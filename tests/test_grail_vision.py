"""Overhead Grail checks must fail closed on unrelated terrain and UI."""
from unittest import TestCase

import cv2
import numpy as np

from grail_vision import (
    at_grail, beam_position, below_vip_ladder, falling_at_bench, grail_ledge,
    grail_position, missed_left_ledge, upper_ledge, upper_stairs,
)


def beam(end, lateral=0, metal=True):
    y, x = np.indices((508, 904))
    y -= 254
    x -= 452
    ridges = ((x + y) % 18 <= 3) | ((x - y) % 18 <= 3)
    floor = np.where(ridges & metal, 55, 96).astype(np.uint8)
    rgb = cv2.cvtColor(floor, cv2.COLOR_GRAY2RGB)
    along = abs(x - lateral + .075 * (y + 61)) < 13
    rgb[along & (y < end)] = (150, 100, 50)
    return rgb


def ladder_scene(mask, color=(94, 49, 18)):
    rgb = np.full((800, 1440, 3), 9, np.uint8)
    crop = np.full((280, 440, 3), 9, np.uint8)
    crop[mask] = color
    rgb[120:672, 280:1160] = cv2.resize(crop, (880, 552))
    return rgb


def cup(x_offset=40, shape="cup", prompt=False):
    y, x = np.indices((256, 456))
    x = abs(x - 228 - x_offset) / 32
    y = abs(y - 128) / 32
    water = x + y <= 1.2
    if shape == "cup":
        water &= abs(x - y) <= .8
    elif shape == "circle":
        water = x*x + y*y < 1.
    rgb = np.zeros((256, 456, 3), np.uint8)
    rgb[water] = (120, 209, 250)
    if prompt:
        rgb[118:139, 125:335] = 238
    return rgb


def sidebar_cup(*, metal=True, notches=True):
    # Synthetic water with a shallow notch next to the button strip.
    rgb = np.zeros((508, 902, 3), np.uint8)
    water = np.array([(80, 0), (54, 0), (1, 44), (6 if notches else 1, 61),
                      (1, 74), (1, 94), (19, 116), (47, 118), (108, 68),
                      (95, 52), (114, 37)], np.int32)
    cv2.fillPoly(rgb, [water + [35, 173]], (120, 209, 250))
    if metal:
        y, x = np.indices((82, 84))
        ridges = ((x+y) % 18 <= 3) | ((x-y) % 18 <= 3)
        rgb[190:272, 246:330] = np.where(ridges, 55, 96)[:, :, None]
    return rgb


