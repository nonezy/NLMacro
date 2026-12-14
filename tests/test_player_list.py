import unittest
from unittest.mock import patch

import numpy as np

import player_list


def panel(second=False):
    image = np.zeros((player_list.HEIGHT, player_list.WIDTH, 3), dtype=np.uint8)
    for y in (9, 36, 42, 85, *((97, 140) if second else ())):
        image[y, 80:90] = image[y, 486:496] = 230
    return image


class PlayerListTests(unittest.TestCase):
    def test_one_and_two_verified_rows(self):
        for second in (False, True):
            with self.subTest(second=second), patch.object(
                player_list, "_word", side_effect=["Ployer", "Rolls", "1.50M", "8.7M" if second else "", ""]
            ):
                self.assertEqual(player_list.read_panel(panel(second)), 2 if second else 1)

    def test_unreadable_second_row_is_not_alone(self):
        image = panel()
        image[97, 486:496] = image[140, 486:496] = 230
        with patch.object(player_list, "_word", side_effect=["Player", "Rolls", "1M", "", ""]):
            self.assertIsNone(player_list.read_panel(image))

    def test_header_and_first_row_are_both_required(self):
        with patch.object(player_list, "_word", return_value=""):
            self.assertIsNone(player_list.read_panel(panel()))
        with patch.object(player_list, "_word", side_effect=["Player", "Rolls"]):
            image = panel()
            image[40:] = 0
            self.assertIsNone(player_list.read_panel(image))

    def test_missing_or_malformed_crop_never_reports_solo(self):
        self.assertIsNone(player_list.read_panel(np.zeros((20, 20, 3), dtype=np.uint8)))
        self.assertIsNone(player_list.read_panel(np.zeros((player_list.HEIGHT, player_list.WIDTH, 3), dtype=np.uint8)))


if __name__ == "__main__":
    unittest.main()
