"""Tests for independently measured confirmation geometry."""

import unittest

import numpy as np

from shop_confirmation_layout import bounds, button_text, locate


SELL = "fishingShopSellConfirmSellButton"
CLIENT = (1808, 1018)


class TestShopConfirmationLayout(unittest.TestCase):
    def test_sell_button_projects_onto_both_atlas_examples(self):
        # SalePrompt and SaleSecond use this same 558 x 299 ROI.
        x1, y1, x2, y2 = bounds(SELL, *CLIENT)

        def project(rect):
            return tuple(round((value / side - offset) * pixels / extent)
                         for value, side, offset, pixels, extent in zip(
                             rect, CLIENT * 2, (.342, .358) * 2,
                             (558, 299) * 2, (.310, .295) * 2))

        self.assertEqual(project((x1, y1, x2, y2)), (2, 192, 269, 250))

        # fishing.sell_confirmation derives the title and Cancel from Sell.
        middle = CLIENT[0] // 2
        w, h = x2 - x1, y2 - y1
        title = project((middle - round(1.7*h), y1 - round(2.94*h),
                         middle + round(1.7*h), y1 - round(2.3*h)))
        cancel = project((2 * middle - x2, y1, 2 * middle - x1, y2))
        for area, ink in ((title, (203, 32, 366, 50)), (cancel, (381, 211, 487, 233))):
            self.assertLess(area[0], ink[0])
            self.assertLess(area[1], ink[1])
            self.assertGreater(area[2], ink[2])
            self.assertGreater(area[3], ink[3])

    def test_unmeasured_sizes_and_other_controls_are_unsupported(self):
        for size in ((1808, 1017), (1809, 1018), (1920, 1052), (3424, 1424), (3440, 1440)):
            self.assertIsNone(bounds(SELL, *size))
        for key in ("fishingShopSellAllButton", "fishingShopSellConfirmCancelButton", None):
            self.assertIsNone(bounds(key, *CLIENT))

    def test_unplaced_purchase_crop_does_not_authorize_coordinates(self):
        for suffix in ("AmountBox", "AmountLabel", "Button", "CloseButton", "Header"):
            name = "fishingShopBuyConfirm" + suffix
            for size in (CLIENT, (445, 249), (1920, 1080), (3440, 1440)):
                self.assertIsNone(bounds(name, *size))