class GrailVision(TestCase):
    def test_vip_ladder_needs_a_full_wall_and_ground_at_character_height(self):
        y, x = np.indices((400, 720))
        for pitch, expected in ((9, True), (10, True), (11, True), (18, False)):
            floor = np.where((x % pitch < 5) & (y % pitch < 5), 130, 105).astype(np.uint8)
            rgb = cv2.cvtColor(floor, cv2.COLOR_GRAY2RGB)
            self.assertFalse(below_vip_ladder(rgb))  # There is no wall.
            rgb[:, :340] = 45
            for size in ((720, 400), (1440, 800)):
                self.assertIs(below_vip_ladder(cv2.resize(rgb, size)), expected)
            rgb[60:140, 400:] = 10
            self.assertFalse(below_vip_ladder(rgb))

    def test_vip_ladder_still_reads_floor_pitch_across_a_dark_platform_edge(self):
        y, x = np.indices((400, 720))
        for pitch, expected in ((9, True), (11, True), (13, False), (18, False)):
            floor = np.where((x % pitch < 5) & (y % pitch < 5), 207, 181).astype(np.uint8)
            rgb = cv2.cvtColor(floor, cv2.COLOR_GRAY2RGB)
            rgb[:, :340] = 55
            rgb[221:223, 464:570] = 12
            rgb[220:330, 450:477] = 12
            self.assertIs(below_vip_ladder(rgb), expected)

    def test_vip_ladder_in_darkness_needs_both_rails_and_receding_rungs(self):
        y, x = np.indices((280, 440))
        top = (np.abs(y - (126 + .38 * x)) < 8) & (x < 140)
        low = (np.abs(y - (315 - .50 * x)) < 8) & (x < 140)
        middle = (y >= 183) & (y < 238)
        rungs = middle & np.logical_or.reduce([
            (x >= a) & (x < b) for a, b in ((0, 10), (27, 52), (63, 81), (88, 100), (106, 115), (120, 130))
        ])

        full = top | low | rungs
        for size in ((720, 400), (1440, 800), (1920, 1080)):
            self.assertTrue(below_vip_ladder(cv2.resize(ladder_scene(full), size)))
        self.assertFalse(below_vip_ladder(ladder_scene(top | rungs)))
        self.assertFalse(below_vip_ladder(ladder_scene(low | rungs)))
        self.assertFalse(below_vip_ladder(ladder_scene(top | low | (middle & (x < 140)))))
        stripes = middle & (x < 140) & (x % 28 < 14)
        self.assertFalse(below_vip_ladder(ladder_scene(top | low | stripes)))
        self.assertFalse(below_vip_ladder(ladder_scene(full, (69, 69, 69))))
        self.assertFalse(below_vip_ladder(ladder_scene(full)[:, ::-1]))

    def test_vip_ladder_close_view_needs_both_rails_and_receding_rungs(self):
        y, x = np.indices((280, 440))
        top = (abs(y - (72 + .65*x)) < 13) & (x > 44) & (x < 180)
        low = (abs(y - (376 - .78*x)) < 9) & (x > 119) & (x < 180)
        between = (y >= 184) & (y < 236)
        rungs = between & np.logical_or.reduce([
            (x >= a) & (x < b) for a, b in ((52, 83), (91, 111), (116, 128), (133, 142), (147, 155))
        ])

        full = top | low | rungs
        for size in ((720, 400), (1440, 800), (1808, 1018), (2560, 1440)):
            self.assertTrue(below_vip_ladder(cv2.resize(ladder_scene(full), size)))
        stripes = between & (x < 165) & (x % 28 < 14)
        for mask in (top | rungs, low | rungs, top | low | stripes,
                     top | low | (between & (x < 164)), full & (x < 111)):
            self.assertFalse(below_vip_ladder(ladder_scene(mask)))
        self.assertFalse(below_vip_ladder(ladder_scene(full, (69, 69, 69))))
        self.assertFalse(below_vip_ladder(ladder_scene(full)[:, ::-1]))

    def test_vip_bench_requires_sustained_motion_away_from_the_avatar(self):
        rng = np.random.default_rng(42)
        floor = cv2.resize(rng.integers(30, 150, (127, 226, 3), dtype=np.uint8), (904, 508))
        noise = [rng.integers(30, 150, floor.shape, dtype=np.uint8) for _ in range(3)]
        self.assertFalse(falling_at_bench(*noise))
        b, c = (np.roll(floor, d, axis=0) for d in (30, 70))
        self.assertTrue(falling_at_bench(floor, b, c))
        self.assertFalse(falling_at_bench(floor, b, floor))
        self.assertFalse(falling_at_bench(floor, b, b))
        self.assertFalse(falling_at_bench(floor, floor + 30, floor + 55))
        for frame in (b, c):
            frame[:, :345] = floor[:, :345]
            frame[:, 559:] = floor[:, 559:]
        self.assertFalse(falling_at_bench(floor, b, c))

    def test_vip_checks_ignore_blank_incomplete_or_resized_views(self):
        rgb = np.zeros((508, 904, 3), np.uint8)
        for bad in (None, rgb, rgb[:, :650], rgb[:200], rgb[:, :, 0], rgb[:-1]):
            self.assertFalse(below_vip_ladder(bad))
            self.assertFalse(falling_at_bench(bad, rgb, rgb))
            self.assertFalse(falling_at_bench(rgb, bad, rgb))
            self.assertFalse(falling_at_bench(rgb, rgb, bad))

    def test_second_landing_with_sky_at_left_requires_two_distinct_plates(self):
        y, x = np.indices((508, 904))
        plate = np.where(((x + y) % 28 < 4) | ((x - y) % 28 < 4), 35, 72).astype(np.uint8)
        floor = cv2.cvtColor(plate, cv2.COLOR_GRAY2RGB)
        rgb = np.full_like(floor, 40)
        rgb[197:231, 275:321] = floor[197:231, 275:321]
        self.assertFalse(grail_ledge(rgb, second=True))
        rgb[195:235, 330:376] = floor[195:235, 330:376]
        self.assertTrue(grail_ledge(rgb, second=True))
        self.assertFalse(grail_ledge(rgb))
        rgb[248:290, 330:395] = floor[248:290, 330:395]
        self.assertFalse(grail_ledge(rgb, second=True))

    def test_sand_storm_tints_the_wall_behind_the_end_of_the_landing(self):
        rgb = beam(24)
        wood = rgb[..., 0] == 150
        rgb[..., 0] += 12
        rgb[:254, 417:438, 0] += 4
        rgb[322:, :, 0] += 8
        rgb[wood] = (70, 56, 49)
        self.assertEqual(beam_position(rgb), (0, 0))
        # A break in the middle of the beam isn't its end.
        rgb[300:322, 442:461] = (70, 56, 49)
        self.assertIsNone(beam_position(rgb))

    def test_dim_red_tread_and_highlight_on_left_wall(self):
        red, blue = beam(24), beam(26, 7)
        for rgb, face, edge, wood in [(red, (7, 3, 4), (3, 3, 4), (32, 10, 6)),
                                      (blue, (14, 20, 24), (7, 11, 17), (22, 15, 16))]:
            ridges, timber = rgb[..., 0] == 55, rgb[..., 0] == 150
            rgb[:] = face
            rgb[ridges] = edge
            rgb[timber] = wood
        blue[173:214, 407:414] = (20, 18, 14)
        self.assertEqual(beam_position(red), (0, 0))
        self.assertEqual(beam_position(blue), (7, 0))

    def test_dim_red_landing_against_a_blue_background(self):
        rgb = beam(24)
        floor = rgb[..., 0] == 96
        wood = rgb[..., 0] == 150
        rgb[:] = (2, 3, 5)
        area = np.zeros_like(wood)
        area[210:318, 398:513] = True
        rgb[area & floor] = (5, 3, 5)
        rgb[wood] = (26, 7, 3)
        self.assertEqual(beam_position(rgb), (0, 0))
        rgb[area & floor] = (2, 3, 5)
        self.assertIsNone(beam_position(rgb))

    def test_snowy_wall_glint_outside_the_beam(self):
        rgb = beam(24)
        rgb[173:214, 407:408] = (150, 100, 50)
        self.assertEqual(beam_position(rgb), (0, 0))
        # A second stripe inside the possible beam width is ambiguous.
        rgb[173:214, 429:432] = (150, 100, 50)
        self.assertIsNone(beam_position(rgb))

    def test_orange_metal_in_heaven_is_brighter_than_the_beam(self):
        for end, length in [(25, 0), (82, 82)]:
            rgb = beam(end)
            landing = np.indices(rgb.shape[:2])[0] > 232
            ridges = landing & (rgb[..., 0] == 55)
            face = landing & (rgb[..., 0] == 96)
            rgb[ridges] = (195, 141, 107)
            rgb[face] = (230, 164, 124)
            self.assertEqual(beam_position(rgb)[1], length)

    def test_sunlit_platform_beside_beam_does_not_shift_its_center(self):
        # In HEAVEN both the ground ahead and the raised tread on the right
        # can be more orange than the beam itself.
        for end, offset in ((16, 7), (85, 0), (16, -18), (85, 15)):
            rgb = beam(end, lateral=offset)
            y, x = np.indices(rgb.shape[:2])
            orange = (y > 229) | ((x > 452 + 12 + offset) & (y > 168))
            face, wood = rgb[..., 0] == 96, rgb[..., 0] == 150
            rgb[:] = (195, 207, 220)
            rgb[face] = (213, 230, 244)
            rgb[orange] = (196, 128, 99)
            rgb[orange & face] = (230, 167, 130)
            if end == 16:
                # The shaded vertical side of the platform is brown too.
                rgb[310:323, 420:480] = (145, 78, 63)
            rgb[wood] = (157, 102, 65)
            with self.subTest(end=end, offset=offset):
                position = beam_position(rgb)
                if offset in (-18, 15):
                    self.assertIsNone(position)
                else:
                    self.assertIsNotNone(position)
                    self.assertLessEqual(abs(position[0] - offset), 1)
                    self.assertEqual(position[1], end if end > 44 else 0)

    def test_tip_position_measures_remaining_travel(self):
        for end, length in [(17, 0), (82, 82), (136, 136)]:
            for h in (508, 1018):
                view = cv2.resize(beam(end), (round(h*16/9), h))
                pos = beam_position(view)
                self.assertIsNotNone(pos)
                self.assertLessEqual(abs(pos[0]), 1)
                self.assertLessEqual(abs(pos[1] - length), 1)

    def test_rejects_misaligned_beam_unseen_exit_and_plain_ground(self):
        for view in (beam(25, -16), beam(90, 15), beam(210), beam(36, metal=False),
                     beam(95, metal=False), None, np.zeros((240, 368, 3), np.uint8)):
            self.assertIsNone(beam_position(view))

    def test_right_edge_of_beam_requires_a_landing_already_underfoot(self):
        x, remaining = beam_position(beam(24, -12))
        self.assertLessEqual(abs(x + 12), 1)
        self.assertEqual(remaining, 0)
        self.assertIsNone(beam_position(beam(82, -12)))
        self.assertIsNone(beam_position(beam(24, -12, metal=False)))

    def test_partial_name_tag_only_confirms_metal_underfoot(self):
        for tip, metal, expected in [(24, True, True), (82, True, False), (24, False, False)]:
            view = beam(tip, -6, metal=metal)
            # The lower part of the near stripe is missing a few columns.
            view[189:213, 446:451] = (120, 132, 210)
            result = beam_position(view)
            self.assertEqual(result is not None, expected)
            if expected:
                self.assertEqual(result[1], 0)
                view[:213, 446:451] = (120, 132, 210)
                self.assertIsNone(beam_position(view))

    def test_bright_title_only_at_the_exit_of_a_continuous_beam(self):
        for tip, metal, expected in [(20, True, True), (84, True, False), (20, False, False)]:
            rgb = beam(tip, lateral=4, metal=metal)
            rgb[166:215, 431:475] = (120, 115, 211)
            position = beam_position(rgb)
            self.assertEqual(position is not None, expected)
            if expected:
                self.assertEqual(position[1], 0)
                self.assertLessEqual(abs(position[0] - 4), 1)
                rgb[95:166, 429:434] = (150, 100, 50)
                self.assertIsNone(beam_position(rgb))

    def test_name_and_small_reflection_require_independent_landing_checks(self):
        for tip, metal, expected in [(24, True, True), (82, True, False), (24, False, False)]:
            view = beam(tip, 3, metal=metal)
            view[189:213, 446:451] = (120, 132, 210)
            view[189:213, 479:484] = (150, 100, 50)
            view[233:272, 481:505] = (92, 130, 205)
            result = beam_position(view)
            self.assertEqual(result is not None, expected)
            if expected:
                self.assertEqual(result[1], 0)
                view[272:316, 464:517] = (92, 130, 205)
                self.assertIsNone(beam_position(view))

    def test_cup_is_visible_with_and_without_the_prompt(self):
        for prompt in (True, False):
            self.assertTrue(at_grail(grail_position(cup(prompt=prompt))))
            self.assertTrue(at_grail(grail_position(cv2.resize(cup(-32, prompt=prompt), (1808, 1018)))))

    def test_dim_vip_water_requires_the_whole_pending_roll_panel(self):
        def overlay(image):
            image = cv2.resize(image, (900, 508), interpolation=cv2.INTER_AREA)
            image = cv2.convertScaleAbs(image, alpha=.8)
            for x, color in ((360, (103, 166, 245)), (540, (244, 87, 91))):
                image[429:435, x-10:x+10] = color
                for dx in (-68, 61):
                    for y in (418, 440):
                        image[y:y+2, x+dx:x+dx+6] = color
            return image

        frame = overlay(cup(-147))
        original = frame.copy()
        position = grail_position(frame, vip=True)
        self.assertIsNotNone(position)
        clear = cv2.resize(cup(-147), (900, 508), interpolation=cv2.INTER_AREA)
        np.testing.assert_allclose(position, grail_position(clear, vip=True), atol=1/508)
        self.assertFalse(at_grail(position))
        np.testing.assert_array_equal(frame, original)
        # Thin corners lose saturation or only retain a few pixels after
        # resampling. A missing corner or a handful of specks is not a panel.
        faint = frame.copy()
        faint[418:420, 292:298] = (63, 107, 165)
        faint[418:420, 472:478] = 0
        faint[418, 472:475] = (158, 66, 64)
        self.assertIsNotNone(grail_position(faint, vip=True))
        for dx in (-68, 61):
            for y in (418, 440):
                faint[y:y+2, 360+dx:366+dx] = 0
                faint[y, 360+dx:363+dx] = (103, 166, 245)
        self.assertIsNone(grail_position(faint, vip=True))
        self.assertIsNone(grail_position(frame))
        self.assertIsNone(grail_position(overlay(cup(shape="circle")), vip=True))
        self.assertIsNone(grail_position(overlay(np.maximum(cup(-60), cup(54))), vip=True))
        snow = cup()
        snow[snow[..., 2] > 0] = (157, 202, 229)
        self.assertIsNone(grail_position(overlay(snow), vip=True))
        for area in ((418, 420, 292, 298), (429, 435, 530, 550), (415, 446, 285, 615)):
            top, bottom, left, right = area
            partial = frame.copy()
            partial[top:bottom, left:right] = 0
            self.assertIsNone(grail_position(partial, vip=True))

    def test_regular_low_landing_with_flat_notches_is_for_correction_only(self):
        # The lower and right cutouts each end in a short straight edge.
        water = np.array([(87, 0), (75, 10), (60, 0), (3, 46), (13, 60), (0, 71),
                          (35, 110), (44, 102), (51, 102), (64, 112), (123, 61),
                          (113, 50), (113, 44), (123, 36)], np.int32)
        rgb = np.zeros((508, 902, 3), np.uint8)
        cv2.fillPoly(rgb, [water + (199, 115)], (130, 197, 245))
        point = grail_position(rgb)
        self.assertIsNotNone(point)
        self.assertAlmostEqual(point[0], -.374, delta=.005)
        self.assertAlmostEqual(point[1], -.162, delta=.005)
        self.assertFalse(at_grail(point))
        self.assertIsNone(grail_position(rgb, vip=True))
        self.assertIsNone(grail_position(np.roll(rgb, (82, 190), axis=(0, 1))))

        # A blue patch missing both opposite corners must not steer.
        water[7:9, 1] = 110
        water[11:13, 0] = 123
        rgb.fill(0)
        cv2.fillPoly(rgb, [water + (199, 115)], (130, 197, 245))
        self.assertIsNone(grail_position(rgb))

    def test_from_the_ladder_the_cup_is_visible_but_out_of_reach(self):
        pos = grail_position(cup(-147))
        self.assertAlmostEqual(pos[0], -147/256, places=2)
        self.assertFalse(at_grail(pos))

    def test_far_vip_cup_requires_a_level_unclipped_view_and_does_not_confirm_arrival(self):
        frame = cup(-175)
        self.assertIsNone(grail_position(frame))
        point = grail_position(frame, vip=True)
        self.assertIsNotNone(point)
        assert point is not None
        self.assertAlmostEqual(point[0], -.684, places=2)
        self.assertFalse(at_grail(point))
        for bad in (cup(-181), np.roll(frame, 14, axis=0), np.roll(frame, -14, axis=0),
                    frame[:, 27:-27], np.maximum(frame, cup(50))):
            self.assertIsNone(grail_position(bad, vip=True))

    def test_similar_colours_and_distant_cup_do_not_count(self):
        for view in (cup(88), cup(shape="diamond"), cup(shape="circle"), None,
                     np.zeros((508, 904, 3), np.uint8)):
            self.assertFalse(at_grail(grail_position(view)))

    def test_vip_sidebar_cup_needs_metal_rim_and_two_opposing_notches(self):
        view = sidebar_cup()
        self.assertIsNone(grail_position(view))
        point = grail_position(view, vip=True)
        assert point is not None
        self.assertAlmostEqual(point[0], -.705, places=2)
        self.assertFalse(at_grail(point))
        for bad in (sidebar_cup(metal=False), sidebar_cup(notches=False),
                    np.roll(view, -12, axis=1), np.roll(view, 60, axis=0)):
            self.assertIsNone(grail_position(bad, vip=True))

    def test_reject_ambiguous_cups_and_blue_snow(self):
        snow = cup()
        snow[snow[..., 2] > 0] = (157, 202, 229)
        self.assertIsNone(grail_position(snow))
        self.assertIsNone(grail_position(np.maximum(cup(-60), cup(54))))

    def test_upper_checkpoints_require_distinct_treads_and_gaps(self):
        for view in (None, beam(0), cup(), np.zeros((508, 904, 3), np.uint8),
                     np.full((508, 904, 3), 255, np.uint8)):
            self.assertFalse(upper_ledge(view))
            self.assertFalse(upper_stairs(view))
            self.assertFalse(missed_left_ledge(view))

    def test_upper_ledge_gap_avoids_the_avatar_effect(self):
        rgb = np.zeros((508, 904, 3), np.uint8)
        crop = rgb[194:440, 292:452]
        metal = beam(0)[194:440, 292:452]
        crop[170:] = metal[170:]
        crop[71:100, 56:118] = metal[71:100, 56:118]
        self.assertTrue(upper_ledge(rgb))
        crop[99:128] = metal[99:128]
        self.assertFalse(upper_ledge(rgb))

    def test_upper_stairs_ignore_snow_beside_the_top_step(self):
        y, x = np.indices((370, 210))
        plate = ((x+y) % 18 <= 3) | ((x-y) % 18 <= 3)
        metal = np.where(plate, 52, 94).astype(np.uint8)
        rgb = np.zeros((508, 904, 3), np.uint8)
        crop = rgb[34:404, 372:582]
        for rows, cols in ((slice(21, 82), slice(48, 71)),
                           (slice(8, 39), slice(94, 165)),
                           (slice(329, 365), slice(121, 198))):
            crop[rows, cols] = metal[rows, cols, None]
        self.assertTrue(upper_stairs(rgb))
        crop[26:68, 12:38] = 155 + metal[26:68, 12:38, None]
        self.assertTrue(upper_stairs(rgb))
        crop[266:299, 34:171] = metal[266:299, 34:171, None]
        self.assertFalse(upper_stairs(rgb))

    def test_wall_miss_needs_both_plates_and_their_spacing(self):
        y, x = np.indices((508, 904))
        plate = ((x+y) % 18 <= 3) | ((x-y) % 18 <= 3)
        floor = np.where(plate, 52, 94).astype(np.uint8)
        metal = cv2.cvtColor(floor, cv2.COLOR_GRAY2RGB)
        rgb = np.zeros_like(metal)
        rgb[322:456, 130:255] = metal[322:456, 130:255]
        self.assertFalse(missed_left_ledge(rgb))
        # The small tab at the far right drops out of view when standing
        # on the bottom step. Both main plates are still in place.
        rgb[185:295, 602:728] = metal[185:295, 602:728]
        self.assertTrue(missed_left_ledge(rgb))
        rgb[300:390, 320:407] = metal[300:390, 320:407]
        self.assertFalse(missed_left_ledge(rgb))
