"""Public API tests with generated geometry. Real crops stay outside the tree."""

import unittest

import cv2
import numpy as np

from panel_anchors import locate


SELL = "fishingShopSellTab"
ITEMS = "inventoryItemsTab"
REGULAR = "auraStorageAuraRegularTab"
ICON = "mainInterfaceInventory"


def tab(widths, color):
    image = np.zeros((120, 600, 3), np.uint8)
    cv2.rectangle(image, (50, 40), (549, 79), (90, 90, 90))
    for x in (50, 542):
        for y in (41, 78):
            image[y, x:x + 8] = 220
    left = (600 - sum(widths) - 3 * (len(widths) - 1)) // 2
    for w in widths:
        image[54:66, left:left + w] = color
        left += 3 + w
    return image


def icon():
    image = np.zeros((160, 160, 3), np.uint8)
    for x in (40, 117):
        for y in (40, 117):
            image[y:y + 3, 40:59] = image[y:y + 3, 101:120] = 255
            image[40:59, x:x + 3] = image[101:120, x:x + 3] = 255
    image[54:58, 57:89] = 255
    image[63:96, 56:68] = 255
    cv2.circle(image, (91, 89), 12, (255, 255, 255), -1)
    return image


class TestPanelAnchors(unittest.TestCase):
    def test_tab_labels_and_local_coordinates(self):
        for key, widths, rgb in (
            (SELL, (11, 10, 3, 3), (145, 215, 230)),
            (ITEMS, (3, 8, 12, 21, 11), (220, 220, 220)),
            (REGULAR, (8,) * 16, (190, 185, 225)),
        ):
            with self.subTest(key=key):
                crop = tab(widths, rgb)[10:, 15:]
                result = locate(key, crop, (20, 50, 570, 94))
                self.assertIsNotNone(result)
                x, y, scale, confidence = result
                self.assertEqual((x, y), (285, 50))
                self.assertAlmostEqual(scale, 500 / 550)
                self.assertTrue(.8 < confidence <= 1)
                for other in {SELL, ITEMS, REGULAR} - {key}:
                    self.assertIsNone(locate(other, crop, (35, 30, 535, 70)))

    def test_frame_or_text_alone_is_insufficient(self):
        image = tab((11, 10, 3, 3), (145, 215, 230))
        expected = (50, 40, 550, 80)
        for rows in (slice(40, 43), slice(54, 66), slice(77, 80)):
            partial = image.copy()
            partial[rows] = 0
            self.assertIsNone(locate(SELL, partial, expected))
        self.assertIsNone(locate(SELL, image[:, :, ::-1], expected))

    def test_icon_needs_glyph(self):
        image = icon()
        expected = (44, 49, 114, 119)
        x, y, scale, confidence = locate(ICON, image, expected)
        self.assertAlmostEqual(x, 80, delta=1)
        self.assertAlmostEqual(y, 80, delta=2)
        self.assertAlmostEqual(scale, 80 / 70)
        self.assertTrue(.8 < confidence <= 1)
        for rows in (slice(54, 58), slice(78, 105)):
            incomplete = image.copy()
            incomplete[rows, 52:107] = 0
            self.assertIsNone(locate(ICON, incomplete, expected))

    def test_snow_outside_inventory_does_not_replace_the_glyph(self):
        image = icon()
        image[:, :40] = image[:, 120:] = 190
        expected = (40, 40, 120, 120)
        match = locate(ICON, image, expected)
        self.assertIsNotNone(match)
        self.assertEqual(match[:2], (80, 80))
        image[78:105, 72:107] = 0
        self.assertIsNone(locate(ICON, image, expected))

    def test_inventory_stroke_on_a_dark_background(self):
        image = icon()
        # A midtone bridge merges the top stroke into the book on WINDY.
        # Most pixels outside the button are dark, unlike the snow case.
        image[58:63, 58:61] = 184
        expected = (40, 40, 120, 120)
        match = locate(ICON, image, expected)
        self.assertIsNotNone(match)
        self.assertEqual(match[:2], (80, 80))
        # A real occlusion must still block the click.
        image[58:63, 58:61] = 255
        self.assertIsNone(locate(ICON, image, expected))
        image[58:63, 58:61] = 184
        image[78:105, 72:107] = 0
        self.assertIsNone(locate(ICON, image, expected))

    def test_inventory_over_a_light_beam_needs_the_same_glyph_at_both_levels(self):
        image = icon()
        image[image > 0] = 198
        image[58:63, 58:61] = 172
        expected = (40, 40, 120, 120)
        self.assertIsNotNone(locate(ICON, image, expected))
        image[58:63, 58:61] = 187
        self.assertIsNone(locate(ICON, image, expected))
        image[58:63, 58:61] = 172
        image[78:105, 72:107] = 0
        self.assertIsNone(locate(ICON, image, expected))

    def test_unsupported_crops(self):
        image = icon()
        expected = (40, 40, 120, 120)
        self.assertIsNone(locate("unknown", image, expected))
        for malformed in (None, (), expected[::-1], (0, 0, float("nan"), 42)):
            self.assertIsNone(locate(ICON, image, malformed))
        self.assertIsNone(locate(ICON, image, (-200, 30, -120, 110)))
        for crop in [image[:0], image[:, :, 0], image.astype(float), np.zeros_like(image)]:
            self.assertIsNone(locate(ICON, crop, expected))


if __name__ == "__main__":
    unittest.main()
