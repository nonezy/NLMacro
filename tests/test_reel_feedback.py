"""Run the actual fishing feedback loop with generated pixels and a virtual clock."""

from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import fishing
import game
from linux_desktop import Window


def sample(x=84, rail=True, extra=False):
    frame = np.zeros((94, 428, 3), np.uint8)
    if x is not None:
        frame[7:26, x-4:x+5] = 245
        frame[26:29, x-11:x+12] = 245
    frame[33:48, 100:145] = (30, 160, 225)
    if extra:
        frame[33:48, 200:240] = (30, 160, 225)
    if rail:
        frame[[70, 82], :360] = 220
    return frame


class FeedbackTests(TestCase):
    def setUp(self):
        self.now = 12.
        self.actions = []
        self.window = Window("game", 0, 0, 1920, 1080)
        self.at = (470, 160)
        clock = SimpleNamespace(monotonic=lambda: self.now, perf_counter=lambda: self.now, sleep=self.advance)
        self.enterContext(patch.object(fishing, "time", clock))
        self.enterContext(patch.object(fishing, "marker_region", return_value=(0, 0, 428, 53)))
        self.enterContext(patch.object(fishing, "catch_region", return_value=(0, 58, 360, 94)))
        self.enterContext(patch.object(fishing, "fcentre", return_value=self.at))
        self.emit = self.enterContext(patch.object(fishing.local_stages, "emit"))
        self.focus = self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.modal = self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.park = self.enterContext(patch.object(game, "move_to"))
        self.cursor = self.enterContext(patch.object(game, "cursor", return_value=self.at))
        self.grab = self.enterContext(patch.object(game, "grab"))
        self.button = self.enterContext(patch.object(game, "button", side_effect=self.press))

    def advance(self, seconds):
        self.now += seconds

    def press(self, name, down):
        self.assertEqual(name, "left")
        self.actions.append((self.now, down, self.grab.call_count))
        return True

    def replay(self, *frames, halt=lambda: False):
        iterator = iter(frames)
        end = sample(None, rail=False)

        def capture(bounds):
            self.assertEqual(bounds, (0, 0, 428, 94))
            return next(iterator, end)

        self.grab.side_effect = capture
        return fishing.reel(halt)

    def test_press_and_release_are_paced_and_only_use_fresh_frames(self):
        self.assertEqual(self.replay(*([sample()] * 16)), 2)
        self.park.assert_called_once_with(*self.at, settle=0)
        self.emit.assert_called_once()
        self.assertEqual([action[1] for action in self.actions], [True, False, True, False])
        self.assertEqual(self.actions[0][2], 2)
        self.assertGreaterEqual(self.actions[2][0] - self.actions[1][0], fishing.REEL_CLICK_GAP)
        for down, up in zip(self.actions[::2], self.actions[1::2]):
            self.assertAlmostEqual(up[0] - down[0], .025)

    def test_ambiguous_marker_missing_rail_and_truncated_frames_cannot_start(self):
        for frame in (sample(None), sample(rail=False), sample(extra=True), sample()[:-1], None):
            with self.subTest(shape=getattr(frame, "shape", None)):
                self.assertIsNone(self.replay(frame))
        self.park.assert_not_called()
        self.button.assert_not_called()

    def test_bright_terrain_with_an_isolated_white_brick_is_not_an_arrow(self):
        tile = sample(None, rail=False)[:53]
        tile[7:17, 85:94] = 245
        self.assertIsNotNone(fishing.fishing_hud.reel_geometry(tile))
        tile[:25, :79] = 210
        tile[:25, 100:] = 210
        self.assertIsNone(fishing.fishing_hud.reel_geometry(tile))
        tile[:25] = 155
        tile[7:17, 85:94] = 181
        self.assertIsNone(fishing.fishing_hud.reel_geometry(tile))

    def test_target_covers_right_edge_of_track(self):
        # A blue target can sit over the last background sample, both
        # straddling the arrow and moving entirely ahead of it.
        for x, left, end in ((364, 340, 405), (348, 350, 414),
                             (324, 354, 417), (58, 354, 417)):
            with self.subTest(arrow=x):
                frame = sample(x)
                band = frame[33:48]
                band[:] = (10, 26, 13)
                band[:, :x] = (37, 101, 171)
                band[:, left:end] = (30, 60, 133)
                if left < x:
                    band[:, left:x] = (44, 98, 212)
                self.assertEqual(fishing.fishing_hud.reel_geometry(frame[:53]),
                                 (x, left, min(end, 409)))

    def test_fill_alone_at_right_edge_or_second_target_cannot_authorize_clicks(self):
        frame = sample(326)
        frame[33:48] = (37, 101, 171)
        self.assertIsNone(fishing.fishing_hud.reel_geometry(frame[:53]))
        frame[33:48, 326:] = (10, 26, 13)
        frame[33:48, 354:417] = (30, 60, 133)
        frame[33:48, 130:168] = (44, 98, 212)
        self.assertIsNone(fishing.fishing_hud.reel_geometry(frame[:53]))

    def test_pale_target_can_look_like_the_fill_across_the_arrow(self):
        frame = sample(214)
        band = frame[33:48]
        band[:] = (6, 22, 7)
        band[:, :185] = (44, 126, 156)
        band[:, 185:214] = (55, 165, 199)
        band[:, 214:249] = (32, 117, 136)
        self.assertEqual(fishing.fishing_hud.reel_geometry(frame[:53]), (214, 185, 249))

    def test_lost_or_right_hand_marker_after_hover_does_not_click(self):
        self.assertEqual(self.replay(sample(), sample(None), sample(rail=False), sample(128)), 0)
        self.button.assert_not_called()

    def test_one_missing_frame_can_recover_but_an_expired_track_cannot(self):
        self.assertEqual(self.replay(sample(), sample(None), sample()), 1)
        self.assertEqual(self.actions[0][2], 3)
        self.assertEqual(self.replay(sample(), *([sample(None)] * 36), sample()), 0)
        self.assertEqual(len(self.actions), 2)

    def test_cancellation_after_a_read_never_clicks(self):
        self.assertEqual(self.replay(sample(), sample(), halt=lambda: self.grab.call_count >= 2), 0)
        self.button.assert_not_called()

    def test_absent_window_cannot_start(self):
        self.focus.return_value = None
        self.assertIsNone(self.replay(sample(), sample()))
        self.park.assert_not_called()
        self.button.assert_not_called()

    def test_pointer_or_window_motion_cancels_the_click(self):
        self.cursor.return_value = (self.at[0] + 3, self.at[1])
        self.assertEqual(self.replay(sample(), sample()), 0)
        self.cursor.return_value = self.at

        def moved(*args, **kwargs):
            self.focus.return_value = replace(self.window, x=1)

        self.park.side_effect = moved
        self.assertEqual(self.replay(sample(), sample()), 0)
        self.button.assert_not_called()

    def test_reward_appears_while_reeling(self):
        self.modal.side_effect = [None, "claim"]
        self.assertEqual(self.replay(sample(), sample()), 0)
        self.button.assert_not_called()

    def test_stalled_verification_invalidates_an_old_measurement(self):
        self.modal.side_effect = lambda: self.advance(fishing.REEL_LOST_S + .01)
        self.assertEqual(self.replay(sample(), sample()), 0)
        self.button.assert_not_called()

    def test_one_slow_overlay_check_reacquires_the_slider(self):
        def check():
            if self.modal.call_count == 2:
                self.advance(.49)
        self.modal.side_effect = check
        self.assertEqual(self.replay(sample(), sample(), sample(137), sample(82)), 1)
        # Frame 2 was stale, 3 is on the right. Only 4 can cause input.
        self.assertEqual(self.actions[0][2], 4)

    def test_slow_check_cannot_click_through_new_overlay(self):
        def check():
            if self.modal.call_count == 2:
                self.advance(.49)
            if self.modal.call_count >= 3:
                return "claim"
        self.modal.side_effect = check
        self.assertEqual(self.replay(sample(), sample(), sample()), 0)
        self.button.assert_not_called()

    def test_bad_capture_does_not_create_a_bite(self):
        self.grab.return_value = None
        self.assertFalse(fishing.bitten(.5, lambda: False))
        self.park.assert_not_called()

    def test_no_phantom_click_if_button_is_unavailable(self):
        self.button.side_effect = None
        self.button.return_value = False
        self.assertEqual(self.replay(sample(), sample()), 0)
        self.button.assert_called_once_with("left", True)

    def test_release_survives_interrupted_delay(self):
        with patch.object(fishing.time, "sleep", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                self.replay(sample(), sample())
        self.assertEqual([action[1] for action in self.actions], [True, False])
