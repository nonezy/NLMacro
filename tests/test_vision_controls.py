"""Verify the live lookup path using in-memory client windows, never a desktop."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import control_layout
import fishing
import game
import legacy_layout
from linux_desktop import NotFocused, Window
import panel_anchors
import panel_titles
import points
import reward_panel


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.window = Window("window", -3500, -31, 3424, 1424, "nightcap")
        self.find = self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.enterContext(patch.object(points, "_seen", {}))
        self.enterContext(patch.object(game, "CONFIG_FILE", Path(self.enterContext(TemporaryDirectory()))/"test.json"))

    def test_native_lookups_do_not_use_the_legacy_table(self):
        with patch.object(legacy_layout, "bounds", side_effect=AssertionError):
            for key in ("inventoryInvClose", "mainInterfaceInventory", "auraStorageAuraRegularTab",
                        "fishingMinigameFishButton", "fishingShopSellTab", "sellsFor",
                        "dialogueChoicesFrame", "dialogueSkipDialogue", reward_panel.CLAIM, reward_panel.CLOSE):
                with self.subTest(key=key):
                    l, t, r, b = points.rule_box(key)
                    self.assertLess(l, r)
                    self.assertLess(t, b)
                    self.assertTrue(self.window.contains(l, t))
                    self.assertTrue(self.window.contains(r-1, b-1))
            self.find.return_value = replace(self.window, width=1808, height=1018)
            self.assertEqual(control_layout.local_bounds(fishing.SELL_YES, 1808, 1018), (620, 557, 889, 616))
            with patch.object(game.desktop, "foreground", return_value=None):
                self.assertIsNone(points.rule_box(fishing.SELL_YES))

    def test_unmeasured_price_requires_two_nonoverlapping_anchors(self):
        self.assertIsNone(control_layout.local_bounds("sellsFor", 1280, 720))
        self.assertEqual(control_layout.bounds("sellsFor", 1280, 720), (297, 507, 391, 523))
        for anchors in ([(297, 414, 492, 450), None],
                        [None, (400, 524, 493, 551)],
                        [(297, 414, 492, 520), (400, 524, 493, 551)],
                        [(297, 414, 492, 450), (370, 524, 493, 551)]):
            with self.subTest(anchors=anchors), patch.object(legacy_layout, "bounds", side_effect=anchors):
                self.assertIsNone(control_layout.bounds("sellsFor", 1280, 720))

    def test_original_profiles_are_bounded_and_unknowns_fail_closed(self):
        self.assertIn((1920, 1080), points.sizes())
        for w, h in points.sizes():
            for control in game.BUILT_IN.values():
                rect = control_layout.bounds(control, w, h)
                if rect is not None:
                    x, y, r, b = rect
                    self.assertTrue(0 <= x < r <= w and 0 <= y < b <= h, (control, w, h, rect))
        self.assertIsNone(points.rule_box("not-a-real-name"))
        self.assertIsNone(control_layout.bounds(None, 800, 600))
        self.assertIsNone(control_layout.bounds("inventoryInvClose", 0, 0))
        self.assertIsNone(control_layout.bounds("inventoryInvClose", 1920, float("nan")))
        with patch.object(legacy_layout, "bounds", return_value=(-1, 0, 10, 10)):
            self.assertIsNone(points.rule_box("unmeasured"))
        with (patch.object(legacy_layout, "bounds", side_effect=AssertionError),
              patch.object(game.desktop, "foreground", return_value=None)):
            self.assertIsNone(points.rule_box("loadingPlayButton"))
        self.find.return_value = None
        self.assertIsNone(points.rule_box("loadingPlayButton"))
        self.assertIsNone(points.centre("inventoryItemsTab"))
        with self.assertRaises(NotFocused):
            game.client_box((0, 0, 1, 1))

    def test_rounding_is_client_relative_on_negative_desktops(self):
        self.assertEqual(game.client_box((.1, .2, .5, .65)), (-3158, 253, -1788, 894))
        with self.assertRaises(ValueError):
            game.client_box((0, 0, 1.01, 1))

    def test_bad_click_profiles_cannot_override_a_control(self):
        name = "inventoryUseButton"
        l, t, r, b = points.rule_box(name)
        default = (l+r)//2, (t+b)//2
        for data in ([.4, .5, 800, 600], [True, 1, 3424, 1424], [float("inf"), .2, 3424, 1424],
                     [-1, 0, 3424, 1424], [None, None, 3424, 1424], "bad", [.2, .5], [.1, .1, 3424, 1424]):
            with self.subTest(data=data):
                game.CONFIG_FILE.write_text(json.dumps({"clicks": {"use": data}}))
                self.assertEqual(game.point_at("use"), default)
        valid = [(l+4-self.window.x)/3424, (t+5-self.window.y)/1424, 3424, 1424]
        game.CONFIG_FILE.write_text(json.dumps({"clicks": {"use": valid}}))
        self.assertEqual(game.point_at("use"), (l+4, t+5))
        self.find.return_value = replace(self.window, x=10, y=20)
        self.assertEqual(game.point_at("use"), (l+3514, t+56))
        self.find.return_value = replace(self.window, width=3440)
        self.assertFalse(game.load_points())

    def test_invalid_profiles_are_read_only(self):
        for value in ("[", "null", '{"clicks":null}', '{"clicks":[]}', " " * 65537):
            game.CONFIG_FILE.write_text(value)
            self.assertFalse(game.load_points())
            self.assertEqual(game.CONFIG_FILE.read_text(), value)

    def test_two_agreeing_observations_and_no_transfer_between_windows(self):
        name = "fishingShopSellTab"
        l, t, r, b = points.rule_box(name)
        center = (l+r)//2, (t+b)//2

        def image(box):
            return np.zeros((box[3]-box[1], box[2]-box[0], 3), np.uint8)

        def shifted(key, rgb, target):
            a, b, c, d = target
            return (a+c)//2+4, (b+d)//2+2, 1., .99

        with (patch.object(game, "grab", side_effect=image),
              patch.object(panel_anchors, "locate", side_effect=shifted) as locate,
              patch.object(points.time, "sleep")):
            self.assertEqual(points.centre(name), (center[0]+4, center[1]+2))
            self.assertEqual(locate.call_count, 2)
            self.assertNotEqual(points.box(name), points.rule_box(name))
            self.assertEqual(points.box("fishingShopBuyTab"), points.rule_box("fishingShopBuyTab"))
            self.find.return_value = replace(self.window, address="other")
            self.assertEqual(points.box(name), points.rule_box(name))
            self.assertFalse(points._seen)
            for pair in ((None,), ((515, 68, 1., .99), None),
                         ((515, 68, 1., .99), (520, 68, 1., .99)),
                         ((515, 68, .2, .99),), ((515, 68, 1., .4),)):
                locate.side_effect = pair
                self.assertIsNone(points.centre(name))
                self.assertFalse(points._seen)

    def test_anchor_cannot_move_across_client_or_resize(self):
        def changed(rect):
            self.find.return_value = replace(self.window, width=self.window.width+2)
            return np.zeros((rect[3]-rect[1], rect[2]-rect[0], 3), np.uint8)

        with patch.object(game, "grab", side_effect=changed), patch.object(panel_anchors, "locate") as locate:
            self.assertIsNone(points.centre("inventoryItemsTab"))
            locate.assert_not_called()


class SidePanelTests(unittest.TestCase):
    def test_lookalike_windows_and_modal_overlap(self):
        rgb = np.zeros((1080, 1920, 3), np.uint8)
        for titles in ((), ("Inventory",), ("Aura Storage",), ("Daily Rewards",),
                       ("Inventory", "Daily Rewards"), ("Inventory", "Aura Storage")):
            with self.subTest(titles=titles), patch.object(panel_titles, "detect", return_value=dict.fromkeys(titles)):
                self.assertEqual(game.inventory_open(rgb), titles == ("Inventory",))

    def test_close_cannot_be_forwarded_to_aura_storage(self):
        window = Window("client", 0, 0, 1920, 1080)
        with (patch.object(game, "take_foreground", return_value=window),
              patch.object(game, "storage_title", return_value="Aura Storage"),
              patch.object(game, "click") as click, patch.object(game, "press_point") as press):
            self.assertFalse(game.close_inventory())
            self.assertFalse(game.open_by_click("inventory"))
            click.assert_not_called()
            press.assert_not_called()

    def test_inventory_close_after_search_uses_verified_device_motion(self):
        window = Window("nightcap", 81, 31, 1808, 1018)
        at = (1413, 311)
        with (patch.object(game, "take_foreground", return_value=window),
              patch.object(game, "inventory_open", side_effect=[True, True, False]),
              patch.object(game, "unobstructed", return_value=True),
              patch.object(game, "paced"), patch.object(points, "centre", return_value=at),
              patch.object(game, "move_to") as move,
              patch.object(game.desktop, "click_at", return_value=True) as click):
            self.assertTrue(game.close_inventory())
            self.assertTrue(move.call_args.kwargs["device_motion"])
            click.assert_called_once_with(*at)

    def test_inventory_close_cancels_on_window_change_during_hover(self):
        first = Window("one", 0, 0, 1920, 1080)
        second = replace(first, address="two")
        with (patch.object(game, "take_foreground", side_effect=[first, first, first, second]),
              patch.object(game, "inventory_open", return_value=True),
              patch.object(points, "centre", return_value=(1400, 300)),
              patch.object(game, "move_to"),
              patch.object(game.desktop, "click_at") as click):
            self.assertFalse(game.close_inventory())
            click.assert_not_called()

    def test_unknown_aura_tab_does_not_override_an_inventory_title(self):
        for header in ("Inventory", "blocked"):
            with (patch.object(game, "storage_title", return_value=header),
                  patch.object(game, "grab", side_effect=AssertionError)):
                self.assertIsNone(fishing.aura_storage_layout())

    def test_abort_hover_or_replacement_never_press_use(self):
        window = Window("client", 0, 0, 1920, 1080)
        with (patch.object(game, "take_foreground", return_value=window),
              patch.object(game, "inventory_open", return_value=False),
              patch.object(game, "move_to") as move,
              patch.object(game.desktop, "click_at", side_effect=AssertionError)):
            self.assertFalse(game.inventory_click((20, 20), lambda: True))
            self.assertFalse(game.inventory_click((-1, 20), lambda: False))
            move.assert_not_called()
            self.assertFalse(game.inventory_click((20, 20), lambda: False))
            move.assert_called_once()

    def test_paths_stay_inside_both_endpoints_and_land_on_the_selected_pixel(self):
        for a, b in [((0, 0), (0, 0)), ((-50, 20), (-100, 19)), ((-1400, 10), (1541, 711))]:
            path = game.move_path(a, b)
            self.assertEqual(path[-1], b)
            self.assertLessEqual(len(path), 12)
            for x, y in path:
                self.assertTrue(min(a[0], b[0]) <= x <= max(a[0], b[0]))
                self.assertTrue(min(a[1], b[1]) <= y <= max(a[1], b[1]))
