"""The stacked shop seen in Nightcap. No game images or input devices."""
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

from event_actions import Order
import event_inventory as inventory
import game
from linux_desktop import Window
import merchant_layout
import merchant_offer
import points
from tests.test_merchant_layout import AMOUNT, CARDS, CLOSE, DETAIL, MAX, PURCHASE, ROW, clear


def stacked(amount="35", *, client=(1808, 1018), shift=(0, 0)):
    """Recreate the measured brackets and the new ordering of controls."""
    width, height = client
    rgb = np.full((height, width, 3), 34, np.uint8)
    x, y = width-990+shift[0], height//2-165+shift[1]
    white = (241, 241, 241)
    fields = {}

    def text(label, left, baseline, size=.5):
        cv2.putText(rgb, label, (x+left, y+baseline), cv2.FONT_HERSHEY_SIMPLEX,
                    size, white, 1, cv2.LINE_AA)

    def frame(name, left, top, w, h, label=""):
        l, t = x+left, y+top
        if name:
            fields[name] = (l, t, l+w, t+h)
        tile = rgb[t:t+h, l:l+w]
        for corner in (tile, tile[::-1], tile[:, ::-1], tile[::-1, ::-1]):
            corner[:2, :9] = corner[:9, :2] = white
        if label:
            text(label, left+13, top+h//2+5, .47)

    frame(None, 0, 0, 895, 305)
    frame(ROW, 0, 308, 895, 50)
    frame(None, 5, 4, 207, 208)
    frame(DETAIL, 219, 4, 672, 208)
    text("Jester's Shop", 394, -12, .58)
    for a, b in ((-23, -11), (-11, -23)):
        cv2.line(rgb, (x+880, y+a), (x+892, y+b), white, 2)
    text("Lucky Potion | Uncommon", 230, 29, .6)
    frame(merchant_layout.STOCK, 25, 181, 166, 20, "Stock Left: 35")
    frame(AMOUNT, 5, 218, 335, 30)
    text(amount, 172-6*len(amount), 240, .61)
    frame(MAX, 349, 218, 188, 30, "Set to Max")
    frame(PURCHASE, 5, 254, 576, 46, "Purchase for (35 Points)")
    for i, key in enumerate(CARDS):
        frame(key, 5+179*i, 313, 170, 40, "Lucky Potion" if not i else "Potion")
    return rgb, fields


class MeasuredShop(TestCase):
    def setUp(self):
        self.rgb, self.boxes = stacked()
        self.window = Window("sample", -1823, -107, 1808, 1018, "nightcap")
        self.panel = points.Panel(self.window, self.rgb, self.boxes)

    def test_partial_or_ambiguous_stacked_shop_exposes_no_targets(self):
        found = merchant_layout.locate(self.rgb)
        self.assertIsNotNone(found)
        self.assertEqual(found.keys(), merchant_layout.STACKED_NAMES)
        for key in (*self.boxes, CLOSE):
            with self.subTest(key=key):
                damaged = self.rgb.copy()
                clear(damaged, found[key])
                self.assertIsNone(merchant_layout.locate(damaged))
        self.assertIsNone(merchant_layout.locate(np.vstack([self.rgb, self.rgb])))

    def test_hover_over_close_can_touch_the_corner_but_cannot_authorize_a_purchase(self):
        found = merchant_layout.locate(self.rgb)
        panel = points.Panel(self.window, self.rgb, found)
        model = self.rgb.copy()
        l, t, r, b = found[DETAIL]
        # A white hand extends into the top-right join and its dark edge
        # covers the right corner of the detail frame. The X stays visible.
        model[t-4:t-2, r+3:r+12] = 245
        model[t:t+10, r-9:r] = 25
        self.assertIsNone(merchant_layout.locate(model))
        without_hand = model.copy()
        x, _, _, bottom = found[CLOSE]
        model[bottom-7:bottom+13, x-2:x+2] = 255
        model[bottom+2:bottom+10, x-7:x+8] = 255
        with (patch.object(points, "_capture") as capture, patch.object(game, "roblox_window", return_value=self.window),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game, "take_foreground", return_value=self.window),
              patch.object(game, "move_to"), patch.object(game, "unobstructed", return_value=True),
              patch.object(inventory, "_require_clear_receipt"),
              patch.object(game.desktop, "click_at", return_value=True) as send):
            for key, damage, expected in ((CLOSE, None, True), (PURCHASE, None, False), (MAX, None, False),
                                          (CLOSE, CLOSE, False), (CLOSE, MAX, False), (CLOSE, ROW, False),
                                          (CLOSE, CARDS[1], False), (CLOSE, DETAIL, False)):
                with self.subTest(key=key, damage=damage):
                    capture.return_value = model.copy()
                    if damage:
                        clear(capture.return_value, found[damage])
                    send.reset_mock()
                    self.assertEqual(inventory._shop_click(panel, key, lambda: False, lambda v: True), expected)
                    self.assertEqual(send.called, expected)
            capture.return_value = model
            send.reset_mock()
            self.assertFalse(inventory._shop_click(panel, CLOSE, lambda: False, lambda v: False))
            send.assert_not_called()
            capture.return_value = without_hand
            self.assertFalse(inventory._shop_click(panel, CLOSE, lambda: False, lambda v: True))
            send.assert_not_called()

    def test_rare_font_needs_a_second_clean_read_with_the_exact_tier(self):
        title = np.zeros((19, 227, 3), np.uint8)
        title[3:16, :162] = title[3:16, 182:] = 220
        title[:, 170:173] = 220
        with patch.object(merchant_offer, "_line", return_value=title):
            for confirm, expected in (("rare", "lucky potion xl"), ("rore", ""), ("epic", ""), ("", "")):
                with patch.object(merchant_offer, "_word", side_effect=["rore", confirm, "lucky potion xl"]):
                    self.assertEqual(merchant_offer.selected(self.panel), expected)

    def test_gear_name_needs_confirmation_without_changing_grade(self):
        tile = np.full((14, 76, 3), 200, np.uint8)
        with patch.object(merchant_offer, "_line", return_value=tile):
            for confirmation, expected in ((["gear a", "gear a"], "gear a"),
                                           (["gear a", "gear b"], ""), (["gear b", "gear b"], "")):
                with patch.object(merchant_offer, "_word", side_effect=["geor a", *confirmation]):
                    self.assertEqual(merchant_offer.card(self.panel, CARDS[1]), expected)

    def test_stacked_bounds_do_not_depend_on_the_client_origin(self):
        for amount in ("1", "25", "100", "250", "999"):
            with self.subTest(amount=amount):
                rgb, fields = stacked(amount, client=(1416, 964), shift=(-291, 29))
                found = merchant_layout.locate(rgb)
                self.assertIsNotNone(found)
                self.assertEqual({key: found[key] for key in fields}, fields)

    def test_hover_keeps_a_real_stock_change_from_authorizing_max(self):
        order = Order("Lucky Potion", 1, 1, set_to_max=True)
        with (patch.object(inventory.points, "merchant_panel", return_value=self.panel),
              patch.object(merchant_offer, "name", return_value="Jester"),
              patch.object(merchant_offer, "max_label", return_value=True),
              patch.object(merchant_offer, "selected", return_value="lucky potion"),
              patch.object(merchant_offer, "cost", return_value=1),
              patch.object(merchant_offer, "amount", return_value=1),
              patch.object(merchant_offer, "stock", side_effect=[35, 35, 30, 30]),
              patch.object(inventory, "_shop_reply", return_value=[]),
              patch.object(game, "take_foreground", return_value=self.window),
              patch.object(game, "move_to") as move, patch.object(game.desktop, "click_at") as click):
            self.assertEqual(inventory._buy_one("Jester", order, 35, lambda: False), 0)
            move.assert_called_once()
            click.assert_not_called()

    def test_stock_budget_and_complete_amount_must_agree(self):
        with (patch.object(merchant_offer, "name", return_value="Jester"),
              patch.object(merchant_offer, "max_label", return_value=True),
              patch.object(merchant_offer, "selected", return_value="lucky potion"),
              patch.object(merchant_offer, "cost", return_value=35),
              patch.object(merchant_offer, "amount", return_value=35),
              patch.object(merchant_offer, "stock") as read,
              patch.object(inventory, "_shop_click") as click):
            for stock in (None, 0, 1, 34, 36, 35):
                with self.subTest(stock=stock):
                    read.return_value = stock
                    val = inventory.quote("Lucky Potion", "Jester", self.panel, quantity=35)
                    self.assertEqual(val, 35 if stock == 35 else None)
                    self.assertIsNone(inventory.quote("Lucky Potion", "Mari", self.panel, quantity=35))
            self.assertIsNone(inventory._max_quote(self.panel, "Jester", "Lucky Potion", 1, 34, lambda: False))
            click.assert_not_called()

    def test_shop_cost_is_not_the_bonus_in_the_description(self):
        # The description can contain time, luck, roll counts and percentages.
        # Only the full purchase button with the correct currency may price it.
        self.assertIsNone(merchant_offer.cost(self.panel, "Mari"))
        clear(self.rgb, self.boxes[PURCHASE], 3)
        self.assertIsNone(merchant_offer.cost(self.panel, "Jester"))

    def test_points_receipt_requires_stacked_jester_and_the_confirmed_total(self):
        order = Order("Lucky Potion", 1, 1000)
        for shop, stacked_shop, receipt, valid in (
                ("Jester", True, "you purchased lucky potion for 1,000 points!", True),
                ("Jester", False, "you purchased lucky potion for 1,000 points!", False),
                ("Mari", True, "you purchased lucky potion for 1,000 points!", False),
                ("Jester", True, "purchased lucky potion for 1,001 points", False),
                ("Jester", True, "purchased lucky potion for 1000 fish points", False),
                ("Jester", True, "purchased lucky potion for 1000 points + 1", False),
                ("Jester", True, "purchased lucky potion xl for 1000 points", False),
                ("Jester", True, "purchased x2 lucky potion for 1000 points", False)):
            with (self.subTest(shop=shop, stacked=stacked_shop, receipt=receipt),
                  patch.object(points, "merchant_panel", return_value=self.panel),
                  patch.object(merchant_offer, "stacked", return_value=stacked_shop),
                  patch.object(inventory, "quote", return_value=1000),
                  patch.object(inventory, "_shop_reply", side_effect=[[], [receipt]]),
                  patch.object(inventory, "_shop_click", return_value=True) as pay,
                  patch.object(inventory, "wait", side_effect=lambda check, *a, **k: check())):
                if valid:
                    self.assertEqual(inventory._buy_one(shop, order, 1000, lambda: False), 1000)
                else:
                    with self.assertRaises(game.DialogError):
                        inventory._buy_one(shop, order, 1000, lambda: False)
                pay.assert_called_once()
        self.assertIsNone(inventory.price(["1000 points"], "Jester"))

    def test_seller_must_be_confirmed_by_both_words_on_ambiguous_header(self):
        boxes = merchant_layout.locate(self.rgb)
        panel = points.Panel(self.window, self.rgb, boxes)
        title = np.zeros((15, 106, 3), np.uint8)
        title[:12, :54] = title[:, 61:] = (232, 175, 140)
        with patch.object(merchant_offer, "_line", return_value=title):
            for first, last, expected in (("Mari’s", "Shop", "Mari"), ("Mori's", "Shop", None),
                                          ("Mari's", "Stock", None), ("Jester's", "Shop", None)):
                with (self.subTest(first=first, last=last),
                      patch.object(merchant_offer.ocr, "read_word",
                                   side_effect=["Mori's Shop", first, last]) as read):
                    self.assertEqual(merchant_offer.name(panel), expected)
                    for call in read.call_args_list[1:]:
                        tile = call.args[0]
                        self.assertTrue(np.all(tile[:, :, 0] == tile[:, :, 2]))
            # A third word cannot be discarded to make a valid header.
            title[:, 80:88] = 0
            with patch.object(merchant_offer.ocr, "read_word", side_effect=["Mori's Shop"]):
                self.assertIsNone(merchant_offer.name(panel))

    def test_ambiguous_purchase_label_needs_an_exact_second_read(self):
        line = np.zeros((15, 145, 3), np.uint8)
        line[:, :105] = line[:, 114:] = 240
        for word, expected in (("purchase", "purchase for"), ("purchose", ""), ("sell", "")):
            with (self.subTest(word=word),
                  patch.object(merchant_offer.ocr, "read_word", side_effect=["Purchose for", word, "for"])):
                self.assertEqual(merchant_offer._label(line, 1), expected)

    def test_faint_parenthesis_edge_needs_a_continuous_bend(self):
        arc = np.zeros((33, 11, 3), np.uint8)
        for y in range(33):
            start = round(6*((y-16)/16)**2)
            arc[y, start:start+3] = 119 if y == 0 else 228
        self.assertTrue(merchant_offer._parenthesis(arc))
        self.assertFalse(merchant_offer._parenthesis(arc[:, ::-1]))
        arc[17] = 0
        self.assertFalse(merchant_offer._parenthesis(arc))

    def test_ambiguous_rank_needs_two_exact_reads_and_never_a_guessed_tier(self):
        tile = np.zeros((16, 180, 3), np.uint8)
        with patch.object(merchant_offer, "_line", return_value=tile):
            for replies, expected in ((["strange potion i", "stronge potion i"], "strange potion i"),
                                      (["strange potion ii", "strange potion i"], ""),
                                      (["strange potion !", "strange potion i"], "")):
                with self.subTest(replies=replies), patch.object(
                        merchant_offer, "_word", side_effect=["stronge potion !", *replies]):
                    self.assertEqual(merchant_offer.card(self.panel, CARDS[0]), expected)

    def test_second_read_removes_dim_background_without_altering_original_label(self):
        line = np.full((15, 145, 3), (33, 54, 65), np.uint8)
        line[:, :105] = line[:, 114:] = (240, 178, 160)
        line[5:10, 4:8] = (33, 54, 65)
        original = line.copy()
        with patch.object(merchant_offer, "_word", side_effect=["purchose for", "purchase", "for"]) as read:
            self.assertEqual(merchant_offer._label(line, 1), "purchase for")
            second = read.call_args_list[1].args[0]
            self.assertFalse(second[5:10, 4:8].any())
            self.assertTrue((second[0] > 200).all())
        np.testing.assert_array_equal(line, original)

    def test_card_top_edge_glow_does_not_hide_or_replace_the_text(self):
        tile = self.panel.crop(CARDS[0])
        tile[:8, 92:102] = 242
        self.assertEqual(merchant_offer.card(self.panel, CARDS[0]), "lucky potion")
        tile[9:] = 0
        self.assertEqual(merchant_offer.card(self.panel, CARDS[0]), "")

    def test_title_split_keeps_the_tier_even_when_ocr_omits_the_bar(self):
        # Rarity, tier I and the taller vertical separator can touch one
        # another in whole-line OCR. Only a single full bar separates them.
        title = np.zeros((21, 343, 3), np.uint8)
        title[3:18, :173] = title[3:18, 183:187] = 220
        title[:, 197:200] = title[3:18, 210:] = 220

        def recognize(tile, *_args):
            return {187: "strange potion i", 133: "uncommon"}.get(
                tile.shape[1], "strange potion iuncommon")

        with (patch.object(merchant_offer, "_line", return_value=title),
              patch.object(merchant_offer, "_word", side_effect=recognize)):
            self.assertEqual(merchant_offer.selected(self.panel), "strange potion i")
            title[:, 183:187] = 220
            self.assertEqual(merchant_offer.selected(self.panel), "")
            title[:, 183:200] = 0
            self.assertEqual(merchant_offer.selected(self.panel), "")

    def test_numeric_ocr_cannot_drop_a_digit_or_include_a_clipped_one(self):
        digits = np.zeros((16, 29, 3), np.uint8)
        for start in (0, 10, 20):
            digits[:, start:start+9] = 230
        with patch.object(merchant_offer, "_word") as text:
            text.return_value = "99"
            self.assertIsNone(merchant_offer._integer(digits))
            text.return_value = "999"
            self.assertEqual(merchant_offer._integer(digits), 999)
            digits[:9, :9] = 0
            self.assertIsNone(merchant_offer._integer(digits))
