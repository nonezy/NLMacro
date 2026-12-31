from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import os
import time
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import app
import auto_play as play
import biome
import desktop_config as config
import game
from linux_desktop import Window
from private_server import PLACE_ID
from tests.test_play_layout import synthetic_menu


JOB = "12345678-1234-1234-1234-123456789abc"
MENU = ('[FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence","data":{'
        '"largeImage":{"hoverText":"Normal"},"state":"In Main Menu"}}\n')
JOIN = f"[FLog::Output] ! Joining game '{JOB}' place {PLACE_ID}\n"
ACCEPT = "[DFLog::NetworkClient] Connection accepted from 127.0.0.1|10000\n"
WIN = Window("game", 15, 70, 1600, 900, "nightcap")


class PlayPositionTests(TestCase):
    def test_check_bounds_before_capture_on_uncomposited_x11(self):
        with patch.object(game, "roblox_window", return_value=WIN), patch.object(game, "desktop") as desktop:
            desktop.foreground.return_value = WIN
            desktop.point_on_screen.side_effect = [True, False]
            with self.assertRaisesRegex(game.NotFocused, "Play"):
                play.locate(WIN)
            desktop.grab.assert_not_called()
            desktop.arm.assert_not_called()

    def test_reject_offscreen_calibrated_point_before_motion(self):
        box = (42, 870, 326, 924)
        with patch.object(play.points, "rule_box", return_value=box), \
                patch.object(play.game, "desktop") as desktop, \
                patch.object(play.calibration, "point", return_value=(140, 903)):
            desktop.foreground.return_value = WIN
            desktop.point_on_screen.return_value = False
            with self.assertRaisesRegex(game.NotFocused, "Play"):
                play.locate(WIN)
            desktop.point_on_screen.assert_called_once_with(140, 903)
            desktop.grab.assert_not_called()
            desktop.arm.assert_not_called()

    def test_hover_clearance_at_reference_sizes_and_small_window(self):
        sizes = play.points.sizes()
        self.assertGreaterEqual(len(sizes), 53)
        with (patch.object(game, "roblox_window") as current, patch.object(game, "desktop") as desktop,
              patch.object(play.calibration, "point", return_value=None)):
            for width, height in [*sizes, (640, 360)]:
                with self.subTest(width=width, height=height):
                    window = replace(WIN, width=width, height=height)
                    current.return_value = desktop.foreground.return_value = window
                    rgb, (l, t, r, b) = synthetic_menu(width, height)
                    desktop.grab.return_value = rgb
                    desktop.grab.reset_mock()
                    left, top, right, bottom = l + WIN.x, t + WIN.y, r + WIN.x, b + WIN.y
                    self.assertEqual(play.points.rule_box("loadingPlayButton"), (left, top, right, bottom))
                    x, y = play.locate(window)
                    word_left = left + round((right - left) * .322)
                    self.assertTrue(left + 8 < x < word_left - 12)
                    self.assertEqual(y, (top + bottom) // 2)
                    self.assertTrue(window.contains(x, y))
                    self.assertEqual(desktop.grab.call_count, 2)
                    desktop.grab.assert_called_with((WIN.x, WIN.y, WIN.x + width, WIN.y + height))

    def test_play_hover_grows_only_within_the_verified_left_padding(self):
        with (patch.object(game, "desktop") as desktop,
              patch.object(play.points, "rule_box") as region,
              patch.object(play.calibration, "point", return_value=None)):
            desktop.foreground.return_value = WIN
            region.return_value = (64, 810, 471, 887)
            point = play.locate(WIN)
            region.return_value = (54, 809, 481, 889)
            self.assertEqual(play.locate(WIN, hover=point), point)
            for other in ((35, 809, 462, 889), (54, 814, 481, 894),
                          (75, 809, 502, 889), (54, 809, 195, 889)):
                region.return_value = other
                self.assertIsNone(play.locate(WIN, hover=point))

    def test_hover_keeps_the_ocr_word_clear_and_preserves_user_calibration(self):
        rgb, (l, t, r, b) = synthetic_menu(WIN.width, WIN.height, origin=(27, 558), size=(284, 51))
        box = (l + WIN.x, t + WIN.y, r + WIN.x, b + WIN.y)
        with (patch.object(game, "roblox_window", return_value=WIN),
              patch.object(game, "desktop") as desktop,
              patch.object(play.calibration, "point", return_value=None) as calibrated):
            desktop.foreground.return_value = WIN
            desktop.grab.return_value = rgb
            x, y = play.locate(WIN)
            self.assertTrue(box[0] + 8 < x < box[0] + (box[2] - box[0]) * .322 - 12)
            self.assertEqual(y, 653)
            calibrated.assert_called_once_with("play", box)
            calibrated.return_value = (265, 650)
            self.assertEqual(play.locate(WIN), (265, 650))
            calibrated.return_value = (box[2], 650)
            self.assertIsNone(play.locate(WIN))
            desktop.foreground.return_value = None
            self.assertIsNone(play.locate(WIN))

    def test_popup_or_focus_loss_during_capture_fails_closed(self):
        rgb, _ = synthetic_menu(WIN.width, WIN.height)
        with (patch.object(game, "roblox_window", return_value=WIN), patch.object(game, "desktop") as desktop,
              patch.object(play.calibration, "point") as calibrated):
            def lose_focus(_):
                desktop.foreground.return_value = None
                return rgb
            desktop.foreground.return_value = WIN
            desktop.grab.side_effect = [np.zeros_like(rgb), rgb[:-1]]
            self.assertIsNone(play.locate(WIN))
            self.assertIsNone(play.locate(WIN))
            desktop.grab.side_effect = lose_focus
            self.assertIsNone(play.locate(WIN))
            calibrated.assert_not_called()


class TitleScreenTests(TestCase):
    def setUp(self):
        self.p = Path(self.enterContext(TemporaryDirectory())) / "local.log"
        self.p.write_text(JOIN + ACCEPT + MENU)
        self.log = biome.BiomeLog([self.p], track_session=True)
        self.log.poll()
        self.session = self.log.session
        self.stop = Event()
        self.report = Mock()
        self.button = play.PlayButton(self.p.parent, WIN, self.report)
        self.d = self.enterContext(patch.object(game, "desktop"))
        self.d.foreground.return_value = WIN
        self.d.click_at.return_value = True
        self.real_locate = play.locate
        self.locate = self.enterContext(patch.object(play, "locate", return_value=(236, 903)))
        self.enterContext(patch.object(self.stop, "wait", return_value=False))

    def check(self):
        self.button.check(self.stop, self.log, self.session)

    def test_real_detector_rechecks_the_same_position_after_pointer_motion(self):
        self.locate.side_effect = self.real_locate
        first, (l, t, r, b) = synthetic_menu(WIN.width, WIN.height)
        x, y = l + (r-l) // 5, (t+b) // 2
        hover = first.copy()
        hover[y:y+9, x:x+8] = 255
        moved, _ = synthetic_menu(WIN.width, WIN.height, origin=(l+16, t))
        changed, _ = synthetic_menu(WIN.width, WIN.height, play="Buy")
        with (patch.object(game, "roblox_window", return_value=WIN),
              patch.object(play.calibration, "point", return_value=None)):
            for second in (moved, changed, np.zeros_like(first)):
                self.button.next_check = 0
                self.d.grab.side_effect = [first, second]
                self.check()
                self.d.click_at.assert_not_called()
            self.button.next_check = 0
            self.d.grab.side_effect = [first, hover]
            self.check()
        self.assertEqual(self.d.grab.call_count, 8)
        self.d.click_at.assert_called_once_with(WIN.x + x, WIN.y + y)

    def test_wrong_place_chat_and_missing_connection_never_arm(self):
        for log in (MENU, JOIN + MENU, JOIN.replace(PLACE_ID, "11") + ACCEPT + MENU,
                    JOIN + ACCEPT + "[FLog::ExpChat] " + MENU, JOIN + ACCEPT + MENU.replace("In Main Menu", "Loading")):
            self.p.write_text(log)
            self.log = biome.BiomeLog([self.p], track_session=True)
            self.log.poll()
            self.session = self.log.session
            self.assertFalse(self.session.menu)
            self.check()
        self.d.arm.assert_not_called()

    def test_off_screen_play_reports_before_motion_and_releases_input(self):
        self.d.point_on_screen.return_value = False
        with self.assertRaisesRegex(game.NotFocused, "Play"):
            self.check()
        self.d.point_on_screen.assert_called_once_with(236, 903)
        self.d.move_for_click.assert_not_called()
        self.d.click_at.assert_not_called()
        self.d.close.assert_called_once()
        self.assertIsNone(self.button.pressed)

    def test_once_per_connection_and_gameplay_needs_real_confirmation(self):
        self.assertTrue(self.session.menu)
        self.check()
        self.d.click_at.assert_called_once_with(236, 903)
        self.assertFalse(self.session.ready)
        self.d.close.assert_called_once()
        self.button.next_check = 0
        self.check()
        self.d.click_at.assert_called_once()
        with self.p.open("a") as out:
            out.write(MENU.replace("In Main Menu", "Equipped _None_"))
        self.log.poll()
        self.assertTrue(self.log.session.ready)
        self.assertFalse(self.log.session.menu)
        self.assertNotIn(JOB, str(self.report.call_args))
        self.session = self.log.session
        self.check()
        self.d.click_at.assert_called_once()

    def test_ignores_stale_or_replaced_file_and_wrong_client(self):
        self.d.foreground.return_value = replace(WIN, client="sober")
        self.check()
        self.d.foreground.return_value = WIN
        self.button.next_check = 0
        past = time.time() - 150
        os.utime(self.p, (past, past))
        self.check()
        self.button.next_check = 0
        self.p.rename(self.p.with_suffix(".old"))
        self.p.write_text(JOIN + ACCEPT + MENU)
        self.check()
        self.locate.assert_not_called()
        self.d.arm.assert_not_called()

    def test_second_check_blocks_an_overlay_changed_target_or_stop(self):
        for second in (None, (356, 903)):
            self.locate.side_effect = [(236, 903), second]
            self.button.next_check = 0
            self.check()
        self.locate.side_effect = None
        self.button.next_check = 0
        self.d.move_for_click.side_effect = lambda *_: self.stop.set()
        self.check()
        self.assertEqual(self.d.close.call_count, 3)
        self.d.click_at.assert_not_called()

    def test_session_change_and_resize_during_hover(self):
        def changed(*_):
            self.log.session = self.session.disconnected()

        self.d.move_for_click.side_effect = changed
        self.check()
        self.log.session = self.session
        self.d.move_for_click.side_effect = lambda *_: setattr(self.d.foreground, "return_value", replace(WIN, width=1200))
        self.button.next_check = 0
        self.check()
        self.d.click_at.assert_not_called()

    def test_automatic_rejoin_must_match_the_initial_job(self):
        self.button.job = JOB
        self.log.session = self.session = replace(self.session, generation=1)

        def wait(stop, log, check, seconds):
            check(replace(self.session, job="other"))
            self.d.click_at.assert_not_called()
            check(self.session)
            return False

        with patch.object(app, "wait_for_session", side_effect=wait):
            app.wait_for_reconnect(self.stop, self.log, self.report, 0, None, WIN, self.log.identity,
                                   play=self.button)
        self.d.click_at.assert_called_once()

    def test_disabled_by_default_and_explicit_log_files_never_trigger_play(self):
        self.assertIs(config.DEFAULTS["auto_play"], False)
        for enabled, file in [(False, None), (True, self.p), (True, None)]:
            args = SimpleNamespace(log_file=file, log_dir=None, auto_play=enabled, private_server="")
            with patch.dict(biome.PLAYER_LOG_SOURCES, nightcap=self.p.parent), \
                    patch.object(app, "BIOME_STARTUP_WAIT", 0):
                self.assertEqual(app.run_game_session(
                    args, self.stop, self.log, self.report, None, None, {}, 0), 1)
            if enabled and file is None:
                self.d.click_at.assert_called_once()
            else:
                self.d.click_at.assert_not_called()
