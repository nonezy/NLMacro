"""Per-stage menu timing. All screen I/O and movement are simulated."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import desktop_config as config
import fishing
import game
import memory_match
import profiles
import questboard


def timing():
    return game.PACE, game.MOUSE_PACE, game.LIMIT


class ActionSettingsTests(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", directory / "desktop.json"))

    def test_old_settings_and_all_supported_values(self):
        config.CONFIG.write_text('{"pc_speed": 1.4}')
        for action in config.PACE_ACTIONS:
            self.assertEqual(config.load()[f"pace_{action}"], 0.)
        for speed in (0., *config.PC_SPEEDS):
            settings = {f"pace_{action}": speed for action in config.PACE_ACTIONS}
            config.save(settings)
            loaded = config.load()
            for key in settings:
                self.assertEqual(loaded[key], speed)

    def test_corrupt_speed_only_resets_its_own_override(self):
        for invalid in (True, False, None, "1.5", .45, .55, -1, 2.1, float("nan"), float("inf")):
            with self.subTest(invalid=invalid):
                config.CONFIG.write_text(json.dumps({"pc_speed": 1.2, "pace_board": 2, "pace_sale": invalid}))
                settings = config.load()
                self.assertEqual(settings["pace_sale"], 0.)
                self.assertEqual(settings["pc_speed"], 1.2)
                self.assertEqual(settings["pace_board"], 2.)
                with self.assertRaises(ValueError):
                    config.save(dict(settings, pace_sale=invalid))

    def test_explicit_overrides_survive_profile_and_general_cli_speed(self):
        settings = dict(config.DEFAULTS, pc_speed=1.2, pace_board=.7, pace_sale=2.)
        config.save(settings)
        profiles.save("A", settings)
        self.assertFalse(any(key.startswith("pace_") for key in profiles.read()["A"]))
        for flags, base in (([], 1.2), (["--desktop-config"], 1.2), (["--profile", "A", "--pc-speed", ".8"], .8)):
            with (self.subTest(flags=flags), patch.object(app.sys, "argv", ["mmacro", "run", *flags]),
                  patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
                  patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
                  patch.object(game, "ABORT", False), patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                expected = dict.fromkeys(config.PACE_ACTIONS, base)
                expected.update(board=.7, sale=2.)
                self.assertEqual(run.call_args.args[0].action_speeds, expected)
        self.assertEqual(config.load(), settings)


class ActionPaceTests(TestCase):
    def setUp(self):
        self.addCleanup(game.set_pace, 1)
        game.set_pace(1.25)
        self.enterContext(patch.object(game, "ACTION_SPEEDS", dict(
            board=2., memory=.5, controllers=1.25, aura=.8, fishing=1., sale=.5)))
        self.enterContext(patch.object(game, "INTERRUPT", None))
        self.enterContext(patch.object(game, "ABORT", False))
        self.enterContext(patch.object(game.desktop, "foreground", return_value=object()))
        self.enterContext(patch.object(game, "handle_daily_rewards", return_value=True))
        self.enterContext(patch.object(app, "_DESKTOP_PROGRESS", False))
        self.stop = Event()

    def actions(self, *, visits=(), fisher=None, due=None):
        return app.run_game_actions(self.stop, SimpleNamespace(current="NORMAL"), Mock(), None,
                                    fisher, due or {}, 0, self.stop.is_set, visits=visits)

    def test_limits_and_restoration_even_when_a_nested_menu_fails(self):
        for bad in (None, True, 0, .45, -1, 2.1, float("nan"), float("inf")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                game.set_pace(bad)
            self.assertEqual(timing(), (1.25, 1.25, 1.25))
        with game.action_pace("board"):
            self.assertEqual(timing(), (.6, .5, 1))
            with self.assertRaises(game.DialogError), game.action_pace("memory"):
                self.assertEqual(timing(), (2, 2, 2))
                raise game.DialogError
            self.assertEqual(timing(), (.6, .5, 1))
        self.assertEqual(timing(), (1.25, 1.25, 1.25))

    def test_visits_enter_their_own_speed_and_unwind_on_failure(self):
        for task, expected in ((questboard.QuestBoard(False, (), True), (.6, .5, 1)),
                               (memory_match.MemoryMatch(False), (2, 2, 2))):
            def visit(*_):
                self.assertEqual(timing(), expected)
                raise game.DialogError("stop")

            with self.subTest(task=task.activity), patch.object(task, "visit", side_effect=visit):
                self.assertEqual(self.actions(visits=(task,)), "stop")
                self.assertEqual(timing(), (1.25, 1.25, 1.25))

    def test_both_controllers_keep_their_speed_through_inventory_close(self):
        seen = []
        for term in (game.BR, game.SC):
            self.stop.clear()
            with (patch.object(game, "item_pass", side_effect=lambda *a, **k: seen.append(timing())),
                  patch.object(game, "close_inventory", side_effect=lambda: seen.append(timing())),
                  patch.object(self.stop, "wait", side_effect=lambda _: self.stop.set())):
                self.actions(due={term: 0})
                self.assertEqual(timing(), (1.25, 1.25, 1.25))
        self.assertEqual(seen, [(.8, .8, 1)] * 4)

    def test_sale_and_first_cast_have_independent_speeds(self):
        seen = []
        fisher = fishing.Fisher(say=Mock(), unequip_on_spawn=False)
        fisher.spawn_ready = True

        def cast(*args, **kwargs):
            seen.append(("cast", timing()))
            self.stop.set()
            return False

        with (patch.object(game, "align_camera", return_value=True),
              patch.object(fishing, "walk", return_value=True), patch.object(fishing, "nap", return_value=True),
              patch.object(fishing, "talked", return_value=True),
              patch.object(fishing, "sell", side_effect=lambda *a, **k: seen.append(("sale", timing())) or (0, True)),
              patch.object(fishing, "close_fishing_shop", return_value=True),
              patch.object(fishing, "close_flarg_dialogue", return_value=True),
              patch.object(fishing, "cast", side_effect=cast)):
            self.actions(fisher=fisher)
        self.assertEqual(seen, [("sale", (2, 2, 2)), ("cast", (1, 1, 1))])
        self.assertEqual(timing(), (1.25, 1.25, 1.25))

    def test_aura_cleanup_uses_its_own_timing_even_inside_a_visit(self):
        checks = []
        with (game.action_pace("board"), patch.object(fishing, "wait_seconds", return_value=True) as wait,
              patch.object(fishing, "aura_storage_layout", side_effect=lambda: checks.append(timing()))):
            self.assertTrue(fishing.close_aura_storage(lambda: False))
            self.assertEqual(timing(), (.6, .5, 1))
        self.assertEqual(checks, [(1.25, 1.25, 1.25)] * 2)
        self.assertAlmostEqual(wait.call_args.args[0], .35 * 1.25)
