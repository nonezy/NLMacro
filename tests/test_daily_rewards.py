from contextlib import redirect_stdout
from io import StringIO
import os
from types import SimpleNamespace
import unittest
from threading import Event
from unittest.mock import Mock, call, patch

import numpy as np

import app
import desktop_config as config
import game
import reward_panel
import scenarios
from linux_desktop import Window
import points
from localization import tr


class DailyTests(unittest.TestCase):
    def test_bright_sky_only_runs_fallback_if_caption_edges_are_present(self):
        title = np.zeros((53, 240, 3), np.uint8)
        title[:, :180] = np.linspace((98, 154, 201), (176, 213, 244), len(title))[:, None]
        title[:, 184:186] = 240
        with (patch("panel_titles.detect_region", return_value={}),
              patch("ocr.read_lines", return_value=["Daily Rewards"]) as lines,
              patch("ocr.read_word", return_value="") as word):
            self.assertFalse(reward_panel._has_title(title, (1600, 900), False))
            lines.assert_not_called()
            word.assert_not_called()
            title[15:31, 84:155:4] = 215
            self.assertTrue(reward_panel._has_title(title, (1600, 900), False))
            lines.assert_called_once()

    def test_green_terrain_and_off_center_highlights_do_not_start_slow_title_ocr(self):
        geometry = reward_panel.layout(1600, 900)
        l, t, r, b = geometry.capture
        frame = np.full((b-t, r-l, 3), (100, 180, 222), dtype=np.uint8)
        title = geometry.crop(frame, geometry.title)
        title[6:17, -32:] = 210
        geometry.crop(frame, geometry.claim)[:] = (43, 175, 74)
        with (patch("panel_titles.detect_region", return_value={}),
              patch("ocr.read_lines", return_value=["Daily Rewards"]) as detect,
              patch("ocr.read_word", return_value="Claim")):
            self.assertIsNone(reward_panel.read(frame, geometry))
            detect.assert_not_called()
            title[16:27, 86:155] = 225
            self.assertEqual(reward_panel.read(frame, geometry), "claim")
            detect.assert_called_once()

    def test_green_framed_action_vetoes_input_while_the_header_is_hidden(self):
        geometry = reward_panel.layout(1600, 900)
        l, t, r, b = geometry.capture
        frame = np.zeros((b-t, r-l, 3), np.uint8)
        button = geometry.crop(frame, geometry.claim)
        button[10:26, 96:144, 1] = 185
        with (patch.object(reward_panel, "_has_title", return_value=False),
              patch.object(reward_panel, "_action", return_value="claim") as caption):
            self.assertIsNone(reward_panel.read(frame, geometry))
            button[:, :2, 1] = 185
            self.assertIsNone(reward_panel.read(frame, geometry))
            button[:, -2:, 1] = 185
            self.assertEqual(reward_panel.read(frame, geometry), "unreadable")
            caption.return_value = "unreadable"
            self.assertIsNone(reward_panel.read(frame, geometry))
            caption.return_value = "covered"
            self.assertIsNone(reward_panel.read(frame, geometry))

    def test_rewards_over_shop(self):
        window = Window("daily", -1920, 30, 1920, 1052)
        geometry = reward_panel.layout(window.width, window.height)
        l, t, r, b = geometry.capture
        frame = np.zeros((b-t, r-l, 3), np.uint8)
        geometry.crop(frame, geometry.title)[18:23, 80:210] = 220
        geometry.crop(frame, geometry.claim)[12:30, 115:175, 1] = 180
        for title, label, expected in (("Daily Rewards", "Claim", "claim"),
                                       ("Doity Reweads", "Claim", "claim"),
                                       ("Sell Confirm", "Claim", None),
                                       ("Daily Rewards", "Sell", "unreadable")):
            with (patch.object(game, "roblox_window", return_value=window),
                  patch.object(game, "grab", return_value=frame) as capture,
                  patch("ocr.read_lines", return_value=[title]),
                  patch("ocr.read_word", side_effect=["?", label])):
                self.assertEqual(game.daily_state(), expected)
                capture.assert_called_once_with((window.x+l, window.y+t, window.x+r, window.y+b))

    def test_quest_line_must_span_both_edges_and_be_unambiguous(self):
        image = np.zeros((60, 272, 3), np.uint8)
        image[20:28] = 220
        with (patch("panel_titles.detect_region", return_value={}),
              patch("ocr.read_word", return_value="oll Twilight ot the moment the sun") as line,
              patch("ocr.read_lines", return_value=["Daily Rewards"]) as read):
            self.assertFalse(reward_panel._has_title(image, (1808, 1018), False))
            read.assert_not_called()
            for word in ("", "the moment", "Daily Rewards at the moment of reset",
                         "Claim reward at the moment of reset", "a different long label without the phrase"):
                line.return_value = word
                self.assertTrue(reward_panel._has_title(image, (1808, 1018), False))
            line.reset_mock()
            self.assertTrue(reward_panel._has_title(image, (1808, 1018), True))
            image[:, :25] = 0
            self.assertTrue(reward_panel._has_title(image, (1808, 1018), False))
            line.assert_not_called()

    def test_exact_actions_and_occluded_text(self):
        layout = reward_panel.layout(1920, 1052)
        l, t, r, b = layout.capture
        image = np.full((b-t, r-l, 3), 15, np.uint8)
        button = layout.crop(image, layout.claim)
        with patch("panel_titles.detect_region", return_value={"Daily Rewards": (0, 0, 1, 1)}):
            for label, lit, target in (("Cloim", True, "claim"), ("Claim", False, "disabled"),
                                       ("Cloimed!", False, "claimed"), ("Already claimed!", True, "claimed"),
                                       ("Claim All", True, "unreadable"), ("Reclaim", True, "unreadable"),
                                       ("Sell", True, "unreadable"), ("Buy", False, "inactive")):
                button[:] = 15
                if lit:
                    button[9:27, 115:175, 1] = 180
                with self.subTest(label=label), patch("ocr.read_word", side_effect=[label, "Claim"]) as read:
                    self.assertEqual(reward_panel.read(image, layout), target)
                    read.assert_called_once()
            button[9:27, 115:175, 1] = 180
            button[10:20, 138:148] = 255
            with patch("ocr.read_word", return_value="Clcim"):
                self.assertEqual(reward_panel.read(image, layout), "covered")

    def test_black_incomplete_and_wrong_format_captures_are_unsafe(self):
        layout = reward_panel.layout(3424, 1424)
        l, t, r, b = layout.capture
        blank = np.zeros((b-t, r-l, 3), np.uint8)
        for invalid in (blank, blank[1:]+1, blank.astype(float)+1, blank[..., 0], None):
            self.assertEqual(reward_panel.read(invalid, layout), "unreadable")


