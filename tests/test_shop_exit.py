"""Simulated delayed transitions and measured merchant geometry. No real input."""
from unittest import TestCase
from unittest.mock import Mock, patch

import fishing
import game
from linux_desktop import Window
from tests.test_merchant_observed import stacked


def running():
    return False


class ShopExit(TestCase):
    def setUp(self):
        self.window = Window("test", 0, 0, 1808, 1018, "nightcap")
        self.focus = self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.click = self.enterContext(patch.object(game.desktop, "click_at", return_value=True))
        self.enterContext(patch.object(game, "move_to"))
        self.enterContext(patch.object(game, "handle_daily_rewards", return_value=True))
        self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.enterContext(patch.object(fishing, "result_state", return_value=None))

    def test_jester_panel_blocks_respawn_and_route_without_any_shop_input(self):
        frame, _ = stacked()
        fisher = fishing.Fisher(say=Mock(), sell_on_start=True)
        with (patch.object(game, "roblox_window", return_value=self.window),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game, "grab", return_value=frame),
              patch.object(fishing, "respawn") as spawn, patch.object(fishing, "walk") as walk,
              patch.object(fishing, "sell") as sell):
            self.assertFalse(fisher.to_spot(running))
        self.assertTrue(fisher.failure)
        self.assertTrue(fisher.sell_pending)
        for action in (spawn, walk, sell, self.click):
            action.assert_not_called()

    def test_flarg_shop_must_still_match_after_hover(self):
        close = (1040, 100)
        for point, shop, confirmation in (((1041, 100), True, None), (close, False, None),
                                           (close, True, (None, None)), (close, True, None)):
            with (self.subTest(point=point, shop=shop, confirmation=confirmation),
                  patch.object(fishing.points, "centre", side_effect=[close, point]),
                  patch.object(fishing, "sell_confirmation", side_effect=[None, confirmation]),
                  patch.object(fishing, "fishing_shop_open", side_effect=[True, shop]),
                  patch.object(fishing, "_until", return_value=True)):
                expected = point == close and shop and confirmation is None
                self.click.reset_mock()
                self.assertEqual(fishing.close_fishing_shop(running, Mock()), expected)
                self.assertEqual(self.click.call_count, int(expected))


class DelayedCollection(TestCase):
    def setUp(self):
        self.window = Window("test", 0, 0, 1808, 1018, "nightcap")
        self.focus = self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.enterContext(patch.object(game, "align_fails", 0))
        self.enterContext(patch.object(game, "after_align", None))
        self.enterContext(patch.object(game, "cursor", return_value=(0, 0)))
        self.enterContext(patch.object(game, "glide"))
        self.wait = self.enterContext(patch.object(game, "_sleep"))
        self.press = self.enterContext(patch.object(game, "press_point", return_value=True))
        self.zoom = self.enterContext(patch.object(game, "zoom_out_camera", return_value=True))

    def test_last_sidebar_click_can_settle_without_a_fourth_click(self):
        with patch.object(game, "collection_open", side_effect=[False]*6 + [False, True, True, False, False]):
            self.assertTrue(game.align_camera())
        self.assertEqual([call.args[0] for call in self.press.call_args_list],
                         ["collection"] * 3 + ["exit_collection"])
        self.assertEqual(self.wait.call_count, 3)
        self.zoom.assert_called_once()

    def test_stalled_unreadable_or_single_frame_menu_cannot_authorize_exit(self):
        for late in ([False]*4, [True, False, True, False], [True, None]):
            self.press.reset_mock()
            with patch.object(game, "collection_open", side_effect=[False]*6 + late):
                self.assertFalse(game.align_camera())
            self.assertEqual([call.args[0] for call in self.press.call_args_list], ["collection"] * 3)
            self.zoom.assert_not_called()

    def test_focus_loss_or_stop_cancels_the_passive_wait(self):
        for stop in (True, False):
            self.wait.reset_mock()
            self.focus.return_value = self.window
            self.wait.side_effect = lambda _: setattr(self.focus, "return_value", self.window if stop else None)
            with patch.object(game, "collection_open") as read:
                self.assertFalse(game._late_collection(self.window, lambda: stop and self.wait.called))
            read.assert_not_called()
            self.press.assert_not_called()
            self.zoom.assert_not_called()
