"""Regression cases for Nightcap at 2496x1664, in an offset window."""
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
            return self.image[t-y:b-y, l-x:r-x]

        self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.enterContext(patch.object(game, "grab", side_effect=crop))
        self.enterContext(patch.object(fishing, "bugged", False))

    def test_result_uses_visible_cross_and_rechecks_after_hover(self):
        # The 3:2 result stays centred, independent of the lower fishing HUD.
        frame = self.image
        for direction in (-1, 1):
            cv2.line(frame, (1428, 586-9*direction), (1446, 586+9*direction), (210,)*3, 2)
        point = (self.window.x + 1437, self.window.y + 586)
        with (patch.object(fishing.ocr, "read_word") as word,
              patch.object(game, "take_foreground", return_value=self.window),
              patch.object(game.desktop, "click_at") as click,
              patch.object(game, "move_to", side_effect=lambda *a, **k: frame.fill(0))):
            for title, expected in (("Fishing Failed", "failed"), ("Fish Caught!", "catch")):
                word.return_value = title
                self.assertEqual(fishing.result_overlay(), (expected, point))
            self.assertIsNone(fishing.click_result_close(point, lambda: False))
            click.assert_not_called()
            self.assertIsNone(fishing.result_overlay())

    def test_idle_icon_and_inventory_avoid_the_wrong_target(self):
        # The pulsing lower tip reaches row 1295. The third sidebar slot is Quests.
        for key, rect in (("fishingMinigameIcon", (1459, 1290, 1465, 1294)),
                          ("mainInterfaceInventory", (10, 836, 72, 898))):
            l, t, r, b = points.rule_box(key)
            x, y = (l+r)//2 - self.window.x, (t+b)//2 - self.window.y
            self.assertTrue(rect[0] <= x < rect[2] and rect[1] <= y < rect[3], (key, x, y))
