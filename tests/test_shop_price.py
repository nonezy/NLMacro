"""Generated crops exercise price validation independently of OCR assets."""

from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

import shop_price


def price_row(digits="0"):
    row = np.zeros((32, 248, 3), dtype=np.uint8)
    # No real text or screen pixels. OCR outputs are supplied in each test.
    row[14:25, 17:83:2] = 230
    cv2.circle(row, (118, 18), 9, (60, 170, 205), 2)
    for i, char in enumerate(digits):
        x = 140 + i * 11
        if char == "0":
            row[15:25, x:x + 9] = 230
            row[16:24, x + 3:x + 6] = 0
        elif char == ",":
            row[23:26, x:x + 2] = 230
        else:
            row[15:25, x:x + 8] = 230
    return row


class ShopPriceTests(TestCase):
    def read(self, row, *words):
        with patch.object(shop_price.ocr, "read_word", side_effect=words):
            return shop_price.read(row)

    def test_single_zero_has_distinct_evidence(self):
        for recognition in ("0", "□", "口"):
            with self.subTest(recognition=recognition):
                self.assertEqual(self.read(price_row(), "Sells for", recognition), 0)
        for ambiguous in ("", "O", "8", "00", "1.0", "0 FP"):
            self.assertIsNone(self.read(price_row(), "Sells for", ambiguous))

    def test_rejects_erased_or_extra_strokes(self):
        for row in (price_row(), price_row("8")):
            row[15, 144] = 0
            self.assertIsNone(self.read(row, "Sellsfor", "0"))
        eight = price_row()
        eight[19, 140:149] = 250
        self.assertIsNone(self.read(eight, "Sells for", "0"))

    def test_two_consistent_reads_and_correct_digit_count(self):
        for text in ("3", "13", "18", "33", "48", "1,023", "1204"):
            with self.subTest(text=text):
                self.assertEqual(self.read(price_row(text), "Sellsfor", text, text),
                                 int(text.replace(",", "")))
        for first, second in (("18", "13"), ("18", ""), ("8", "8"), ("0", "0"),
                              ("-8", "-8"), ("00", "00"), ("3k", "3k")):
            self.assertIsNone(self.read(price_row("18"), "Sells for", first, second))
        self.assertIsNone(self.read(price_row("1,2"), "Sells for", "1,2", "1,2"))

    def test_missing_leading_digit_and_ocr_failure(self):
        partial = price_row("18")
        partial[:, 140:151] = 0
        self.assertIsNone(self.read(partial, "Sells for", "8", "8"))
        self.assertIsNone(self.read(price_row(), "Sells for", RuntimeError("no OCR")))
        self.assertIsNone(self.read(price_row(), None))

    def test_dim_fringe_between_price_digits_keeps_both_checks(self):
        row = price_row("173")
        # Two adjacent digits share dim edge pixels in the compact font.
        row[15, 159:161] = 145
        row[16, 161] = 136
        self.assertEqual(self.read(row, "Sells for", "173", "173"), 173)
        for first, second in (("173", "178"), ("13", "13"), ("73", "73")):
            with self.subTest(first=first, second=second):
                self.assertIsNone(self.read(row, "Sells for", first, second))
        # A solid link or an extra stroke is ambiguous even if OCR agrees.
        for value, height in ((230, 1), (145, 3)):
            linked = row.copy()
            linked[15:15 + height, 159:162] = value
            self.assertIsNone(self.read(linked, "Sells for", "173", "173"))

    def test_dim_leading_digit_cannot_disappear(self):
        row = price_row("173")
        row[15:25, 140:148] = 155
        row[15, 159:162] = 145
        self.assertIsNone(self.read(row, "Sells for", "73", "73"))

    def test_compact_eight_requires_two_counters_and_two_numeric_reads(self):
        row = price_row("8")
        row[16:19, 142:146] = row[20:24, 142:146] = 0
        self.assertEqual(self.read(row, "Sells for", "B", "8", "8"), 8)
        for pair in (("8", "B"), ("B", "8"), ("8", "6"), ("3", "3")):
            self.assertIsNone(self.read(row, "Sells for", "B", *pair))
        for bad in (price_row("8"), price_row("0"), price_row("18")):
            self.assertIsNone(self.read(bad, "Sells for", "B", "8", "8"))
        row[17, 140:143] = 0
        self.assertIsNone(self.read(row, "Sells for", "B", "8", "8"))

    def test_compact_shop_rounds_only_the_caption_margin(self):
        row = np.zeros((23, 131, 3), dtype=np.uint8)
        row[9:17, 3:51] = 230
        cv2.circle(row, (64, 12), 6, (60, 170, 205), 2)
        row[9:17, 78:84] = row[9:17, 85:91] = 230
        self.assertEqual(self.read(row, "Sells for", "29", "29"), 29)
        clipped = row.copy()
        clipped[9:17, 78:84] = 0
        self.assertIsNone(self.read(clipped, "Sells for", "9", "9"))
        row[9:17, 51] = 230
        self.assertIsNone(self.read(row, "Sells for", "29", "29"))

    def test_small_double_digits_require_two_padded_matching_reads(self):
        row = np.zeros((23, 131, 3), dtype=np.uint8)
        row[9:17, 3:51] = 230
        cv2.circle(row, (64, 12), 6, (60, 170, 205), 2)
        row[9:17, 78:84] = row[9:17, 85:91] = 230

        def compact(image):
            if image.shape[1] > 4 * image.shape[0]:
                return "Sells for"
            # At 8 px the last 3 looks like 9 with a one-pixel margin.
            return "29" if image.shape[0] == 40 else "23"

        with patch.object(shop_price.ocr, "read_word", side_effect=compact):
            self.assertEqual(shop_price.read(row), 23)
        self.assertIsNone(self.read(row, "Sells for", "29", "23"))
        self.assertIsNone(self.read(row, "Sells for", "23", ""))

    def test_caption_emblem_and_uncropped_number_are_required(self):
        row = price_row()
        self.assertIsNone(self.read(row, "Buys for", "0"))
        for left, right in ((10, 90), (104, 132), (136, 155)):
            broken = row.copy()
            broken[:, left:right] = 0
            self.assertIsNone(self.read(broken, "Sells for", "0"))
        dirty = row.copy()
        dirty[8:21, 179:190] = 230
        self.assertIsNone(self.read(dirty, "Sells for", "0"))
        self.assertIsNone(self.read(row[:, :, ::-1], "Sells for", "0"))
        self.assertIsNone(self.read(row[:, :149], "Sells for", "0"))

    def test_empty_and_malformed_inputs(self):
        row = price_row()
        for bad in (None, row[:0], row[:, :0], row[:, :, 0], row.astype(float),
                    np.zeros_like(row), np.full_like(row, 255)):
            self.assertIsNone(self.read(bad))


if __name__ == "__main__":
    import unittest
    unittest.main()
