from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import app
import desktop_config as config
import event_crafting
import fishing
import game
import memory_match
import profiles
import questboard
import quest_routes


class SpeedTests(TestCase):
    def setUp(self):
        self.addCleanup(game.set_pace, 1)

    def test_wait_floor_and_timeout_never_cut_short(self):
        for value in config.PC_SPEEDS:
            game.set_pace(1 / value)
            self.assertEqual(game.LIMIT, max(1, 1 / value))
            self.assertEqual(game.MOUSE_PACE, 1 / value)
            self.assertGreaterEqual(game.PACE, game.WAIT_FLOOR)
            with patch.object(fishing, "wait_seconds", return_value=True) as wait:
                halt = lambda: False
                fishing.nap(.25, halt)
                self.assertAlmostEqual(wait.call_args.args[0], .25 * max(game.WAIT_FLOOR, 1 / value))

    def test_action_speeds_restore_previous_values_on_failure(self):
        game.set_pace(1.25)
        with patch.object(game, "ACTION_SPEEDS", {"board": 2.0, "aura": .5}):
            with game.action_pace("board"):
                self.assertEqual((game.PACE, game.MOUSE_PACE, game.LIMIT), (.6, .5, 1))
                with self.assertRaises(RuntimeError), game.action_pace("aura"):
                    self.assertEqual((game.PACE, game.LIMIT), (2, 2))
                    raise RuntimeError
                self.assertEqual((game.PACE, game.LIMIT), (.6, 1))
            self.assertEqual((game.PACE, game.MOUSE_PACE, game.LIMIT), (1.25, 1.25, 1.25))

    def test_pointer_travel_scales_once(self):
        with (patch.object(game, "move_path", return_value=[(1, 1), (2, 2), (3, 3)]),
              patch.object(game, "cursor", return_value=(0, 0)),
              patch.object(game, "stopped", return_value=False),
              patch.object(game.desktop, "move"), patch.object(game, "_sleep") as pause):
            for value in config.PC_SPEEDS:
                game.set_pace(1 / value)
                pause.reset_mock()
                game.glide(3, 3, settle=.25, travel=.3)
                self.assertEqual(pause.call_count, 3)
                for step in pause.call_args_list[:2]:
                    self.assertAlmostEqual(step.args[0], .1 / value)
                self.assertAlmostEqual(pause.call_args.args[0], .25 * game.PACE)

    def test_no_short_respawn_even_at_fastest_speed(self):
        with (patch.object(game, "take_foreground", return_value=True), patch.object(fishing, "press") as press,
              patch.object(fishing, "wait_seconds", return_value=True) as wait):
            for value in (.5, 1, 2):
                wait.reset_mock()
                press.reset_mock()
                game.set_pace(1 / value)
                self.assertTrue(fishing.respawn(lambda: False))
                self.assertEqual([c.args[0] for c in press.call_args_list], ["esc", "r", "enter"])
                self.assertEqual([c.args[0] for c in wait.call_args_list], [s * max(1, 1 / value) for s in (1.25, .75, 3)])

    def test_routes_have_identical_input_timestamps(self):
        def replay(route, speed):
            now = 0.
            events = []
            def advance(delay):
                nonlocal now
                now += delay
            game.set_pace(1 / speed)
            with (patch.object(fishing.time, "perf_counter", side_effect=lambda: now),
                  patch.object(fishing.time, "sleep", side_effect=advance),
                  patch.object(game.desktop, "require_foreground"),
                  patch.object(game, "down", side_effect=lambda key: events.append((now, key, True))),
                  patch.object(game, "up", side_effect=lambda key: events.append((now, key, False)))):
                self.assertTrue(fishing.walk(route, lambda: False))
            return events
        routes = [fishing.TO_SHOP, fishing.TO_SHOP_FREE, fishing.TO_SPOT, fishing.TO_SPOT_FREE]
        for vip in (True, False):
            routes.extend((memory_match.route(vip), questboard.board_route(vip),
                           event_crafting.route(vip), quest_routes.grail_route(vip)))
            routes.extend(quest_routes.npc_route(npc, vip) for npc in ("Lime", "Stella", "Jake"))
        for route in routes:
            held = set()
            last_stamp = 0.
            for stamp, action, key in route:
                self.assertGreaterEqual(stamp, last_stamp)
                self.assertIn(key, {"w", "a", "s", "d", " ", "left", "right"})
                if action == "down":
                    self.assertNotIn(key, held)
                    held.add(key)
                else:
                    self.assertEqual(action, "up")
                    self.assertIn(key, held)
                    held.remove(key)
                last_stamp = stamp
            self.assertFalse(held)
            expected = replay(route, 1.)
            self.assertEqual(replay(route, .5), expected)
            self.assertEqual(replay(route, 2), expected)


class SpeedSettingsTests(TestCase):
    def setUp(self):
        path = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(config, "CONFIG", Path(path) / "desktop-beta.json"))

    def test_default_and_corrupt_values(self):
        self.assertEqual(config.load()["pc_speed"], 1.)
        for value in (0., -1., 3., .51, True, "2", None, float("nan")):
            config.CONFIG.write_text(json.dumps({"pc_speed": value}))
            self.assertEqual(config.load()["pc_speed"], 1.)
        for value in config.PC_SPEEDS:
            config.save(dict(config.DEFAULTS, pc_speed=value))
            self.assertEqual(config.load()["pc_speed"], value)

    def test_machine_setting_is_not_part_of_a_preset(self):
        profiles.save("A", dict(config.DEFAULTS, pc_speed=.6))
        self.assertNotIn("pc_speed", profiles.read()["A"])
        config.save(dict(config.DEFAULTS, pc_speed=1.2))
        for flags, value in (([], 1.2), (["--profile", "A"], 1.2), (["--desktop-config"], 1.2),
                             (["--profile", "A", "--pc-speed", "0.5"], .5), (["--pc-speed", "2"], 2)):
            with (patch.object(app.sys, "argv", ["mmacro", "run", *flags]), patch.object(app.signal, "signal"),
                  patch.object(app, "run_instance", return_value=0) as start, patch.object(game.desktop, "commands", ()),
                  patch.object(game.desktop, "close"), patch.object(game, "ABORT", False), patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                self.assertEqual(start.call_args.args[0].pc_speed, value)
        self.assertEqual(config.load()["pc_speed"], 1.2)

    def test_invalid_cli_never_runs(self):
        for value in ("0", "-1", "nan", "0.45", "2.1", "inf", "x"):
            with (patch.object(app.sys, "argv", ["mmacro", "run", "--pc-speed", value]),
                  patch.object(app, "run_instance") as start, redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
                app.main()
            start.assert_not_called()
