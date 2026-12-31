"""Synthetic crops for empty, moving, filled and absent fishing rails."""
from unittest import TestCase

import numpy as np

from reel_outline import visible


class ReelOutlineTests(TestCase):
    def assert_absent(self, crop):
        self.assertIs(visible(crop, new=True), False)
        self.assertIs(visible(crop), False)

    def test_missing_and_invalid_captures(self):
        self.assertIsNone(visible(None))
        self.assertIsNone(visible(None, True))
        for shape in ((0, 360, 3), (36, 0, 3), (36, 360), (36, 360, 4), (6, 60, 3)):
            self.assert_absent(np.zeros(shape, np.uint8))
        self.assert_absent(np.zeros((36, 360, 3), np.float32))

    def test_1080p_empty_and_filled_band(self):
        crop = np.zeros((36, 360, 3), np.uint8)
        crop[[12, 24]] = 220
        self.assertTrue(visible(crop, True))
        self.assertTrue(visible(crop))
        for fill in ((220, 220, 220), (0, 165, 219)):
            crop[13:24] = fill
            self.assertFalse(visible(crop, True))
            self.assertTrue(visible(crop))

    def test_weak_resampled_opposite_edge_and_narrow_target_tick(self):
        crop = np.full((39, 360, 3), 5, np.uint8)
        crop[12], crop[13] = 100, 175
        crop[24:26] = 51
        crop[14:24, 308:312] = (220, 30, 20)
        self.assertTrue(visible(crop, True))
        crop[24:26] = 5
        self.assert_absent(crop)

    def test_snow_and_reel_caption_do_not_hide_the_progress_rail(self):
        # 1808x1018 Nightcap. During reeling the white caption enters the
        # last two rows of the padded crop over a light, translucent panel.
        crop = np.full((45, 350, 3), (82, 91, 101), np.uint8)
        crop[15], crop[16], crop[28] = 143, 204, 202
        crop[17:28] = 43
        crop[43:, 55:295:4] = 245
        self.assertTrue(visible(crop, new=True))
        for end in (80, 140, 320):
            crop[17:28, :end] = 255
            self.assertTrue(visible(crop))
            self.assertFalse(visible(crop, new=True))
        crop[15:17] = 82
        self.assert_absent(crop)

    def test_broad_extra_line_still_rejects_an_apparent_rail(self):
        crop = np.full((45, 350, 3), 82, np.uint8)
        crop[[16, 28]] = 210
        crop[43, 35:-35] = 147
        self.assert_absent(crop)

    def test_moving_rail_inside_larger_noncontiguous_capture(self):
        for top, bottom in ((17, 35), (18, 35), (26, 43), (30, 48)):
            with self.subTest(rows=(top, bottom)):
                image = np.full((80, 600, 3), 65, np.uint8)
                crop = image[10:64, 40:554]
                crop[[top, bottom]] = 168
                crop[top:bottom + 1, :24] = 0
                crop[top + 1:bottom, 440:443] = (247, 0, 0)
                self.assertTrue(visible(crop, True))
                self.assertTrue(visible(crop))
                crop[top + 1:bottom, 35:320] = (30, 201, 140)
                self.assertFalse(visible(crop, True))
                self.assertTrue(visible(crop))

    def test_bright_floor_shadow_and_repeated_lines_are_not_a_rail(self):
        floor = np.full((54, 514, 3), (224, 238, 250), np.uint8)
        self.assert_absent(floor)
        floor[29:36] = 170
        floor[32:34, :90] = 80
        self.assert_absent(floor)
        for period in (2, 6, 9, 18):
            floor.fill(15)
            floor[::period] = 230
            self.assert_absent(floor)

    def test_gap_length_width_and_direction_must_agree(self):
        for rows in ((12,), (12, 13), (12, 17), (4, 30), (0, 12)):
            crop = np.zeros((36, 360, 3), np.uint8)
            crop[list(rows)] = 215
            self.assert_absent(crop)
        crop = np.zeros((36, 360, 3), np.uint8)
        crop[12, :255] = 215
        crop[24, 105:] = 215
        self.assert_absent(crop)
        crop[[12, 24]] = 215
        self.assert_absent(crop.transpose(1, 0, 2))
        self.assert_absent(crop[:, :35])
        self.assert_absent(255 - crop)
