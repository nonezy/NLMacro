"""Private, read-only analytics from temporary sessions and fresh aura changes."""
import csv
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import analytics_view as view
import aura_features
from aura_watch import equipped_id
import session_stats as stats


class RecordedHistory(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.home / "events.sqlite3"
        self.clock = self.enterContext(patch.object(stats.time, "time", return_value=1700000000.1234567))

    def start(self, **fields):
        writer = stats.Recorder(self.file, self.fail)
        self.addCleanup(writer.close)
        writer.profile(SimpleNamespace(**fields))
        return writer

    def advance(self, seconds):
        self.clock.return_value += seconds

    def csv(self, exporter, rows):
        output = self.home / f"{exporter.__name__}.csv"
        exporter(output, rows)
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            exporter(output, rows)
        with output.open(encoding="utf-8-sig") as file:
            return list(csv.DictReader(file))

    def test_biome_intervals_end_at_a_gap_unknown_or_session_end(self):
        writer = self.start()
        self.advance(10)
        writer.record("biome", 1, "WINDY")
        self.advance(27)
        writer.record("biome_end")
        self.advance(100)
        writer.record("biome", 1, "WINDY")
        self.advance(15)
        writer.record("biome", 1, "NEW SECRET")
        self.advance(25)
        writer.record("biome", 1, "SNOWY")
        self.advance(32)
        writer.record("biome", 1, "NORMAL")
        self.advance(14)
        writer.close()
        self.advance(45)
        row, = view.history(self.file)
        self.assertEqual(row.seconds, 223)
        self.assertEqual(row.biome_seconds, {"WINDY": 42, "SNOWY": 32, "NORMAL": 14})
        self.assertEqual([e.value for e in row.timeline], [27, 15, 32, 14])
        self.assertNotIn("SECRET", repr(row))
        self.assertNotIn(b"SECRET", self.file.read_bytes())
        exported, = self.csv(view.export_csv, [row])
        self.assertEqual(float(exported["seconds_WINDY"]), 42)
        self.assertEqual(exported["WINDY"], "2")
        self.assertEqual(exported["seconds_RAINY"], "")

    def test_active_biome_duration_respects_stale_heartbeat(self):
        writer = self.start()
        writer.record("biome", 1, "RAINY")
        self.advance(120)
        writer.heartbeat()
        self.advance(20)
        self.assertEqual(view.history(self.file)[0].biome_seconds["RAINY"], 140)
        self.advance(50)
        self.assertEqual(view.history(self.file)[0].biome_seconds["RAINY"], 120)

    def test_profile_grouping_and_weighted_rates_ignore_private_names(self):
        first = self.start(profile="SECRET", private_server="SECRET", fishing=True, sell_every=25)
        first.record("caught", 10)
        first.record("points", 2400)
        self.advance(900)
        first.close()
        second = self.start(profile="renamed", fishing=True, sell_every=25)
        second.record("caught", 20)
        second.record("spent", 6250)
        second.record("unpriced")
        self.advance(2700)
        second.close()
        third = self.start(fishing=True, sell_every=50)
        third.close()
        rows = view.history(self.file)
        self.assertEqual(rows[1].net, -6250)
        self.assertNotEqual(rows[0].profile, rows[1].profile)
        self.assertEqual(rows[1].profile, rows[2].profile)
        latest, grouped = view.compare(rows)
        self.assertEqual((latest.runs, grouped.runs), (1, 2))
        self.assertEqual(grouped.hourly("caught"), 30)
        self.assertEqual(grouped.hourly("net"), -3850)
        self.assertEqual(grouped.counts["unpriced"], 1)
        self.assertIsNone(latest.hourly("net"))
        self.assertNotIn(b"SECRET", self.file.read_bytes())
        _, profile = self.csv(view.export_profiles, rows)
        self.assertEqual(profile["confirmed_spent_fp"], "6250")
        self.assertEqual(profile["confirmed_net_fp"], "-3850")
        self.assertNotIn("SECRET", repr(profile))
        latest, spent, revenue = self.csv(view.export_csv, rows)
        self.assertEqual((spent["confirmed_net_fp"], revenue["confirmed_net_fp"]), ("-6250", "2400"))
        self.assertEqual(latest["net_fp_per_hour"], "")

    def test_merchant_teleport_and_aura_floor_distinguish_profiles(self):
        for auto, floor in ((False, 1_000_000), (True, 1_000_000), (True, 10_000_000)):
            self.start(merchant_buy=True, merchant_auto=auto, aura_floor=floor).close()
        groups = view.compare(view.history(self.file))
        self.assertEqual([group.runs for group in groups], [1, 1, 1])

    def test_timing_groups_only_differ_for_effective_changes(self):
        key = lambda **kw: stats.profile_key(SimpleNamespace(fishing=True, **kw))
        self.assertEqual(key(), key(selector_snowy=True))
        self.assertEqual(key(auto_selector=True), key(auto_selector=True, selector_snowy=False))
        self.assertNotEqual(key(auto_selector=True), key(auto_selector=True, selector_snowy=True))
        self.assertEqual(key(), key(pc_speed=1.0, action_speeds={"sale": 1.0}, background_fps=0))
        self.assertEqual(len({key(), key(pc_speed=1.5), key(action_speeds={"sale": .7}),
                              key(background_fps=30), key(background_fps=60), key(performance_mode=True)}), 6)

    def test_enabled_game_rules_split_profiles_without_private_data(self):
        def key(**kw):
            return stats.profile_key(SimpleNamespace(**kw))

        self.assertEqual(key(), key(private_server="SECRET", pop_rules="GLITCHED=Heavenly Potion*1"))
        self.assertTrue(key(daily_rewards=True).startswith("Rewards-"))
        self.assertNotEqual(key(auto_pop=True, pop_rules="GLITCHED=Heavenly Potion*1"),
                            key(auto_pop=True, pop_rules="GLITCHED=Heavenly Potion*2"))
        self.assertNotEqual(key(auto_selector=True, selector_schedule="0=HELL"),
                            key(auto_selector=True, selector_schedule="30=HELL"))
        self.assertNotEqual(key(merchant_buy=True, buy_budget=20, buy_rules="Mari=Lucky Potion*1@10"),
                            key(merchant_buy=True, buy_budget=30, buy_rules="Mari=Lucky Potion*1@10"))
        self.assertEqual(key(auto_craft=True, craft_single="Fortune Potion I"),
                         key(auto_craft=True, craft_single="Fortune Potion I", craft_rules="SECRET"))

    def test_zero_disallowed_and_confirmed_cost_displayed(self):
        writer = self.start()
        for bad in (-1, 0, False, None, "6250", 10**12):
            writer.record("spent", bad)
        writer.record("points", 500)
        writer.record("spent", 6250)
        writer.close()
        summary = stats.summary(file=self.file)
        self.assertEqual(summary.counts["spent"], 6250)
        self.assertIn("-5750", stats.display(summary))

    def test_aura_history_uses_fresh_changes_not_alert_debounce_or_keep(self):
        writer = self.start()
        stop, log = Event(), SimpleNamespace()
        args = SimpleNamespace(aura_floor=1000000)
        aura_features.start(args, stop, log, self.fail, None, (), on_equip=writer.aura)
        watch = log.auras
        watch.read("Equipped Starborn", "NORMAL", fresh=False)
        watch.read("Equipped Origin", "NORMAL", fresh=True)
        watch.read("Equipped Origin", "NORMAL", fresh=True)
        watch.read("Equipped Gilded", "NORMAL", fresh=True)
        watch.read("Equipped Origin", "NORMAL", fresh=True)
        watch.restoring = equipped_id("Equipped Starborn")
        watch.read("Equipped Starborn", "NORMAL", fresh=True)
        watch.reset()
        watch.read("Equipped Origin", "NORMAL", fresh=True)
        watch.read("Equipped SECRET", "NORMAL", fresh=True)
        stop.set()
        watch.read("Equipped Origin", "NORMAL", fresh=True)
        writer.close()
        row, = view.history(self.file)
        self.assertEqual(row.counts["aura"], 2)
        self.assertEqual([(e.label, e.value) for e in row.timeline], [("Origin", 6500000)] * 2)
        entries = self.csv(view.export_timeline, row)
        self.assertEqual([item["name"] for item in entries], ["Origin"] * 2)
        self.assertEqual(entries[0]["odds_denominator"], "6500000")
        self.assertNotIn(b"SECRET", self.file.read_bytes())

    def test_invalid_event_labels_and_odds_not_exported(self):
        writer = self.start()
        with writer.db:
            for kind, n, label in (("profile", 1, "=SECRET"), ("aura", 1000000, "=SECRET"),
                                   ("aura", 1, "Origin"), ("biome", 1, "=SECRET")):
                writer.db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                                  (writer.run, self.clock.return_value, kind, n, label))
        writer.close()
        row, = view.history(self.file)
        self.assertFalse(row.timeline)
        self.assertNotIn("SECRET", repr(row))
        self.assertNotIn("SECRET", repr(self.csv(view.export_csv, [row])))

    def test_legacy_rows_have_no_assumed_zero_cost_or_profile(self):
        with sqlite3.connect(self.file) as db:
            db.executescript("""
                CREATE TABLE runs(id INTEGER PRIMARY KEY, started REAL, updated REAL, finished INTEGER);
                CREATE TABLE events(run INTEGER, at REAL, kind TEXT, n INTEGER, label TEXT);
                INSERT INTO runs VALUES (1, 1699999900, 1700000000, 1);
                INSERT INTO events VALUES (1, 1699999901, 'points', 100, '');
                INSERT INTO events VALUES (1, 1699999910, 'biome', 1, 'WINDY');
            """)
        db.close()
        before = self.file.read_bytes()
        row, = view.history(self.file)
        self.assertIsNone(row.net)
        self.assertIsNone(row.spent)
        self.assertEqual(row.biome_seconds, {"WINDY": 90})
        self.assertFalse(view.compare([row]))
        exported, = self.csv(view.export_csv, [row])
        for key in ("confirmed_net_fp", "confirmed_spent_fp", "profile", "rare_equips"):
            self.assertEqual(exported[key], "")
        self.assertEqual(self.file.read_bytes(), before)

    def test_disabled_statistics_do_not_create_files(self):
        recorder = stats.Recorder(None, self.fail)
        recorder.profile(SimpleNamespace(fishing=True))
        recorder.record("spent", 6250)
        recorder.aura(equipped_id("Equipped Origin"), "NORMAL", 1000000)
        recorder.close()
        self.assertFalse(list(self.home.iterdir()))

    @unittest.skipUnless(os.environ.get("DISPLAY"), "Tk needs an isolated display")
    def test_all_three_tabs_export_their_own_table(self):
        writer = self.start(fishing=True)
        writer.record("biome", 1, "WINDY")
        writer.record("spent", 6250)
        self.advance(120)
        writer.close()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        window = view.HistoryWindow(root)
        window.deiconify()
        with patch.object(stats, "path", return_value=self.file):
            window.refresh()
        window.metric.current(2)
        window.plot()
        for index, key in enumerate(("started", "observed_seconds", "runs")):
            window.tabs.select(index)
            window.update()
            self.assertFalse(window.export.instate(["disabled"]))
            output = self.home / f"{index}.csv"
            with patch.object(view.filedialog, "asksaveasfilename", return_value=output):
                window.export.invoke()
            self.assertIn(key, output.read_text())
            self.assertIn(str(output), window.notice.cget("text"))
