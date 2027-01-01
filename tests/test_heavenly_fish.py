"""Flarg's Lucky Potion order. No real display, OCR, input or purchases."""
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, call, patch

import numpy as np

import event_actions
from linux_desktop import Window
import fishing
import game
import heavenly_fish as shop


class PriceTests(TestCase):
    def test_laptop_card_divider_is_not_a_digit(self):
        row = np.zeros((26, 157, 3), dtype=np.uint8)
        row[1, 6:151] = 229
        row[7:22, 48:64] = (40, 190, 245)
        row[11:21, 71:80] = row[11:21, 82:91] = 245
        with patch.object(shop.ocr, "read_word", return_value="25") as read:
            self.assertTrue(shop._unit_price(row))
            for x in (66, 94):
                extra = row.copy()
                extra[11:21, x:x+3] = 245
                self.assertFalse(shop._unit_price(extra))
            row[2:4, 6:151] = 229
            self.assertFalse(shop._unit_price(row))
            read.assert_called_once()

    def test_isolate_currency_emblem_and_keep_every_digit(self):
        image = np.zeros((32, 171, 3), dtype=np.uint8)
        cyan = (40, 190, 245)
        image[6:23, 46:63] = cyan
        image[21:26, 82:86] = cyan
        for x in (70, 88, 100, 112):
            image[11:23, x:x + 10] = cyan
        with patch.object(shop.ocr, "read_word", return_value="6,250") as read:
            self.assertEqual(shop._price_text(image), "6,250")
            self.assertEqual(np.count_nonzero(read.call_args.args[0][:, :, 1]), 500)
            image[11:23, 30:40] = cyan
            self.assertEqual(shop._price_text(image), "")
            image[:, :65] = 0
            self.assertEqual(shop._price_text(image), "")
            read.assert_called_once()


