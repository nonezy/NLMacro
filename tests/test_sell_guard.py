from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import fishing


def keep_running():
    return False


class SellGuardTests(TestCase):
    def test_ultrawide_button_ignores_scenery_but_still_requires_the_blue_label(self):
        for width, height in ((185, 41), (246, 53), (248, 54), (368, 54)):
            tile = np.zeros((height, width, 3), np.uint8)
            center = width // 2
            tile[height//3:2*height//3, center-height:center+height] = (95, 160, 255)
            # Scenery outside the text was read as "T Sell All 2" through the shop.
            tile[:, width//6:width//6+3] = 255
            tile[:, 5*width//6:5*width//6+3] = 255
            with (self.subTest(size=(width, height)), patch.object(fishing.points, 'grab', return_value=tile),
                  patch.object(fishing.ocr, 'read_word') as read):
                read.side_effect = lambda rgb: 'T Sell All 2' if rgb[..., 0].max() > 200 else 'Sell All'
                self.assertTrue(fishing.sell_page())
                read.side_effect = None
                for label in ('Buy All', 'Sell', 'Sell All 2', ''):
                    read.return_value = label
                    self.assertFalse(fishing.sell_page())
                tile[:] = 0
                tile[:, width//7:width//5] = (95, 160, 255)
                read.return_value = 'Sell All'
                self.assertFalse(fishing.sell_page())

    def test_flarg_sell_choice_uses_checked_pointer_motion(self):
        with (patch.object(fishing, 'fishing_shop_open', return_value=False),
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'sell_fish_option', return_value=(1720, 1256)),
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, '_until', return_value=True)):
            self.assertTrue(fishing.open_sell_dialogue(keep_running, Mock()))
            click.assert_called_once_with((1720, 1256), keep_running, device_motion=True)

    def test_transient_caption_miss_does_not_repeat_the_transaction(self):
        with (patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'sell_confirmation', return_value=None),
              patch.object(fishing, 'sell_page', side_effect=[False, True]),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing.points, 'centre', return_value=(1196, 1074)),
              patch.object(fishing, 'confirm_up', return_value=((1024, 600), None)),
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, 'answer', return_value=True)):
            self.assertTrue(fishing.sell_all(keep_running, Mock()))
            self.assertEqual([entry.args[0] for entry in click.call_args_list], [(1196, 1074), (1024, 600)])

    def test_stop_during_caption_retry_never_clicks_or_reports_a_sale(self):
        stopped = False

        def stop(*_):
            nonlocal stopped
            stopped = True
            return False

        with (patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'sell_confirmation', return_value=None),
              patch.object(fishing, 'sell_page', return_value=False) as read,
              patch.object(fishing, 'nap', side_effect=stop),
              patch.object(fishing.points, 'centre', return_value=(1196, 1074)),
              patch.object(fishing, 'click_with_hover') as click):
            say = Mock()
            self.assertFalse(fishing.sell_all(lambda: stopped, say))
            read.assert_called_once()
            click.assert_not_called()
            say.assert_not_called()

    def test_only_bright_blue_sell_all(self):
        tile = np.zeros((41, 139, 3), np.uint8)
        with patch.object(fishing.points, 'grab', return_value=tile), patch.object(fishing.ocr, 'read_word') as read:
            read.return_value = ' Sell  All '
            for color in [(255, 255, 255), (40, 100, 145), (25, 255, 70), (0, 0, 0)]:
                tile[15:30, 40:95] = color
                self.assertFalse(fishing.sell_page())
            read.assert_not_called()
            tile[15:30, 40:95] = (95, 160, 255)
            self.assertTrue(fishing.sell_page())
            for label in ('Buy All', 'Sell', '', 'Buy', 'Sell All 2'):
                read.return_value = label
                self.assertFalse(fishing.sell_page())

    def test_translucent_shop_requires_exact_blue_reread(self):
        tile = np.full((34, 116, 3), (40, 35, 40), np.uint8)
        tile[12:22, 23:88] = (95, 160, 255)
        with patch.object(fishing.points, 'grab', return_value=tile), patch.object(fishing.ocr, 'read_word') as read:
            for first in ('Sell AlIl', 'Sell Al'):
                read.side_effect = [first, 'Sell All']
                self.assertTrue(fishing.sell_page())
                self.assertEqual(read.call_args.args[0][0, 0].tolist(), [0, 0, 0])
                for second in ('Sell', first, 'Buy All', '', 'Sell All 2'):
                    read.side_effect = [first, second]
                    self.assertFalse(fishing.sell_page())
            for first in ('Buy All', 'Sell', '', 'Sell All 2'):
                read.side_effect = [first]
                self.assertFalse(fishing.sell_page())

    def test_shop_already_on_sell_skips_tab_click(self):
        with (patch.object(fishing, 'sell_page', return_value=True),
              patch.object(fishing, 'click_with_hover') as clicks):
            self.assertTrue(fishing.enter_sell_tab(keep_running, Mock()))
            clicks.assert_not_called()

    def test_missed_tab_retried_only_in_open_shop(self):
        with (patch.object(fishing, 'sell_page', return_value=False),
              patch.object(fishing, 'fishing_shop_open', return_value=True) as shop,
              patch.object(fishing.points, 'centre', return_value=(100, 200)) as centre,
              patch.object(fishing, 'click_with_hover', return_value=True) as clicks,
              patch.object(fishing, '_until', side_effect=[False, True])):
            self.assertTrue(fishing.enter_sell_tab(keep_running, Mock()))
            self.assertEqual(clicks.call_count, 2)
            self.assertEqual([x.args for x in centre.call_args_list], [(fishing.SELL_TAB,)] * 2)
            shop.return_value = False
            self.assertFalse(fishing.enter_sell_tab(keep_running, Mock()))
            self.assertEqual(clicks.call_count, 2)

    def test_buy_page_never_picks_fish_or_proceeds_to_sale(self):
        with (patch.object(fishing, 'sell_page', return_value=False),
              patch.object(fishing, 'fishing_shop_open', return_value=True),
              patch.object(fishing.points, 'centre', return_value=(100, 200)),
              patch.object(fishing, 'click_with_hover', return_value=True) as clicks,
              patch.object(fishing, '_until', return_value=False),
              patch.object(fishing, 'to_sell') as select):
            self.assertEqual(fishing.sell_groups(keep_running, 1, Mock(), True), (0, False))
            self.assertEqual(clicks.call_count, 2)
            select.assert_not_called()

    def test_tab_changes_before_select_or_sell(self):
        with (patch.object(fishing, 'sell_grid_empty', return_value=False),
              patch.object(fishing, 'sell_confirmation', return_value=None),
              patch.object(fishing, 'sell_page', return_value=False),
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, '_until', return_value=False),
              patch.object(fishing, 'click_with_hover') as clicks,
              patch.object(fishing.points, 'centre', return_value=(100, 200))):
            self.assertIsNone(fishing.to_sell(keep_running))
            self.assertFalse(fishing.sell_all(keep_running, Mock()))
            clicks.assert_not_called()

    def test_closed_confirmation_alone_does_not_count_a_sale(self):
        with (patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'sell_confirmation', return_value=None),
              patch.object(fishing, 'fishing_shop_open', return_value=True),
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, '_until', side_effect=[False, True]) as wait):
            self.assertFalse(fishing.answer(keep_running, Mock()))
            self.assertTrue(fishing.answer(keep_running, Mock()))
            self.assertIs(wait.call_args.args[0], fishing.product_cleared)

    def test_stop_before_attempt(self):
        with patch.object(fishing, 'sell_page') as read, patch.object(fishing, 'click_with_hover') as click:
            self.assertEqual(fishing.sell_groups(lambda: True, 2, Mock(), False), (0, False))
            read.assert_not_called()
            click.assert_not_called()

    def test_empty_selection_with_fish_retries_without_opening_confirmation(self):
        with (patch.object(fishing, 'sell_grid_empty', return_value=False),
              patch.object(fishing, '_until', return_value=True),
              patch.object(fishing.points, 'centre', return_value=(200, 300)),
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'product_cleared', return_value=True),
              patch.object(fishing, 'sells_for') as price):
            self.assertIsNone(fishing.to_sell(keep_running))
            self.assertEqual(click.call_count, fishing.TRIES)
            price.assert_not_called()

    def test_move_off_stuck_button_and_recheck_before_retry(self):
        for updated in (None, (None, None), ((98, 91), None)):
            with (self.subTest(updated=updated), patch.object(fishing, 'nap', return_value=True),
                  patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
                  patch.object(fishing, 'sell_confirmation', side_effect=[((100, 91), None), updated, None, None]),
                  patch.object(fishing.points, 'box', return_value=(20, 70, 180, 110)),
                  patch.object(fishing.game, 'move_to') as move,
                  patch.object(fishing, 'slower'), patch.object(fishing, 'click_with_hover', return_value=True) as click,
                  patch.object(fishing, 'product_cleared', return_value=True),
                  patch.object(fishing, 'fishing_shop_open', return_value=True)):
                self.assertTrue(fishing.answer(keep_running, Mock()))
                move.assert_called_once_with(100, 50, settle=.18, device_motion=True)
                if updated and updated[0]:
                    click.assert_called_once_with(updated[0], keep_running, device_motion=True)
                else:
                    click.assert_not_called()
