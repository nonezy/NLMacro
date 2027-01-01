"""Synthetic shop pages. The purchase dialog has a separate replay on real pixels."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

import buy_layout
import fishing
import game
import heavenly_fish
import legacy_layout
from linux_desktop import Window
import points
import shop_layout


def page(width=1920, height=1080, *, active=True, button="Purchase", potion="Lucky Potion",
         price="25", inset=0, corner=True):
    rgb = np.zeros((height, width, 3), np.uint8)
    bright = (245, 245, 245)
    blue = (65, 224, 255)
    border = (185, 204, 232)
    size = width, height

    def scaled(l, t, r, b):
        return round(l * width), round(t * height), round(r * width), round(b * height)

    def label(text, rect, ink=bright, ratio=.47):
        l, t, r, b = rect
        scale = (b-t) * ratio / 22
        weight = max(1, round(2 * scale))
        font = cv2.FONT_HERSHEY_SIMPLEX
        (w, h), _ = cv2.getTextSize(text, font, scale, weight)
        cv2.putText(rgb, text, ((l+r-w)//2, (t+b+h)//2), font, scale, ink, weight, cv2.LINE_AA)

    def draw(rect, color=border):
        l, t, r, b = rect
        tile = rgb[t:b,l:r]
        tile[:] = (17, 24, 34)
        for part in (tile, tile[::-1], tile[:, ::-1], tile[::-1, ::-1]):
            part[:2, :12 if corner else None] = color
            part[:12 if corner else None, :2] = color
        return rect

    label("Fishing Shop", scaled(.226, .226, .371, .263), ratio=.56)
    label(potion, shop_layout.bounds(fishing.PRODUCT_NAME, *size), ratio=.44)
    for name, text, enabled in ((fishing.BUY_TAB, "Buy", active), (fishing.SELL_TAB, "Sell", not active)):
        area = draw(shop_layout.bounds(name, *size))
        label(text, area, blue if enabled else bright)
    grid = draw(scaled(.3925, .306, .7726, .77))
    l = grid[0] + round(.004 * width)+inset
    t = grid[1] + round(.004 * width)
    w = round(.09*width)
    h = round(1.28*w)
    slot = draw((l, t, l+w, t+h))
    label(potion, (l, t+round(.54*h), l+w, t+round(.73*h)), ratio=.42)
    label(price, (l+round(.44*w), t+round(.85*h), l+round(.82*w), t+round(.97*h)), ratio=.55)
    action = draw(scaled(.233, .726, .382, .764))
    label(button, action, blue)
    return rgb, {fishing.BUY_GRID: grid, fishing.SLOT: slot, fishing.PURCHASE: action}


class FlargBuy(TestCase):
    def setUp(self):
        self.w = Window("sample", -2010, 19, 1920, 1080, "nightcap")
        self.focus = self.enterContext(patch.object(game.desktop, "foreground", return_value=self.w))
        self.current = self.enterContext(patch.object(game, "roblox_window", return_value=self.w))
        self.enterContext(patch.object(game, "take_foreground", return_value=self.w))
        self.move = self.enterContext(patch.object(game, "move_to"))
        self.click = self.enterContext(patch.object(game.desktop, "click_at", return_value=True))
        self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.enterContext(patch.object(legacy_layout, "bounds", side_effect=AssertionError))
        self.grab = self.enterContext(patch.object(game, "grab", side_effect=self.crop))
        self.rgb, self.boxes = page()

    def crop(self, region):
        x, y, r, b = region
        self.assertTrue(self.w.contains(x, y) and self.w.contains(r-1, b-1))
        return self.rgb[y-self.w.y:b-self.w.y, x-self.w.x:r-self.w.x].copy()

    def test_grid_and_first_card_follow_the_frame(self):
        for size in ((1808, 1018), (1920, 1052), (1920, 1080), (3424, 1424), (3440, 1440)):
            for corner in (True, False):
                rgb, expected = page(*size, inset=3, corner=corner)
                with self.subTest(size=size, corner=corner):
                    self.assertEqual(buy_layout.locate(rgb), expected)

    def test_dim_scenery_touching_the_grid_does_not_hide_a_real_corner(self):
        rgb, expected = page(1600, 900)
        l, t, _, _ = expected[fishing.BUY_GRID]
        # The scene behind the translucent panel touches a corner at 900p.
        rgb[t:t+2, l-10:l] = (106, 126, 135)
        x, y, _, _ = expected[fishing.PURCHASE]
        rgb[y:y+2, x-9:x] = (100, 128, 150)
        self.assertEqual(buy_layout.locate(rgb), expected)
        rgb[t:t+15, l:l+15] = 0
        self.assertIsNone(buy_layout.locate(rgb))

    def test_inactive_sell_tab_on_an_identified_buy_page(self):
        with (patch.object(points, 'centre', return_value=None),
              patch.object(fishing, '_until', return_value=True),
              patch.object(fishing, 'click_with_hover', return_value=True) as click):
            self.assertTrue(fishing.enter_sell_tab(lambda: False, print))
            l, t, r, b = points.box(fishing.SELL_TAB)
            x, y = click.call_args.args[0]
            self.assertTrue(l < x < (l+r)//2 - 30 and t < y < b)
            verify = click.call_args.kwargs['verify']
            self.assertTrue(verify())
            with patch.object(heavenly_fish.purchase_panel, 'locate', return_value=object()):
                self.assertFalse(verify())
            self.rgb, _ = page(active=False)
            self.assertFalse(verify())

    def test_open_shop_keeps_pointer_clear_of_buy_word(self):
        tab = shop_layout.bounds(fishing.BUY_TAB, 1600, 900)
        with (patch.object(fishing, 'respawn', return_value=True),
              patch.object(game, 'handle_daily_rewards', return_value=True),
              patch.object(game, 'align_camera', return_value=True),
              patch.object(fishing, 'walk', return_value=True),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'talked', return_value=True),
              patch.object(fishing, 'open_sell_dialogue', return_value=True),
              patch.object(points, 'box', return_value=tab),
              patch.object(heavenly_fish, 'click', return_value=True) as click,
              patch.object(heavenly_fish, 'wait', return_value=True)):
            self.assertTrue(heavenly_fish._open_shop(True, lambda: False, print))
            l, t, r, b = click.call_args.args[0]
            self.assertTrue(tab[0] < (l+r)//2 < (tab[0]+tab[2])//2 - 30)
            self.assertTrue(tab[1] < (t+b)//2 < tab[3])

    def test_disagreeing_tabs_clipped_dialog_and_wrong_action(self):
        for broken in (None, np.zeros(2), self.rgb.astype(float), self.rgb[:, :1030],
                       page(active=False)[0], np.zeros_like(self.rgb)):
            self.assertIsNone(buy_layout.locate(broken))
        self.rgb, _ = page(button="Sell All")
        self.assertIsNone(points.box(fishing.PURCHASE))
        self.rgb, _ = page()
        l, t, r, b = self.boxes[fishing.SLOT]
        self.rgb[t:t+14, l:l+14] = 0
        self.assertIsNone(points.box(fishing.SLOT))

    def test_purchase_hover_ignores_white_pointer_but_requires_blue_action(self):
        l, t, r, b = self.boxes[fishing.PURCHASE]
        x, y = l+(r-l)//6, (t+b)//2
        self.rgb[y-2:y+12, x-6:x+6] = 255
        self.assertEqual(buy_layout.locate(self.rgb), self.boxes)
        tile = self.rgb[t+5:b-5, l+5:r-5]
        tile[tile[..., 2] > 120] = 255
        self.assertNotIn(fishing.PURCHASE, buy_layout.locate(self.rgb))

    def test_dim_tab_borders_still_require_both_labels_and_colours(self):
        for active in (True, False):
            self.rgb, _ = page(active=active)
            for name in (fishing.BUY_TAB, fishing.SELL_TAB):
                l, t, r, b = shop_layout.bounds(name, self.w.width, self.w.height)
                tile = self.rgb[t:b, l:r]
                tile[np.all(tile == (185, 204, 232), axis=2)] = (65, 81, 93)
            self.assertEqual(buy_layout.locate(self.rgb), self.boxes if active else None)
            self.rgb[t:b,l:r] = 0
            self.assertIsNone(buy_layout.locate(self.rgb))

    def test_view_and_ocr_use_one_copy_of_the_card(self):
        view = points.buy_page()
        self.assertIsNotNone(view)
        for key, (x, y, r, b) in self.boxes.items():
            self.assertEqual(view.box(key), (x+self.w.x, y+self.w.y, r+self.w.x, b+self.w.y))
            self.assertTrue(np.array_equal(view.crop(key), self.rgb[y:b, x:r]))
        self.grab.assert_called_once()
        with (patch.object(fishing, "fishing_shop_open", return_value=True),
              patch.object(fishing, "sell_page", return_value=False),
              patch.object(heavenly_fish, "_modal", return_value=False)):
            self.assertTrue(heavenly_fish._offer())
            for kw in (dict(price="250"), dict(price="24"), dict(potion="Lucky Potion L"),
                       dict(active=False), dict(potion="Speed Potion")):
                with self.subTest(kwargs=kw):
                    self.rgb, _ = page(**kw)
                    self.assertFalse(heavenly_fish._offer())
        self.click.assert_not_called()

    def test_header_tabs_price_and_title_are_read_from_one_capture(self):
        self.assertTrue(heavenly_fish._offer())
        self.grab.assert_called_once()
        self.click.assert_not_called()

    def test_screenshot_reader_distinguishes_offer_and_selected_item(self):
        from tests.replay_controls import inspect
        self.assertEqual(inspect(self.rgb), {"buy", "purchase", "lucky", "selected"})
        l, t, r, b = shop_layout.bounds(fishing.PRODUCT_NAME, self.w.width, self.w.height)
        self.rgb[t:b, l:r] = 0
        self.assertEqual(inspect(self.rgb), {"buy", "purchase", "lucky"})
        self.click.assert_not_called()

    def test_focus_loss_or_shifted_card_on_hover_never_clicks(self):
        self.focus.return_value = None
        self.assertIsNone(points.box(fishing.PURCHASE))
        self.grab.assert_not_called()
        self.focus.return_value = self.w
        self.current.side_effect = [self.w, replace(self.w, x=10)]
        self.assertIsNone(points.buy_page())
        self.current.side_effect = None

        def shift(*args, **kwargs):
            self.rgb, _ = page(inset=6)

        self.move.side_effect = shift
        with patch.object(heavenly_fish, "_offer", return_value=True):
            self.assertFalse(heavenly_fish._prepare(lambda: False))
        self.move.assert_called_once()
        self.click.assert_not_called()

    def test_a_leading_or_trailing_digit_must_not_fall_outside_the_price(self):
        for price, shift in (("250", 24), ("125", -36), ("25", 0)):
            self.rgb, _ = page(price=price)
            l, t, r, b = self.boxes[fishing.SLOT]
            row = self.rgb[t+round(.85*(b-t)):t+round(.97*(b-t)), l+3:r-3]
            row[:] = np.roll(row, shift, axis=1)
            with (self.subTest(price=price), patch.object(fishing, "fishing_shop_open", return_value=True),
                  patch.object(fishing, "sell_page", return_value=False)):
                self.assertEqual(heavenly_fish._offer(), price == "25")
        self.click.assert_not_called()

    def test_a_changed_item_in_the_same_position_is_not_selected(self):
        captures = 0

        def changed(region):
            nonlocal captures
            captures += 1
            if captures > 1:
                self.rgb, _ = page(price="250", potion="Speed Potion")
            return self.crop(region)

        self.grab.side_effect = changed
        with (patch.object(fishing, "fishing_shop_open", return_value=True),
              patch.object(fishing, "sell_page", return_value=False),
              patch.object(heavenly_fish, "_modal", return_value=False),
              patch.object(heavenly_fish, "wait", return_value=False)):
            self.assertFalse(heavenly_fish._prepare(lambda: False))
        self.move.assert_called_once()
        self.click.assert_not_called()
