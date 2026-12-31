"""Control waits must not convert a late observation into another action."""
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import fishing
import fishing_hud
import game
from linux_desktop import Window


class Waits(TestCase):
    def setUp(self):
        self.stopped = False
        self.clock = 1.
        self.enterContext(patch.object(game, "LIMIT", 1.))
        self.enterContext(patch.object(game, "PACE", 1.))
        self.enterContext(patch.object(fishing.time, "monotonic", side_effect=lambda: self.clock))
        self.pause = self.enterContext(patch.object(fishing, "nap", side_effect=self.advance))

    def advance(self, delay, halt):
        self.clock += delay
        return not halt()

    def halt(self):
        return self.stopped

    def test_interruption_inside_ocr_wins_over_a_positive_result(self):
        def read():
            self.stopped = True
            return "fish"
        self.assertIsNone(fishing._until(read, 1, self.halt))
        self.stopped = False
        with patch.object(fishing, "window_state", side_effect=read):
            self.assertIsNone(fishing.wait_state("fish", 1, self.halt))
        self.pause.assert_not_called()

    def test_cancelled_wait_does_not_read(self):
        self.stopped = True
        read = Mock(return_value=True)
        self.assertIsNone(fishing._until(read, 2, self.halt))
        read.assert_not_called()

    def test_final_pause_is_bounded_and_timeout_is_distinct(self):
        self.assertFalse(fishing._until(lambda: False, .35, self.halt))
        self.assertAlmostEqual(self.clock, 1.35)
        self.assertEqual(self.pause.call_count, 2)
        self.assertAlmostEqual(self.pause.call_args.args[0], .15)

    def test_transient_loss_is_not_a_stable_disappearance(self):
        with patch.object(fishing, "window_state", side_effect=[None, None, "line", None, None, None]) as read:
            self.assertIsNone(fishing.wait_state(None, 1, self.halt))
        self.assertEqual(read.call_count, 6)

    def test_a_slow_dialog_does_not_change_subsequent_waits(self):
        with (patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "sell_confirmation", return_value=((35, 38), None))):
            self.assertFalse(fishing.answer(self.halt, Mock()))
            times = [call.args[0] for call in self.pause.call_args_list]
            self.assertEqual(times[0], fishing.SELL_CLOSE_S)
            self.assertLess(times[0], times[-1])
            self.assertLessEqual(max(times), fishing.SELL_CLOSE_S + fishing.SLOW_MAX)
            self.pause.reset_mock()
            self.assertFalse(fishing.answer(self.halt, Mock()))
            self.assertEqual(self.pause.call_args_list[0].args[0], times[0])


class PanelSafety(TestCase):
    def test_unknown_or_moving_window_cannot_default_to_unshifted_hud(self):
        name = "fishingMinigameFishButton"
        a = Window("nightcap", 0, 0, 1920, 1080)
        b = Window("nightcap", 3, 0, 1920, 1080)
        with (patch.object(fishing, "bugged", True),
              patch.object(fishing.points, "box", return_value=(200, 200, 500, 300)),
              patch.object(game, "roblox_window", side_effect=[None, a, b])):
            self.assertIsNone(fishing.fbox(name))
            self.assertIsNone(fishing.fcentre(name))

    def test_ambiguous_button_colours_never_authorize_an_action(self):
        frame = np.ones((30, 180, 3), np.uint8)
        frame[:, :90, 2] = 220
        frame[:, 90:, 0] = 220
        self.assertEqual(fishing_hud.button_ink(frame), (.5, .5, 0.))
        with (patch.object(fishing, "fbox", return_value=(10, 20, 190, 50)),
              patch.object(game, "grab", return_value=frame),
              patch.object(fishing_hud, "button_word", return_value="fish") as word):
            self.assertIsNone(fishing._button_state(False))
        word.assert_not_called()
        for bad in (None, frame[:, :, 0], np.zeros((0, 1, 3), np.uint8)):
            self.assertEqual(fishing_hud.button_ink(bad), (0., 0., 0.))

    def test_ocr_phrase_matching_respects_the_error_budget(self):
        self.assertTrue(game.fuzzy_has("flarg • fishng shop", "fishing shop", .9))
        self.assertTrue(game.fuzzy_has("Fish Caught!", "fish caught", 1.0))
        self.assertFalse(game.fuzzy_has("Fish Ca!", "fish caught", .9))
        self.assertFalse(game.fuzzy_has("Exit", "Edit", .5))
        self.assertFalse(game.fuzzy_has("unreadable", "", .8))
