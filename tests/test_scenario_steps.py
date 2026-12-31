"""The scenario editor and both sides of the worker contract, with no live client."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime
import gc
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import desktop_config as config
import profiles
import recovery
import scenario_steps as recipes
import scenarios as sc
import season
import session_stats


class RecipeTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", folder / "test.json"))
        self.example = recipes.overnight(config.DEFAULTS)
        self.fish, self.sale, self.board, self.memory, self.idle = self.example.steps
        self.event = replace(self.fish, condition="caught", target=25)

    def test_roundtrip_filters_credentials_and_snapshots_gameplay(self):
        data = dict(config.DEFAULTS, webhook_url="SECRET", private_server="PRIVATE",
                    auto_rejoin=True, discord=True, sell_limit=5, vip=True)
        config.save(data)
        before = config.CONFIG.read_bytes()
        recipe = sc.Scenario((replace(self.event, profile=data), self.sale), "00:05")
        name = recipes.save("  Night  ", recipe)
        contents = recipes.path().read_text()
        self.assertNotIn("SECRET", contents)
        self.assertNotIn("PRIVATE", contents)
        self.assertEqual(name, "Night")
        data["vip"] = False
        stored = recipes.read()[name]
        self.assertTrue(stored.steps[0].profile["vip"])
        self.assertEqual(stored.stop_time, "00:05")
        self.assertEqual(stored.steps[0].target, 25)
        self.assertFalse(stored.steps[0].profile["biome_randomizer"])
        with self.assertRaises(FileExistsError):
            recipes.save(name, self.example)
        recipes.save(name, self.example, overwrite=True)
        self.assertEqual(recipes.read(), {name: self.example})
        recipes.delete(name)
        self.assertEqual(recipes.read(), {})
        self.assertEqual(config.CONFIG.read_bytes(), before)

    def test_damaged_storage_not_replaced(self):
        recipes.save("One", self.example)
        data = json.loads(recipes.path().read_text())
        data["recipes"]["One"]["steps"][0]["profile"]["auto_craft"] = True
        for bad in (json.dumps(data), "{", "[]", '{"version": 2, "recipes": {}}'):
            recipes.path().write_text(bad)
            with self.assertRaises(ValueError):
                recipes.save("Two", self.example)
            self.assertEqual(recipes.path().read_text(), bad)

    def test_reject_invalid_or_impossible_goals(self):
        for invalid in (
            replace(self.event, target=True), replace(self.event, target=0),
            replace(self.event, target=100000), replace(self.event, condition="rounds"),
            replace(self.event, condition="board"), replace(self.event, on_timeout="retry"),
            replace(self.event, condition="biome", target="WET"),
            replace(self.event, condition="merchant", target="Flarg"),
            replace(self.fish, action="arbitrary"), replace(self.fish, condition="unknown"),
            replace(self.sale, condition="caught", target=1), replace(self.sale, on_timeout="next"),
            replace(self.idle, condition="caught", target=1),
        ):
            with self.subTest(step=invalid.name), self.assertRaises(ValueError):
                invalid.checked()
        for value in ("25:01", "-1:03", "8:00", "08:70", "٠١:٣٠", None, True):
            with self.assertRaises(ValueError):
                sc.Scenario((self.fish,), value).checked()

    def test_next_clock_across_midnight_and_same_minute(self):
        with patch.object(recipes, "datetime", wraps=datetime) as local, patch.object(
                recipes.time, "monotonic_ns", return_value=200):
            local.now.return_value = datetime(2026, 12, 29, 23, 58, 30)
            self.assertEqual(recipes.next_clock("00:01"), 200 + 150_000_000_000)
            self.assertEqual(recipes.next_clock("23:59"), 200 + 30_000_000_000)
            self.assertEqual(recipes.next_clock("23:58"), 200 + 86_370_000_000_000)

    def test_explicit_destinations_are_forward_and_present(self):
        for route in ("step:0", "step:1", "step:3", "step:02", "step:-2", "step:٢", 2, True, None, {}):
            for key in ("on_success", "on_timeout"):
                with self.subTest(key=key, route=route), self.assertRaises(ValueError):
                    sc.Scenario((replace(self.event, **{key:route}), self.sale)).checked()
        with self.assertRaises(ValueError):
            sc.Scenario((self.event, replace(self.sale, on_success="step:1"))).checked()
        with self.assertRaises(ValueError):
            sc.Scenario((self.event,), daily_rewards=1).checked()

    def test_library_keeps_v1_until_branch_or_rewards_and_refuses_partial_v2(self):
        recipes.save("Original", self.example)
        old = json.loads(recipes.path().read_text())
        self.assertEqual(old["version"], 1)
        self.assertNotIn("daily_rewards", old["recipes"]["Original"])
        self.assertNotIn("on_success", old["recipes"]["Original"]["steps"][0])
        custom = sc.Scenario((replace(self.event, on_timeout="step:3"), self.sale, self.idle),
                             daily_rewards=True)
        recipes.save("Catch", custom)
        latest = recipes.path().read_text()
        self.assertEqual(json.loads(latest)["version"], 2)
        self.assertEqual(recipes.read(), {"Original": self.example, "Catch": custom})
        for key in ("on_success", "on_timeout", "daily_rewards"):
            data = json.loads(latest)
            entry = data["recipes"]["Catch"]
            (entry if key == "daily_rewards" else entry["steps"][0]).pop(key)
            recipes.path().write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                recipes.read()
        recipes.path().write_text(latest)
        recipes.delete("Catch")
        self.assertEqual(json.loads(recipes.path().read_text()), old)

    def test_template_and_one_shot_worker_switches(self):
        config.save(dict(config.DEFAULTS, auto_craft=True, merchant_buy=True, discord=True))
        self.assertEqual(self.example.stop_time, "08:00")
        self.assertEqual(self.fish.minutes, 120)
        self.assertFalse(self.fish.profile["sell_on_start"])
        self.assertEqual(self.fish.profile["sell_every"], 0)
        self.assertTrue(self.idle.profile["anti_afk"])
        for step, flag in ((self.sale, "fishing"), (self.board, "quest_board"), (self.memory, "memory_match")):
            source = dict(config.DEFAULTS, **dict.fromkeys(profiles.SWITCHES, True), sell_limit=7)
            plan = sc.StepPlan(replace(step, profile=source))
            with patch.dict(os.environ, plan.environment({})):
                settings = sc.worker_config()
            self.assertEqual([k for k in profiles.SWITCHES if settings[k]], [flag])
            self.assertFalse(any(settings[k] for k in (*season.RESOURCE_ACTIONS, "discord", "auto_rejoin")))
            self.assertEqual(settings["scenario_action"], step.action)
            if step.action == "sell":
                self.assertEqual((settings["sell_limit"], settings["sell_every"], settings["sell_on_start"]),
                                 (0, 0, True))

    def test_real_desktop_config_parser_delivers_the_goal_or_one_shot(self):
        for step in (self.event, self.sale, self.board, self.memory):
            env = sc.StepPlan(step).environment({})
            with (patch.dict(os.environ, env),
                  patch.object(app.sys, "argv", ["macro", "run", "--desktop-config", "--background-window"]),
                  patch.object(app.signal, "signal"), patch.object(app.game, "ABORT", False),
                  patch.object(app.game.desktop, "background", True, create=True),
                  patch.object(app.game.desktop, "commands", ()), patch.object(app.game.desktop, "close"),
                  patch.object(app, "run_instance", return_value=0) as run, patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
            args = run.call_args.args[0]
            self.assertEqual(args.scenario_action, step.action)
            self.assertEqual(args.scenario_condition, step.condition)
            self.assertEqual(args.stop_at, int(env[recovery.TIMER]))
            if step.condition == "caught":
                args.scenario_goal.record("caught", 25)
                self.assertTrue(args.scenario_goal.reached)
            if step.action == "sell":
                self.assertTrue(args.fishing and args.sell_on_start)
                self.assertEqual(args.sell_limit, 0)
            if step.action == "board":
                self.assertTrue(args.quest_board)
            if step.action == "memory":
                self.assertTrue(args.memory_match)

    def test_recorded_events_without_database(self):
        stats = session_stats.Recorder(None, Mock())
        for key, target, events in (
            ("caught", 3, (("failed", 1), ("caught", 2), ("caught", 1))),
            ("sold", 5, (("caught", 5), ("sold", 4), ("sold", 4))),
            ("board", 1, (("board_failed", 1), ("board", 1))),
            ("rounds", 2, (("memory", 10), ("memory", 0))),
            ("merchant", "Mari", (("merchant", 1, "Jester"), ("merchant", 1, "Mari"))),
            ("biome", "RAINY", (("biome", 1, "SNOWY"), ("biome", 1, "RAINY"))),
        ):
            goal = sc.Goal(key, target)
            stats.on_event = goal.record
            for event in events:
                self.assertFalse(goal.reached)
                stats.record(*event)
            self.assertTrue(goal.reached)
            stats.record("biome", 1, "SNOWY")
            self.assertTrue(goal.reached)


class Transitions(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(sc.time, "monotonic_ns", return_value=1_000))
        self.fish, self.sale, self.board, self.memory, self.idle = recipes.overnight(config.DEFAULTS).steps
        self.event = replace(self.fish, condition="caught", target=25)
        self.w = Mock(child=None, closing=False)
        self.w.background.busy = False
        self.w.background.host.running.return_value = True
        self.w._launch_worker.side_effect = lambda: setattr(self.w, "child", SimpleNamespace(returncode=None))

    def begin(self, *steps, stop_time=""):
        self.w._launch_worker.reset_mock()
        self.run = sc.Sequence(self.w, steps, stop_time)
        self.run.launch()

    def exit(self, status=None, *, code=0, expire=False, stage="idle"):
        if expire:
            self.clock.return_value = self.w.recovery.stop_ns
            status = status or 'elapsed'
        if status:
            self.assertTrue(self.w.recovery.accept_result(sc.result_line(status)))
        self.w.child.returncode = code
        self.w.child = None
        self.w.session.run.stage = stage
        self.run.advance()

    def test_complete_example_with_cooldown_and_hard_stop(self):
        deadline = 12_000_000_000_000
        with patch.object(recipes, "next_clock", return_value=deadline) as next_clock:
            self.begin(self.fish, self.sale, self.board, self.memory, self.idle, stop_time="08:00")
            self.exit(expire=True)
            self.exit("done")
            self.exit("done")
            self.exit("skip")
            self.assertEqual(self.w.recovery.stop_ns, deadline)
            self.assertTrue(self.w.recovery.config["anti_afk"])
            self.exit(expire=True)
        next_clock.assert_called_once_with("08:00")
        self.assertFalse(self.run.active)
        self.assertIn("08:00", self.run.message)
        self.assertEqual(self.run.history, ["timer", "done", "done", "skip"])
        self.assertEqual(self.w._launch_worker.call_count, 5)

    def test_global_wall_time_can_cut_off_the_first_step(self):
        with patch.object(recipes, "next_clock", return_value=50_000):
            self.begin(self.fish, self.sale, stop_time="08:00")
            self.assertEqual(self.w.recovery.environment({})[recovery.TIMER], "50000")
            self.exit(expire=True)
        self.assertFalse(self.run.active)
        self.w._launch_worker.assert_called_once()

    def test_clock_condition_obeys_max_duration(self):
        step = replace(self.idle, condition="clock", target="23:05", minutes=3)
        for seconds, expected in ((10, True), (200, False)):
            with patch.object(recipes, "next_clock", return_value=self.clock.return_value + seconds * 10**9):
                self.begin(step, self.sale)
                self.assertEqual(self.w.recovery.config["scenario_condition"], "timer")
                self.exit(expire=True)
                self.assertEqual(self.run.active, expected)
                if expected:
                    self.exit(code=1)

    def test_only_confirmed_one_shots_may_advance(self):
        for step in (self.sale, self.board, self.memory):
            for args in (dict(code=1), dict(code=1, status="done"), dict(expire=True),
                         dict(expire=True, code=1), dict(stage="waiting", status="done"), {}):
                self.begin(step, self.idle)
                self.exit(**args)
                self.assertFalse(self.run.active)
                self.w._launch_worker.assert_called_once()
        self.begin(self.sale, self.idle)
        self.exit("skip")
        self.assertFalse(self.run.active)

    def test_malformed_late_or_duplicate_results_never_advance(self):
        for lines in (("bad",), ("done 999",), ("done 1001",), ("done 1000", "done 1000")):
            self.begin(self.sale, self.idle)
            self.assertFalse(self.w.recovery.accept_result("12:01:00 " + sc.result_line("done")))
            for line in lines:
                self.w.recovery.accept_result(sc.RESULT + line)
            self.exit()
            self.assertFalse(self.run.active)
        self.begin(self.sale, self.idle)
        self.exit("done", expire=True)
        self.assertFalse(self.run.active)

    def test_goal_timeout_is_explicit_and_never_ignores_an_error(self):
        self.begin(self.event, self.sale)
        self.exit(expire=True)
        self.assertFalse(self.run.active)
        self.assertEqual(self.run.history, ["timeout"])
        step = replace(self.event, on_timeout="next")
        self.begin(step, self.sale)
        self.exit(expire=True, code=1)
        self.assertFalse(self.run.active)
        self.begin(step, self.sale)
        self.exit(expire=True)
        self.assertTrue(self.run.active)
        self.assertEqual(self.run.history, ["timeout"])
        self.exit(code=1)
        self.begin(step, self.sale)
        self.exit("done")
        self.assertEqual(self.run.history, ["done"])

    def test_poll_after_deadline_needs_a_timer_marker(self):
        for status in (None, "elapsed"):
            self.begin(self.fish, self.sale)
            if status:
                self.w.recovery.accept_result(sc.result_line(status))  # too early
            self.clock.return_value = self.w.recovery.stop_ns + 1
            self.exit(stage="flarg")
            self.assertFalse(self.run.active)
            self.w._launch_worker.assert_called_once()

    def test_global_clock_stops_one_shots_without_reporting_failure(self):
        for step in (self.sale, self.board, self.memory):
            with patch.object(recipes, "next_clock", return_value=self.clock.return_value + 10_000):
                self.begin(step, self.idle, stop_time="08:00")
                self.exit("elapsed", expire=True, stage=step.action)
                self.assertIn("08:00", self.run.message)
                self.assertFalse(self.run.active)
                self.w._launch_worker.assert_called_once()

    def test_interrupted_flarg_never_advances_to_second_sale(self):
        for action, incomplete in (("timed", False), ("timed", True), ("sell", False), ("board", False), ("memory", False)):
            step = {"timed": self.fish, "sell": self.sale, "board": self.board, "memory": self.memory}[action]
            with self.subTest(action=action, incomplete=incomplete), patch.object(
                    recipes, "next_clock", return_value=self.clock.return_value + 10_000):
                self.begin(step, self.sale, stop_time="" if action == "timed" else "08:00")
                args = SimpleNamespace(scenario_action=action, private_server="", log_file="test",
                                       log_dir=None, hold_biome=())
                stop = Event()
                fisher = app.fishing.Fisher() if step.profile["fishing"] else None
                log = Mock(identity=1)
                log.session.ready = True
                def halt(*a, **kw):
                    if fisher:
                        fisher.sale_in_progress = not incomplete
                        fisher.incomplete_sales = int(incomplete)
                    self.clock.return_value = self.w.recovery.stop_ns
                    args.scenario_elapsed = True
                    stop.set()

                output = StringIO()
                with (patch.dict(os.environ, self.w.recovery.environment({})),
                      patch.object(app.game, "desktop", Mock()),
                      patch.object(app, "run_game_actions", side_effect=halt),
                      patch.object(app, "run_single_action", side_effect=halt)):
                    code = app.run_game_session(args, stop, log, Mock(), None, fisher, {}, 0)
                    self.assertEqual(code, 0)
                    with redirect_stdout(output):
                        app.publish_scenario_result(args, False)
                self.assertTrue(self.w.recovery.accept_result(output.getvalue().strip()))
                self.assertEqual(self.w.recovery.result, "sale_pending" if fisher else "elapsed")
                self.exit(stage="flarg" if fisher else action)
                if action != "timed":
                    self.assertIn("08:00", self.run.message)
                if fisher:
                    self.assertIn("FP", self.run.message)
                self.assertFalse(self.run.active)
                self.w._launch_worker.assert_called_once()

    def test_user_stop_after_confirmation_still_cancels(self):
        self.begin(self.sale, self.idle)
        self.w.recovery.cancel.set()
        self.exit("done")
        self.assertFalse(self.run.active)
        self.w._launch_worker.assert_called_once()

    def test_partial_full_bag_sale_closes_flarg_before_any_cast_or_later_sale(self):
        self.begin(self.fish, self.sale)
        args = SimpleNamespace(scenario_action="timed", private_server="", log_file="test",
                               log_dir=None, hold_biome=())
        log = Mock(identity=1)
        log.session.ready = True
        stop = Event()
        fisher = app.fishing.Fisher(say=Mock(), sell_every=0, sell_on_start=False)
        fisher.full_bag()

        def partial(*a, **kw):
            fisher.to_spot(stop.is_set, selling=fisher.sell_pending)
            self.assertTrue(stop.is_set())
            self.clock.return_value = self.w.recovery.stop_ns
            args.scenario_elapsed = True

        with (patch.dict(os.environ, self.w.recovery.environment({})),
              patch.object(app.game, "desktop", Mock()),
              patch.object(app, "run_game_actions", side_effect=partial),
              patch.object(fisher, "prepare_spawn", return_value=True),
              patch.object(app.game, "align_camera", return_value=True),
              patch.object(app.fishing, "talked", return_value=True),
              patch.object(app.fishing, "walk", return_value=True),
              patch.object(app.fishing, "nap", return_value=True),
              patch.object(app.fishing, "sell", return_value=(1, False)) as sell,
              patch.object(app.fishing, "close_fishing_shop", return_value=True) as shop,
              patch.object(app.fishing, "close_flarg_dialogue", return_value=True) as dialogue,
              patch.object(fisher, "cast") as cast):
            self.assertEqual(app.run_game_session(args, stop, log, Mock(), None, fisher, {}, 0), 0)
        sell.assert_called_once()
        shop.assert_called_once()
        dialogue.assert_called_once()
        cast.assert_not_called()
        with redirect_stdout(StringIO()) as output:
            app.publish_scenario_result(args, False)
        self.assertTrue(self.w.recovery.accept_result(output.getvalue().strip()))
        self.assertEqual(self.w.recovery.result, "sale_pending")
        self.exit(stage="flarg")
        self.assertFalse(self.run.active)
        self.w._launch_worker.assert_called_once()
        self.assertIn("FP", self.run.message)

    def test_branch_timeout_skips_sale_and_preserves_deadline(self):
        step = replace(self.event, on_timeout="step:3")
        deadline = 12_000_000_000_000
        with patch.object(recipes, "next_clock", return_value=deadline):
            self.begin(step, self.sale, self.idle, stop_time="08:00")
            self.exit(expire=True)
        self.assertEqual(self.run.index, 2)
        self.assertEqual(self.run.history, ["timeout", "bypass"])
        self.assertEqual(self.w.recovery.stop_ns, deadline)
        self.assertTrue(self.w.recovery.config["anti_afk"])
        self.assertEqual(self.w._launch_worker.call_count, 2)

    def test_branch_success_stop_and_unknown_sale(self):
        step = replace(self.event, on_success="step:3")
        self.begin(step, self.sale, replace(self.board, on_success="stop"), self.idle)
        self.exit("done")
        self.assertEqual(self.run.index, 2)
        self.exit("done")
        self.assertFalse(self.run.active)
        self.assertEqual(self.run.history, ["done", "bypass", "done"])
        self.assertEqual(self.w._launch_worker.call_count, 2)
        self.begin(step, self.sale, self.idle)
        self.exit("sale_pending")
        self.assertFalse(self.run.active)
        self.w._launch_worker.assert_called_once()

    def test_daily_rewards_require_recipe_opt_in_and_pending_cannot_branch(self):
        step = replace(self.event, on_success="step:3", on_timeout="step:3")
        for enabled in (False, True):
            self.run = sc.Sequence(self.w, (step, self.sale, self.idle), daily_rewards=enabled)
            self.run.launch()
            with patch.dict(os.environ, self.run.plan.environment({})), patch.object(
                    config, "load", return_value=dict(config.DEFAULTS, daily_rewards=not enabled)):
                self.assertIs(sc.worker_config()["daily_rewards"], enabled)
            self.exit("daily_pending")
            self.assertFalse(self.run.active)
            self.assertEqual(self.run.history, [])
            if enabled:
                self.assertIn("Daily Rewards", self.run.message)


@unittest.skipUnless(os.environ.get("DISPLAY"), "Tk needs an isolated display")
class EditorTest(unittest.TestCase):
    def release_widgets(self):
        # A later watcher thread must not be the one that collects Tk variables.
        self.editor = self.owner = None
        gc.collect()

    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", folder / "test.json"))
        root = tk.Tk()
        self.addCleanup(self.release_widgets)
        self.addCleanup(root.destroy)
        root.withdraw()
        self.owner = Mock(root=root, child=None, closing=False)
        self.owner.background.busy = False
        self.owner._launch_worker.side_effect = lambda: setattr(self.owner, "child", SimpleNamespace(returncode=None))
        self.editor = sc.Editor(self.owner)
        self.editor.template()
        self.editor.update()

    def test_edit_save_load_and_start(self):
        e = self.editor
        self.assertEqual(len(e.steps), 5)
        e.condition.current(e.keys.index("caught"))
        e.change_target()
        e.target.set("25")
        e.timeout.current(e.links.index("next"))
        e.apply.invoke()
        e.update()
        self.assertEqual(e.steps[0].target, 25)
        self.assertEqual(e.steps[0].on_timeout, "next")
        e.save()
        e.clear()
        e.name.current(0)
        e.load()
        e.update()
        self.assertEqual(e.target.get(), "25")
        self.assertEqual(e.stop_time.get(), "08:00")
        e.move(1)
        self.assertEqual(e.steps[0].action, "sell")
        e.drop()
        self.assertEqual(len(e.steps), 4)
        e.add.invoke()
        self.assertEqual(len(e.steps), 5)
        e.start.invoke()
        self.assertTrue(e.queue.active)
        self.assertTrue(e.add.instate(["disabled"]))
        e.stop.invoke()
        self.assertFalse(e.queue.active)
        self.owner.stop.assert_called_once()
        with patch.object(sc.messagebox, "askyesno", return_value=True):
            e.delete()
        self.assertEqual(recipes.read(), {})

    def test_replacement_does_not_change_loaded_gameplay_settings(self):
        e = self.editor
        self.assertFalse(e.steps[0].profile["sell_on_start"])
        e.duration.set(90)
        e.apply.invoke()
        self.assertFalse(e.steps[0].profile["sell_on_start"])
        self.assertEqual(e.steps[0].minutes, 90)
        e.focus_row(3)
        self.assertTrue(e.condition.instate(["disabled"]))
        self.assertTrue(e.timeout.instate(["disabled"]))