class OfferTests(TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))
        image = np.zeros((100, 100, 3), dtype=np.uint8)
        image[87:95, 55:59] = 240
        image[87:95, 62:66] = 240
        self.page = self.enterContext(patch.object(shop.points, "buy_page")).return_value
        self.page.window = game.take_foreground()
        self.page.image = image
        self.page.crop.return_value = image
        self.enterContext(patch.object(shop.points, "grab", return_value=image))
        self.ocr = self.enterContext(patch.object(shop.ocr, "read_word", return_value="Lucky Potion"))
        self.words = {fishing.HEADER: "confirm purchase", fishing.AMOUNT_BOX: "250"}
        self.words[fishing.AMOUNT_TEXT] = "250 / 1,000"
        self.lines = {fishing.AMOUNT_BOX: ["250"]}
        self.words[fishing.PRICE] = "6,250"
        self.panel = self.enterContext(patch.object(shop.points, "order_form")).return_value
        self.panel.product = image
        self.panel.crop.side_effect = lambda name: name
        self.enterContext(patch.object(shop, "_word", side_effect=lambda key, panel=None: self.words.get(key, "")))
        self.enterContext(patch.object(shop, "read_pixels", side_effect=self.lines.get))

    def test_only_ordinary_potion_at_25_fp_on_buy_tab(self):
        self.words[fishing.HEADER] = ""
        with (patch.object(fishing, "fishing_shop_open", return_value=True),
              patch.object(fishing, "sell_page", return_value=False) as sell):
            for price in ("25", "2S", "250", "24", "26", "25 Coins", ""):
                with self.subTest(price=price):
                    self.ocr.side_effect = ["Lucky Potion"] * 3 + [price]
                    self.assertEqual(shop._offer(), price == "25")
            sell.return_value = True
            self.assertFalse(shop._offer())

    def test_quote_rejects_mixed_tiers_even_with_two_exact_reads(self):
        for item in ("Lucky Potion L", "Lucky Potion XL", "Speed Potion", ""):
            with self.subTest(item=item):
                self.ocr.side_effect = ["Lucky Potion", item, "Lucky Potion"]
                self.assertFalse(shop._quote())
        self.ocr.side_effect = ["Lucky Potian"] * 3
        self.assertFalse(shop._quote())
        self.ocr.side_effect = ["Lucky Potian", "Lucky Potion", "Lucky Potian"]
        self.assertTrue(shop._quote())

    def test_quote_requires_modal_two_amount_reads_and_exact_total(self):
        for price in ("6250", "6,250", "6251", "6.250", "6,25O", "6250 6250", ""):
            with self.subTest(price=price):
                self.words[fishing.PRICE] = price
                self.assertEqual(shop._quote(), price in ("6250", "6,250"))
        self.words[fishing.PRICE] = "6,250"
        for word, lines in (("25", ["250"]), ("250", ["25"]), ("250", ["250", "1"]),
                            ("250", []), ("25O", ["25O"]), ("251", ["251"])):
            with self.subTest(word=word, lines=lines):
                self.words[fishing.AMOUNT_BOX] = word
                self.lines[fishing.AMOUNT_BOX] = lines
                self.assertFalse(shop._quote())
        self.words.update({fishing.HEADER: "sell confirm", fishing.AMOUNT_BOX: "250"})
        self.lines[fishing.AMOUNT_BOX] = ["250"]
        self.assertFalse(shop._quote())

    def test_stock_must_agree_with_the_order(self):
        for stock in ("", "Sold Out", "250 / 249", "25 / 1,000", "250 / 1,00", "250 / 1,000 coins", "250/25O"):
            self.words[fishing.AMOUNT_TEXT] = stock
            with self.subTest(stock=stock):
                self.assertFalse(shop._quote())
        for stock in ("250 / 1,000", "250/1000", "250/250"):
            self.words[fishing.AMOUNT_TEXT] = stock
            with self.subTest(stock=stock):
                self.assertTrue(shop._quote())

    def test_hover_allows_only_small_centred_expansion_of_purchase(self):
        before = (419, 727, 693, 777)
        self.assertTrue(shop._purchase_hover(before, before))
        self.assertTrue(shop._purchase_hover(before, (416, 726, 696, 777)))
        for invalid in (None, (420, 727, 694, 777), (419, 727, 696, 777),
                        (412, 725, 700, 779), (421, 728, 691, 776)):
            self.assertFalse(shop._purchase_hover(before, invalid))

    def test_prepare_types_250_without_enter_or_confirm_click(self):
        boxes = {fishing.SLOT: (0, 0, 20, 20), fishing.PURCHASE: (100, 10, 140, 30),
                 fishing.HEADER: (200, 30, 240, 40), fishing.AMOUNT_BOX: (280, 50, 320, 70)}
        self.panel.box.side_effect = boxes.__getitem__
        self.page.box.side_effect = boxes.__getitem__
        with (patch.object(shop.points, "box", side_effect=boxes.__getitem__),
              patch.object(shop, "_offer", return_value=True),
              patch.object(shop, "wait", side_effect=lambda check, halt, seconds: check()),
              patch.object(fishing, "nap", return_value=True),
              patch.object(game, "move_to"), patch.object(game, "desktop") as desktop,
              patch.object(game, "type_term") as type_term, patch.object(game, "tap") as tap):
            desktop.click_at.return_value = True
            self.assertTrue(shop._prepare(lambda: False))
            type_term.assert_called_once_with("250")
            tap.assert_not_called()
            self.assertEqual(desktop.click_at.call_args_list, [
                call(10, 5), call(106, 20), call(300, 60), call(220, 60)])

    def test_move_after_edit_box_click_blocks_typing(self):
        boxes = {fishing.SLOT: (0, 0, 20, 20), fishing.PURCHASE: (100, 10, 140, 30),
                 fishing.HEADER: (200, 30, 240, 40), fishing.AMOUNT_BOX: (280, 50, 320, 70)}
        self.panel.box.side_effect = [boxes[fishing.AMOUNT_BOX], boxes[fishing.HEADER]] * 2 + [(300, 50, 340, 70)]
        self.page.box.side_effect = boxes.__getitem__
        with (patch.object(shop.points, "box", side_effect=boxes.__getitem__),
              patch.object(shop, "_offer", return_value=True),
              patch.object(shop, "wait", side_effect=lambda check, halt, seconds: check()),
              patch.object(fishing, "nap", return_value=True),
              patch.object(game, "move_to"), patch.object(game, "desktop") as desktop,
              patch.object(game, "type_term") as type_term, patch.object(game, "tap") as tap):
            desktop.click_at.return_value = True
            self.assertFalse(shop._prepare(lambda: False))
            type_term.assert_not_called()
            tap.assert_not_called()
            self.assertEqual(desktop.click_at.call_args_list, [
                call(10, 5), call(106, 20), call(300, 60)])


