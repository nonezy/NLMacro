"""Verify opt-in event delivery with an isolated clock and no external network."""
from collections import defaultdict
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

import app
import desktop_config as config
import discord_notify as dn
import session_stats


ONE = "https://discord.com/api/webhooks/1000001/fixture_one"
TWO = "https://discord.com/api/webhooks/2000002/fixture_two"
INVITE = "https://www.roblox.com/share?code=LOCAL_TEST_FIXTURE&type=Server"
ENABLED = dict(config.DEFAULTS, webhook_url=ONE, webhook_url_2=TWO, private_server=INVITE, discord=True,
               **dict.fromkeys(config.ACTIVITY_LABELS, True))


class Reports(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", self.root / "desktop-beta.json"))
        self.enterContext(patch.object(app, "STATE_DIR", self.root / "state"))
        self.sent = defaultdict(list)
        self.logs = []

        def capture(url, payload):
            self.sent[url].append(payload)

        self.enterContext(patch.object(dn, "send", capture))
        self.clock = self.enterContext(patch.object(dn, "time")).monotonic
        self.clock.return_value = 100.

    def notifier(self, *, minutes=0, events=config.ACTIVITY_LABELS):
        out = dn.Notifier(dn.webhook_settings(ENABLED), self.logs.append, events=events, summary_minutes=minutes)
        self.addCleanup(out.close)
        return out

    def embeds(self):
        self.assertEqual(len(self.sent), 2)
        first, second = self.sent.values()
        self.assertEqual(len(first), len(second))
        self.assertNotIn("LOCAL_TEST_FIXTURE", str(list(self.sent.values())))
        self.assertNotIn("fixture", str(self.logs))
        for a, b in zip(first, second, strict=True):
            self.assertIsNot(a, b)
            self.assertEqual(a["allowed_mentions"], {"parse": []})
            for key in ("title", "description", "color"):
                self.assertEqual(a["embeds"][0][key], b["embeds"][0][key])
        return [data["embeds"][0] for data in first]

    def test_full_webhook_keeps_the_final_summary_and_stop_in_order(self):
        # Freeze both transports as if they were waiting out a Discord 429.
        with patch.object(dn, "Thread") as worker:
            worker.return_value.is_alive.return_value = False
            out = self.notifier(events={"notify_status", "notify_summary", "notify_sc"})
            for _ in range(90):
                out.emit_controller("strange controller")
            out.record_activity("caught", 24, "")
            out.emit_status(False)
            out.close()
        for channel in out.channels:
            channel._deliver()
        records = self.embeds()
        self.assertEqual([x["title"] for x in records[:-2]], ["Strange Controller Used"] * 64)
        self.assertEqual([x["title"] for x in records[-2:]], ["Session summary", "🛑 Monitoring Stopped"])
        self.assertIn("Caught · 24", records[-2]["description"])

    def test_failed_checks_show_zero_accepted_in_summary(self):
        out = self.notifier(events={"notify_summary"})
        out.record_activity("board_failed", 2, "")
        out.record_activity("invalid_quest", 1, "")
        out.poll_summary(final=True)
        out.close()
        description = self.embeds()[0]["description"]
        self.assertIn("0 complete · 2 failed", description)
        self.assertIn("Accepted · 0   Rewards · 0", description)
        self.assertIn("Invalid quest · 1", description)
        self.assertNotIn("FP", description)

    def test_existing_webhooks_receive_no_additional_messages(self):
        old = {key: value for key, value in ENABLED.items() if key not in config.ACTIVITY_LABELS}
        config.save(old)
        loaded = config.load()
        self.assertFalse(any(loaded[key] for key in config.ACTIVITY_LABELS))
        out = self.notifier(events=[k for k in config.NOTIFICATION_LABELS if loaded[k]], minutes=15)
        out.record_activity("accepted", 1, "Minnow Rookie")
        out.record_activity("claimed", 1, "River Angler")
        out.record_activity("memory", 0, "")
        out.record_activity("rejoin", 1, "")
        self.clock.return_value += 7200
        out.poll_summary()
        out.emit_status(False)
        out.close()
        self.assertEqual([x["title"] for x in self.embeds()], ["🛑 Monitoring Stopped"])
        self.assertFalse(out.counts)

    def test_corrupt_interval_cannot_enable_repeated_messages(self):
        for value in (True, 1, -60, 120.0, "15", [], None, 1000000000):
            config.save(dict(ENABLED, summary_minutes=value))
            self.assertEqual(config.load()["summary_minutes"], 0)
        for value in config.SUMMARY_MINUTES:
            config.save(dict(ENABLED, summary_minutes=value))
            self.assertEqual(config.load()["summary_minutes"], value)

    def test_per_event_filters_and_no_ocr_leak(self):
        out = self.notifier(events={"notify_quests"})
        out.record_activity("accepted", 1, "Minnow Rookie")
        out.record_activity("claimed", 1, "@everyone <private> " + INVITE)
        out.record_activity("memory", 4, "")
        out.record_activity("rejoin", 1, "")
        out.emit_status(False)
        out.close()
        self.assertEqual([(x["title"], x["description"]) for x in self.embeds()],
                         [("Quest accepted", "Minnow Rookie"), ("Quest rewards claimed", "")])

    def test_periodic_reports_are_cumulative_and_do_not_burst_after_sleep(self):
        out = self.notifier(minutes=15, events={"notify_summary"})
        out.record_activity("caught", 7, "")
        self.clock.return_value += 899.9
        out.poll_summary()
        out.record_activity("sold", 3, "")
        self.clock.return_value = 1000.
        out.poll_summary()
        self.clock.return_value += 7200
        out.record_activity("caught", 2, "")
        for _ in range(25):
            out.poll_summary()
        self.clock.return_value += 23
        out.emit_status(False)
        self.clock.return_value += 900
        out.poll_summary()
        out.poll_summary(final=True)
        out.close()
        reports = self.embeds()
        self.assertEqual([x["title"] for x in reports], ["Session update", "Session update", "Session summary"])
        self.assertIn("00:15:00", reports[0]["description"])
        self.assertIn("Groups sold · 3", reports[0]["description"])
        self.assertIn("Caught · 7", reports[0]["description"])
        self.assertIn("Caught · 9", reports[1]["description"])
        self.assertIn("02:15:23", reports[2]["description"])

    def test_only_final_and_zero_pair_game(self):
        out = self.notifier()
        out.record_activity("memory", 0, "")
        out.record_activity("memory", 3, "")
        out.record_activity("rejoin", 1, "")
        self.clock.return_value += 25 * 3600
        out.poll_summary()
        out.emit_status(False)
        out.close()
        reports = self.embeds()
        self.assertEqual(len(reports), 4)
        self.assertIn("Pairs · 0", reports[0]["description"])
        self.assertIn("25:00:00", reports[-1]["description"])
        self.assertIn("games · 2   Pairs · 3", reports[-1]["description"])
        self.assertIn("Rejoins · 1", reports[-1]["description"])

    def test_stats_keeps_quest_names_out_of_storage(self):
        path = self.root / "test.sqlite3"
        recorder = session_stats.Recorder(path, self.fail)
        out = self.notifier()
        recorder.on_event = out.record_activity
        recorder.record("accepted", 1, "Delivery V")
        recorder.record("claimed", 1, "@everyone " + INVITE)
        recorder.record("points", 861)
        recorder.record("unpriced")
        recorder.record("memory", 11)
        recorder.record("rejoin", True)
        recorder.record("merchant", 1, "unknown")
        recorder.record("biome", 1, "UNKNOWN")
        recorder.record("injected", 1, "anything")
        recorder.close()
        out.emit_status(False)
        out.close()
        entries = self.embeds()
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["description"], "Delivery V")
        self.assertEqual(entries[1]["description"], "")
        self.assertIn("Confirmed FP · 861", entries[-1]["description"])
        self.assertIn("without a reading · 1", entries[-1]["description"])
        self.assertNotIn("Memory", entries[-1]["description"])
        self.assertNotIn("Rejoins", entries[-1]["description"])
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT DISTINCT label FROM events").fetchall(), [("",)])

    def test_concurrent_counts_and_report_polling(self):
        out = self.notifier(minutes=15, events={"notify_summary"})
        self.clock.return_value += 900

        def run():
            for _ in range(1500):
                out.record_activity("biome", 1, "NORMAL")
                out.poll_summary()

        workers = [Thread(target=run) for _ in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        out.poll_summary(final=True)
        out.close()
        reports = self.embeds()
        self.assertEqual(len(reports), 2)
        self.assertIn("Biomes · 6000", reports[-1]["description"])

    def test_runner_stop_and_desktop_settings_without_local_storage(self):
        config.save(dict(ENABLED, record_stats=False, summary_minutes=30, merchant_chat_ocr=False, fishing=False,
                         strange_controller=False, biome_randomizer=False))

        def run_game(args, stop, log, notifier=None, record=None):
            self.assertEqual(notifier.period, 1800)
            record("board")
            record("claimed", 1, "River Angler")
            record("memory", 3)
            record("rejoin")
            record("caught", 7)
            record("spent", 6250)
            record("points", 7250)
            self.clock.return_value += 1800
            notifier.poll_summary()
            return 0

        with (patch.object(app, "RUNTIME", self.root / "runtime"),
              patch.object(app, "say"), patch.object(app, "control"),
              patch.object(app.signal, "signal"), patch.object(app, "follow"),
              patch.object(app.biome, "BiomeLog"), patch.object(app, "run_macro", side_effect=run_game),
              patch.object(app.game, "ABORT", False), patch.object(app.game.desktop, "close"),
              patch.object(sys, "argv", ["mmacro", "run", "--desktop-config"])):
            self.assertEqual(app.main(), 0)
        entries = self.embeds()
        self.assertEqual([x["title"] for x in entries],
                         ["✅ Monitoring Started", "Quest rewards claimed", "Memory Match complete",
                          "Rejoined the game", "Session update", "Session summary", "🛑 Monitoring Stopped"])
        self.assertIn("Caught · 7", entries[-2]["description"])
        for summary in entries[-3:-1]:
            self.assertIn("Confirmed FP · 7,250", summary["description"])
            self.assertIn("Spent FP · 6,250   Net confirmed FP · 1,000", summary["description"])
        self.assertFalse((app.STATE_DIR / session_stats.FILENAME).exists())

    def simulate_failure(self, error, *, cancel=False, enabled=True):
        from threading import Event
        from types import SimpleNamespace
        stop = Event()

        def run(*args, **kwargs):
            if cancel:
                stop.set()
            raise error

        with (patch.object(app, "RUNTIME", self.root / "runtime"),
              patch.object(app, "say"), patch.object(app, "control"),
              patch.object(app, "follow"), patch.object(app, "run_macro", side_effect=run)):
            return app.run_instance(SimpleNamespace(pc_speed=1, record_stats=False, summary_minutes=0),
                                    stop, None, dn.webhook_settings(ENABLED),
                                    {"notify_crash"} if enabled else set())

    def test_crash_is_sanitized_and_delivered_once_per_hook(self):
        with self.assertRaises(ValueError):
            self.simulate_failure(ValueError("secret " + INVITE + ONE))
        entries = self.embeds()
        self.assertEqual(len(entries), 1)
        self.assertIn("ValueError", entries[0]["description"])
        self.assertIn("app.py:", entries[0]["description"])
        for secret in ("secret", "/home/", INVITE, ONE, TWO):
            self.assertNotIn(secret, str(entries))

    def test_focus_stop_and_disabled_skip_crash(self):
        self.simulate_failure(app.NotFocused("focus"))
        self.simulate_failure(RuntimeError("stop"), cancel=True)
        self.simulate_failure(RuntimeError("disabled"), enabled=False)
        self.assertFalse(self.sent)

    def test_runtime_failure_and_signals(self):
        import signal
        import crash_report
        self.assertEqual(self.simulate_failure(RuntimeError("secret")), 1)
        self.assertEqual(len(self.embeds()), 1)
        self.assertEqual(crash_report.fatal_signal(-signal.SIGSEGV), "SIGSEGV")
        for code in (0, 1, -signal.SIGTERM, -signal.SIGINT):
            self.assertIsNone(crash_report.fatal_signal(code))
