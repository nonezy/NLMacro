from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
import desktop_config
import game


class AntiAfkTests(unittest.TestCase):
    def test_run_reads_settings_when_only_anti_afk_is_selected(self):
        config = {**desktop_config.DEFAULTS, "anti_afk": True, "anti_afk_interval": 17,
                  "fishing": False, "biome_randomizer": False, "strange_controller": False}
        with patch.object(app.sys, "argv", ["mmacro", "run", "--desktop-config"]), patch.object(
            desktop_config, "load", return_value=config
        ), patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run, patch.object(
            game.desktop, "commands", ()
        ), patch.object(game.desktop, "close"), patch.object(game, "ABORT", False), patch.object(app, "say"):
            self.assertEqual(app.main(), 0)
            args = run.call_args.args[0]
            self.assertTrue(args.anti_afk)
            self.assertEqual(args.anti_afk_interval, 17)
            self.assertFalse(args.fishing or app.enabled_controllers(args))

    def test_jump_only_session_honors_each_interval_and_stop(self):
        nanoseconds = 1_000_000_000
        now = 0
        jumps = []

        def wait(seconds):
            nonlocal now
            now += round(seconds * nanoseconds)

        def jump(key, *, hold):
            self.assertEqual(key, " ")
            self.assertGreaterEqual(hold, 0.05)
            jumps.append(now)
            wait(hold)

        stop = SimpleNamespace(is_set=lambda: len(jumps) >= 3, wait=wait)
        with patch.object(app.time, "monotonic_ns", side_effect=lambda: now), patch.object(
            game.desktop, "foreground", return_value=object()
        ), patch.object(game, "tap", side_effect=jump), patch.object(
            game, "handle_daily_rewards"
        ) as rewards:
            timer = app.AntiAfk(2)
            app.run_game_actions(stop, None, print, None, None, {}, 0, stop.is_set, anti_afk=timer)
            self.assertEqual(jumps, [2 * nanoseconds, 4 * nanoseconds, 6 * nanoseconds])
            rewards.assert_not_called()

    def test_missed_intervals_do_not_queue_jumps(self):
        with patch.object(app.time, "monotonic_ns", side_effect=[0, 10_000_000_000, 10_000_000_000]), patch.object(
            game, "tap"
        ) as jump:
            timer = app.AntiAfk(2)
            timer.jump_if_due(lambda: False)
            timer.jump_if_due(lambda: False)
            jump.assert_called_once_with(" ", hold=0.1)
            self.assertEqual(timer.deadline, 12_000_000_000)


if __name__ == "__main__":
    unittest.main()
