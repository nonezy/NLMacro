import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import game
import linux_desktop
import local_stages


class StageTests(unittest.TestCase):
    def test_hyprland_grim_and_focus_change(self):
        info = dict(address="0x1", initialClass="io.github.CoderDayton.nightcap",
                    at=[80, 30], size=[16, 10])
        for lost in (False, True):
            calls = []
            def command(*args):
                if args[0] == "grim":
                    calls.append(args)
                    return b"P6\n16 10\n255\n" + bytes(480)
                return json.dumps({} if lost and calls else info).encode()

            with TemporaryDirectory() as tmp, patch.object(linux_desktop, "command", command):
                desktop = linux_desktop.Desktop()
                monitor = local_stages.Monitor(Path(tmp), None, desktop, True)
                desktop._target = "0x1"
                monitor.event("Flarg")
                monitor.close()
                event = json.loads((monitor.dest / "events.jsonl").read_text())
                self.assertIn("80,30 16x10", calls[0])
                self.assertEqual(event["backend"], "Desktop")
                self.assertEqual(bool(event["image"]), not lost)
                self.assertEqual(len(list(monitor.dest.glob("*.jpg"))), int(not lost))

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
