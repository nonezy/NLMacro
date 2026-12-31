"""Portal crossings use only synthetic frames and an in-memory clock."""
from itertools import chain, repeat
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

import event_crafting as craft
import game
from linux_desktop import Window
import quest_actions
import quest_routes
import stella_portal as portal


def running():
    return False


class PortalImages(TestCase):
    def test_outside_and_inside_require_different_geometry(self):
        image = np.full((80, 160, 3), 34, np.uint8)
        image[:, 6:23] = (151, 92, 24)
        cv2.circle(image, (81, 37), 36, (40, 153, 222), -1)
        cv2.circle(image, (81, 37), 26, (231, 236, 254), -1)
        interior = np.full_like(image, 34)
        cv2.circle(interior, (110, 30), 61, (73, 195, 228), -1)
        cv2.circle(interior, (110, 30), 26, (231, 236, 254), -1)
        for height in (446, 558, 631, 670, 893):
            for src, expected in ((image, "entrance"), (interior, "exit")):
                self.assertEqual(portal.view(cv2.resize(src, (2*height, height))), expected)
        image[:, 6:23] = 34
        self.assertIsNone(portal.view(image))
        interior[interior[:, :, 0] > 170] = 34
        self.assertIsNone(portal.view(interior))

    def test_sky_and_snow_are_not_the_portal(self):
        frame = np.full((80, 160, 3), (83, 171, 230), np.uint8)
        frame[52:] = (244, 249, 253)
        self.assertIsNone(portal.view(frame))
        self.assertEqual(portal.view(frame * 0), "fade")
        for missing in (None, frame[0], frame[:, :40], frame[:0], frame[:, :, :1]):
            self.assertIsNone(portal.view(missing))

    def test_snow_at_the_pier_with_a_bronze_wall_is_not_an_entrance(self):
        frame = np.full((80, 160, 3), 34, np.uint8)
        frame[:, 6:23] = (151, 92, 24)
        frame[10:42, 51:119] = (42, 163, 232)
        frame[42:, 51:119] = (211, 232, 241)
        self.assertIsNone(portal.view(frame))

    def test_full_sanctuary_name_and_gold_required(self):
        image = np.full((320, 640, 3), 36, np.uint8)
        with patch.object(portal.ocr, "read_word", return_value="Stello's Sonctuory") as read:
            self.assertIsNone(portal.view(image))
            read.assert_not_called()
            image[8:17, 246:391] = (253, 213, 94)
            self.assertEqual(portal.view(image), "title")
            for title in ("Stella", "Stella's Sanctu", "Leaving Stella's Sanctuary"):
                read.return_value = title
                self.assertIsNone(portal.view(image))

    def test_capture_is_relative_to_the_game_not_the_monitor(self):
        window = Window("game", -1500, 100, 1600, 900)
        with patch.object(game, "grab", return_value=None) as grab:
            self.assertIsNone(portal._observe(window))
            grab.assert_called_once_with((-1258, 244, -142, 802))
            self.assertIsNone(portal._observe(Window("game", 0, 0, 660, 900)))
            self.assertEqual(grab.call_count, 1)

    def test_narrow_client_is_padded_inside_the_capture_only(self):
        window = Window("game", 125, 10, 1714, 1428)
        with (patch.object(game, "grab", return_value=np.full((885, 1714, 3), 26, np.uint8)) as grab,
              patch.object(portal, "view", return_value=None) as view):
            self.assertIsNone(portal._observe(window))
            grab.assert_called_once_with((125, 238, 1839, 1123))
            frame = view.call_args.args[0]
            self.assertEqual(frame.shape, (885, 1770, 3))
            self.assertTrue((frame[:, 28:-28] == 26).all())
            self.assertFalse(frame[:, :28].any())
            self.assertFalse(frame[:, -28:].any())


