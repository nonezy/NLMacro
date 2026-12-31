import csv
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import analytics_view as view
from biome_names import RETIRED_BIOMES
import session_stats as stats


class SessionHistoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.root / "sample.sqlite3"
        self.clock = self.enterContext(patch.object(stats.time, "time", return_value=1700000000))

    def start(self):
        writer = stats.Recorder(self.file, self.fail)
        self.addCleanup(writer.close)
        return writer

    def test_empty(self):
        self.assertEqual(view.history(self.file), [])
        self.assertFalse(self.file.exists())

    def test_archived_biomes_are_read_only_and_exported_only_when_present(self):
        writer = self.start()
        writer.record("biome", 1, "WINDY")
        for label in RETIRED_BIOMES:
            writer.record("biome", 4, label)
        initial = stats.summary(file=self.file)
        self.assertEqual(initial.biomes, {"WINDY": 1})
        self.assertFalse(RETIRED_BIOMES.intersection(dict(initial.biome_rows("missing"))))
        clean = self.root / "current.csv"
        view.export_csv(clean, view.history(self.file))
        self.assertFalse(any(name in clean.read_text() for name in RETIRED_BIOMES))
        with writer.db:
            for label in sorted(RETIRED_BIOMES):
                writer.db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                                  (writer.run, self.clock.return_value, "biome", 2, label))
        writer.close()
        result = stats.summary(file=self.file)
        expected = {"WINDY": 1, **dict.fromkeys(RETIRED_BIOMES, 2)}
        self.assertEqual(dict(result.biome_rows()), expected)
        self.assertEqual(result.recent, sorted(RETIRED_BIOMES, reverse=True) + ["WINDY"])
        rows = view.history(self.file)
        self.assertEqual(rows[0].biomes, expected)
        output = self.root / "archive.csv"
        view.export_csv(output, iter(rows))
        with output.open(encoding="utf-8-sig") as file:
            item, = csv.DictReader(file)
        self.assertEqual({name: int(item[name]) for name in expected}, expected)

    def test_history_is_newest_first_and_separates_runs(self):
        first = self.start()
        first.record("points", 640)
        first.record("caught", 10)
        first.record("unpriced")
        first.record("merchant", 1, "Mari")
        first.record("biome", 1, "SNOWY")
        self.clock.return_value += 7200
        first.close()
        second = self.start()
        second.record("caught", 3)
        latest, earlier = view.history(self.file)
        self.assertEqual(earlier.hourly("points"), 320)
        self.assertEqual(earlier.hourly("caught"), 5)
        self.assertEqual(earlier.biomes, {"SNOWY": 1})
        self.assertEqual(earlier.merchants, {"Mari": 1})
        self.assertEqual(earlier.counts["unpriced"], 1)
        self.assertIsNone(latest.hourly("caught"))
        self.assertFalse(latest.biomes)
        self.clock.return_value += 60
        row = view.history(self.file)[0]
        self.assertEqual(row.hourly("caught"), 180)
        self.assertIsNone(row.hourly("points"))

    def test_old_heartbeat_stops_at_last_observation(self):
        writer = self.start()
        self.clock.return_value += 180
        writer.heartbeat()
        self.clock.return_value += 90
        self.assertEqual(view.history(self.file)[0].seconds, 180)

    def test_csv_excludes_arbitrary_labels_and_is_private(self):
        writer = self.start()
        writer.record("biome", 2, "NORMAL")
        writer.record("merchant", 1, "Rin")
        writer.record("caught", 6)
        with writer.db:
            for kind in ("merchant", "biome", "unknown"):
                writer.db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                                  (writer.run, self.clock.return_value, kind, 1, "=SECRET"))
        self.clock.return_value += 120
        writer.close()
        rows = view.history(self.file)
        self.assertNotIn("SECRET", repr(rows))
        output = self.root / "stats.csv"
        view.export_csv(output, rows)
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("SECRET", output.read_text())
        with output.open(encoding="utf-8-sig") as file:
            item, = csv.DictReader(file)
        self.assertEqual(item["NORMAL"], "2")
        self.assertEqual(item["Rin"], "1")
        self.assertEqual(item["caught_per_hour"], "180.0")
        self.assertEqual(item["confirmed_fp_per_hour"], "")
        with self.assertRaises(FileExistsError):
            view.export_csv(output, [])

    def test_corrupt_storage_is_not_rewritten(self):
        self.file.write_bytes(b"corrupt")
        with self.assertRaises(sqlite3.DatabaseError):
            view.history(self.file)
        self.assertEqual(self.file.read_bytes(), b"corrupt")
