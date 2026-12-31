"""Public synthetic tests. Real-strip replay lives in replay_panel_titles.py."""

import unittest
from unittest.mock import patch

import cv2
import numpy as np

import panel_titles as titles


def synthetic(text, *, width=174, height=20):
    """Generic lettering for exercising the detector independently of game art."""
    ink = np.zeros((60, 700), np.uint8)
    cv2.putText(ink, text, (10, 43), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 3)
    x, y, w, h = cv2.boundingRect(ink)
    scaled = cv2.resize(ink[y:y+h, x:x+w], (width, height), interpolation=cv2.INTER_NEAREST)
    x, y, w, h = cv2.boundingRect(scaled)
    return scaled[y:y+h, x:x+w]


def add_title(frame, ink, y=374, offset=0, border=255, value=255):
    height, width = ink.shape
    x = (frame.shape[1] - width)//2 + offset
    frame[y:y+height, x:x+width, 1] = np.where(ink, value, 0)
    frame[y-height//2, max(0, x-2*height):x+width+2*height] = border
    return x, y, x+width, y+height


def fake_model(label, ink):
    return label, ink.shape[1] / ink.shape[0], titles._signature(ink)


class PanelTitleTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1052, 1920, 3), np.uint8)

    def test_feature_bank(self):
        models = titles._models()
        self.assertEqual(len(models), 8)
        self.assertEqual({row[0] for row in models}, titles.TITLES)
        self.assertEqual(sum(name == "Fish Caught!" for name, *_ in models), 2)
        for name, aspect, vector in models:
            self.assertTrue(3.4 < aspect < 12.5, name)
            self.assertEqual(vector.shape, (239,))
            self.assertAlmostEqual(float(np.linalg.norm(vector)), 1.0, places=5)

    def test_unknown_or_invalid_regions(self):
        for frame in (None, [], np.empty((0, 0, 3), np.uint8),
                      np.empty((1, 1, 3), np.uint8), self.frame[:, :, 0],
                      self.frame.astype(float), np.empty((10, 8, 4), np.uint8)):
            self.assertEqual(titles.detect(frame), {})
        self.assertEqual(titles.detect_region(self.frame, 1920, 1052), {})
        self.assertEqual(titles.region(1280, 720, only=[]), (0, 0, 0, 0))
        self.assertEqual(titles.detect(self.frame, only={"unknown"}), {})

    def test_real_models_ignore_blanks_noise_and_imitations(self):
        for level in (0, 160, 176, 255):
            self.frame.fill(level)
            self.assertEqual(titles.detect(self.frame), {})
        rng = np.random.default_rng(42)
        self.frame[:] = rng.integers(0, 256, self.frame.shape, dtype=np.uint8)
        self.assertEqual(titles.detect(self.frame), {})
        for name, row in (("Daily Rewards", 374), ("Memory Match", 280),
                          ("Fishing", 700), ("Inventory", 280)):
            for ink in (np.full((20, 170), 255, np.uint8), synthetic(name),
                        np.tile(np.array([0, 255, 255, 0], np.uint8), (20, 44))):
                self.frame.fill(0)
                add_title(self.frame, ink, y=row)
                self.assertEqual(titles.detect(self.frame), {}, name)

    def test_crop_and_full_results_use_exclusive_window_coordinates(self):
        label = "Daily Rewards"
        ink = synthetic(label)
        with patch.object(titles, "_models", return_value=(fake_model(label, ink),)):
            box = add_title(self.frame, ink, value=176)
            original = self.frame.copy()
            expected = {label: box}
            self.assertEqual(titles.detect(self.frame), expected)
            self.assertEqual(titles.detect(self.frame, only=(v for v in [label])), expected)
            self.assertEqual(titles.detect(self.frame, only=["Inventory"]), {})
            l, t, r, b = titles.region(1920, 1052, only=label)
            crop = self.frame[t:b, l:r]
            result = titles.detect_region(crop, 1920, 1052, only={label})
            self.assertEqual(result, expected)
            self.assertEqual(titles.detect_region(crop[1:], 1920, 1052, only={label}), {})
            self.assertTrue(np.array_equal(self.frame, original))
            add_title(self.frame, ink, value=175)
            self.assertFalse(titles.detect(self.frame))

    def test_daily_bounds_and_thin_edges(self):
        label = "Daily Rewards"
        self.assertEqual(titles.region(3424, 1424, only=label), (1455, 400, 1969, 513))
        frame = np.zeros((1440, 3440, 3), np.uint8)
        ink = synthetic(label, width=302, height=34)
        with patch.object(titles, "_models", return_value=(fake_model(label, ink),)):
            for border in (80, 255):
                box = add_title(frame, ink, y=448, border=border)
                self.assertEqual(titles.detect(frame, only={label}), {label: box})
            add_title(frame, ink, y=448, border=0)
            self.assertFalse(titles.detect(frame))

    def test_daily_tracks_width_on_tall_and_ultrawide_windows(self):
        label = "Daily Rewards"
        for width, height in ((1920, 1600), (3840, 1080)):
            with self.subTest(width=width, height=height):
                frame = np.zeros((height, width, 3), np.uint8)
                ink = synthetic(label, width=round(.089 * width), height=round(.01 * width))
                with patch.object(titles, "_models", return_value=(fake_model(label, ink),)):
                    box = add_title(frame, ink, y=round(.5 * height - .079 * width))
                    l, t, r, b = titles.region(width, height, only=label)
                    self.assertLess(b - t, width * .04)
                    self.assertEqual(titles.detect(frame), {label: box})
                    self.assertEqual(titles.detect_region(frame[t:b, l:r], width, height, only=label),
                                     {label: box})

    def test_unframed_sign_and_wrong_position(self):
        label = "Memory Match"
        ink = synthetic(label)
        with patch.object(titles, "_models", return_value=(fake_model(label, ink),)):
            for y, offset, border in ((275, 0, 0), (275, 48, 255), (340, 0, 255)):
                self.frame.fill(0)
                add_title(self.frame, ink, y=y, offset=offset, border=border)
                self.assertFalse(titles.detect(self.frame))
            self.frame.fill(0)
            box = add_title(self.frame, ink, y=275)
            self.assertEqual(titles.detect(self.frame), {label: box})

    def test_two_headings_and_trailing_text(self):
        inventory = synthetic("Inventory", width=144)
        fishing = synthetic("Fishing", width=96)
        models = fake_model("Inventory", inventory), fake_model("Fishing", fishing)
        with patch.object(titles, "_models", return_value=models):
            inv = add_title(self.frame, inventory, y=275)
            fish = add_title(self.frame, fishing, y=700)
            self.assertEqual(titles.detect(self.frame), {"Inventory": inv, "Fishing": fish})
            self.assertEqual(titles.detect(self.frame, only={"Fishing"}), {"Fishing": fish})
            self.frame[700:720, fish[2]+19:fish[2]+23] = 255
            self.assertEqual(titles.detect(self.frame), {"Inventory": inv})


if __name__ == "__main__":
    unittest.main()
