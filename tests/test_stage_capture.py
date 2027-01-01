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
    def test_private_join_parameters_do_not_enter_local_or_remote_stage_logs(self):
        with TemporaryDirectory() as tmp:
            monitor = local_stages.Monitor(Path(tmp), None, None, False)
            monitor.tasks = Mock()
            for value in ("privateServerLinkCode=fixture", "privateServerLinkCode%3Dfixture",
                          "privateServerLinkCode: fixture", "ROBLOX://placeId=1&linkCode=fixture",
                          "password = fixture", "token=fixture"):
                text = "Item search · " + value
                with self.subTest(value=value):
                    monitor.event(text)
                    self.assertIsNone(local_stages.summary(text))
                    self.assertEqual(monitor.tasks.put_nowait.call_args.args[0][1], "[redacted]")

    def test_fishing_stages_keep_local_and_webhook_language_in_sync(self):
        import fishing
        for lang, start, sold in (
            ("en", "Flarg · Sell tab opened", "Flarg · sold group 1"),
            ("ru", "Flarg · вкладка продажи открыта", "Flarg · продажа группы 1"),
        ):
            with (self.subTest(lang=lang), patch("localization.language", return_value=lang),
                  patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(fishing, "enter_sell_tab", return_value=True),
                  patch.object(fishing, "to_sell", side_effect=(True, False)),
                  patch.object(fishing, "sell_all", return_value=True)):
                lines = []
                self.assertEqual(fishing.sell_groups(lambda: False, 1, lines.append, True), (1, True))
                self.assertEqual(lines, [start, sold])
                self.assertEqual(list(map(local_stages.summary, lines)), lines)
        for text in ("Stage · memory", "Bite · reeling in", "Fishing result · catch"):
            self.assertEqual(local_stages.summary(text), text)
        self.assertIsNone(local_stages.summary("Item search · privateServerLinkCode=test"))

    def test_controller_progress_uses_selected_language_and_reaches_stage_feed(self):
        with (patch.object(game, "stopped", return_value=False),
              patch.object(game, "INTERRUPT", None),
              patch.object(game, "steady_front", return_value=True),
              patch.object(game, "paced"),
              patch.object(game, "open_by_click", return_value=True),
              patch.object(game, "select_items", return_value=True),
              patch.object(game, "search_item", return_value=0),
              patch.object(game, "press_use", return_value=True),
              patch.object(game, "close_inventory")):
            for lang, opened, search in (
                ("en", "Inventory · Items tab opened", "Item search"),
                ("ru", "Инвентарь · предметы открыты", "Поиск предмета"),
            ):
                with self.subTest(lang=lang), patch("localization.language", return_value=lang):
                    messages = []
                    game.item_pass(lambda: "NORMAL", messages.append, (game.BR, game.SC))
                    self.assertEqual(messages, [opened, f"{search} · {game.BR}", f"{search} · {game.SC}"])
                    self.assertEqual(list(map(local_stages.summary, messages)), messages)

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
