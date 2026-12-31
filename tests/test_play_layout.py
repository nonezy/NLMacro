"""Synthetic title menus only. No desktop capture, vendor profiles or input."""
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

import play_layout


def synthetic_menu(width, height, *, origin=None, size=None, play="Play",
                   header="Changelogs", colour=(30, 157, 250), border=True):
    """Render a framed action and heading. Return RGB and exclusive client box."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    w, h = size or (max(168, round(.29 * height)), max(34, round(.058 * height)))
    x, y = origin or ((width - w) // 3, round(height * .64))
    frame[y-h:y+h, x:x+w] = (16, 20, 33)
    if border:
        frame[y:y+h, x:x+w] = (174, 193, 237)
        frame[y+2:y+h-2, x+2:x+w-2] = (16, 20, 33)

    def label(text, cx, cy, scale, ink):
        if not text:
            return
        font = cv2.FONT_HERSHEY_SIMPLEX
        thickness = max(1, round(1.45 * scale))
        (tw, th), base = cv2.getTextSize(text, font, scale, thickness)
        cv2.putText(frame, text, (cx - tw // 2, cy + (th - base) // 2),
                    font, scale, ink, thickness, cv2.LINE_AA)

    label(play, x + w // 2, y + h // 2, .019 * h, colour)
    label(header, x + round(.28 * w), y - h // 2, .0025 * w, (240, 240, 240))
    return frame, (x, y, x + w, y + h)


class PlayLayoutTests(TestCase):
    def test_exact_box_can_move_within_the_same_client(self):
        for origin in ((24, 191), (890, 632), (511, 351)):
            with self.subTest(origin=origin):
                rgb, box = synthetic_menu(1280, 720, origin=origin)
                self.assertEqual(play_layout.locate(rgb), box)
                padded = np.pad(rgb, ((0, 0), (12, 12), (0, 0)))
                self.assertEqual(play_layout.locate(padded[:, 12:-12]), box)

    def test_both_distinct_whole_labels_and_blue_ink_are_required(self):
        for changes in ({"play": ""}, {"header": ""}, {"play": "Buy"}, {"play": "Play now"},
                        {"header": "Join"}, {"header": "Changelogs now"}, {"header": "hangelog"},
                        {"colour": (230, 120, 35)}, {"colour": (225, 225, 225)}, {"border": False}):
            with self.subTest(changes=changes):
                rgb, _ = synthetic_menu(1600, 900, **changes)
                self.assertIsNone(play_layout.locate(rgb))

    def test_colour_mask_must_not_hide_a_label_suffix(self):
        rgb, (left, top, right, bottom) = synthetic_menu(1600, 900)
        cv2.putText(rgb, "now", (right - 85, bottom - 18), cv2.FONT_HERSHEY_SIMPLEX,
                    .7, (235, 235, 235), 2, cv2.LINE_AA)
        self.assertIsNone(play_layout.locate(rgb))

    def test_corner_only_frame_requires_every_corner_and_both_labels(self):
        for heading, label in (("Changelogs", "Play"), ("", "Play"), ("Changelogs", "Synced")):
            with self.subTest(heading=heading, label=label):
                rgb, box = synthetic_menu(1600, 900, play=label, header=heading, border=False)
                l, t, r, b = box
                body = rgb[t:b,l:r]
                for corner in (body, body[::-1], body[:, ::-1], body[::-1, ::-1]):
                    corner[:2, :12] = (174, 193, 237)
                    corner[:12, :2] = (174, 193, 237)
                expected = box if heading and label == "Play" else None
                self.assertEqual(play_layout.locate(rgb), expected)
                body[:13, :13] = 0
                self.assertIsNone(play_layout.locate(rgb))

    def test_header_has_its_own_frame_with_separated_corners(self):
        for heading in ("Changelogs", "Changelogs now", ""):
            rgb, box = synthetic_menu(1600, 900, size=(407, 77), header=heading)
            l, t, r, b = box
            header = rgb[t-58:t-17, l:l+226]
            for corner in (header, header[::-1], header[:, ::-1], header[::-1, ::-1]):
                corner[:2, :9] = 220
                corner[:9, :2] = 220
            self.assertEqual(play_layout.locate(rgb), box if heading == "Changelogs" else None)

    def test_only_known_alternate_ocr_readings(self):
        rgb, box = synthetic_menu(1600, 900)
        with patch.object(play_layout.ocr, "read_word", side_effect=["Ploy", "Chongelogs"]):
            self.assertEqual(play_layout.locate(rgb), box)
        for word in ("Buy", "Play now", "P1ay", "Play?", "Replay"):
            with patch.object(play_layout.ocr, "read_word", return_value=word):
                self.assertIsNone(play_layout.locate(rgb))

    def test_narrow_tile_keeps_both_ends_of_the_header(self):
        rgb, box = synthetic_menu(800, 600, size=(174, 61), header="")
        left, top, _, _ = box
        cv2.putText(rgb, "Changelogs", (left, top - 27), cv2.FONT_HERSHEY_SIMPLEX,
                    .54, (248, 248, 248), 1, cv2.LINE_AA)
        self.assertEqual(play_layout.locate(rgb), box)
        rgb[top - 61:top, left:left + 13] = 0
        self.assertIsNone(play_layout.locate(rgb))

    def test_ambiguity_and_incomplete_context_fail_closed(self):
        first, box = synthetic_menu(1600, 900, origin=(107, 322))
        second, _ = synthetic_menu(1600, 900, origin=(995, 510))
        self.assertIsNone(play_layout.locate(first | second))
        left, top, right, bottom = box
        self.assertIsNone(play_layout.locate(first[top - 2:bottom + 4]))
        self.assertIsNone(play_layout.locate(first[:, left + 10:]))
        self.assertIsNone(play_layout.locate(first[:, :right - 5]))
        self.assertIsNone(play_layout.locate(first[:bottom - 4]))

    def test_blank_bad_format_and_colour_blocks_do_not_invoke_ocr(self):
        rgb, box = synthetic_menu(1600, 900, play="")
        left, top, right, bottom = box
        rgb[top+12:bottom-12, left+90:right-90] = (16, 95, 235)
        with patch.object(play_layout.ocr, "read_word", side_effect=AssertionError):
            for bad in (None, rgb[:, :, 0], rgb.astype(float), rgb[:30], rgb[:0],
                        np.zeros_like(rgb), np.full_like(rgb, (0, 127, 255)), rgb):
                self.assertIsNone(play_layout.locate(bad))
