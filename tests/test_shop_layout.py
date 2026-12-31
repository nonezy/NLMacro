"""Geometry checks independent of a running game or stored captures."""

import unittest

from shop_layout import bounds


class TestShopLayout(unittest.TestCase):
    def assert_region(self, key, size, observed, tolerance=2):
        actual = bounds(key, *size)
        self.assertIsNotNone(actual)
        self.assertLessEqual(max(abs(x - y) for x, y in zip(actual, observed)), tolerance)

    def test_tab_and_button_edges(self):
        for size, buy, sell, sell_all in (
            ((3440, 1440), (1350, 394, 1998, 432), (2009, 394, 2658, 432), (1071, 1045, 1319, 1100)),
            ((3424, 1424), (1344, 390, 1989, 427), (2000, 390, 2644, 427), (1066, 1033, 1313, 1088)),
            ((1920, 1052), (753, 287, 1116, 316), (1121, 287, 1484, 316), (597, 763, 737, 804)),
        ):
            with self.subTest(size=size):
                self.assert_region("fishingShopBuyTab", size, buy)
                self.assert_region("fishingShopSellTab", size, sell)
                self.assert_region("fishingShopSellAllButton", size, sell_all)

    def test_first_card_is_square(self):
        key = "fishingShopSellItem[1,1]"
        self.assert_region(key, (3440, 1440), (1373, 464, 1598, 689))
        self.assert_region(key, (3424, 1424), (1367, 459, 1591, 683))
        self.assert_region(key, (1920, 1052), (766, 336, 891, 461))
        for size in ((1600, 900), (1808, 1018), (1920, 1080), (2560, 1440), (2560, 1080)):
            with self.subTest(size=size):
                x, y, right, bottom = bounds(key, *size)
                self.assertEqual(right - x, bottom - y)
                self.assertGreater(y, bounds("fishingShopBuyTab", *size)[3])
                self.assertLess(right, bounds("fishingShopBuyTab", *size)[2])

    def test_price_avoids_name_and_actions(self):
        for size in ((1808, 1018), (1920, 1052), (3440, 1440), (3424, 1424)):
            with self.subTest(size=size):
                product = bounds("fishingShopBuyProductName", *size)
                price = bounds("sellsFor", *size)
                button = bounds("fishingShopSellAllButton", *size)
                self.assertGreater(price[1], product[3])
                self.assertLessEqual(price[3], button[1])
                self.assertLess(price[2], button[0])

    def test_unobserved_layouts_defer_to_caller(self):
        for size in ((0, 900), (1600, 0), (1714, 1428), (640, 360), (5120, 1440), (None, 720)):
            self.assertIsNone(bounds("fishingShopSellTab", *size))
        for name in ("BuyConfirmButton", "BuyItem[1,1]", "SellConfirmSellButton",
                     "BuyPurchaseButton", "SellItem[1,2]", "Unknown"):
            self.assertIsNone(bounds("fishingShop" + name, 3440, 1440))
        self.assert_region("fishingShopCloseButton", (3440, 1440), (2597, 328, 2653, 384))

    def test_close_covers_the_measured_laptop_crosses(self):
        for size, x, y in (((1920, 1052), 1459, 259), ((1920, 1080), 1459, 267),
                           ((1808, 1018), 1373, 251), ((1840, 1035), 1397, 255)):
            with self.subTest(size=size):
                l, t, r, b = bounds("fishingShopCloseButton", *size)
                self.assertAlmostEqual((l+r)/2, x, delta=2)
                self.assertAlmostEqual((t+b)/2, y, delta=2)
                self.assertEqual(r-l, b-t)


if __name__ == "__main__":
    unittest.main()
