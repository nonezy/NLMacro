"""Geometry and consumer checks. No desktop or input devices are used."""
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

import fishing
import fishing_layout
import panel_titles


_PREFIX = "fishingMinigame"
_PROMPT = ("PromptWindowRoot", "FishButton", "Icon", "BarOuter", "CatchBarOuter")
_RESULT = ("ResultHeaderLabel", "ResultCloseIcon", "ResultCloseButton")
_SIZES = ((2496, 1664), (3440, 1440), (3424, 1424), (1920, 1052), (1920, 1080), (1840, 1035), (1808, 1018))


def centre(box):
    l, t, r, b = box
    return (l + r) // 2, (t + b) // 2


class FishingLayoutTests(unittest.TestCase):
    def test_strict_keys_and_coverage(self):
        for size in _SIZES:
            for name in _PROMPT + _RESULT:
                with self.subTest(size=size, name=name):
                    box = fishing_layout.bounds(_PREFIX + name, *size)
                    l, t, r, b = box
                    self.assertTrue(0 <= l < r <= size[0] and 0 <= t < b <= size[1])
            for bad in ("BarOuter", "", _PREFIX, _PREFIX + "Result", _PREFIX + "BarOuterExtra"):
                self.assertIsNone(fishing_layout.bounds(bad, *size))
        for size in ((0, 0), (1714, 1428), (1920, 1079), (3840, 2160)):
            self.assertIsNone(fishing_layout.bounds(_PREFIX + "FishButton", *size))

    def test_translated_window_and_shifted_hud_leave_x_fixed(self):
        for w, h in _SIZES:
            def box(key):
                l, t, r, b = fishing_layout.bounds(key, w, h)
                return l - w, t + 21, r - w, b + 21

            with (self.subTest(size=(w, h)), patch.object(fishing, "bugged", True),
                  patch.object(fishing.points, "box", box),
                  patch.object(fishing.points, "centre", lambda key: centre(box(key))),
                  patch.object(fishing.game, "roblox_window", return_value=object()),
                  patch.object(fishing.game, "client_rect", return_value=(-w, 21, w, h))):
                root = fishing.fbox(_PREFIX + "PromptWindowRoot")
                self.assertLessEqual(abs(centre(root)[1] - (h // 2 + 21)), 1)
                for name in ("Icon", "FishButton"):
                    x, y = fishing.fcentre(_PREFIX + name)
                    self.assertTrue(root[0] < x < root[2] and root[1] < y < root[3])
                x = centre(box(_PREFIX + "ResultCloseIcon"))
                self.assertEqual(fishing.fcentre(_PREFIX + "ResultCloseIcon"), x)
                self.assertEqual(fishing.fcentre(_PREFIX + "ResultCloseButton"), x)

    def test_bar_reads_in_native_and_centred_panels(self):
        # Independent samples from inside the normal marker, coloured bar and
        # lower outline, including the moving outline on both PCs and 1018p.
        samples = (
            (2496, 1664, 1181, 1212, 1261, 1276, 1261, 1276),
            (3440, 1440, 969, 1009, 1069, 1086, 1077, 1094),
            (3424, 1424, 957, 997, 1056, 1073, 1064, 1082),
            (1920, 1052, 714, 741, 783, 795, 783, 795),
            (1920, 1080, 736, 763, 805, 817, 805, 817),
            (1840, 1035, 698, 728, 771, 783, 770, 783),
            (1808, 1018, 686, 715, 757, 769, 768, 781),
        )
        for w, h, marker, bar, top, bottom, early_top, early_bottom in samples:
            def box(key):
                return fishing_layout.bounds(key, w, h)

            with (self.subTest(size=(w, h)), patch.object(fishing.points, "box", box),
                  patch.object(fishing.game, "roblox_window", return_value=object()),
                  patch.object(fishing.game, "client_rect", return_value=(0, 0, w, h))):
                frame = np.zeros((h, w, 3), dtype=np.uint8)

                def grab(b):
                    l, t, r, d = b
                    return frame[t:d, l:r]

                for shifted in (False, True):
                    with patch.object(fishing, "bugged", shifted), patch.object(fishing.game, "grab", grab):
                        dy = fishing._shift(shifted)
                        mid, scale = w // 2, 1 if w <= 1920 else 1.42
                        # Bright marker core just under its pointed top.
                        y = marker + dy
                        half = round(5 * scale)
                        frame[y:y + 2 * half, mid - half:mid + half] = 255
                        y = bar + dy
                        frame[y:y + round(16 * scale), mid - 24:mid + 24] = (0, 120, 210)
                        measured = fishing.reel_measurement()
                        self.assertIsNotNone(measured)
                        arrow, left, right = measured
                        self.assertTrue(left < arrow < right)
                        for a, b in ((top, bottom), (early_top, early_bottom)):
                            frame[[a + dy, b + dy], mid - 260:mid + 260] = 210
                            self.assertTrue(fishing.catch_bar_up(new=True))
                            frame[[a + dy, b + dy]] = 0
                        frame.fill(0)
                        self.assertFalse(fishing.catch_bar_up(new=True))

    def test_laptop_samples_avoid_the_lower_white_diamond_tip(self):
        # Shared dark interior across resting and cast frames, and the
        # visible button interior excluding its coloured frame.
        for size, diamond, button in (
            ((1808, 1018), (1083, 785, 1087, 787), (716, 774, 875, 795)),
            ((1840, 1035), (1101, 799, 1105, 801), (729, 787, 892, 809)),
        ):
            for name, (l, t, r, b) in (("Icon", diamond), ("FishButton", button)):
                with self.subTest(size=size, name=name):
                    x, y = centre(fishing_layout.bounds(_PREFIX + name, *size))
                    self.assertTrue(l <= x < r and t <= y < b)

    def test_1035p_result_includes_both_titles_and_the_moving_cross(self):
        l, t, r, b = fishing_layout.bounds(_PREFIX + "ResultHeaderLabel", 1840, 1035)
        for x0, x1 in ((811, 1030), (797, 1043)):
            self.assertTrue(l <= x0 < x1 <= r and t <= 326 < 354 <= b)
        x, y = centre(fishing_layout.bounds(_PREFIX + "ResultCloseButton", 1840, 1035))
        for top in (305, 308, 313):
            self.assertTrue(1063 <= x < 1077 and top <= y < top + 14)

    def test_dim_failure_keeps_the_title_and_rejects_a_passing_x(self):
        frame = np.zeros((1018, 1808, 3), np.uint8)
        with Image.open(Path(__file__).parent / "fixtures/fishing_failed_dim.png") as image:
            frame[270:415, 726:1080] = np.asarray(image.convert("RGB"))

        l, t, r, b = fishing_layout.bounds(_PREFIX + "ResultHeaderLabel", 1808, 1018)
        x, y, x1, y1 = panel_titles.detect(frame, only=["Fishing Failed"])["Fishing Failed"]
        self.assertTrue(l <= x < x1 <= r and t <= y < y1 <= b)
        close = fishing_layout.bounds(_PREFIX + "ResultCloseIcon", 1808, 1018)
        self.assertEqual(centre(close), (1053, 315))
        l, t, r, b = close
        self.assertTrue(fishing.result_close_visible(frame[t:b, l:r]))
        # A cross still 13 pixels above its final position must not authorize
        # clicking the stationary centre merely because its tips are bright.
        self.assertFalse(fishing.result_close_visible(frame[t + 13:b + 13, l:r]))
