"""Run the merchant reader and its normal input guards on synthetic RGB clients."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

from event_actions import Order, ShoppingList
import event_inventory as inv
import game
import legacy_layout
from linux_desktop import Window
import merchant_layout
import points
from tests.test_merchant_layout import fixture, clear, AMOUNT, PURCHASE, CARDS, MAX, CLOSE, DETAIL


class ReceiptTests(TestCase):
    def setUp(self):
        self.image = np.zeros((27, 720, 3), np.uint8)
        self.image[:, :, 2] = 62
        self.image[8:20, 256:465] = (5, 177, 9)

    def test_isolate_green_line_and_only_normalize_the_verb(self):
        for value in ("1 Lucky Potion", "5 Lucky Potion XL", "2 Strange Potion II for 50P"):
            with self.subTest(value=value), patch.object(
                    inv.ocr, "read_word", return_value="You purchosed " + value) as read:
                self.assertEqual(inv._green_receipt(self.image), "you purchased " + value.lower())
                self.assertEqual(read.call_count, 2)
        with patch.object(inv.ocr, "read_word", side_effect=[
                "You purchased 1 Lucky Potion", "You purchased 1 Lucky Potion L"]):
            self.assertIsNone(inv._green_receipt(self.image))

    def test_ignore_clipped_wrapped_or_unrelated_green_text(self):
        for y, x in ((0, 360), (26, 360), (14, 0), (12, 700)):
            image = self.image.copy()
            image[y, x] = (0, 255, 0)
            with self.subTest(x=x, y=y), patch.object(inv.ocr, "read_word", side_effect=AssertionError):
                self.assertIsNone(inv._green_receipt(image))
        with patch.object(inv.ocr, "read_word", return_value="Not purchased 1 Lucky Potion"):
            self.assertIsNone(inv._green_receipt(self.image))
        with patch.object(inv, "_shop_reply", return_value=["you purchosed 1 lucky pation"]):
            with self.assertRaises(game.DialogError):
                inv._require_clear_receipt()


class MerchantScreens(TestCase):
    def setUp(self):
        self.window = Window("sample", -1517, -13, 1600, 900, "nightcap")
        self.focus = self.enterContext(patch.object(game.desktop, "foreground", return_value=self.window))
        self.current = self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.enterContext(patch.object(game, "take_foreground", side_effect=lambda: self.focus.return_value))
        self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.enterContext(patch.object(game, "held"))
        self.move = self.enterContext(patch.object(game, "move_to"))
        self.click = self.enterContext(patch.object(game.desktop, "click_at", return_value=True))
        self.enterContext(patch.object(legacy_layout, "bounds", side_effect=AssertionError))
        self.grab = self.enterContext(patch.object(game, "grab", side_effect=self.capture))
        self.order = Order("Lucky Potion", 1, 10)
        self.render()

    def render(self, name="Mari", **kw):
        self.rgb, self.boxes = fixture(name, **kw)

    def capture(self, area):
        self.assertEqual(area, (self.window.x, self.window.y,
                                self.window.x+self.window.width, self.window.y+self.window.height))
        return self.rgb.copy()

    def test_all_fields_use_one_observation_with_negative_origin(self):
        panel = points.merchant_panel()
        self.assertEqual(len(panel.regions), 11)
        for key in merchant_layout.NAMES:
            l, t, r, b = self.boxes[key]
            self.assertEqual(panel.box(key), (l-1517, t-13, r-1517, b-13))
            self.assertTrue(np.array_equal(panel.crop(key), self.rgb[t:b, l:r]))
        self.render("Jester", amount="2")
        self.assertEqual(inv.merchant_name(panel), "Mari")
        self.assertEqual(inv.quote("Lucky Potion", "Mari", panel), 10)
        self.grab.assert_called_once()
        self.assertIsNone(inv.quote("Lucky Potion", "Jester"))
        self.click.assert_not_called()

    def test_recognition_at_multiple_scales_with_real_ocr(self):
        for who in ("Mari", "Jester"):
            for scale in (.75, 1., 1.3):
                with self.subTest(who=who, scale=scale):
                    self.render(who, scale=scale)
                    panel = points.merchant_panel()
                    self.assertTrue(inv.shop_open(panel))
                    self.assertTrue(inv._card_matches(panel, CARDS[0], "Lucky Potion"))
                    self.assertFalse(inv._card_matches(panel, CARDS[1], "Lucky Potion"))
                    self.assertEqual(inv.quote(self.order.item, who, panel), 10)
        self.click.assert_not_called()

    def test_same_shop_with_wrong_item_currency_or_quantity_is_not_a_quote(self):
        for changes in ({"product": "Speed Potion"}, {"product": "Lucky Potion XL"},
                        {"amount": "10"}, {"amount": "2"}, {"price": "10P"},
                        {"price": "10 FP"}, {"price": "10 Robux"}, {"price": "10"}):
            with self.subTest(changes=changes):
                self.render(**changes)
                self.assertIsNone(inv.quote(self.order.item, "Mari"))
        self.click.assert_not_called()

    def test_incomplete_or_unfocused_client_disables_every_target(self):
        clear(self.rgb, self.boxes[AMOUNT])
        self.assertIsNone(points.merchant_panel())
        for key in (MAX, CARDS[0], PURCHASE, CLOSE, DETAIL):
            self.assertIsNone(points.box(key))
        self.render()
        self.focus.return_value = None
        self.grab.reset_mock()
        self.assertIsNone(points.centre(PURCHASE))
        self.grab.assert_not_called()
        self.focus.return_value = self.window
        self.current.side_effect = [self.window, replace(self.window, client="sober")]
        self.assertIsNone(points.merchant_panel())
        self.click.assert_not_called()

    def test_unexpected_second_price_or_pack_size_blocks_quote(self):
        for extra in ("+ 100 Gems", "x10"):
            with self.subTest(line=extra):
                self.render()
                l, t, r, b = self.boxes[DETAIL]
                cv2.putText(self.rgb, extra, (l+135, b-20),
                            cv2.FONT_HERSHEY_SIMPLEX, .8, (250, 250, 250), 2, cv2.LINE_AA)
                self.assertIsNone(inv.quote(self.order.item, "Mari"))

    def test_price_changed_while_checking_receipt_cancels_the_click(self):
        def replies():
            if reply.call_count == 2:
                self.render(amount="2", price="12 Coins")
            return []

        with patch.object(inv, "_shop_reply", side_effect=replies) as reply:
            self.assertEqual(inv._buy_one("Mari", self.order, 10, lambda: False), 0)
        self.assertEqual(reply.call_count, 2)
        self.click.assert_not_called()

    def test_hover_detects_changed_quote_missing_button_or_moved_panel(self):
        def remove():
            clear(self.rgb, self.boxes[PURCHASE])

        for alter in (lambda: self.render(price="11 Coins"), lambda: self.render(amount="2"),
                      lambda: self.render("Jester"), lambda: self.render(offset=(26, 0)), remove):
            self.render()
            self.move.side_effect = lambda *a, **k: alter()
            with patch.object(inv, "_shop_reply", return_value=[]):
                self.assertEqual(inv._buy_one("Mari", self.order, 10, lambda: False), 0)
            self.click.assert_not_called()

    def test_max_cannot_infer_stock_from_amount_price_or_budget(self):
        order = replace(self.order, set_to_max=True)
        for stock in (None, "0", "2+5", "5P", "05"):
            with self.subTest(stock=stock):
                self.render(stock=stock)
                with patch.object(inv, "_shop_reply", return_value=[]):
                    self.assertEqual(inv._buy_one("Mari", order, 50, lambda: False), 0)
                self.click.assert_not_called()

    def test_max_reads_real_pixels_before_and_after_the_batch_selection(self):
        order = replace(self.order, set_to_max=True)
        for shop, unit in (("Mari", " Coins"), ("Jester", "P")):
            for budget, amount, total, allowed in ((50, "5", "50", True), (49, "5", "50", False),
                                                    (50, "5", "10", False), (50, "1", "10", False),
                                                    (1000, "100", "1000", True), (2500, "250", "2500", True),
                                                    (9990, "999", "9990", True), (2499, "250", "2500", False),
                                                    (2520, "250", "2510", False), (2500, "2+5", "2500", False)):
                with self.subTest(shop=shop, budget=budget, amount=amount, total=total):
                    stock = amount if amount.isdigit() and amount != "1" else "5"
                    self.render(shop, stock=stock)
                    steps = [CARDS[0]] + ([MAX] if int(stock)*10 <= budget else [])
                    steps += ([PURCHASE] if allowed else []) + [CLOSE]
                    receipt = []

                    def clicked(x, y):
                        key = steps.pop(0)
                        l, t, r, b = self.boxes[key]
                        self.assertTrue(l < x-self.window.x < r and t < y-self.window.y < b, key)
                        if key == MAX:
                            self.render(shop, amount=amount, price=total+unit, stock=stock)
                        elif key == PURCHASE:
                            receipt.append(f"purchased {amount}x lucky potion for {total}" + unit.lower())
                        elif key == CLOSE:
                            self.rgb[:] = 0
                        return True

                    self.click.side_effect = clicked
                    report = Mock()
                    with patch.object(inv, "_shop_reply", side_effect=lambda: receipt):
                        inv.purchase({shop: ShoppingList((order,), budget)}, lambda: False, report)
                    self.assertFalse(steps)
                    self.assertIn("−" + total if allowed else "Set to Max", report.call_args.args[0])

    def test_purchase_flow_rechecks_the_slot_and_never_uses_max(self):
        for merchant, currency in (("Mari", "10 coins"), ("Jester", "10p")):
            self.render(merchant)
            self.click.reset_mock()

            def cursor(x, y, **kwargs):
                # Moving off the X redraws the pointer, but must not
                # recreate a shop which the previous click closed.
                if self.rgb.any():
                    self.render(merchant)
                u, v = x-self.window.x, y-self.window.y
                cv2.fillConvexPoly(self.rgb, np.array([(u, v), (u, v+27), (u+21, v+19)]),
                                   (248, 248, 248))

            def clicked(x, y):
                px, py = x-self.window.x, y-self.window.y
                slot = (CARDS[0], PURCHASE, CLOSE)[self.click.call_count-1]
                l, t, r, b = self.boxes[slot]
                self.assertTrue(l < px < r and t < py < b)
                if slot == CLOSE:
                    self.rgb[:] = 0
                return True

            self.move.side_effect = cursor
            self.click.side_effect = clicked
            report = Mock()
            with patch.object(inv, "_shop_reply",
                              side_effect=[[], [], ["purchased lucky potion for " + currency]]):
                inv.purchase({merchant: ShoppingList((self.order,), 10)}, lambda: False, report)
            self.assertEqual(self.click.call_count, 3)
            self.assertIn(merchant, report.call_args.args[0])