def _frame(width=1920, height=1080, stretch=1., hover=0):
    """Draw geometric strokes, not game artwork or recorded text."""
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    cx, cy = width // 2, height // 2
    border = round(317 * stretch)
    rgb[cy + 26, cx-border:cx+border] = 220
    rgb[cy-118:cy-99, cx-87:cx+88:3] = 245
    for side, colour, word in ((-1, (80, 225, 75), 60), (1, (245, 76, 80), 110)):
        center = cx + side * round(160 * stretch)
        radius = round(143 * stretch) + hover
        left, right = center - radius, center + radius
        top, bottom = cy + 51, cy + 113 + hover
        for x in (left, right - 14):
            for y in (top, bottom - 14):
                xx = x if x == left else x + 11
                yy = y if y == top else y + 11
                rgb[y:y+14, xx:xx+3] = colour
                rgb[yy:yy+3, x:x+14] = colour
        rgb[cy+73:cy+95, center-word//2:center+word//2:2] = colour
    return rgb


class TestSalePrompt(unittest.TestCase):
    def test_cancel_keeps_antialiasing_but_discards_the_dim_shop(self):
        tile = np.full((39, 140, 3), 36, dtype=np.uint8)
        tile[9:30, 18:123:2] = (242, 70, 80)
        tile[9:30, 19:122:2] = (150, 70, 80)
        tile[4:35, 3:8] = (110, 97, 90)
        word = button_text(tile, sell=False)
        self.assertEqual(word.shape, (29, 115, 3))
        self.assertTrue(0 < word[5, 6, 0] < word[5, 5, 0])
        self.assertTrue(np.all(word[:, :, 0] == word[:, :, 1]))
        self.assertIsNone(button_text(tile, sell=True))

    def test_dim_fish_names_behind_actions_are_not_part_of_the_caption(self):
        tile = np.full((31, 112, 3), 27, dtype=np.uint8)
        tile[4:25, 3:98:2] = 89
        tile[8:25, 33:78:2] = (95, 250, 84)
        self.assertIsNone(button_text(tile, sell=False))
        clean = button_text(tile, sell=True)
        self.assertEqual(clean.shape, (25, 55, 3))
        self.assertEqual(np.count_nonzero(clean[:, :, 0]), 17 * 23)

    def test_coloured_bottom_rules_do_not_count_as_letters(self):
        frame = _frame()
        clear = locate(frame)
        self.assertIsNotNone(clear)
        frame[652, 657:943] = (80, 225, 75)
        frame[652, 977:1263] = (245, 76, 80)
        self.assertEqual(locate(frame), clear)
        frame[609:639, 700:900] = 0
        self.assertIsNone(locate(frame))

    def test_dim_caption_and_underlying_fish_names(self):
        frame = _frame()
        frame[415:420, 863:916] = 161
        self.assertIsNotNone(locate(frame))
        frame[420:445] = np.minimum(frame[420:445], 177)
        self.assertIsNone(locate(frame))

    def test_hover_keeps_same_target(self):
        for hover in (0, 1, 2):
            box = locate(_frame(hover=hover))
            self.assertIsNotNone(box)
            l, t, r, b = box
            self.assertEqual((l + (r-l)//5, (t+b)//2), (714, 622))

    def test_hover_can_paint_one_outer_column_before_its_opposite(self):
        baseline = locate(_frame())
        for column in (655, 944, 975, 1264):
            with self.subTest(column=column):
                frame = _frame(hover=2)
                frame[591:655, column] = 0
                left, top, right, bottom = locate(frame)
                self.assertEqual((left, right), baseline[::2])
                self.assertEqual((left + (right-left)//5, (top+bottom)//2), (714, 622))

    def test_one_button_really_moving_does_not_authorize_confirmation(self):
        for area in (slice(640, 960), slice(960, 1280)):
            for axis in (0, 1):
                frame = _frame()
                frame[586:660, area] = np.roll(frame[586:660, area], 2, axis=axis)
                self.assertIsNone(locate(frame))

    def test_only_hovered_button_expands_on_an_odd_pixel_boundary(self):
        baseline = _frame()
        for area, edge in ((slice(640, 960), 943), (slice(960, 1280), 1263)):
            frame = baseline.copy()
            frame[586:660, area] = _frame(hover=3)[586:660, area]
            frame[591:656, edge+1:edge+3] = 0
            self.assertEqual(locate(frame), locate(baseline))

    def test_button_width_comes_from_visible_frame(self):
        regular = locate(_frame(3440, 1440))
        stretched = locate(_frame(3440, 1440, stretch=1.35))
        self.assertIsNotNone(regular)
        self.assertIsNotNone(stretched)
        self.assertAlmostEqual((regular[0] + regular[2]) / 2, 1560, delta=1)
        self.assertAlmostEqual((stretched[0] + stretched[2]) / 2, 1504, delta=1)
        self.assertEqual(regular[1::2], stretched[1::2])
        self.assertIsNone(bounds(SELL, 3440, 1440))

    def test_rejects_occlusion_and_missing_evidence(self):
        frame = _frame()
        for region in [(slice(420, 444), slice(None)),  # header
                       (slice(560, 570), slice(None)),  # separator
                       (slice(565, 567), slice(959, 961)),  # cursor over its centre
                       (slice(589, 655), slice(960, None)),  # cancel
                       (slice(609, 639), slice(700, 900)),  # sell
                       (slice(590, 607), slice(655, 675))]:  # one corner
            partial = frame.copy()
            partial[region] = 0
            self.assertIsNone(locate(partial))
        self.assertIsNone(locate(frame // 2))
        self.assertIsNone(locate(frame[:, ::-1]))

    def test_invalid_inputs(self):
        frame = _frame()
        for bad in (None, frame[:0], frame[:10], frame[:, :, 0], frame.astype(np.float32)):
            self.assertIsNone(locate(bad))


if __name__ == "__main__":
    unittest.main()