class PurchaseTests(TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))
        self.halt = Event()
        self.report = Mock()
        self.desktop = self.enterContext(patch.object(game, "desktop"))
        self.desktop.click_at.return_value = True
        self.enterContext(patch.object(game, "move_to"))
        self.enterContext(patch.object(shop.points, "box", return_value=(100, 10, 180, 30)))
        self.forms = self.enterContext(patch.object(shop.points, "order_form"))
        self.forms.return_value.box.return_value = (100, 10, 180, 30)
        self.forms.return_value.product = np.full((32, 140, 3), 91, np.uint8)
        self.forms.return_value.crop.return_value = np.full((32, 171, 3), 137, np.uint8)
        self.enterContext(patch.object(shop, "wait", side_effect=lambda check, halt, seconds: not halt() and check()))
        self.need = self.enterContext(patch.object(shop, "visit_stella_and_check_lucky", return_value=250))
        self.watch = self.enterContext(patch.object(shop, "watch_progress"))
        self.check_progress = self.watch.return_value.__enter__.return_value
        self.check_progress.crafted.return_value = False
        self.open = self.enterContext(patch.object(shop, "_open_shop", return_value=True))
        self.close = self.enterContext(patch.object(shop, "_close_shop", return_value=True))
        self.prepare = self.enterContext(patch.object(shop, "_prepare", return_value=True))
        self.quote = self.enterContext(patch.object(shop, "_quote", return_value=True))
        self.steady = self.enterContext(patch.object(shop.fish_points, "steady", return_value=7000))
        self.balance = self.enterContext(patch.object(shop.fish_points, "read_both", return_value=750))

    def purchase(self):
        shop.buy_for_heavenly(False, self.halt.is_set, self.report)

    def test_full_recipe_skips_shop_and_all_spending(self):
        self.need.return_value = False
        self.purchase()
        self.open.assert_not_called()
        self.steady.assert_not_called()
        self.prepare.assert_not_called()
        self.desktop.click_at.assert_not_called()

    def test_insufficient_or_unknown_fp_blocks_preparation(self):
        for before in (None, 0, 6249):
            with self.subTest(before=before), self.assertRaises(game.DialogError):
                self.steady.return_value = before
                self.purchase()
        self.assertFalse(shop._confirm(6249, self.halt.is_set, self.report, self.check_progress))
        self.prepare.assert_not_called()
        self.desktop.click_at.assert_not_called()

    def test_exact_balance_permits_one_order_and_zero_after_payment(self):
        self.steady.side_effect = [6250, 6250, 0]
        self.balance.return_value = 0
        self.purchase()
        self.desktop.click_at.assert_called_once_with(110, 20)
        self.balance.assert_called_once_with(self.desktop.require_foreground.return_value)
        self.assertEqual(self.steady.call_count, 3)
        self.close.assert_called_once()

    def test_quote_or_balance_change_at_hover_cancels_confirmation(self):
        for current, valid in ((None, True), (6999, True), (7000, False)):
            with self.subTest(current=current, valid=valid):
                self.steady.return_value = current
                self.quote.return_value = valid
                self.assertFalse(shop._confirm(7000, self.halt.is_set, self.report, self.check_progress))
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()

    def test_stop_before_selection_or_during_final_recheck_prevents_click(self):
        self.halt.set()
        self.purchase()
        self.need.assert_not_called()
        self.halt.clear()

        def stop_after_quote(panel):
            self.halt.set()
            return True

        self.quote.side_effect = stop_after_quote
        self.purchase()
        self.quote.assert_called_once()
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()

    def test_progress_is_watched_through_the_final_overlay_read(self):
        order = []
        self.check_progress.side_effect = lambda: order.append("progress")
        self.desktop.click_at.side_effect = lambda *a: order.append("click") or True
        with patch.object(game, "unobstructed", side_effect=lambda *a: order.append("overlay") or True):
            shop._confirm(7000, self.halt.is_set, self.report, self.check_progress)
        self.assertEqual(order, ["overlay", "progress", "click"])

    def test_last_frame_allows_only_dark_background_drift(self):
        original = self.forms.return_value
        original.product[:3, :3] = 0
        for new_value, allowed in ((8, True), (180, False)):
            with self.subTest(new_value=new_value):
                last = Mock(product=original.product.copy())
                last.product[:2, :2] = new_value
                last.box = original.box
                last.crop = original.crop
                self.forms.side_effect = [original, original, last]
                self.desktop.click_at.reset_mock()
                shop._confirm(7000, self.halt.is_set, self.report, self.check_progress)
                self.assertEqual(self.desktop.click_at.called, allowed)

    def test_stop_after_confirm_warns_without_polling_or_clicking_again(self):
        def stop_after_click(*args):
            self.halt.set()
            return True

        self.desktop.click_at.side_effect = stop_after_click
        self.purchase()
        self.desktop.click_at.assert_called_once()
        self.balance.assert_not_called()
        self.check_progress.after_click.assert_not_called()
        self.close.assert_not_called()
        self.assertRegex(self.report.call_args.args[0], r"баланс|balance")

    def test_lost_focus_after_confirm_warns_and_propagates(self):
        from linux_desktop import NotFocused
        self.balance.side_effect = NotFocused("lost focus")
        with self.assertRaises(NotFocused):
            self.purchase()
        self.desktop.click_at.assert_called_once()
        self.close.assert_not_called()
        self.assertRegex(self.report.call_args.args[0], r"баланс|balance")

    def test_moved_confirm_button_blocks_payment(self):
        self.forms.return_value.box.side_effect = [(100, 10, 180, 30), (200, 10, 280, 30)]
        self.assertFalse(shop._confirm(7000, self.halt.is_set, self.report, self.check_progress))
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()

    def test_change_during_final_observation_cancels_the_same_button(self):
        first = self.forms.return_value
        for field in (fishing.AMOUNT_TEXT, fishing.AMOUNT_BOX, fishing.PRICE, fishing.PRODUCT_NAME):
            with self.subTest(field=field):
                last = Mock(box=first.box, product=first.product.copy())
                last.crop.side_effect = lambda key: first.crop(key) + (1 if key == field else 0)
                if field == fishing.PRODUCT_NAME:
                    last.product[:] = 0
                self.forms.side_effect = [first, last]
                self.quote.side_effect = [True, False]
                self.assertIsNone(shop._confirm(7000, self.halt.is_set, self.report, self.check_progress))
                self.assertEqual(self.quote.call_args_list[-2:], [call(first), call(last)])
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()

    def test_switching_windows_after_payment_cannot_confirm_debit_or_close_shop(self):
        first, second = object(), object()
        self.desktop.require_foreground.side_effect = [first, first, second]
        self.steady.side_effect = [7000, 7000, 750]
        with self.assertRaises(game.NotFocused):
            self.purchase()
        self.desktop.click_at.assert_called_once()
        self.balance.assert_not_called()
        self.close.assert_not_called()
        self.assertRegex(self.report.call_args.args[0], r"баланс|balance")

    def test_last_auto_added_potion_on_the_way_to_flarg_blocks_payment(self):
        self.need.return_value = 1
        self.check_progress.side_effect = game.DialogError("recipe filled")
        with self.assertRaisesRegex(game.DialogError, "recipe filled"):
            self.purchase()
        self.watch.assert_called_once_with(1)
        self.check_progress.assert_called_once()
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()

    def test_still_missing_one_potion_permits_only_a_full_batch(self):
        self.need.return_value = 1
        self.steady.side_effect = [7000, 7000, 750]
        self.purchase()
        self.watch.assert_called_once_with(1)
        self.check_progress.assert_called_once()
        self.desktop.click_at.assert_called_once()
        self.assertIn("250 Lucky Potion", self.report.call_args_list[-2].args[0])

    def test_receipt_watch_starts_after_click_before_balance_and_separates_results(self):
        order = []
        self.desktop.click_at.side_effect = lambda *_: order.append("click") or True
        self.check_progress.after_click.side_effect = lambda: order.append("observe")
        self.check_progress.crafted.side_effect = lambda _: order.append("receipt") or True
        self.balance.side_effect = lambda _: order.append("balance") or 750
        self.steady.side_effect = [7000, 7000, 750]
        self.purchase()
        self.assertEqual(order, ["click", "observe", "balance", "receipt"])
        debit, craft = (entry.args[0] for entry in self.report.call_args_list[-2:])
        self.assertIn("250 Lucky Potion", debit)
        self.assertNotIn("Auto Crafted", debit)
        self.assertIn("Auto Crafted", craft)
        self.assertIn("Heavenly Potion", craft)
        self.desktop.click_at.assert_called_once()

    def test_confirmed_debit_without_receipt_never_rebuys_or_reports_craft(self):
        self.steady.side_effect = [7000, 7000, 750]
        visit, = event_actions.make_visits({"auto_heavenly_fp": True}, lambda: "NORMAL", False)
        visit.visit(self.halt.is_set, self.report)
        self.assertFalse(visit.due())
        visit.visit(self.halt.is_set, self.report)
        debit, craft = (entry.args[0] for entry in self.report.call_args_list[-2:])
        self.assertIn("250 Lucky Potion", debit)
        self.assertIn("Heavenly Potion", craft)
        self.assertRegex(craft, "не подтверждён|unconfirmed")
        self.assertNotIn("Auto Crafted", craft)
        self.check_progress.after_click.assert_called_once()
        self.desktop.click_at.assert_called_once()
        self.close.assert_called_once()

    def test_stop_waiting_for_craft_keeps_debit_message_and_blocks_close_click(self):
        self.steady.side_effect = [7000, 7000, 750]
        self.check_progress.crafted.side_effect = lambda _: self.halt.set() or False
        self.purchase()
        self.assertIn("250 Lucky Potion", self.report.call_args.args[0])
        self.desktop.click_at.assert_called_once()
        self.close.assert_not_called()

    def test_stop_while_processing_last_receipt_prevents_payment(self):
        self.check_progress.side_effect = self.halt.set
        self.purchase()
        self.quote.assert_called_once()  # The final receipt now follows the quote.
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()
        self.assertNotRegex(self.report.call_args.args[0], r"баланс|balance")

    def test_window_changed_during_confirmation_blocks_click(self):
        self.desktop.require_foreground.side_effect = [object(), object()]
        with self.assertRaises(game.DialogError):
            self.purchase()
        self.desktop.click_at.assert_not_called()
        self.balance.assert_not_called()

    def test_click_failure_warns_only_when_it_may_have_been_sent(self):
        self.desktop.click_at.return_value = False
        with self.assertRaises(game.DialogError):
            self.purchase()
        self.check_progress.crafted.assert_not_called()
        self.assertNotRegex(self.report.call_args.args[0], r"баланс|balance")
        self.desktop.click_at.side_effect = OSError("button release")
        with self.assertRaises(OSError):
            self.purchase()
        self.assertRegex(self.report.call_args.args[0], r"баланс|balance")
        self.balance.assert_not_called()

    def test_no_second_confirmation_for_missing_mismatched_or_unstable_debit(self):
        for first, stable in ((None, None), (7000, 7000), (749, 749), (751, 751), (750, None), (750, 751)):
            with self.subTest(first=first, stable=stable):
                self.desktop.click_at.reset_mock()
                self.check_progress.crafted.reset_mock()
                self.steady.side_effect = [7000, 7000, stable]
                self.balance.return_value = first
                visit, = event_actions.make_visits({"auto_heavenly_fp": True}, lambda: "NORMAL", False)
                with self.assertRaises(game.DialogError):
                    visit.visit(self.halt.is_set, self.report)
                self.assertFalse(visit.due())
                visit.visit(self.halt.is_set, self.report)
                self.desktop.click_at.assert_called_once()
                self.close.assert_not_called()
                self.check_progress.crafted.assert_called_once()

    def test_confirmed_craft_is_reported_even_if_balance_is_unreadable(self):
        self.balance.return_value = None
        self.check_progress.crafted.return_value = True
        visit, = event_actions.make_visits({"auto_heavenly_fp": True}, lambda: "NORMAL", False)
        with self.assertRaises(game.DialogError):
            visit.visit(self.halt.is_set, self.report)
        logs = [entry.args[0] for entry in self.report.call_args_list]
        self.assertRegex(logs[-2], r"баланс|balance")
        self.assertIn("Auto Crafted", logs[-1])
        self.assertFalse(visit.due())
        self.desktop.click_at.assert_called_once()
        self.close.assert_not_called()

    def test_delayed_debit_only_rereads_balance(self):
        self.steady.side_effect = [7000, 7000, 750]
        self.balance.side_effect = [7000, None, 750]
        with patch.object(shop, "wait", side_effect=lambda check, halt, seconds: any(check() for _ in range(3))):
            self.purchase()
        self.assertEqual(self.balance.call_count, 3)
        self.desktop.click_at.assert_called_once()
        self.close.assert_called_once()
