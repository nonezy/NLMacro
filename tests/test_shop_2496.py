"""No game capture, OCR assets, real input or desktop calls required."""
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import shop_layout
import shop_price


class ShopPrice2496Tests(unittest.TestCase):
    def row(self):
        row = np.zeros((38, 182, 3), dtype=np.uint8)
        row[17:28, 3:72:2] = 230
        cv2.circle(row, (92, 21), 11, (60, 170, 205), 2)
        row[17:29, 112:118] = row[17:29, 120:130] = 230
        return row

    def read(self, row, *words):
        with patch.object(shop_price.ocr, 'read_word', side_effect=words):
            return shop_price.read(row)

    def test_exact_price_bounds(self):
        self.assertEqual(shop_layout.bounds("sellsFor", 2496, 1664), (577, 1168, 759, 1206))
        self.assertIsNone(shop_layout.bounds("sellsFor", 2496, 1663))

    def test_tall_window_rejects_a_missing_leading_one(self):
        row = self.row()
        self.assertEqual(self.read(row, 'Sells for', '16', '16'), 16)
        self.assertIsNone(self.read(row, 'Sells for', '16', '18'))
        row[17:29, 112:118] = 0
        self.assertIsNone(self.read(row, 'Sells for', '6', '6'))

    def test_tall_window_zero_and_too_tight_caption(self):
        row = self.row()
        row[:, 112:] = 0
        row[17:29, 113:123] = 230
        row[18:28, 116:120] = 0
        self.assertEqual(self.read(row, 'Sells for', '0'), 0)
        row[17:28, 72] = 230
        self.assertIsNone(self.read(row, 'Sells for', '0'))
