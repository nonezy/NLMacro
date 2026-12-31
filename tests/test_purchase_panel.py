"""Synthetic dialog geometry with no screenshots, real input or OCR."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

import control_layout
import fishing
import game
import legacy_layout
from linux_desktop import Window
import points
import purchase_panel


def card():
    pixels = np.zeros((216, 424, 3), np.uint8)
    pixels[:1] = 241
    pixels[:, [0, 423]] = 235
    pixels[33, 22:203] = 222
    pixels[33:, [22, 202]] = 195
    pixels[69:107, [269, 364]] = 97
    pixels[10:22, 127:299:3] = 231
    for i in range(10):
        pixels[10+i, [405+i, 414-i]] = 247
    return pixels


class OrderPanel(TestCase):
    def setUp(self):
        self.window = Window("game", -1280, -127, 1280, 720, "nightcap")
        self.focus = self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.enterContext(patch.object(legacy_layout, "bounds", side_effect=AssertionError("fixed crop")))
        self.enterContext(patch.object(game, "desktop", object()))
        self.enterContext(patch.object(game, "take_foreground", side_effect=AssertionError("unexpected input")))
        self.frame = np.zeros((720, 1280, 3), np.uint8)

        def capture(rect):
            l, t, r, b = rect
            w = self.window
            self.assertTrue(w.contains(l, t) and w.contains(r-1, b-1))
            return self.frame[t-w.y:b-w.y, l-w.x:r-w.x]

        self.grab = self.enterContext(patch.object(game, "grab", side_effect=capture))

    def test_single_pixel_amount_edge_survives_laptop_scaling(self):
        image = cv2.resize(card(), (598, 305), interpolation=cv2.INTER_NEAREST)
        image[96:152, 506:522] = 0
        image[97:151, 513] = 94
        self.assertIsNotNone(purchase_panel.locate(image))
        image[97:151, 513] = 0
        self.assertIsNone(purchase_panel.locate(image))

    def test_move_updates_all_fields_without_reusing_an_old_point(self):
        for x, y in ((329, 138), (477, 227)):
            self.frame.fill(0)
            self.frame[y:y+216, x:x+424] = card()
            point = points.box(fishing.AMOUNT_BOX)
            self.assertEqual(point, (x-1280+269, y-127+69, x-1280+365, y-127+107))
            self.assertEqual(points.grab(fishing.CONFIRM).shape, (34, 171, 3))
        self.frame.fill(0)
        self.assertIsNone(points.box(fishing.CONFIRM))

    def test_does_not_guess_positions_without_a_visible_dialog(self):
        for name in purchase_panel.NAMES:
            with self.subTest(name=name):
                self.assertIsNone(points.box(name))
                self.assertIsNone(points.grab(name))
                self.assertIsNone(control_layout.bounds(name, 1920, 1080))
                self.assertIsNone(control_layout.local_bounds(name, 1920, 1080))
        self.assertIsNone(purchase_panel.locate(None))
        self.assertIsNone(purchase_panel.locate(card()[:, :, 0]))
        self.assertIsNone(purchase_panel.locate(card().astype(float)))

    def test_two_matching_forms_cannot_supply_a_click(self):
        self.frame[120:336, 407:831] = card()
        self.frame[375:591, 407:831] = card()
        self.assertIsNone(points.order_form())

    def test_every_border_is_required(self):
        for left, right in ((0, 2), (20, 24), (200, 204), (267, 270), (362, 366), (401, 418), (422, 424)):
            with self.subTest(left=left):
                rgb = card()
                rgb[4:, left:right] = 0
                self.assertIsNone(purchase_panel.locate(rgb))
        self.assertIsNone(purchase_panel.locate(card()[:185]))

    def test_incomplete_capture_and_window_change_invalidate_the_measurement(self):
        self.frame[120:336, 407:831] = card()
        self.focus.side_effect = [self.window, replace(self.window, y=57)]
        self.assertIsNone(points.order_form())
        self.focus.side_effect = None
        self.grab.side_effect = None
        self.grab.return_value = card()
        self.assertIsNone(points.order_form())

    def test_unavailable_client_takes_no_screenshot(self):
        self.focus.return_value = None
        self.assertIsNone(points.box(fishing.CONFIRM))
        self.grab.assert_not_called()
