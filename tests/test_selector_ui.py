"""Local selector fixtures. No game, downloaded artwork or real inventory."""
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

import biome_selector
import labels


GOLD = (255, 206, 128)
WHITE = (255, 255, 255)
HEAVEN = "Angelic Hymn Drive"
VOID = "Unknown Void Drive"


def draw(img, text, x, y, ink, scale=.74):
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_DUPLEX, scale, ink, 1, cv2.LINE_AA)


def panel(drive=HEAVEN, colour=GOLD):
    # The selector keeps the log and READY status visible during confirmation.
    img = np.full((436, 854, 3), 15, np.uint8)
    draw(img, "BIOME SELECTOR", 230, 38, colour, .85)
    draw(img, "[SYS] 9 Drives are", 590, 90, colour, .63)
    draw(img, "available.", 590, 118, colour, .63)
    draw(img, "You have selected", 152, 124, colour)
    draw(img, "[ " + drive + " ]", 125, 170, colour)
    draw(img, "Are you sure?", 180, 222, colour)
    draw(img, "Confirm", 95, 286, colour)
    draw(img, "Cancel", 347, 286, colour)
    draw(img, "BIOME SELECTOR IS READY TO BE USED", 30, 392, colour)
    return img


def screen(img, target, prompt):
    with (patch.object(biome_selector.game, "client_box", return_value=(0, 0, 1920, 1080)),
          patch.object(biome_selector.game, "grab", return_value=img)):
        return biome_selector._screen(target, prompt)


class SelectorUI(TestCase):
    def test_close_requires_the_framed_x_aligned_with_the_title(self):
        img = np.zeros((300, 600, 3), np.uint8)
        title = (105, 48, 293, 69)
        # One-character words can be absent from the full-frame text boxes.
        expected = (540, 82, 571, 113)
        def close():
            return labels.selector_close(img, title, expected, (20, 40), None)

        self.assertIsNone(close())
        cv2.rectangle(img, (520, 42), (550, 72), (95, 168, 248), 1)
        draw(img, "X", 528, 66, (95, 168, 248), .75)
        self.assertEqual(close(), (540, 82, 571, 113))
        self.assertIsNone(labels.selector_close(img, title, expected, (20, 60), None))
        img[44:71, 522:549] = 0
        draw(img, "Y", 528, 66, (95, 168, 248), .75)
        self.assertIsNone(close())

    def test_shared_drive_colour_and_ready_footer_with_real_ocr(self):
        for name, ink in ((HEAVEN, GOLD), (VOID, WHITE),
                          ("Infernal Flame Drive", (255, 55, 55)),
                          ("Radiant Star Drive", (36, 96, 185))):
            with self.subTest(name=name):
                image = panel(name, ink)
                found = screen(image, name, True)
                self.assertEqual(set(found), {"Confirm"})
                x, y, r, b = found["Confirm"]
                self.assertTrue(x < 135 < r and y < 280 < b)
        self.assertFalse(screen(panel(), VOID, True))
        self.assertFalse(screen(panel(), HEAVEN, False))

    def test_availability_count_is_not_a_second_drive_selection(self):
        selected = f"you have selected [{VOID.lower()}] are you sure? confirm cancel"
        for line in ("1 drive is available.", "1 drives are available.", "9 drives are available."):
            self.assertTrue(labels.confirmation_text(f"{line} {selected}", VOID))
        for line in ("0 drives are available.", "1 other drive is available.", "1 drive is missing."):
            self.assertFalse(labels.confirmation_text(f"{line} {selected}", VOID))

    def test_themed_dialogue_needs_matching_buttons_and_the_selected_drive(self):
        img = panel()
        rows = [("biome selector", (232, 18, 456, 41), .98),
                ("you have selected", (151, 105, 369, 127), .98),
                ("[angelic hymn drive]", (127, 151, 393, 178), .98),
                ("are you sure?", (179, 204, 350, 230), .98),
                ("confirm", (95, 266, 192, 292), .98),
                ("cancel", (346, 266, 428, 292), .98),
                (labels.READY, (31, 374, 498, 395), .98)]

        def check(lines):
            with patch.object(labels, "_detected", return_value=lines):
                return dict(labels.selector(img, 1920, 1080, "Confirm", HEAVEN))

        self.assertIn("Confirm", check(rows))
        for invalid in (rows[:1] + rows[2:], rows[:3] + rows[4:], rows[:5] + rows[6:],
                        rows + [("other drive", (5, 30, 57, 60), .91)],
                        rows + [("9 drives are available. [biome] unchanged", (1, 5, 7, 9), .7)]):
            self.assertNotIn("Confirm", check(invalid))
        img[250:300, 300:] = img[250:300, 300:, ::-1]
        self.assertNotIn("Confirm", check(rows))

    def test_split_name_and_overlapping_footer_require_exact_local_reads(self):
        img = np.full((436, 854, 3), 15, np.uint8)
        draw(img, VOID, 143, 170, WHITE)
        draw(img, "BIOME SELECTOR IS READY TO BE USED", 30, 392, GOLD)
        rows = [("biome selector", (232, 18, 456, 41), .98),
                ("unknown", (139, 148, 256, 178), .96),
                ("void drive", (253, 147, 400, 179), .98),
                ("biomes", (28, 369, 123, 399), .97),
                ("selector is ready to be used", (112, 369, 500, 399), .95)]

        def check(lines):
            with (patch.object(labels, "_detected", return_value=lines),
                  patch.object(labels.ocr, "read_lines", return_value=[line[0] for line in lines])):
                return screen(img, VOID, False)

        self.assertEqual(check(rows), {VOID: (139, 147, 400, 179)})
        self.assertFalse(check([*rows[:2], ("void drive", (253, 220, 400, 251), .98), *rows[3:]]))
        self.assertFalse(check([rows[0], ("unknown", rows[1][1], .75), *rows[2:]]))
        self.assertFalse(check(rows + [rows[1], rows[2]]))
        img[140:180] //= 2
        self.assertFalse(check(rows))
        img[140:180] *= 2
        img[360:] = 0
        self.assertFalse(check(rows))

    def test_pending_and_refused_requests_block_both_steps(self):
        for notice in ("SENDING REQUEST...", "REQUEST SENT", "[NET] server rejected request.",
                       "code = 403", "[BIOME] unchanged: Unknown Void Drive"):
            self.assertTrue(labels.blocked(notice))
            for prompt in (False, True):
                boxes = [(labels.TITLE, (0, 0, 40, 20)), ("Confirm" if prompt else HEAVEN, (5, 8, 22, 25))]
                text = [labels.READY, HEAVEN, notice]
                if prompt:
                    text.extend(["You have selected", "Are you sure?", "Confirm", "Cancel"])
                with (self.subTest(notice=notice, prompt=prompt), patch.object(labels, "selector", return_value=boxes),
                      patch.object(labels.ocr, "read_lines", return_value=text)):
                    self.assertFalse(screen(panel(), HEAVEN, prompt))
