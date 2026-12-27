"""Nightcap 2496x1664 regression checks with a synthetic, offset client."""
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import fishing
import game
from linux_desktop import Window
import points


class Fishing2496Tests(unittest.TestCase):
    def setUp(self):
        self.window = Window("sample", -2200, 76, 2496, 1664, "nightcap")
        self.image = np.zeros((1664, 2496, 3), np.uint8)

        def crop(box):
            l, t, r, b = box
            x, y = self.window.x, self.window.y
            self.assertTrue(self.window.contains(l, t) and self.window.contains(r-1, b-1))
            return self.image[t-y:b-y, l-x:r-x]

        self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.enterContext(patch.object(game, "grab", side_effect=crop))
        self.enterContext(patch.object(fishing, "bugged", False))
        self.enterContext(patch.object(points, "_seen", {}))

    def test_result_uses_visible_cross_and_rechecks_after_hover(self):
        # The result stays centred even when the lower fishing HUD moves.
        frame = self.image
        for direction in (-1, 1):
            cv2.line(frame, (1428, 586-9*direction), (1446, 586+9*direction), (210,) * 3, 1)
        point = (self.window.x + 1437, self.window.y + 586)
        with (patch.object(fishing.ocr, "read_word") as word,
              patch.object(fishing.ocr, "read_lines", return_value=[]),
              patch.object(game.desktop, "click_at") as click,
              patch.object(game, "move_to", side_effect=lambda *a, **k: frame.fill(0))):
            for title, expected in (("Fishing Failed", "failed"), ("Fish Caught!", "catch")):
                word.return_value = title
                self.assertEqual(fishing.result_overlay(), (expected, point))
            word.return_value = "Inventory"
            self.assertIsNone(fishing.result_overlay())
            word.return_value = "Fish Caught!"
            self.assertIsNone(fishing.click_result_close(point, lambda: False))
            click.assert_not_called()
            self.assertIsNone(fishing.result_overlay())

    def test_reel_pointer_and_lower_rail_in_one_frame(self):
        self.image[1180:1192, 1243:1253] = 255
        self.image[1212:1235, 1206:1290] = (0, 120, 210)
        self.image[[1261, 1276], 1038:1458] = 210
        measurement = fishing.reel_measurement()
        self.assertIsNotNone(measurement)
        arrow, left, right = measurement
        self.assertTrue(left < arrow < right)
        self.assertTrue(fishing.catch_bar_up(new=True))
        self.image.fill(0)
        self.assertIsNone(fishing.reel_measurement())
        self.assertFalse(fishing.catch_bar_up())

    def test_shifted_prompt_does_not_drag_the_result_with_it(self):
        for shifted in (False, True):
            with self.subTest(shifted=shifted), patch.object(fishing, "bugged", shifted):
                x, y = self.window.x, self.window.y
                dy = -411 if shifted else 0
                self.assertEqual(fishing.fbox("fishingMinigameFishButton"),
                                 (x+1022, y+1279+dy, x+1218, y+1312+dy))
                self.assertEqual(points.box("fishingMinigameResultCloseIcon"),
                                 (x+1427, y+576, x+1447, y+596))

    def test_shop_price_excludes_sell_button_and_respects_window_origin(self):
        x, y = self.window.x, self.window.y
        self.assertEqual(fishing._box(fishing.SELLS_FOR), (x+577, y+1168, x+759, y+1206))
        self.assertIsNone(points.measured_box(fishing.SELLS_FOR, (x, y, 1920, 1080)))

    def test_idle_icon_and_inventory_avoid_the_wrong_target(self):
        # The pulsing lower tip reaches row 1295. The third sidebar slot is Quests.
        for key, rect in (("fishingMinigameIcon", (1459, 1290, 1465, 1294)),
                          ("mainInterfaceInventory", (10, 836, 72, 898))):
            l, t, r, b = points.box(key)
            x, y = (l+r)//2 - self.window.x, (t+b)//2 - self.window.y
            self.assertTrue(rect[0] <= x < rect[2] and rect[1] <= y < rect[3], (key, x, y))

    def test_saved_anchor_from_old_layout_cannot_move_the_target(self):
        points._seen["2496x1664"] = {
            "mainInterfaceInventory": [.018, .479, 1.0],
            "fishingMinigameResultHeaderLabel": [.5, .345, 1.1],
        }
        for key in ("mainInterfaceInventory", "fishingMinigameResultCloseIcon"):
            self.assertEqual(points.box(key), points.rule_box(key))
