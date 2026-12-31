import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
import game
import reward_panel
from linux_desktop import Window
import linux_desktop
import local_stages


class StageTests(unittest.TestCase):
    def test_controller_stage_does_not_repeat_biome_to_webhooks(self):
        for term, setting in (("biome randomizer", "notify_br"), ("strange controller", "notify_sc")):
            channels = [Mock(), Mock()]
            notifier = Mock(events={"notify_stages"}, channels=channels)
            monitor = local_stages.Monitor(Path("."), notifier, None, False)
            action = f'item_use_confirmed term="{term}"'
            line = action + ' biome="unfiltered game data"'
            monitor.event(line)
            notifier.events.add(setting)
            monitor.event(line)
            monitor.event('item_use_confirmed term="unknown" biome="other"')
            for channel in channels:
                channel.enqueue.assert_called_once()
                self.assertEqual(channel.enqueue.call_args.args[0]["embeds"][0]["description"], action)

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

    def test_daily_capture_cannot_follow_a_switch_to_a_different_client(self):
        original = Window("daily", -1920, 30, 1920, 1052, "nightcap")
        replacement = Window("other", -1920, 30, 1920, 1052, "sober")
        geometry = reward_panel.layout(original.width, original.height)
        l, t, r, b = geometry.capture
        frame = np.ones((b-t, r-l, 3), np.uint8)
        with (patch.object(game, "roblox_window", side_effect=[original, replacement]),
              patch.object(game, "grab", return_value=frame) as capture,
              patch.object(reward_panel, "read", return_value="claim")):
            self.assertEqual(game.daily_state(), "unreadable")
            capture.assert_called_once_with((original.x+l, original.y+t, original.x+r, original.y+b))
