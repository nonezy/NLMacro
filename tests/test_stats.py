from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
import os
from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import desktop_config
import game
from localization import tr
import session_stats as stats


class StatisticsTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(self.home)))
        self.enterContext(patch.object(desktop_config, "CONFIG", self.home / "config.json"))
        self.clock = self.enterContext(patch.object(stats.time, "time", return_value=1750000000.))
        self.file = stats.path()
        self.report = Mock()

    def start(self):
        writer = stats.Recorder(self.file, self.report)
        self.addCleanup(writer.close)
        return writer

    def test_summary_before_first_session_does_not_create_storage(self):
        self.assertEqual(stats.summary(), stats.Summary())
        with self.assertRaises(ValueError):
            stats.summary("typo")
        self.assertFalse(self.file.exists())

    def test_zero_pairs_still_counts_a_game_and_rate_uses_total_runtime(self):
        writer = self.start()
        writer.record("caught", 7)
        writer.record("sold", 25)
        writer.record("failed")
        writer.record("memory", 0)
        writer.record("memory", 4)
        writer.record("merchant", 1, "Mari")
        self.assertEqual(stats.summary().metrics()[2][1], "—")
        self.clock.return_value += 7200
        writer.close()
        writer.record("caught")
        summary = stats.summary()
        self.assertEqual(summary.runs, 1)
        self.assertEqual([x[1] for x in summary.metrics()], ["02:00:00", "7", "3.5"])
        self.assertEqual(summary.counts, {"caught": 7, "sold": 25, "failed": 1, "rounds": 2, "memory": 4})
        self.assertEqual(summary.merchants, {"Mari": 1})
        self.report.assert_not_called()

    def test_no_arbitrary_text_or_untrusted_labels(self):
        writer = self.start()
        secret = "http://example.invalid/?password=SECRET"
        for key in ("merchant", "biome", "unknown", secret, "accepted"):
            writer.record(key, 1, secret)
        for value in (0, 101, -1, True, 1.5, None, secret):
            writer.record("caught", value)
        writer.record("memory", 11)
        writer.close()
        self.assertEqual(stats.summary().counts, {"accepted": 1})
        self.assertFalse(stats.summary().merchants or stats.summary().biomes)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.file.parent.stat().st_mode & 0o777, 0o700)
        for path in self.file.parent.iterdir():
            self.assertNotIn(b"SECRET", path.read_bytes())

    def test_only_last_session_and_latest_five_biomes(self):
        writer = self.start()
        writer.record("rejoin")
        writer.close()
        self.clock.return_value += 10
        writer = self.start()
        sequence = ["NORMAL", "HELL", "NORMAL", "RAINY", "NORMAL", "STARFALL"]
        for biome in sequence:
            writer.record("biome", 1, biome)
        summary = stats.summary()
        self.assertEqual(summary.recent, sequence[::-1][:5])
        self.assertEqual(summary.biomes["NORMAL"], 3)
        self.assertEqual(summary.counts["rejoin"], 0)
        self.assertEqual(stats.summary("all").counts["rejoin"], 1)
        self.assertIn("NORMAL ×3", stats.display(summary))

    def test_rolling_periods_clip_sessions_and_include_lower_boundary(self):
        then = self.clock.return_value
        writer = self.start()
        writer.record("sc")
        self.clock.return_value += 3600
        writer.record("br")
        self.clock.return_value += 3600
        writer.close()
        for period, duration in (("hour", 3600), ("week", 7 * 86400), ("month", 30 * 86400)):
            with self.subTest(period=period):
                result = stats.summary(period, now=then + duration + 3600)
                self.assertEqual((result.runs, result.seconds, result.counts), (1, 3600, {"br": 1}))
                self.assertEqual(stats.summary(period, now=then + duration + 7201), stats.Summary())

    def test_today_is_local_midnight(self):
        start = datetime(2026, 12, 17).timestamp()
        self.clock.return_value = start - 60
        writer = self.start()
        writer.record("caught", 2)
        self.clock.return_value = start
        writer.record("claimed")
        self.clock.return_value += 12
        writer.close()
        result = stats.summary("today")
        self.assertEqual((result.runs, result.seconds, result.counts), (1, 12, {"claimed": 1}))
        self.assertEqual(stats.summary("all").seconds, 72)

    def test_only_recent_heartbeat_advances_and_a_finished_run_stays_fixed(self):
        writer = self.start()
        self.clock.return_value += 30
        writer.heartbeat()
        self.clock.return_value += 20
        self.assertEqual(stats.summary().seconds, 50)
        self.clock.return_value += 600
        self.assertEqual(stats.summary().seconds, 30)
        writer.close()
        self.clock.return_value += 20
        self.assertEqual(stats.summary().seconds, 650)

    def test_concurrent_recording_reading_and_reopen(self):
        writer = self.start()

        def run(key):
            for i in range(125):
                writer.record(key)
                if i % 10 == 0:
                    writer.heartbeat()
                    self.assertGreater(stats.summary().counts[key], 0)

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(run, ("caught", "board", "br")))
        writer.close()
        self.assertEqual(stats.summary().counts, dict(caught=125, board=125, br=125))
        self.report.assert_not_called()

    def test_damaged_storage_warns_once_and_leaves_existing_data(self):
        self.file.parent.mkdir()
        self.file.write_bytes(b"SECRET corrupt database")
        writer = self.start()
        writer.record("caught")
        writer.heartbeat()
        writer.close()
        self.report.assert_called_once()
        self.assertEqual(self.file.read_bytes(), b"SECRET corrupt database")
        stderr = StringIO()
        with patch.object(app.sys, "argv", ["mmacro", "stats"]), redirect_stderr(stderr):
            self.assertEqual(app.main(), 1)
        self.assertNotIn("SECRET", stderr.getvalue())

    def test_no_recorder_creates_no_files(self):
        writer = stats.Recorder(None, self.report)
        writer.record("memory", 7)
        writer.heartbeat()
        writer.close()
        self.assertFalse(self.file.exists())
        self.report.assert_not_called()

    def test_stats_cli_is_read_only_without_game_or_webhooks(self):
        writer = self.start()
        writer.record("biome", 1, "WINDY")
        writer.close()
        out = StringIO()
        with (patch.object(app.sys, "argv", ["mmacro", "stats", "--period", "week"]),
              patch.object(app, "run_instance") as start, patch.object(game.desktop, "arm") as arm,
              patch.object(app.discord_notify, "Notifier") as notify, redirect_stdout(out)):
            self.assertEqual(app.main(), 0)
        start.assert_not_called()
        arm.assert_not_called()
        notify.assert_not_called()
        self.assertIn("WINDY", out.getvalue())
        self.assertIn(tr("Проверки доски"), out.getvalue())

    def test_global_switch_and_one_run_override(self):
        for enabled, flag in ((True, False), (False, False), (True, True)):
            argv = ["mmacro", "run", "--no-fishing", "--no-items"] + (["--no-stats"] if flag else [])
            desktop_config.save(dict(desktop_config.DEFAULTS, record_stats=enabled))
            with (patch.object(app.sys, "argv", argv), patch.object(app.signal, "signal"),
                  patch.object(app, "run_instance", return_value=0) as start, patch.object(app, "say"),
                  patch.object(game.desktop, "close"), patch.object(game, "ABORT", False)):
                self.assertEqual(app.main(), 0)
                self.assertEqual(start.call_args.args[0].record_stats, enabled and not flag)
            self.assertEqual(desktop_config.load()["record_stats"], enabled)

    def test_log_labels_normalized_and_redundant_updates_ignored(self):
        writer = self.start()
        stop = Event()
        log = Mock()
        data = iter(["NORMAL", "normal", "EVENT SAND_STORM", "[SAND STORM]", "mystery", "RAINY"])

        def poll(_merchants):
            try:
                return next(data)
            except StopIteration:
                stop.set()
                return None

        log.poll.side_effect = poll
        with patch.object(app, "say"), patch.object(stop, "wait"):
            app.follow(log, stop, stats=writer)
        self.assertEqual(stats.summary().biomes, {"NORMAL": 1, "SAND STORM": 1, "RAINY": 1})
