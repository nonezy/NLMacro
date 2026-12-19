import unittest
from unittest.mock import patch

import numpy as np
import game


class DailyTests(unittest.TestCase):
    def test_rewards_over_shop(self):
        header = np.zeros((48, 288, 3), np.uint8)
        header[18:23, 80:210] = 220
        button = np.zeros((42, 288, 3), np.uint8)
        button[12:30, 115:175, 1] = 180
        for title, label, expected in (("Daily Rewards", "Claim", "claim"),
                                       ("Doity Reweads", "Claim", "claim"),
                                       ("Sell Confirm", "Claim", None),
                                       ("Daily Rewards", "Sell", "unreadable")):
            with (patch("points.rule_box", side_effect=[(0, 100, 288, 142), (430, 10, 462, 42)]),
                  patch.object(game, "grab", side_effect=[header, button]),
                  patch("ocr.read_lines", return_value=[title]),
                  patch("ocr.read_word", side_effect=["?", label])):
                self.assertEqual(game.daily_state(), expected)
