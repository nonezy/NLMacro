"""Synthetic viewport geometry and changes to the checked VIP walk only."""
import unittest

import cv2
import numpy as np

import grail_vision as gv


def deck(end, *, slope=.2, width=70, bottom=246):
    yy, xx = np.indices((720, 1280))
    im = np.full((720, 1280, 3), (55, 55, 65), dtype=np.uint8)
    d = bottom - yy
    board = (abs(xx - 640 - end - d*slope) <= width/2) & (d >= 0)
    im[board] = (168, 93, 52)
    return im


def metal(frame, x, y, w, h):
    a, b = np.indices((h, w))
    gray = np.where(((a+b) % 18 <= 3) | ((a-b) % 18 <= 3), 88, 174)
    frame[y:y+h, x:x+w] = gray[..., None]


def corner(y, tread=True):
    frame = np.full((720, 1280, 3), 31, np.uint8)
    metal(frame, 785, y, 77, 112)
    if not tread:
        frame[y:y+112, 785:862] = 164
    return frame


def scale(im, h):
    return cv2.resize(im, (round(im.shape[1]*h/720), h), interpolation=cv2.INTER_LINEAR)


class VipGeometry(unittest.TestCase):
    def test_shorter_step_needs_two_matching_tread_edges(self):
        def stairs(y, *, textured=True, brown=True):
            image = np.full((720, 1280, 3), (104, 72, 60) if brown else (60, 60, 60), np.uint8)
            if textured:
                metal(image, 471, y - 108, 121, 108)
            else:
                image[y-108:y, 471:592] = 146
            image[y-108:y, 471:592, 2] += 40
            return image

        for h in (508, 720, 1018, 1440):
            with self.subTest(height=h):
                front = scale(stairs(364), h)
                self.assertTrue(gv.vip_stair_shorter(front, scale(stairs(362), h)))
                for other in (stairs(354), stairs(315), stairs(364, textured=False),
                              stairs(364, brown=False), stairs(390)):
                    self.assertFalse(gv.vip_stair_shorter(front, scale(other, h)))
                self.assertFalse(gv.vip_stair_shorter(front, None))
                self.assertFalse(gv.vip_stair_shorter(front, scale(stairs(364), h+10)))

    def test_only_a_consistent_offset_at_the_bridge_exit_requires_a_left_step(self):
        for h in (540, 720, 1018, 1440):
            a = scale(deck(-54), h)
            b = scale(deck(-52), h)
            with self.subTest(height=h):
                self.assertTrue(gv.vip_bridge_right(a, b))
                self.assertFalse(gv.vip_bridge_right(a, scale(deck(-30), h)))
                self.assertFalse(gv.vip_bridge_right(a, scale(deck(-67), h)))
                for scene in (deck(-34), deck(-55, slope=0), deck(-51, width=116)):
                    view = scale(scene, h)
                    self.assertFalse(gv.vip_bridge_right(view, view))

    def test_bridge_end_near_avatar_is_distinct_from_a_continuing_board(self):
        for h in (540, 720, 900, 1018, 1080, 1440):
            with self.subTest(height=h):
                a = scale(deck(-58, bottom=289), h)
                b = scale(deck(-58, bottom=292), h)
                self.assertTrue(gv.vip_bridge_right(a, b))
                self.assertFalse(gv.vip_bridge_right(a, scale(deck(-58, bottom=360), h)))
                clear = scale(deck(-39, bottom=300), h)
                self.assertFalse(gv.vip_bridge_right(clear, clear))

    def test_warm_haze_still_requires_a_sloping_walkway_in_both_views(self):
        scene = deck(-57)
        copper = scene[..., 0] > 100
        scene[:] = (103, 91, 85)
        scene[copper] = (86, 62, 61)
        self.assertTrue(gv.vip_bridge_right(scene, scene))
        flat = scene.copy()
        flat[copper] = (85, 62, 61)
        self.assertFalse(gv.vip_bridge_right(scene, flat))
        self.assertFalse(gv.vip_bridge_right(flat, flat))

    def test_turn_only_adjusts_for_two_low_edges_over_tread(self):
        for h in (540, 720, 1018, 1440):
            a, b, good = (scale(corner(y), h) for y in (273, 274, 262))
            with self.subTest(height=h):
                self.assertGreater(gv.vip_turn_extension(a, b), 0)
                self.assertLessEqual(gv.vip_turn_extension(a, b), .080)
                self.assertEqual(gv.vip_turn_extension(good, good), 0)
                self.assertEqual(gv.vip_turn_extension(a, good), 0)
                ui = scale(corner(275, tread=False), h)
                self.assertEqual(gv.vip_turn_extension(ui, ui), 0)

    def test_dim_turn_needs_a_full_width_step_with_visible_ridges(self):
        for h in (540, 720, 1018, 1440):
            with self.subTest(height=h):
                short = scale(corner(295) // 16, h)
                near = scale(corner(296) // 16, h)
                amount = gv.vip_turn_extension(short, near)
                self.assertGreater(amount, .10)
                self.assertLess(amount, .14)
                for other in (corner(253), corner(295, False), corner(289)):
                    self.assertEqual(gv.vip_turn_extension(short, scale(other // 16, h)), 0.)
                dim = corner(295) // 16
                dim[295:, 826:] = 1
                partial = scale(dim, h)
                self.assertEqual(gv.vip_turn_extension(partial, partial), 0.)
                same = scale(np.full_like(dim, 8), h)
                self.assertEqual(gv.vip_turn_extension(same, same), 0.)
                weak = scale(corner(295) // 30, h)
                self.assertEqual(gv.vip_turn_extension(weak, weak), 0.)

    def test_far_corner_needs_a_full_tread_in_both_frames(self):
        # A missed approach put the tread 54 px above centre instead of 107.
        for h in (540, 720, 1018, 1440):
            low, close, high, flat, below = (scale(im, h) for im in (
                corner(306), corner(307), corner(253), corner(306, False), corner(331)))
            with self.subTest(height=h):
                extra = gv.vip_turn_extension(low, close)
                self.assertGreater(extra, .130)
                self.assertLessEqual(extra, .150)
                for other in (high, flat, below):
                    self.assertEqual(gv.vip_turn_extension(low, other), 0.)
                    self.assertEqual(gv.vip_turn_extension(other, other), 0.)

    def test_wrong_ledge_requires_both_plates_to_be_displaced_in_both_frames(self):
        wrong = np.full((720, 1280, 3), 22, np.uint8)
        metal(wrong, 700, 450, 176, 178)
        right = np.full_like(wrong, 22)
        metal(right, 390, 475, 145, 149)
        metal(right, 865, 340, 140, 158)
        for h in (540, 720, 1018, 1440):
            a, b = scale(wrong, h), scale(right, h)
            with self.subTest(height=h):
                self.assertTrue(gv.missed_vip_corner(a, a))
                self.assertFalse(gv.missed_vip_corner(a, b))
                self.assertFalse(gv.missed_vip_corner(b, b))
                whole = right.copy()
                metal(whole, 0, 0, 1280, 720)
                self.assertFalse(gv.missed_vip_corner(whole, whole))

    def test_lower_steps_need_two_views_of_the_same_failure(self):
        steps = np.full((720, 1280, 3), 24, np.uint8)
        metal(steps, 602, 198, 155, 83)
        metal(steps, 648, 355, 135, 95)
        metal(steps, 482, 305, 125, 80)
        corner = np.full_like(steps, 24)
        metal(corner, 700, 450, 176, 178)
        ambiguous = steps.copy()
        metal(ambiguous, 863, 374, 151, 129)
        for h in (540, 720, 900, 1018, 1080, 1440):
            with self.subTest(height=h):
                view = scale(steps, h)
                self.assertTrue(gv.missed_vip_corner(view, view))
                for other in (corner, ambiguous, np.fliplr(steps)):
                    self.assertFalse(gv.missed_vip_corner(view, scale(other, h)))

    def test_unrelated_or_incomplete_views_are_inconclusive(self):
        for im in (None, np.zeros((720, 1280, 3), np.uint8),
                   np.zeros((1080, 1040, 3), np.uint8), np.zeros((480, 900), np.uint8)):
            self.assertFalse(gv.vip_bridge_right(im, im))
            self.assertFalse(gv.vip_turn_extension(im, im))
            self.assertFalse(gv.missed_vip_corner(im, im))
        self.assertFalse(gv.vip_bridge_right(deck(-54), scale(deck(-54), 1080)))
        self.assertFalse(gv.vip_turn_extension(corner(277), scale(corner(277), 1080)))
