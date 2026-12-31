"""Numerical checks against pixel edges measured on separate client captures."""
import unittest

from storage_layout import bounds


ICONS = ("mainInterfaceAuraStorage", "mainInterfaceCollection", "mainInterfaceInventory")
AURAS = tuple("auraStorageAura" + name for name in
              ("RegularTab", "SelectedPreview", "InfoPanel", "EquipButton", "CloseButton"))
ITEMS = tuple("inventory" + name for name in
              ("InvClose", "ItemsTab", "SearchContent", "UseAmount", "UseButton",
               "InvItem[1,1]", "InvItem[1,2]", "InvItem[1,3]"))
CELLS = tuple(f"auraStorageAuraCell[{row},{col}]" for row in (1, 2) for col in range(1, 9))


class StorageLayout(unittest.TestCase):
    def assertEdges(self, key, size, observed, tolerance):
        box = bounds(key, *size)
        self.assertIsNotNone(box, (key, size))
        self.assertLessEqual(max(abs(a-b) for a, b in zip(box, observed)), tolerance,
                             (key, size, box, observed))

    def test_sidebar_client_coordinates(self):
        for size, captures in (
            ((1714, 1428), [(9, 566, 54, 610), (9, 616, 54, 661), (9, 666, 54, 711)]),
            ((3424, 1424), [(9, 436, 97, 523), (9, 529, 97, 616), (9, 622, 97, 709)]),
            ((3440, 1440), [(9, 443, 97, 529), (9, 537, 97, 623), (9, 630, 97, 716)]),
            ((1920, 1052), [(9, 367, 58, 415), (9, 420, 58, 468), (9, 474, 58, 524)]),
        ):
            for key, observed in zip(ICONS, captures):
                self.assertEdges(key, size, observed, 2)

    def test_laptop_inventory_and_storage(self):
        self.assertEdges("inventoryInvItem[1,3]", (1808, 1018), (950, 407, 1033, 491), 2)
        # The atlas crops were scaled for display. Undoing that scale and
        # rounding JPEG edges introduces a few pixels of uncertainty.
        size = (1920, 1052)
        for key, observed in {
            "inventoryInvItem[1,1]": (803, 416, 892, 508),
            "inventoryInvItem[1,2]": (904, 416, 994, 508),
            "inventoryUseAmount": (512, 548, 620, 579),
            "inventoryUseButton": (627, 548, 736, 579),
            "auraStorageAuraRegularTab": (772, 309, 1101, 334),
            "auraStorageAuraEquipButton": (498, 607, 750, 635),
            "auraStorageAuraCell[1,1]": (786, 389, 851, 453),
            "auraStorageAuraCell[1,8]": (1353, 389, 1418, 453),
            "auraStorageAuraCell[2,1]": (786, 471, 851, 536),
        }.items():
            self.assertEdges(key, size, observed, 3)

    def test_other_ultrawide_capture(self):
        size = (3440, 1440)
        for key, observed in {
            "auraStorageAuraRegularTab": (1437, 394, 1932, 432),
            "auraStorageAuraCell[1,1]": (1460, 515, 1556, 611),
            "auraStorageAuraCell[1,7]": (2191, 515, 2287, 611),
            "auraStorageAuraInfoPanel": (1004, 572, 1425, 788),
            "auraStorageAuraEquipButton": (1025, 842, 1404, 883),
        }.items():
            self.assertEdges(key, size, observed, 2)

    def test_supported_client_sizes_keep_all_targets_inside(self):
        for w, h in ((1280, 720), (1600, 900), (1808, 1018), (1920, 1052),
                     (1920, 1080), (2560, 1440), (3424, 1424), (3440, 1440)):
            for key in ICONS + AURAS + ITEMS + CELLS:
                with self.subTest(key=key, size=(w, h)):
                    x, y, r, b = bounds(key, w, h)
                    self.assertTrue(all(type(v) is int for v in (x, y, r, b)))
                    self.assertTrue(0 <= x < r <= w and 0 <= y < b <= h)
            self.assertEqual(bounds(AURAS[-1], w, h), bounds(ITEMS[0], w, h))
            boxes = [bounds(key, w, h) for key in CELLS]
            for first, last in ((0, 7), (8, 15)):
                for i in range(first, last):
                    self.assertLess(boxes[i][2], boxes[i+1][0])
            self.assertLess(boxes[0][3], boxes[8][1])
            self.assertLess(bounds("inventoryUseAmount", w, h)[2],
                            bounds("inventoryUseButton", w, h)[0])

    def test_width_and_height_limits_are_independent(self):
        key = "auraStorageAuraEquipButton"
        x, y, r, b = bounds(key, 1920, 1080)
        self.assertEqual(bounds(key, 1920, 1052), (x, y-14, r, b-14))
        x, y, r, b = bounds(key, 3200, 1440)
        self.assertEqual(bounds(key, 3440, 1440), (x+120, y, r+120, b))

    def test_unknown_sizes_and_keys_return_none(self):
        for key in AURAS + ITEMS + CELLS:
            self.assertIsNone(bounds(key, 1714, 1428))
        for key in (None, [], "", "mainInterface", "auraStorageAuraCell[0,1]",
                    "auraStorageAuraCell[3,1]", "auraStorageAuraCell[2,9]",
                    "inventoryInvItem[1,4]", "inventoryInvItem[2,1]"):
            self.assertIsNone(bounds(key, 1920, 1080))
        for size in ((-1, 10), (1920, 0), (900, 600), (1200, 1000), (1440, 1440),
                     (3840, 2160), (4096, 1280), (1920, True), (1920.0, 1080)):
            self.assertIsNone(bounds(ICONS[0], *size))
            self.assertIsNone(bounds(ITEMS[0], *size))


if __name__ == "__main__":
    unittest.main()
