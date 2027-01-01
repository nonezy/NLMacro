"""Artificial shop scenes for geometry tests and offline OCR experiments.

The initial single-row arrangement predates the stacked display. See
test_merchant_observed and replay_merchant for the latter.
"""
import unittest

import cv2
import numpy as np
import merchant_layout


CLOSE = "merchantShopCloseButton"
DETAIL = "merchantShopproductDetailPanel"
PURCHASE = "merchantShopPurchaseButton"
AMOUNT = "merchantShopPurchaseAmountBox"
MAX = "merchantShopSetToMaxButton"
ROW = "merchantShopProductListRoot"
CARDS = tuple(f"merchantShopItem[{i}]" for i in range(1, 6))


def fixture(merchant="Mari", *, width=1600, height=900, scale=1., offset=(0, 0),
            product="Lucky Potion", price=None, amount="1", boxed=True, brackets=False, stock=None):
    """Return a synthetic RGB frame and expected client-relative exclusive boxes."""
    rgb = np.full((height, width, 3), (29, 48, 36), np.uint8)
    boxes = {}
    left = (width - round(960 * scale)) // 2 + offset[0]
    top = (height - round(450 * scale)) // 2 + offset[1]
    white = (246, 248, 249)
    border = (190, 211, 240)

    def xy(x, y):
        return left + round(x * scale), top + round(y * scale)

    def label(text, x, y, size):
        font = cv2.FONT_HERSHEY_SIMPLEX
        weight = max(1, round(2 * scale))
        (w, h), _ = cv2.getTextSize(text, font, size * scale, weight)
        cx, cy = xy(x, y)
        cv2.putText(rgb, text, (cx - w // 2, cy + h // 2), font,
                    size * scale, white, weight, cv2.LINE_AA)

    def frame(key, x, y, w, h):
        l, t = xy(x, y)
        r, b = xy(x+w, y+h)
        if key:
            boxes[key] = (l, t, r, b)
        if key == CLOSE and not boxed:
            return
        patch = rgb[t:b, l:r]
        patch[:] = (17, 22, 32)
        thickness = max(1, round(2 * scale))
        arm = round(min(17, h*.32, w*.32) * scale)
        for corner in (patch, patch[::-1], patch[:, ::-1], patch[::-1, ::-1]):
            corner[:thickness, :arm if brackets else None] = border
            corner[:arm if brackets else None, :thickness] = border

    rgb[top-8:xy(0, 450)[1], left-8:xy(960, 0)[0]+8] = (15, 15, 20)
    label(merchant, 480, 26, 1.05)
    frame(CLOSE, 918, 5, 42, 42)
    for y1, y2 in ((15, 37), (37, 15)):
        cv2.line(rgb, xy(928, y1), xy(950, y2), white, max(1, round(3 * scale)), cv2.LINE_AA)
    frame(None, 0, 56, 345, 222)
    cv2.circle(rgb, xy(172, 168), round(52 * scale), (62, 132, 72), -1)
    frame(DETAIL, 356, 56, 604, 222)
    label(product, 658, 91, .70)
    if stock is not None:
        label("Stock Left: " + stock, 658, 240, .8)
    label(price if price is not None else ("10P" if merchant == "Jester" else "10 Coins"),
          658, 191, .94)
    frame(PURCHASE, 0, 290, 487, 63)
    frame(AMOUNT, 499, 290, 174, 63)
    frame(MAX, 685, 290, 275, 63)
    label("Purchase", 243, 321, .93)
    label(amount, 586, 321, 1.)
    label("Max", 822, 321, .93)
    for i, name in enumerate((product, "Speed Potion", "Potion L", "Potion XL", "Rune")):
        frame(CARDS[i], i * 194, 365, 184, 77)
        label(name, i * 194 + 92, 403, .7)
    boxes[ROW] = (*boxes[CARDS[0]][:2], *boxes[CARDS[-1]][2:])
    return rgb, boxes


def clear(rgb, box, pad=0):
    l, t, r, b = box
    rgb[t+pad:b-pad, l+pad:r-pad] = 0


class MerchantLayout(unittest.TestCase):
    def test_scrollbar_crossing_both_lower_corners_keeps_the_same_targets(self):
        from tests.test_merchant_observed import stacked

        for offset, tip in (((0, 0), 241), ((-153, 32), 163)):
            with self.subTest(offset=offset, tip=tip):
                rgb, fields = stacked(client=(1600, 900), shift=offset)
                expected = merchant_layout.locate(rgb)
                self.assertIsNotNone(expected)
                left, _, right, bottom = fields[ROW]
                # The translucent end of the bracket dims at night.
                rgb[bottom-2:bottom, right-9:right-3] = tip
                rgb[bottom-3, left:right] = (27, 42, 53)
                self.assertEqual(merchant_layout.locate(rgb), expected)

    def test_scrollbar_cannot_replace_missing_corners_or_shop_controls(self):
        from tests.test_merchant_observed import stacked

        rgb, fields = stacked()
        left, _, right, bottom = fields[ROW]
        rgb[bottom-3, left:right] = (27, 42, 53)
        expected = merchant_layout.locate(rgb)
        self.assertIsNotNone(expected)
        for box in ((right-9, bottom-2, right, bottom), (left, bottom-8, left+3, bottom-3),
                    (left, bottom-4, right, bottom-3), (left+60, bottom-3, left+62, bottom-2),
                    *(expected[k] for k in (CLOSE, AMOUNT, MAX, PURCHASE, CARDS[-1]))):
            with self.subTest(box=box):
                damaged = rgb.copy()
                clear(damaged, box)
                self.assertIsNone(merchant_layout.locate(damaged))

    def test_only_a_single_cursor_aligned_with_the_scrollbar_glow_is_accepted(self):
        from tests.test_merchant_observed import stacked

        rgb, fields = stacked(client=(1600, 900), shift=(-127, 23))
        expected = merchant_layout.locate(rgb)
        self.assertIsNotNone(expected)
        left, _, right, bottom = fields[ROW]
        x, y = fields[CARDS[3]][0] + 35, bottom-3
        rgb[y, left:right] = (27, 42, 53)
        rgb[y, x-9:x+10] = (110 - 7 * np.abs(np.arange(-9, 10)))[:, None]
        self.assertIsNone(merchant_layout.locate(rgb))  # only a streak
        for dx, radius in ((0, 1), (5, 3)):
            damaged = rgb.copy()
            cv2.circle(damaged, (x+dx, y+9), radius, (255,)*3, -1)
            self.assertIsNone(merchant_layout.locate(damaged))
        cv2.circle(rgb, (x, y+9), 4, (255,)*3, -1)
        self.assertEqual(merchant_layout.locate(rgb), expected)
        for box in ((left, bottom-2, left+9, bottom), (x+14, y, x+16, y+1),
                    fields[PURCHASE], fields[CARDS[3]]):
            with self.subTest(box=box):
                damaged = rgb.copy()
                clear(damaged, box)
                self.assertIsNone(merchant_layout.locate(damaged))

    def test_batch_amount_is_centred_on_one_line_across_client_sizes(self):
        for shop in ("Mari", "Jester"):
            for size, scale in (((1280, 720), .64), ((1600, 900), 1.), ((3440, 1440), 1.55)):
                for value in ("1", "99", "100", "250", "999", "1250"):
                    with self.subTest(shop=shop, size=size, value=value):
                        rgb, boxes = fixture(shop, width=size[0], height=size[1], scale=scale, amount=value)
                        self.assertEqual(merchant_layout.locate(rgb), boxes)
        for value in ("", "1234567890"):
            self.assertIsNone(merchant_layout.locate(fixture(amount=value)[0]))
        rgb, boxes = fixture(amount="999")
        x, y, r, b = boxes[AMOUNT]
        rgb[y+7:y+11, x+10:r-10] = 250
        self.assertIsNone(merchant_layout.locate(rgb))

    def test_exact_client_boxes(self):
        for who, w, h, scale, shift in (
            ("Mari", 1600, 900, 1., (0, 0)),
            ("Jester", 1280, 720, .64, (-131, 76)),
            ("Mari", 1920, 1080, 1.15, (144, -65)),
            ("Jester", 1714, 1428, .97, (-178, -182)),
            ("Mari", 3440, 1440, 1.55, (550, 234)),
        ):
            for brackets in (False, True):
                with self.subTest(w=w, h=h, brackets=brackets):
                    rgb, expected = fixture(who, width=w, height=h, scale=scale,
                                            offset=shift, brackets=brackets)
                    self.assertIsInstance(merchant_layout.NAMES, frozenset)
                    self.assertEqual(merchant_layout.NAMES, expected.keys())
                    self.assertEqual(len(expected), 11)
                    self.assertEqual(merchant_layout.locate(rgb), expected)

    def test_unboxed_cross_recovered_after_compression(self):
        rgb, expected = fixture("Jester", boxed=False)
        data = cv2.imencode(".jpg", rgb, [cv2.IMWRITE_JPEG_QUALITY, 88])[1]
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        found = merchant_layout.locate(image)
        self.assertIsNotNone(found)
        for key, box in expected.items():
            error = max(abs(a-b) for a, b in zip(box, found[key]))
            self.assertLessEqual(error, 4 if key == CLOSE else 1)

    def test_controls_under_detail_instead_of_full_width(self):
        rgb, expected = fixture()
        l, t, r, b = expected[DETAIL]
        start, top, end, bottom = expected[PURCHASE]
        controls = rgb[top:bottom, start:r].copy()
        rgb[top:bottom, start:r] = 0
        rgb[top:bottom, l:r] = cv2.resize(controls, (r-l, bottom-top),
                                          interpolation=cv2.INTER_NEAREST)
        found = merchant_layout.locate(rgb)
        self.assertIsNotNone(found)
        self.assertEqual(found[PURCHASE][0], l)
        self.assertEqual(found[MAX][-2], r)
        for key in (DETAIL, ROW, CLOSE, *CARDS):
            self.assertEqual(found[key], expected[key])

    def test_each_frame_matters(self):
        rgb, boxes = fixture()
        for key in (PURCHASE, MAX, AMOUNT, DETAIL, CLOSE, *CARDS):
            with self.subTest(key=key):
                damaged = rgb.copy()
                clear(damaged, boxes[key])
                self.assertIsNone(merchant_layout.locate(damaged))
        preview = boxes[ROW][0], boxes[DETAIL][1], boxes[DETAIL][0]-2, boxes[DETAIL][3]
        clear(rgb, preview)
        self.assertIsNone(merchant_layout.locate(rgb))

    def test_blank_labels_and_missing_title(self):
        rgb, boxes = fixture()
        for key in (CLOSE, AMOUNT, MAX, PURCHASE, CARDS[-1], DETAIL):
            with self.subTest(key=key):
                damaged = rgb.copy()
                clear(damaged, boxes[key], 4)
                self.assertIsNone(merchant_layout.locate(damaged))
        clear(rgb, (boxes[ROW][0], boxes[CLOSE][1], boxes[CLOSE][0], boxes[DETAIL][1]))
        self.assertIsNone(merchant_layout.locate(rgb))

    def test_cross_must_be_diagonal_and_unique(self):
        rgb, boxes = fixture()
        l, t, r, b = boxes[CLOSE]
        duplicate = rgb.copy()
        duplicate[t:b, l-55:r-55] = rgb[t:b, l:r]
        self.assertIsNone(merchant_layout.locate(duplicate))
        clear(rgb, boxes[CLOSE], 3)
        cv2.circle(rgb, ((l+r)//2, (t+b)//2), 11, (255, 255, 255), 3)
        self.assertIsNone(merchant_layout.locate(rgb))

    def test_extra_cards_or_displaced_button(self):
        rgb, boxes = fixture()
        l, t, r, b = boxes[CARDS[-1]]
        rgb[t:b, r+10:2*r-l+10] = rgb[t:b, l:r]
        self.assertIsNone(merchant_layout.locate(rgb))
        rgb, boxes = fixture()
        l, t, r, b = boxes[AMOUNT]
        rgb[t-10:b-10, l:r] = rgb[t:b, l:r].copy()
        rgb[b-10:b, l:r] = 0
        self.assertIsNone(merchant_layout.locate(rgb))

    def test_two_panels_rejected_even_when_each_would_match(self):
        first, _ = fixture(width=1280, height=720, scale=.8)
        second, _ = fixture("Jester", width=1280, height=720, scale=.8)
        self.assertIsNotNone(merchant_layout.locate(first))
        self.assertIsNotNone(merchant_layout.locate(second))
        for image in (np.vstack((first, second)), np.hstack((first, second))):
            self.assertIsNone(merchant_layout.locate(image))

    def test_clear_frame_has_no_history_and_invalid_input_fails_closed(self):
        rgb, boxes = fixture()
        self.assertEqual(merchant_layout.locate(rgb), boxes)
        rgb.fill(0)
        cv2.putText(rgb, "Mari has arrived", (160, 300), cv2.FONT_HERSHEY_SIMPLEX,
                    1., (255, 255, 255), 2)
        for image in (rgb, None, [], rgb[:, :, 0], np.zeros((300, 500, 4), np.uint8),
                      rgb.astype(np.float32), rgb[:14], np.full_like(rgb, 255)):
            self.assertIsNone(merchant_layout.locate(image))


if __name__ == "__main__":
    unittest.main()
