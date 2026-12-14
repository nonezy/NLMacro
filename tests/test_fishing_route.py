from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

import fishing
import desktop_ui


class BiteTests(unittest.TestCase):
    def test_light_at_icon_does_not_count_when_fish_button_is_back(self):
        with patch.object(fishing, "fcentre", return_value=(10, 10)), patch.object(
            fishing, "pixel", return_value=(251, 251, 251)
        ), patch.object(fishing, "dipped", True), patch.object(
            fishing, "reel_measurement", return_value=None
        ), patch.object(fishing, "catch_bar_up", return_value=False), patch.object(
            fishing, "_button_state", return_value="fish"
        ):
            self.assertFalse(fishing.bitten(0.1, lambda: False))


def keep_running():
    return False


class FishingRouteTests(unittest.TestCase):
    def test_late_cast_during_hover_does_not_click_exit(self):
        with (patch.object(fishing, 'fbox', return_value=(762, 820, 934, 848)),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing, '_button_state', return_value='line'),
              patch.object(fishing.game.desktop, 'click_at') as click):
            self.assertTrue(fishing.cast_click(keep_running))
            click.assert_not_called()

    def test_full_bag_does_not_click_a_shop_button_at_the_water(self):
        fisher = fishing.Fisher(say=lambda _: None)
        with patch.object(fishing.points, 'click') as click:
            self.assertTrue(fisher.full_bag())
            self.assertTrue(fisher.sell_pending)
            click.assert_not_called()

    def test_partial_sale_counts_confirmed_groups_in_the_ui(self):
        window = Mock()
        window.log.index.return_value = '2.0'
        window.sold.get.return_value = '3'
        desktop_ui.Window.log_line(window, '12:00:00 WARN sell_incomplete sell_alls=2 caught_since=20')
        window.sold.set.assert_called_once_with('5')

    def test_waits_through_cutscene_and_delayed_cast_without_extra_clicks(self):
        for hidden_until, line_after in ((24, 1), (0, 20)):
            clock = SimpleNamespace(now=0)
            clicks = []

            def nap(seconds, halt):
                clock.now += seconds
                return not halt()

            def state():
                if clock.now < hidden_until:
                    return None
                return 'line' if clicks and clock.now >= clicks[0] + line_after else 'fish'

            with (self.subTest(hidden_until=hidden_until),
                  patch.object(fishing.game, 'take_foreground', return_value=object()),
                  patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
                  patch.object(fishing.time, 'monotonic', side_effect=lambda: clock.now),
                  patch.object(fishing, 'nap', side_effect=nap),
                  patch.object(fishing, 'window_state', side_effect=state),
                  patch.object(fishing, 'bag_full', return_value=False),
                  patch.object(fishing, 'cast_click', side_effect=lambda halt: clicks.append(clock.now) or True)):
                self.assertIs(fishing.cast(keep_running, say=lambda _: None), True)
                self.assertLessEqual(len(clicks), fishing.TRIES)
                self.assertGreaterEqual(clicks[0], hidden_until)

    def test_empty_sell_grid_stops_before_clicking(self):
        heading = np.zeros((54, 292, 3), dtype=np.uint8)
        for left in (130, 141, 152):
            heading[34:40, left:left + 7] = 255
        slot = np.zeros((143, 143, 3), dtype=np.uint8)

        with (patch.object(fishing.points, 'grab', side_effect=[heading, slot] * 3),
              patch.object(fishing.ocr, 'read_lines', return_value=[]),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'click_with_hover') as click):
            self.assertIs(fishing.to_sell(keep_running), False)
            click.assert_not_called()

            # The same unselected product placeholder can coexist with fish.
            slot[10:12, 8:137] = 255
            self.assertFalse(fishing.sell_grid_empty())

    def test_partial_sale_is_not_reported_complete(self):
        with (patch.object(fishing, 'result_state', return_value=None),
              patch.object(fishing, 'open_sell_dialogue', return_value=True),
              patch.object(fishing.points, 'click', return_value=True),
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'to_sell', side_effect=[True, True]),
              patch.object(fishing, 'sell_all', side_effect=[True, False])):
            self.assertEqual(fishing.sell(keep_running), (1, False))

    def test_late_sell_confirmation_is_used_without_second_sell_all(self):
        sell_all = (668, 805)
        confirm_sell = (801, 624)
        with (patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'sell_confirmation', side_effect=[None, (confirm_sell, None)]),
              patch.object(fishing, 'confirm_up', return_value=None),
              patch.object(fishing.points, 'centre', return_value=sell_all),
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, 'answer', return_value=True)):
            self.assertTrue(fishing.sell_all(keep_running))
        self.assertEqual([entry.args[0] for entry in click.call_args_list], [sell_all, confirm_sell])

    def test_partial_sale_preserves_fish_count_and_closes_shop(self):
        fisher = fishing.Fisher(say=lambda message: None)
        fisher.since_sell = 21
        with (patch.object(fisher, 'prepare_spawn', return_value=True),
              patch.object(fishing.game, 'align_camera', return_value=True),
              patch.object(fishing, 'walk', return_value=True),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'talked', return_value=True),
              patch.object(fishing, 'sell', return_value=(1, False)),
              patch.object(fishing, 'close_fishing_shop', return_value=True) as close,
              patch.object(fishing, 'close_flarg_dialogue', return_value=True),
              patch.object(fisher, 'cast', return_value=True)):
            self.assertTrue(fisher.to_spot(keep_running))
            self.assertEqual(fisher.since_sell, 21)
            self.assertEqual(fisher.incomplete_sales, 1)
            close.assert_called_once()

    def test_visible_flarg_after_failed_cast_retries_route_up_to_limit(self):
        fisher = fishing.Fisher(say=lambda message: None)
        with (patch.object(fishing, 'cast', return_value=False),
              patch.object(fishing, 'flarg_prompt_visible', return_value=True)):
            for attempt in range(1, fishing.CAST_ROUTE_RETRIES + 1):
                fisher.at_spot = True
                self.assertTrue(fisher.cast(keep_running))
                self.assertFalse(fisher.at_spot)
                self.assertIsNone(fisher.failure)
                self.assertEqual(fisher.route_retries, attempt)
            self.assertFalse(fisher.cast(keep_running))
            self.assertIsNotNone(fisher.failure)

    def test_no_flarg_prompt_does_not_press_interact(self):
        with (patch.object(fishing, 'sell_fish_option', return_value=None),
              patch.object(fishing, 'fishing_shop_open', return_value=False),
              patch.object(fishing, '_until', return_value=False),
              patch.object(fishing, 'press') as press):
            self.assertFalse(fishing.talked(keep_running))
            press.assert_not_called()


if __name__ == '__main__':
    unittest.main()