class DailyScheduleTests(unittest.TestCase):
    def test_scenario_permission_cannot_be_overridden_by_cli_or_desktop_settings(self):
        for enabled in (False, True):
            profile = dict(config.DEFAULTS, fishing=False, strange_controller=False, biome_randomizer=False)
            plan = scenarios.StepPlan(scenarios.Step("Monitor", 2, profile), daily_rewards=enabled)
            extra = [] if enabled else ["--daily-rewards"]
            with (self.subTest(enabled=enabled), patch.dict(os.environ, plan.environment({})),
                  patch.object(app.sys, "argv", ["nlmacro", "run", "--desktop-config", *extra]),
                  patch.object(config, "load", return_value=dict(config.DEFAULTS, daily_rewards=not enabled)),
                  patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
                  patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
                  patch.object(app.biome, "BiomeLog"), patch.object(game, "ABORT", False),
                  patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                self.assertIs(run.call_args.args[0].daily_rewards, enabled)
                self.assertEqual(run.call_args.args[0].stop_at, plan.stop_ns)

    def test_idle_claim_is_opt_in_and_independent_of_quests(self):
        for extra, setting, enabled in (([], False, False), (["--daily-rewards"], False, True),
                                        (["--desktop-config"], True, True), (["--claim-quests"], False, False)):
            with (self.subTest(extra=extra),
                  patch.object(app.sys, "argv", ["nlmacro", "run", "--no-fishing", "--no-items", *extra]),
                  patch.object(config, "load", return_value=dict(config.DEFAULTS, daily_rewards=setting)),
                  patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
                  patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
                  patch.object(app.biome, "BiomeLog") as log, patch.object(game, "ABORT", False),
                  patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                args = run.call_args.args[0]
                self.assertEqual(args.daily_rewards, enabled)
                self.assertEqual(args.claim_quests, "--claim-quests" in extra)
                self.assertEqual(log.call_args.kwargs["track_session"], enabled or args.claim_quests)

    def test_start_idle_and_rejoin_check_without_a_busy_loop(self):
        for enabled in (False, True):
            now, checks = 0, []
            stop = Event()

            def wait(seconds):
                nonlocal now
                now += seconds
                if now >= 32:
                    stop.set()

            with (patch.object(app.time, "monotonic", side_effect=lambda: now),
                  patch.object(game.desktop, "foreground", return_value=object()),
                  patch.object(game, "handle_daily_rewards", side_effect=lambda *_: checks.append(now) or True),
                  patch.object(stop, "wait", side_effect=wait)):
                for _ in range(2):
                    stop.clear()
                    app.run_game_actions(stop, None, Mock(), None, None, {}, 0, stop.is_set, daily_rewards=enabled)
            self.assertEqual(checks, [0, 15, 30, 32] if enabled else [])

    def test_unhandled_popup_stops_before_jump(self):
        anti = Mock()
        with (patch.object(game.desktop, "foreground", return_value=object()),
              patch.object(game, "handle_daily_rewards", return_value=False)):
            failure = app.run_game_actions(Event(), None, Mock(), None, None, {}, 0, lambda: False,
                                           daily_rewards=True, anti_afk=anti)
        self.assertEqual(failure, tr("Не удалось обработать окно ежедневной награды."))
        anti.jump_if_due.assert_not_called()


class DailyWindowTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(game, "daily_claims", game.DailyClaims(enabled=True)))
        self.stop = Event()
        self.say = Mock()
        self.enterContext(patch.object(game, "paced"))
        self.enterContext(patch.object(game.time, "sleep"))
        self.window = Window("daily", 0, 0, 1920, 1052)
        self.enterContext(patch.object(app.aura_cutscene.Guard, "_sidebar", return_value=True))
        self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.box = self.enterContext(patch.object(points, "rule_box", return_value=(0, 0, 120, 45)))
        self.point = self.enterContext(patch.object(game, "point_at", return_value=(60, 22)))
        self.hover = self.enterContext(patch.object(game, "move_to"))
        self.button = self.enterContext(patch.object(game.desktop, "click_at", return_value=True))

    def act(self, *states):
        with patch.object(game, "daily_state", side_effect=states):
            return game.handle_daily_rewards(self.stop.is_set, self.say)

    def test_disabled_claim_never_clicks_claim_even_on_an_active_route(self):
        with patch.object(game, "daily_claims", game.DailyClaims()):
            self.assertFalse(game.press_daily("claim", self.stop.is_set))
            self.assertTrue(self.act("claim", "claim", None, None))
        self.point.assert_called_once_with("daily_close")
        self.button.assert_called_once_with(60, 22)
        self.assertNotIn(call(tr("Ежедневная награда получена.")), self.say.call_args_list)

    def test_uncertain_claim_cannot_be_repeated_at_a_later_route_check(self):
        self.assertTrue(self.act("claim", "claim", None, None))
        self.assertTrue(self.act("claim", "claim", None, None))
        self.assertEqual(self.point.call_args_list, [call("daily_claim"), call("daily_close")])
        self.assertTrue(game.daily_claims.pending)

    def test_interrupted_click_cannot_be_reissued(self):
        self.button.side_effect = OSError("input interrupted")
        with self.assertRaises(OSError):
            self.act("claim", "claim")
        self.assertTrue(game.daily_claims.pending)
        self.assertFalse(game.press_daily("claim", self.stop.is_set))
        self.button.assert_called_once()

    def test_fishing_resumes_same_profile_after_the_popup(self):
        for enabled in (False, True):
            stop = Event()
            args = SimpleNamespace(log_file="test", log_dir=None, private_server="", hold_biome=(),
                                   daily_rewards=enabled, stop_at=123)
            fisher = app.fishing.Fisher()
            fisher.caught, fisher.since_sell, fisher.at_spot = 17, 5, True
            states = ["claim", "claim", *(["claimed", "claimed"] if enabled else []), None, None]
            self.point.reset_mock()
            with (self.subTest(enabled=enabled), patch.object(game.desktop, "foreground", return_value=self.window),
                  patch.object(game.desktop, "arm"), patch.object(game.desktop, "close"),
                  patch.object(game, "daily_state", side_effect=states),
                  patch.object(fisher, "step", side_effect=lambda *a, **kw: stop.set() or True) as resume):
                result = app.run_game_session(args, stop, Mock(identity=1), self.say, None, fisher, {}, 0)
                self.assertEqual(result, 0)
                resume.assert_called_once()
                self.assertEqual((fisher.caught, fisher.since_sell, args.stop_at), (17, 5, 123))
                self.assertEqual(self.point.call_args_list, ([call("daily_claim")] if enabled else []) +
                                 [call("daily_close")])
                self.assertFalse(game.daily_claims.allowed)

    def run_step(self, args, states, visits=()):
        args.log_file, args.log_dir, args.private_server, args.hold_biome = "test", None, "", ()
        log = Mock(identity=1)
        log.session.ready = True
        with (patch.dict(os.environ, NLMACRO_SCENARIO="1"),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game.desktop, "arm"), patch.object(game.desktop, "close"),
              patch.object(game, "daily_state", side_effect=states)):
            self.assertEqual(app.run_game_session(args, self.stop, log, self.say, None, None,
                                                  {}, 0, visits=visits), 0)
        self.assertFalse(game.daily_claims.allowed)

    def test_claim_resumes_one_shot_exactly_once_and_keeps_its_deadline(self):
        args = SimpleNamespace(scenario_action="memory", daily_rewards=True, stop_at=123)
        visit = Mock(activity="memory", outcome="skip")
        self.run_step(args, ["claim", "claim", "claimed", "claimed", None, None], [visit])
        self.assertEqual(self.point.call_args_list, [call("daily_claim"), call("daily_close")])
        visit.visit.assert_called_once()
        self.assertEqual(args.stop_at, 123)
        self.assertTrue(args.scenario_result.startswith(scenarios.RESULT + "skip "))

    def test_monitoring_resumes_without_completing_the_step_or_changing_the_timer(self):
        args = SimpleNamespace(scenario_action="timed", daily_rewards=True, stop_at=123)
        with patch.object(self.stop, "wait", side_effect=lambda _: self.stop.set()) as wait:
            self.run_step(args, ["claim", "claim", "claimed", "claimed", None, None])
        self.assertEqual(self.point.call_args_list, [call("daily_claim"), call("daily_close")])
        wait.assert_called_once()
        self.assertEqual(args.stop_at, 123)
        self.assertFalse(hasattr(args, "scenario_result"))

    def test_uncertain_claim_prevents_one_shot_and_overrides_elapsed_marker(self):
        args = SimpleNamespace(scenario_action="board", daily_rewards=True, scenario_elapsed=True)
        visit = Mock(activity="board", outcome="done")
        self.run_step(args, ["claim", "claim", None, None], [visit])
        self.button.assert_called_once()
        visit.visit.assert_not_called()
        self.assertTrue(args.scenario_daily_pending)
        with redirect_stdout(StringIO()) as output:
            app.publish_scenario_result(args, False)
        self.assertTrue(output.getvalue().startswith(scenarios.RESULT + "daily_pending "))

    def test_claim_once_even_during_lag_then_close_only_confirmed_window(self):
        self.assertTrue(self.act("claim", "claim", "claim", "claimed", "claimed", None, None))
        self.assertEqual(self.point.call_args_list, [call("daily_claim"), call("daily_close")])
        self.assertEqual(self.button.call_args_list, [call(24, 22), call(60, 22)])
        self.assertTrue(all(c.kwargs["device_motion"] for c in self.hover.call_args_list))
        self.say.assert_any_call(tr("Ежедневная награда получена."))

    def test_move_off_an_obscured_label_once_and_wait_for_a_fresh_claim(self):
        with patch.object(game, "park_pointer") as park:
            self.assertTrue(self.act("covered", "claim", "claim", None, None))
            park.assert_called_once_with(self.window)
        self.assertEqual(self.hover.call_args.args[:2], (24, 22))
        self.button.assert_called_once_with(24, 22)

    def test_lost_focus_during_last_panel_read_blocks_device_click(self):
        with patch.object(game, "daily_state", return_value="claim") as state:
            def lost():
                game.take_foreground.return_value = None
                return "claim"
            state.side_effect = lost
            self.assertFalse(game.press_daily("claim", self.stop.is_set))
            self.button.assert_not_called()

    def test_persistent_occlusion_cannot_authorize_claim_or_close(self):
        with patch.object(game, "park_pointer") as park:
            self.assertFalse(self.act(*["covered"]*6))
            park.assert_called_once_with(self.window)
            self.assertFalse(game.press_daily("covered", self.stop.is_set))
            self.button.assert_not_called()
            self.point.assert_not_called()

    def test_stale_modal_moved_window_bad_calibration_and_stop_do_not_click(self):
        self.assertTrue(self.act("claim", None, None))
        self.box.side_effect = [(0, 0, 120, 45), (8, 0, 128, 45)]
        self.assertTrue(self.act("claimed", "claimed", None))
        self.box.side_effect = None
        self.point.return_value = (120, 45)
        self.assertTrue(self.act("claim", None))
        self.point.return_value = (60, 22)
        self.hover.side_effect = lambda *_a, **_kw: self.stop.set()
        self.assertFalse(self.act("claim"))
        self.button.assert_not_called()
        self.say.assert_not_called()

    def test_never_click_an_unreadable_or_disabled_prompt(self):
        for state in ("inactive", "unreadable"):
            self.assertFalse(self.act(*([state] * 6)))
        self.button.assert_not_called()

    def test_unconfirmed_claim_does_not_repeat_or_announce_success(self):
        self.assertFalse(self.act(*(["claim"] * 7)))
        self.assertEqual(self.point.call_args_list, [call("daily_claim")])
        self.button.assert_called_once_with(24, 22)
        self.say.assert_not_called()

    def test_disappearance_or_disabled_button_does_not_prove_a_reward(self):
        for states in (("claim", "claim", None, None),
                       ("claim", "claim", "inactive", "inactive", None, None)):
            self.say.reset_mock()
            with patch.object(game, "daily_claims", game.DailyClaims(enabled=True)):
                self.assertTrue(self.act(*states))
            self.assertNotIn(call(tr("Ежедневная награда получена.")), self.say.call_args_list)
            self.say.assert_any_call(tr("Daily Rewards · Claim нажат, получение не подтверждено."))

    def test_slow_close_is_not_clicked_repeatedly(self):
        self.assertTrue(self.act("claimed", "claimed", "claimed", "claimed", None, None))
        self.point.assert_called_once_with("daily_close")
