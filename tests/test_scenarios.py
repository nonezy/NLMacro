"""Simulate the desktop and process clock. No game, input or network."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import desktop_config as config
import profiles
import recovery
import scenarios as sc
import season


def step(label="Рыбалка", minutes=2):
    return sc.Step(label, minutes, profiles.gameplay({**config.DEFAULTS, **profiles.preset(label)}))


class Scenarios(unittest.TestCase):
    def setUp(self):
        temporary = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", temporary / "desktop-test.json"))
        self.clock = self.enterContext(patch.object(sc.time, "monotonic_ns", return_value=1000))
        w = self.w = Mock(child=None, closing=False)
        w.background.busy = False
        w.background.host.running.return_value = True
        self.host = w.background.host
        w._launch_worker.side_effect = lambda: setattr(w, "child", SimpleNamespace(returncode=None))
        self.steps = [step(), step("Anti-AFK", 1)]
        self.run = sc.Sequence(w, self.steps)

    def done(self, code=0, stage="fishing", expired=True):
        self.w.child.returncode = code
        self.w.child = None
        self.w.session.run.stage = stage
        if expired:
            self.clock.return_value = self.w.recovery.stop_ns
            self.w.recovery.accept_result(sc.result_line('elapsed'))
        self.run.advance()

    def test_strict_limits(self):
        for bad in ([], self.steps * 7, [step(minutes=0)], [step(minutes=True)], [step(minutes=1441)]):
            with self.assertRaises(ValueError):
                sc.Sequence(self.w, bad)

    def test_only_selected_step_needs_quest_categories(self):
        source = dict(config.DEFAULTS, quest_board=False, private_server="PRIVATE",
                      **{"quest_" + kind: False for kind in config.QUEST_KINDS})
        config.save(source)
        editor = Mock(options=sc.editor_options(), steps=[])
        editor.duration.get.return_value = "15"
        self.assertNotIn("PRIVATE", str(editor.options))
        for name in ("Наблюдение", "Квесты", "Рыбалка"):
            editor.choice.current.return_value = list(profiles.PRESETS).index(name)
            sc.Editor.append(editor)
            self.assertEqual(bool(editor.details.set.call_args.args[0]), name == "Квесты")
        self.assertEqual([step.profile["fishing"] for step in editor.steps], [False, True])
        self.assertEqual(editor.listing.insert.call_count, 2)

    def test_snapshot_uses_no_saved_permissions_or_secrets_and_keeps_settings(self):
        cfg = dict(config.DEFAULTS, private_server="PRIVATE", webhook_url="SECRET", discord=True,
                   auto_rejoin=True, record_stats=False, **dict.fromkeys(season.RESOURCE_ACTIONS, True))
        config.save(cfg)
        before = config.CONFIG.read_bytes()
        plan = sc.StepPlan(sc.Step("User", 40, cfg))
        env = plan.environment({recovery.RESUME: "old-ticket"})
        self.assertNotIn(recovery.RESUME, env)
        for word in ("SECRET", "PRIVATE"):
            self.assertNotIn(word, str(env))
        with patch.dict(os.environ, env):
            settings = sc.worker_config()
        self.assertEqual(settings["stop_minutes"], 40)
        self.assertFalse(any(settings[k] for k in (*season.RESOURCE_ACTIONS, "discord", "auto_rejoin",
                                                  "record_stats", "biome_randomizer", "strange_controller")))
        self.assertEqual(config.CONFIG.read_bytes(), before)

    def test_runtime_uses_step_and_never_arms_saved_resource_actions(self):
        config.save(dict(config.DEFAULTS, auto_craft=True, merchant_buy=True, discord=True))
        env = sc.StepPlan(step("Anti-AFK", 10)).environment({})
        with (patch.dict(os.environ, env), patch.object(app.sys, "argv", ["macro", "run", "--desktop-config"]),
              patch.object(app.signal, "signal"), patch.object(app.game, "ABORT", False),
              patch.object(app.game.desktop, "commands", ()), patch.object(app.game.desktop, "close"),
              patch.object(app, "run_instance", return_value=0) as run, patch.object(app, "say")):
            self.assertEqual(app.main(), 0)
        args, _, _, hook = run.call_args.args[:4]
        self.assertTrue(args.anti_afk)
        self.assertFalse(args.fishing or args.event_settings or app.enabled_controllers(args))
        self.assertIsNone(hook)
        self.assertEqual(args.stop_at, int(env[recovery.TIMER]))

    def test_advance_only_on_success_and_elapsed_time(self):
        self.run.launch()
        self.done()
        self.assertTrue(self.run.active)
        self.assertEqual(self.w._launch_worker.call_count, 2)
        self.assertTrue(self.w.recovery.config["anti_afk"])
        self.assertFalse(self.w.recovery.config["fishing"])
        self.done(stage="idle")
        self.assertFalse(self.run.active)
        self.assertEqual(self.run.index, 2)

    def test_unstarted_or_failed_step_cannot_advance(self):
        for params in ({"expired": False}, {"code": 1}, {"stage": "waiting"}, {"stage": "rejoining"}):
            self.run = sc.Sequence(self.w, self.steps)
            self.w._launch_worker.reset_mock()
            self.run.launch()
            self.done(**params)
            self.assertFalse(self.run.active)
            self.w._launch_worker.assert_called_once()

    def test_manual_stop_during_exit_cancels_queue(self):
        self.run.launch()
        self.w.recovery.cancel.set()
        self.done()
        self.assertFalse(self.run.active)
        self.w._launch_worker.assert_called_once()

    def test_lost_or_replaced_background_window_stops_owned_process(self):
        self.run.launch()
        self.w.background.host = Mock()
        self.run.advance()
        self.w.stop.assert_called_once()
        self.assertFalse(self.run.active)

    def test_queue_does_not_stop_a_new_manual_run(self):
        self.run.launch()
        self.w.child = Mock()
        self.run.advance()
        self.w.stop.assert_not_called()
        self.assertFalse(self.run.active)

    def test_no_host_no_input(self):
        self.w.background.host = None
        with self.assertRaises(ValueError):
            sc.Sequence(self.w, self.steps).launch()
        self.w._launch_worker.assert_not_called()

    def test_parent_does_not_force_stop_normal_worker_shutdown(self):
        self.run.launch()
        self.clock.return_value = self.w.recovery.stop_ns
        self.assertFalse(self.w.recovery.expired())
        self.clock.return_value += 8_000_000_000
        self.assertTrue(self.w.recovery.expired())
