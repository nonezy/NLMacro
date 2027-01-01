from unittest import TestCase
from unittest.mock import ANY, Mock, patch

import numpy as np

import fishing
from linux_desktop import Window


def keep_running():
    return False


class SellGuardTests(TestCase):
    def setUp(self):
        # These tests model the shop alone. Modal overlap has separate tests.
        self.enterContext(patch.object(fishing.game, 'daily_state', return_value=None))

    def test_hover_keeps_the_cursor_off_the_sell_all_caption(self):
        # At 1600x900 the hand on the middle letter turns "Sell All" into "Selj All".
        win = Window("fixture", 0, 0, 1600, 900, "nightcap")
        pointer, authorized = [], []

        def hover(at, halt, *, device_motion, verify):
            pointer.append(at)
            authorized.append(verify())
            return False  # Never submit a transaction in this probe.

        with (patch.object(fishing.game, 'roblox_window', return_value=win),
              patch.object(fishing.game, 'load_points', return_value={}) as saved,
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'sell_confirmation', return_value=None),
              patch.object(fishing, 'sell_page', side_effect=lambda: not pointer or pointer[-1][0] > 592),
              patch.object(fishing, 'sells_for', return_value=54),
              patch.object(fishing, 'product_selected', return_value=True),
              patch.object(fishing, 'click_with_hover', side_effect=hover)):
            self.assertFalse(fishing.sell_all(keep_running, Mock()))
            self.assertEqual(authorized, [True])
            self.assertEqual(pointer, [(599, 680)])
            key = next(k for k, v in fishing.game.BUILT_IN.items() if v == fishing.SELL_ALL)
            saved.return_value = {key: (510/1600, 667/900)}
            self.assertEqual(fishing.points.centre(fishing.SELL_ALL), (510, 667))

    def test_hover_refusal_distinguishes_unreadable_moved_and_lost_dialogs(self):
        sell, cancel = (673, 586), (1054, 586)
        for current, reason in (((None, None), "unreadable"), (None, "missing"),
                                ((sell, (1050, 586)), "moved"), (((674, 586), cancel), "moved")):
            log, clicks = [], []

            def hover(at, halt, *, device_motion, verify):
                if not verify():
                    return False
                clicks.append(at)
                return True

            with (self.subTest(after=current),
                  patch.object(fishing.game, "handle_daily_rewards", return_value=True),
                  patch.object(fishing, "sell_confirmation", side_effect=[None, current]),
                  patch.object(fishing, "confirm_up", return_value=(sell, cancel)),
                  patch.object(fishing, "sell_page", return_value=True),
                  patch.object(fishing, "sells_for", return_value=23),
                  patch.object(fishing, "product_selected", return_value=True),
                  patch.object(fishing.points, "centre", return_value=(120, 115)),
                  patch.object(fishing, "click_with_hover", side_effect=hover),
                  patch.object(fishing, "answer") as answer):
                self.assertFalse(fishing.sell_all(keep_running, log.append))
                self.assertEqual(clicks, [(120, 115)])
                self.assertIn("sell_confirm_hover reason=" + reason, " ".join(log))
                answer.assert_not_called()

    def test_close_cannot_click_cancel_after_the_dialog_changes(self):
        with (patch.object(fishing.game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "result_state", return_value=None),
              patch.object(fishing, "sell_confirmation", side_effect=[((61, 58), (105, 58)), None]),
              patch.object(fishing, "click_with_hover",
                           side_effect=lambda at, halt, **kw: kw.get("verify", lambda: True)()),
              patch.object(fishing, "_until", return_value=True),
              patch.object(fishing, "fishing_shop_open", return_value=False)):
            self.assertFalse(fishing.close_fishing_shop(keep_running, Mock()))

    def test_selling_validates_the_name_and_placeholder_on_the_same_capture(self):
        product = np.zeros((28, 160, 3), np.uint8)
        product[10:23, 54:102] = 230
        with (patch.object(fishing.points, "grab", return_value=product) as grab,
              patch.object(fishing, "located_text", return_value=[("fish", 1, 2)]) as read,
              patch.object(fishing.game, "grab", side_effect=AssertionError)):
            self.assertTrue(fishing.product_selected())
            grab.assert_called_once_with(fishing.PRODUCT_NAME)
            self.assertIs(read.call_args.args[0], product)
            read.return_value = []
            self.assertFalse(fishing.product_selected())

    def test_a_readable_product_name_cannot_replace_the_price(self):
        for price, expected in ((None, None), (0, None), (13, True)):
            with (self.subTest(price=price),
                  patch.object(fishing, 'sell_grid_empty', return_value=False),
                  patch.object(fishing.points, 'centre', return_value=(150, 100)),
                  patch.object(fishing, '_until', return_value=True),
                  patch.object(fishing, 'click_with_hover', return_value=True),
                  patch.object(fishing, 'nap', return_value=True),
                  patch.object(fishing, 'product_selected', return_value=True),
                  patch.object(fishing, 'sells_for', return_value=price)):
                self.assertIs(fishing.to_sell(keep_running), expected)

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
              patch.object(fishing, 'sell_fish_option', return_value=(1720, 1256)) as option,
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, '_until', return_value=True)):
            self.assertTrue(fishing.open_sell_dialogue(keep_running, Mock()))
            click.assert_called_once_with((1720, 1256), keep_running, device_motion=True, verify=ANY)
            self.assertTrue(click.call_args.kwargs['verify']())
            option.return_value = (1740, 1256)
            self.assertFalse(click.call_args.kwargs['verify']())

    def test_sell_dialogue_ocr_tracks_the_same_button_under_the_pointer(self):
        frame = np.zeros((72, 858, 3), np.uint8)
        with (patch.object(fishing.points, 'box', return_value=(568, 895, 1402, 943)),
              patch.object(fishing.game, 'grab', return_value=frame),
              patch.object(fishing.ocr, 'read_word', return_value=''),
              patch.object(fishing, 'located_text') as read):
            for x in (976, 979, 987):
                read.return_value = [('sellfish', x, 921)]
                self.assertEqual(fishing.sell_fish_option(), (985, 919))
            for bad in [('sellfish', 1277, 919), ('sellfish', 985, 946), ('leave', 985, 919)]:
                read.return_value = [bad]
                self.assertIsNone(fishing.sell_fish_option())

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

    def test_receipt_ellipsis_survives_pointer_in_upper_corner_only(self):
        # 1808x1018: the pointer remains at Confirm, now over the product title.
        product = np.zeros((50, 275, 3), np.uint8)
        product[7:18, 249:261] = 255
        for x in (123, 133, 144):
            product[32:37, x:x+6] = 245
        with patch.object(fishing.points, "grab", return_value=product):
            self.assertTrue(fishing.product_cleared())
            for y, x in ((32, 154), (32, 249), (11, 130)):
                product[y:y+5, x:x+6] = 255
                self.assertFalse(fishing.product_cleared())
                product[y:y+5, x:x+6] = 0
            product[32:37, 144:150] = 0
            self.assertFalse(fishing.product_cleared())
            product[23:28, 144:150] = 245
            self.assertFalse(fishing.product_cleared())

    def test_receipt_requires_sell_tab_and_open_shop_without_another_click(self):
        for shop, page, expected in ((True, True, True), (False, True, False), (True, False, False)):
            with (self.subTest(shop=shop, page=page),
                  patch.object(fishing, "nap", return_value=True),
                  patch.object(fishing.game, "handle_daily_rewards", return_value=True),
                  patch.object(fishing, "sell_confirmation", return_value=None),
                  patch.object(fishing, "product_cleared", return_value=True),
                  patch.object(fishing, "fishing_shop_open", return_value=shop),
                  patch.object(fishing, "sell_page", return_value=page),
                  patch.object(fishing, "click_with_hover") as click):
                self.assertIs(fishing.answer(keep_running, Mock()), expected)
                click.assert_not_called()

    def test_closed_confirmation_alone_does_not_count_a_sale(self):
        with (patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'sell_confirmation', return_value=None),
              patch.object(fishing, 'fishing_shop_open', return_value=True),
              patch.object(fishing, 'sell_page', return_value=True),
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

    def test_wait_for_stuck_button_without_resubmitting_even_if_moved(self):
        for updated in (None, (None, None), ((98, 91), None)):
            with (self.subTest(updated=updated), patch.object(fishing, 'nap', return_value=True),
                  patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
                  patch.object(fishing, 'sell_confirmation', side_effect=[((100, 91), None), updated, None, None]),
                  patch.object(fishing, 'click_with_hover', return_value=True) as click,
                  patch.object(fishing, 'product_cleared', return_value=True),
                  patch.object(fishing, 'sell_page', return_value=True),
                  patch.object(fishing, 'fishing_shop_open', return_value=True)):
                self.assertTrue(fishing.answer(keep_running, Mock()))
                click.assert_not_called()
