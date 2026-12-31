"""Synthetic crops. The separate replay exercises OCR on real Inventory text."""

import unittest
from unittest.mock import patch

import numpy as np

from inventory_signals import has_box, items_tab, use_lit


def brackets(rgb, inset, length, colour, count=4):
    for corner in (rgb, rgb[::-1], rgb[:, ::-1], rgb[::-1, ::-1])[:count]:
        mark = corner[inset:inset + length, inset:inset + length]
        mark[:2] = colour
        mark[:, :2] = colour


def button(level=245):
    rgb = np.full((32, 108, 3), 12, dtype=np.uint8)
    brackets(rgb, 1, 10, 248)
    # Three separate strokes stand in for the labelled word. Mock only
    # the OCR result so the brightness and border tests still use pixels.
    for x in (37, 52, 65):
        rgb[13:23, x:x + 3] = level
    return rgb


class InventorySignals(unittest.TestCase):
    def test_controller_and_coloured_potions(self):
        for colour in ((250, 250, 250), (200, 140, 65), (91, 76, 168), (64, 106, 175)):
            for pitch in (68, 101, 152):
                with self.subTest(colour=colour, pitch=pitch):
                    rgb = np.zeros((pitch * 2, pitch * 2, 3), np.uint8)
                    brackets(rgb, round(.58 * pitch), round(.11 * pitch), colour)
                    self.assertTrue(has_box((pitch, pitch), rgb, float(pitch)))

    def test_card_needs_three_visible_brackets(self):
        rgb = np.zeros((100, 100, 3), dtype=np.uint8)
        brackets(rgb, 7, 11, 250, count=2)
        self.assertFalse(has_box((50, 50), rgb, 100))
        brackets(rgb, 7, 11, 250, count=3)
        self.assertTrue(has_box((50, 50), rgb, 100))
        self.assertFalse(has_box((42, 50), rgb, 100))

    def test_background_and_solid_blocks_are_not_card_corners(self):
        for level in (0, 60, 220):
            rgb = np.full((100, 100, 3), level, np.uint8)
            self.assertFalse(has_box((50, 50), rgb, 100))
        rgb.fill(0)
        rgb[35:60, 27:74] = 230
        for y in (5, 85):
            for x in (5, 85):
                rgb[y:y + 10, x:x + 10] = 248
        self.assertFalse(has_box((50, 50), rgb, 100))

    @patch("ocr.read_word", return_value="Use")
    def test_dim_and_live_words_with_white_corners(self, _read):
        self.assertTrue(items_tab(button(88)))
        self.assertFalse(use_lit(button(88)))
        self.assertTrue(use_lit(button()))
        rgb = button(88)
        rgb[8:21, 28:41] = 255
        self.assertFalse(use_lit(rgb))
        rgb[12:22, 52:57] = 255
        self.assertFalse(use_lit(rgb))
        self.assertFalse(use_lit(button((255, 240, 40))))

    @patch("ocr.read_word")
    def test_button_requires_exact_use_and_visible_frame(self, read):
        self.assertFalse(items_tab(np.full((32, 108, 3), 245, np.uint8)))
        read.assert_not_called()
        for other in ("1", "Jse", "Reuse", "Use 1", "Equip", ""):
            read.return_value = other
            self.assertFalse(items_tab(button()))
            self.assertFalse(use_lit(button()))
        read.side_effect = ("Jse", " Use ")
        self.assertTrue(items_tab(button()))
        self.assertNotEqual(read.call_args_list[-1].args[0].shape,
                            read.call_args_list[-2].args[0].shape)

    @patch("ocr.read_word")
    def test_dim_use_over_translucent_world_text(self, read):
        # A nearby Offer label can show through the empty inventory.
        dim = button(88)
        dim[12:22, 30:32] = 18

        def read_layer(rgb):
            return "Use" if rgb.max() == 255 and rgb.min() == 0 else "ouse"

        read.side_effect = read_layer
        self.assertTrue(items_tab(dim))
        self.assertFalse(use_lit(dim))
        # Never apply this recovery to a bright, ambiguous action.
        self.assertFalse(items_tab(button()))
        # Neither an empty background nor a partial word proves the tab.
        read.reset_mock()
        self.assertFalse(items_tab(button(18)))
        self.assertEqual(read.call_count, 2)
        read.side_effect = None
        read.return_value = "ouse"
        self.assertFalse(items_tab(dim))
        self.assertFalse(use_lit(dim))

    def test_missing_data_or_invalid_measurement(self):
        for rgb in (None, [], np.empty((0, 3), np.uint8), np.empty((32, 108, 4), np.uint8),
                    np.empty((32, 108, 3), float), np.empty((3, 10, 3), np.uint8)):
            self.assertFalse(has_box((50, 50), rgb, 100))
            self.assertFalse(items_tab(rgb))
            self.assertFalse(use_lit(rgb))
        card = np.zeros((100, 100, 3), np.uint8)
        brackets(card, 7, 11, 240)
        for centre, pitch in ((None, 100), ((50, 50), 0), ((50, 50), float("nan")),
                              ((50, 50), None), ((50, float("inf")), 100)):
            self.assertFalse(has_box(centre, card, pitch))


if __name__ == "__main__":
    unittest.main()
