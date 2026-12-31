"""Tiny card layouts with synthetic ink and controlled OCR responses."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import game
import ocr
from linux_desktop import Window


def card(suffix_width=0, gap=3):
    rgb = np.zeros((69, 69, 3), dtype=np.uint8)
    rgb[3:64, [3, 63]] = 160
    rgb[49:55, 22:56] = 255
    green = (114, 191, 94)
    rgb[25:32, 21:47] = green
    start = 20 if not suffix_width else 20 - (suffix_width + gap) // 2
    rgb[36:42, start:start + 28] = green
    if suffix_width:
        start += 28 + gap
        rgb[37:42, start:start + suffix_width] = green
    return rgb


def ranked_card(family, rank):
    image = np.zeros((96, 96, 3), dtype=np.uint8)
    colour = (0, 100, 180) if family == "Haste" else (22, 79, 20)
    image[37:45, 28:68] = colour
    left = 27 - 2 * rank
    image[53:61, left:left + 39] = colour
    for i in range(rank):
        x = left + 44 + 4 * i
        image[53:61, x:x + 2] = colour
    return image


class InventoryNames(TestCase):
    def test_only_ranked_potions_consider_a_verified_third_card(self):
        window = Window("nightcap", 81, 31, 1808, 1018)
        frame = np.zeros((1018, 1808, 3), np.uint8)
        slots = {"slot1": (880, 480), "slot2": (976, 480), "slot3": (1073, 480)}
        names = {799: "Fortune Potion II", 895: "Fortune Potion III", 992: "Fortune Potion I"}
        with (patch.object(game, "roblox_window", return_value=window),
              patch.object(game, "point_at", side_effect=slots.get) as locate,
              patch.object(game, "grab", return_value=frame),
              patch.object(game, "inventory_open", return_value=True),
              patch.object(game.inventory_signals, "has_box", return_value=True) as framed,
              patch.object(game, "item_label", side_effect=lambda image, xy, pitch, term: names[xy[0]])):
            self.assertEqual(game.find_item("fortune potion i"), (2, list(names.values())))
            self.assertIsNone(game.find_item("haste potion i")[0])
            framed.side_effect = lambda xy, image, pitch: xy[0] != 992
            self.assertIsNone(game.find_item("fortune potion i")[0])
            locate.reset_mock()
            names[992] = game.SC
            self.assertIsNone(game.find_item(game.SC)[0])
            self.assertEqual(locate.call_count, 2)

    def label(self, image, text, second=None):
        readings = ["Lucky", "Lucky", text, second or text]
        with patch.object(ocr, "read_word", side_effect=readings), \
                patch.object(ocr, "read_lines", side_effect=AssertionError):
            return game.item_label(image, (34, 34), 69, term="lucky potion")

    def test_speed_requires_blue_ink_and_readable_suffix(self):
        image = card(5)
        image[image[..., 1] == 191] = (110, 153, 202)
        for word, row, expected in (("Speed", "Potion L", "Speed Potion L"),
                                    ("Speed", "Potion", ""), ("Lucky", "Potion L", "")):
            with patch.object(ocr, "read_word", side_effect=[word, word, row, row]):
                label = game.item_label(image, (34, 34), 69, term="speed potion")
                self.assertEqual(label, expected)

    def test_warp_grid_requires_both_words_and_no_extra_tier(self):
        tile = np.zeros((154, 154, 3), np.uint8)
        for top, bottom, accepted in ((" Warp. ", " Potion ", True), ("Worp", "Potion", False),
                                      ("Warp", "Potion II", False), ("", "Potion", False)):
            with (self.subTest(top=top, bottom=bottom), patch.object(ocr, "read_lines", return_value=["Worp", "Potion"]),
                  patch.object(ocr, "read_word", side_effect=[top, bottom])):
                name = game.item_label(tile, (77, 77), 152, term="warp potion")
                self.assertEqual(game.controller_label_matches(name, "warp potion"), accepted)

    def test_ambiguous_rainy_bottle_requires_both_exact_rows(self):
        tile = np.zeros((96, 96, 3), np.uint8)
        for top, bottom, accepted in ((" Rainy ", "Bottle", True), ("Roiny", "Bottle", False),
                                      ("Rainy", "Bottle II", False), ("", "Bottle", False)):
            with (self.subTest(top=top, bottom=bottom), patch.object(ocr, "read_lines", return_value=["Roiny", "Bottle"]),
                  patch.object(ocr, "read_word", side_effect=[top, bottom])):
                name = game.item_label(tile, (48, 48), 96, term="rainy bottle")
                self.assertEqual(game.controller_label_matches(name, "rainy bottle"), accepted)

    def test_dim_rainy_card_can_be_read_but_mismatched_label_is_final(self):
        tile = np.zeros((96, 96, 3), np.uint8)
        with patch.object(ocr, "read_lines", return_value=[]), patch.object(ocr, "read_word", side_effect=["Rainy", "Bottle"]):
            self.assertEqual(game.item_label(tile, (48, 48), 96, term="rainy bottle"), "Rainy Bottle")
        with patch.object(ocr, "read_lines", return_value=["Rainy Bottle II"]), patch.object(ocr, "read_word") as word:
            self.assertEqual(game.item_label(tile, (48, 48), 96, term="rainy bottle"), "Rainy Bottle II")
            word.assert_not_called()

    def test_variant_does_not_match_another_size(self):
        variants = ((0, "Potion"), (5, "Potion L"), (11, "Potion XL"))
        for width, expected in variants:
            label = self.label(card(width), expected)
            self.assertEqual(label, "Lucky " + expected)
            for _, requested in variants:
                self.assertEqual(game.controller_label_matches(label, "lucky " + requested.lower()),
                                 requested == expected)

    def test_ocr_cannot_drop_or_invent_a_suffix(self):
        self.assertEqual(self.label(card(), "Potian"), "Lucky Potion")
        self.assertFalse(self.label(card(5), "Potian"))
        self.assertFalse(self.label(card(11), "Potian"))
        self.assertFalse(self.label(card(), "Potian", "Potion"))
        for width, text in ((5, "Potion"), (11, "Potion"), (11, "Potion L"),
                            (5, "Potion XL"), (0, "Potion L"), (2, "Potion L")):
            with self.subTest(width=width, text=text):
                self.assertFalse(self.label(card(width), text))
        self.assertFalse(self.label(card(5, gap=1), "Potion"))
        self.assertFalse(self.label(card(5), "Potion L", "Potion"))
        self.assertFalse(self.label(card(5), "Potion", "Potion L"))

    def test_extra_line_and_ambiguous_names_fail_closed(self):
        image = card()
        image[44:47, 29:35] = (114, 191, 94)
        self.assertFalse(self.label(image, "Potion"))
        for text in ("Pation", "Potion I", "Potion II", "Potion III", "Potion?", "Potion |"):
            self.assertFalse(self.label(card(), text))

    def test_roman_rank_comes_from_the_card_not_the_search_text(self):
        for family in ("Haste", "Fortune"):
            for rank in (1, 2, 3):
                image = ranked_card(family, rank)
                seen = "Hoste" if family == "Haste" else "Fortune"
                for wanted in (1, 2, 3):
                    term = family + " Potion " + "I" * wanted
                    with patch.object(ocr, "read_word", side_effect=["Potion", seen]):
                        label = game.item_label(image, (48, 48), 96, term=term)
                    self.assertEqual(label, family + " Potion " + "I" * rank)
                    self.assertEqual(game.controller_label_matches(label, term), wanted == rank)

    def test_rank_needs_separate_complete_bars_and_exact_words(self):
        def read(image, name="Fortune", word="Potion"):
            with patch.object(ocr, "read_word", side_effect=[word, name, name, name]):
                return game.item_label(image, (48, 48), 96, term="fortune potion i")

        for rank in (0, 4):
            self.assertFalse(read(ranked_card("Fortune", rank)))
        self.assertFalse(read(ranked_card("Haste", 1)))
        card = ranked_card("Fortune", 2)
        self.assertFalse(read(card, name="Lucky"))
        self.assertFalse(read(card, word="Spoid"))
        fused = card.copy()
        fused[53:61, 69:71] = (22, 79, 20)
        self.assertFalse(read(fused))
        card[:, 71:] = 0  # Occlusion must not make II look like I.
        self.assertFalse(read(card))

    def test_other_items_keep_their_own_reader(self):
        with patch.object(ocr, "read_word", side_effect=AssertionError), \
                patch.object(ocr, "read_lines", return_value=["Red Moon", "Potion II"]):
            label = game.item_label(card(), (34, 34), 69, term="red moon potion i")
            self.assertFalse(game.controller_label_matches(label, "red moon potion i"))
            self.assertTrue(game.controller_label_matches(label, "red moon potion ii"))