class Crossing(TestCase):
    def setUp(self):
        self.window = Window("game", 0, 0, 1808, 1018)
        self.now = 0.
        self.enterContext(patch.object(portal, "time", SimpleNamespace(monotonic=lambda: self.now)))
        self.focus = self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.enterContext(patch.object(portal.fishing, "wait_seconds", side_effect=self.advance))
        self.observe = self.enterContext(patch.object(portal, "_observe"))
        self.walk = self.enterContext(patch.object(portal.fishing, "walk", return_value=True))
        self.report = Mock()

    def advance(self, seconds, halt):
        self.now += .25
        return not halt()

    def cross(self, states, vip=True, halt=running):
        self.observe.side_effect = chain(states, repeat(None))
        return portal.cross(self.window, vip, halt, self.report)

    def test_normal_transition_never_adds_a_step(self):
        self.assertTrue(self.cross(["entrance", "fade", "fade", "exit", "exit"]))
        self.assertGreaterEqual(self.now, 1.)
        self.walk.assert_not_called()

    def test_missing_portal_hint_only_when_no_sign_of_a_transition(self):
        for language, hint in (("ru", "голубой портал"), ("en", "blue portal")):
            with self.subTest(language=language), patch("event_actions.language", return_value=language):
                self.assertIsNone(self.cross([], vip=False))
                self.assertIn(hint, self.report.call_args.args[0])
                for state in ("entrance", "fade", "exit", "title"):
                    self.assertIs(self.cross([state], vip=False), False)
                    self.assertNotIn(hint, self.report.call_args.args[0])
        self.walk.assert_not_called()

    def test_missing_fade_requires_a_complete_title_twice(self):
        self.assertFalse(self.cross(["entrance", "exit", "exit", "title", None]))
        self.assertTrue(self.cross([None, None, "exit", "title", "title"]))
        self.walk.assert_not_called()

    def test_each_speed_gets_at_most_one_confirmed_correction(self):
        for vip, step in ((True, .4), (False, .5)):
            self.walk.reset_mock()
            self.assertTrue(self.cross(["entrance"]*10 + ["fade"]*3 + ["exit"]*2, vip))
            self.walk.assert_called_once_with([(0., "down", "s"), (step, "up", "s")], running)

    def test_unclear_result_cannot_trigger_a_second_step(self):
        self.assertFalse(self.cross(repeat("entrance")))
        self.walk.assert_called_once()
        self.assertLessEqual(self.now, 7.5)

    def test_lost_focus_stop_or_changed_view_prevents_step(self):
        self.assertFalse(self.cross(["entrance"]*9 + ["fade"]))
        self.assertFalse(self.cross(["entrance"]*9 + ["title"]))
        self.assertFalse(self.cross(["exit"] + ["entrance"]*14))
        self.assertFalse(self.cross(["fade"] + ["entrance"]*14))
        stop_at = self.now + 2
        self.assertFalse(self.cross(repeat("entrance"), halt=lambda: self.now >= stop_at))
        self.report.side_effect = lambda _: setattr(self.focus, "return_value", None)
        self.assertFalse(self.cross(repeat("entrance")))
        self.walk.assert_not_called()

    def test_unrelated_fade_or_partial_title_does_not_authorize_departure(self):
        self.assertFalse(self.cross(["fade"]*3 + ["exit"]*4))
        self.assertFalse(self.cross(["title", None, "title"]))
        self.walk.assert_not_called()

    def test_only_confirmed_portal_preserves_the_cauldron_or_delivery_tail(self):
        for vip in (True, False):
            for path in (craft.route(vip), quest_routes.npc_route("Stella", vip)):
                self.walk.reset_mock()
                self.observe.side_effect = iter(["entrance", "fade", "fade", "exit", "exit"])
                self.assertTrue(craft.walk_to_stella(path, vip, running, self.report))
                first, last = (call.args[0] for call in self.walk.call_args_list)
                self.assertEqual(first, craft.route(vip)[:-2])
                self.assertEqual(first[-1][1:], ("up", "s"))
                self.assertEqual(last[0], (0., "down", "a"))
                self.assertEqual(len(first)+len(last), len(path))
                for (time, op, key), (stamp, action, original) in zip(last, path[len(first):]):
                    self.assertAlmostEqual(time, stamp - path[len(first)][0])
                    self.assertEqual((op, key), (action, original))

    def test_delivery_stops_without_a_transition(self):
        with patch.object(quest_actions, "_prepare_walk", return_value=True):
            self.observe.return_value = None
            self.assertFalse(quest_actions._approach(quest_routes.npc_route("Stella", False),
                                                     running, self.report, stella_vip=False))
        self.walk.assert_called_once_with(craft.route(False)[:-2], running)
