"""Local RGB panels with generated text. No game, display capture or external images."""
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import biome_selector
import labels


GREEN = (108, 249, 110)
RED = (255, 120, 125)
WHITE = (242, 242, 242)
DRIVE = "Chilling Frost Drive"
OTHER = "Raging Gale Drive"


def draw(image, x, y, text, color=WHITE, size=.75):
    cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_DUPLEX, size, color, 1, cv2.LINE_AA)


def button(word, color):
    image = np.full((50, 308, 3), 20, np.uint8)
    width = cv2.getTextSize(word, cv2.FONT_HERSHEY_DUPLEX, .8, 1)[0][0]
    draw(image, (308-width)//2, 32, word, color, .8)
    return image


def panel(prompt=False, error=""):
    image = np.full((442, 680, 3), 23, np.uint8)
    draw(image, 200, 45, "BIOME SELECTOR", size=.99)
    if prompt:
        draw(image, 230, 110, "Are you sure?")
        draw(image, 200, 175, DRIVE, (70, 208, 251))
        draw(image, 140, 310, "Confirm", GREEN)
        draw(image, 424, 310, "Cancel", RED)
    else:
        draw(image, 85, 115, "BIOME SELECTOR IS READY TO BE USED")
        draw(image, 155, 215, DRIVE, (70, 208, 251))
        draw(image, 155, 290, OTHER, (150, 228, 103))
    if error:
        draw(image, 75, 380, error, RED)
    return image


class TestLabels(unittest.TestCase):
    def test_rgb_planes_exclude_neutral_ink(self):
        image = np.array([[RED, GREEN, WHITE, (20, 20, 255), (0, 0, 0)]], np.uint8)
        self.assertEqual((labels.green(image) > 55).tolist(), [[False, True, False, False, False]])
        self.assertEqual((labels.red(image) > 55).tolist(), [[True, False, False, False, False]])

    def test_exact_verb_and_color_with_real_ocr(self):
        for text, ink, expected in (("Equip", GREEN, "equip"), ("Unequip", RED, "unequip"),
                                    ("Remove", RED, None), ("Unlock", GREEN, None),
                                    ("Equip", RED, None), ("Unequip", GREEN, None),
                                    ("Equip", WHITE, None)):
            with self.subTest(text=text, ink=ink):
                self.assertEqual(labels.equip_button(button(text, ink)), expected)

    def test_red_title_only_with_real_ocr(self):
        self.assertTrue(labels.cannot_fish(button("Cannot Fish", RED), 1920, 1080))
        self.assertFalse(labels.cannot_fish(button("Cannot Fish", WHITE), 1920, 1080))
        self.assertFalse(labels.cannot_fish(button("Warning", RED), 1920, 1080))
        self.assertFalse(labels.cannot_fish(np.full((50, 200, 3), RED, np.uint8), 1920, 1080))

    def test_framed_fishing_titles_still_require_the_exact_words(self):
        for thickness in (1, 2):
            for value, expected in (("Cannot Fish", True), ("Warning", False)):
                with self.subTest(thickness=thickness, value=value):
                    image = np.full((120, 378, 3), 20, np.uint8)
                    image[20:70, 35:343] = button(value, RED)
                    cv2.rectangle(image, (9, 9), (369, 110), RED, thickness)
                    self.assertEqual(labels.cannot_fish(image, 1808, 1018), expected)

    def test_empty_or_wrong_format_rejected_before_ocr(self):
        with patch.object(labels.ocr, "reader", side_effect=AssertionError):
            for image in (None, np.zeros((0, 10, 3), np.uint8), np.zeros((90, 90), np.uint8),
                          np.ones((100, 100, 3), float)):
                self.assertIsNone(labels.equip_button(image))
                self.assertFalse(labels.cannot_fish(image, 1920, 1080))
                self.assertFalse(labels.selector(image, 1920, 1080, DRIVE))


class TestSelector(unittest.TestCase):
    def test_screen_includes_client_offset_and_only_current_targets(self):
        with patch.object(biome_selector.game, "client_box", return_value=(-120, 50, 560, 492)), \
                patch.object(biome_selector.game, "grab") as grab:
            grab.return_value = panel()
            found = biome_selector._screen(DRIVE, False)
            self.assertEqual(set(found), {DRIVE, OTHER})
            x, y, r, b = found[DRIVE]
            self.assertTrue(x < 130 < r and y < 256 < b)
            grab.return_value = panel(True)
            found = biome_selector._screen(DRIVE, True)
            self.assertEqual(set(found), {"Confirm"})
            x, y, r, b = found["Confirm"]
            self.assertTrue(x < 65 < r and y < 350 < b)

    def test_unavailable_message_overrides_ready_text(self):
        for message in ("RECHARGING...", "CONNECTION UNSTABLE", "Waiting"):
            with self.subTest(message=message):
                lines = dict(labels.selector(panel(error=message), 1920, 1080, DRIVE))
                self.assertNotIn(DRIVE, lines)
                self.assertNotIn(OTHER, lines)
                if message != "Waiting":
                    self.assertIn(message, lines)

    def test_joined_names_do_not_allow_partial_or_competing_drives(self):
        for drive in labels.DRIVES:
            joined = drive.lower().replace(" ", "")
            self.assertTrue(labels.names_drive(joined, drive))
            self.assertFalse(labels.names_drive("no" + joined, drive))
            self.assertFalse(labels.names_drive(joined + "s", drive))
            self.assertFalse(labels.names_drive(joined + " " + drive.lower(), drive))

    def test_no_confirm_if_wrong_drive_or_missing_cancel(self):
        image = panel(True)
        self.assertFalse(labels.selector(image, 1920, 1080, "Confirm", OTHER))
        image[250:, 412:] = 23
        self.assertFalse(labels.selector(image, 1920, 1080, "Confirm", DRIVE))

    def test_confirmation_safety_with_controlled_detections(self):
        image = panel(True)
        rows = [("biome selector", (199, 19, 470, 48), .95),
                ("are you sure?", (225, 85, 409, 120), .96),
                (DRIVE.lower(), (193, 148, 435, 190), .99),
                ("confirm", (133, 282, 244, 322), .98),
                ("cancel", (420, 282, 512, 322), .97)]

        def check(lines):
            with patch.object(labels, "_detected", return_value=lines):
                return dict(labels.selector(image, 1920, 1080, "Confirm", DRIVE))

        self.assertIn("Confirm", check(rows))
        for bad in (rows[1:], rows + [rows[-1]], rows + [rows[-2]],
                    rows + [(OTHER.lower(), (10, 120, 80, 175), .95)],
                    rows + [("insufficient", (10, 60, 320, 90), .4)],
                    rows[:-1] + [("cancel", rows[-1][1], .45)],
                    rows[:-1] + [("cancel", rows[-2][1], .99)]):
            self.assertNotIn("Confirm", check(bad))
        image[:] = image[..., [1, 0, 2]]
        self.assertNotIn("Confirm", check(rows))

    def test_disabled_or_duplicate_drive_never_selected(self):
        image = panel()
        rows = [("biome selector", (199, 19, 470, 48), .95),
                (labels.READY, (85, 90, 559, 119), .98),
                (DRIVE.lower(), (155, 195, 387, 223), .95)]
        with patch.object(labels, "_detected", return_value=rows):
            self.assertIn(DRIVE, dict(labels.selector(image, 1920, 1080, DRIVE)))
            rows.append(rows[-1])
            self.assertNotIn(DRIVE, dict(labels.selector(image, 1920, 1080, DRIVE)))
            rows.pop()
            image[:] = image.max(axis=2, keepdims=True)
            self.assertNotIn(DRIVE, dict(labels.selector(image, 1920, 1080, DRIVE)))


if __name__ == "__main__":
    unittest.main()
