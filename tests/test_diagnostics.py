from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from unittest.mock import patch

import app
import biome
import desktop_config
import diagnostics
import game
from linux_desktop import Window
from localization import tr


RPC = ('[FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence","data":'
       '{"largeImage":{"hoverText":"Windy"},"state":"Equipped TEST_SECRET"}}\n')
JOB = "12345678-1234-1234-1234-123456789abc"
JOIN = f"[FLog::Output] ! Joining game '{JOB}' place 15532962292 at 127.0.0.1\n"
MERCHANT = "2026-04-04T10:00:00Z, [Merchant]: <b>Mari</b> has arrived on the island\n"


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.players = {k: self.root / k for k in diagnostics.CLIENTS}
        self.wrappers = {k: self.root / (k + "-TEST_SECRET.log") for k in diagnostics.CLIENTS}
        for path in self.players.values():
            path.mkdir()
        self.nightcap = self.players["nightcap"] / "abc_Player_TEST_SECRET.log"
        self.sources = self.wrappers["nightcap"], self.players["nightcap"]
        self.enterContext(patch.multiple(biome, PLAYER_LOG_SOURCES=self.players, WRAPPER_LOG_SOURCES=self.wrappers,
                                         LOG_SOURCES=self.sources, _NATIVE_PLAYER=self.root / "native-player"))
        self.enterContext(patch.object(desktop_config, "load", return_value=dict(
            desktop_config.DEFAULTS, webhook_url="TEST_SECRET", private_server="TEST_SECRET", desktop_mode="kde",
        )))
        self.window = Window("0xdead", 0, 0, 1920, 1080, "nightcap")
        self.foreground = self.enterContext(patch.object(game.desktop, "foreground", return_value=self.window))
        self.enterContext(patch.object(game.desktop, "close"))
        for blocked in ("arm", "grab", "click_at", "move", "key"):
            if hasattr(game.desktop, blocked):
                self.enterContext(patch.object(game.desktop, blocked, side_effect=AssertionError(blocked)))

    def test_export_contains_only_known_codes_and_safe_metadata(self):
        state = self.root / "mmacro-linux"
        state.mkdir()
        (state / "mmacro.log").write_text(
            "01:00:00 WARN catch_failed token=TEST_SECRET\n"
            "01:00:01 WARN TEST_SECRET\n"
            "01:00:02 NLMacro error: https://example.com/TEST_SECRET\n"
            "01:00:03 player chat with TEST_SECRET\n", encoding="utf-8",
        )
        output = self.root / "diagnostics.zip"
        with patch.dict(os.environ, XDG_STATE_HOME=str(self.root)):
            diagnostics.export_zip(output, "memory", True)
        with ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {"diagnostics.txt", "events.txt"})
            self.assertIn(b"Stage: memory", archive.read("diagnostics.txt"))
            self.assertNotIn(b"TEST_SECRET", archive.read("diagnostics.txt"))
            self.assertEqual(archive.read("events.txt"), b"01:00:00 catch_failed\n01:00:02 macro_error")

    def test_selected_player_and_monitoring_source_can_differ(self):
        self.nightcap.write_text(RPC + MERCHANT + JOIN + "https://server.example/TEST_SECRET\n")
        self.wrappers["nightcap"].write_text(RPC * 2)
        os.utime(self.nightcap, (200, 200))
        os.utime(self.wrappers["nightcap"], (210, 210))
        with patch.object(diagnostics.time, "time", return_value=240):
            output = diagnostics.report()
        self.assertIn("Nightcap · 1920×1080", output)
        self.assertIn("Nightcap Player · 40", output)
        self.assertIn("Nightcap wrapper · 30", output)
        self.assertIn("Biome RPC 1 · Join 1 · Merchant 1", output)
        self.assertIn("Biome RPC 2 · Join 0 · Merchant 0", output)
        for private in (JOB, "0xdead", "127.0.0.1", "TEST_SECRET", "server.example", str(self.root), "Mari", "Windy"):
            self.assertNotIn(private, output)

    def test_newest_log_agrees_with_watcher_after_rotation_and_tie(self):
        wrapper = self.wrappers["nightcap"]
        wrapper.write_text(RPC.replace("Windy", "HEAVEN"))
        self.nightcap.write_text(RPC)
        os.utime(wrapper, (100, 100))
        os.utime(self.nightcap, (200, 200))
        (self.nightcap.parent / "CrashHandler_Player_2026.log").write_text(RPC)
        log = biome.BiomeLog()
        self.assertEqual(log.poll(), "WINDY")
        self.assertIn("Nightcap Player", diagnostics.log_summary(self.sources))
        os.utime(wrapper, (200, 200))
        self.assertEqual(log.poll(), "HEAVEN")
        self.assertIn("Nightcap wrapper", diagnostics.log_summary(self.sources))
        wrapper.unlink()
        old = wrapper.with_name("TEST_SECRET.log")
        old.write_text(RPC.replace("Windy", "RAINY"))
        wrapper.symlink_to(self.root / "inside_flatpak" / old.name)
        self.assertEqual(log.poll(), "RAINY")
        self.assertEqual(biome.newest_log(self.sources), (wrapper, log.path))
        self.assertNotIn(old.name, diagnostics.log_summary(self.sources))

    def test_counts_only_whole_lines_in_bounded_tail_and_skips_partial_start(self):
        end = MERCHANT + RPC + JOIN.rstrip()
        self.nightcap.write_text(JOIN + end)
        for offset, expected in ((0, 1), (1, 0)):
            with patch.object(diagnostics, "TAIL", len(end.encode()) - offset):
                self.assertIn(f"Biome RPC 1 · Join 0 · Merchant {expected}", diagnostics.log_summary(self.sources))

    def test_ignores_spoofed_joins_bad_rpc_and_unrelated_merchant_chat(self):
        self.nightcap.write_bytes(
            b"\xff [FLog::CreatorOutput] " + JOIN.encode() + JOIN.replace("15532962292", "999").encode()
            + b"[BloxstrapRPC] {" + b"[" * 1500 + b"\n[Merchant]: who has arrived?\n"
            + b"[BloxstrapRPC] " + b"[" * 1500 + b"\n" + RPC.encode()
        )
        self.assertIn("Biome RPC 1 · Join 0 · Merchant 0", diagnostics.log_summary(self.sources))

    def test_unavailable_desktop_and_missing_logs_are_reported_without_errors_or_paths(self):
        self.foreground.side_effect = RuntimeError("PRIVATE_TITLE")
        result = diagnostics.report()
        self.assertNotIn("PRIVATE_TITLE", result)
        self.assertIn(tr("журнал не найден"), result)
        self.assertIn(tr("Окно игры недоступно. Проверь рабочее окружение."), result)

    def test_read_error_and_negative_age(self):
        self.nightcap.write_text(RPC)
        with patch.object(Path, "open", side_effect=PermissionError("TEST_SECRET")):
            self.assertEqual(diagnostics.log_summary(self.sources), tr("нет доступа к журналу"))
        with patch.object(diagnostics.time, "time", return_value=0):
            self.assertIn("Nightcap Player · 0", diagnostics.log_summary(self.sources))

    def test_cli_handles_custom_log_without_recording_or_starting_session(self):
        sample = self.root / "LOCAL_SECRET.log"
        sample.write_text(RPC)
        self.foreground.return_value = None
        out = StringIO()
        with (patch.object(app.sys, "argv", ["mmacro", "diagnostics", "--log-file", str(sample)]),
              patch.object(app, "run_instance") as start, patch.object(app, "say") as log, redirect_stdout(out)):
            self.assertEqual(app.main(), 0)
        self.assertIn("Biome RPC 1", out.getvalue())
        self.assertNotIn("LOCAL_SECRET", out.getvalue())
        self.foreground.assert_called_once()
        start.assert_not_called()
        log.assert_not_called()

    def test_short_wait_allows_switching_to_the_game(self):
        self.foreground.side_effect = (None, self.window)
        with patch.object(diagnostics.time, "sleep") as pause:
            self.assertIn("Nightcap · 1920×1080", diagnostics.report(wait=5))
            pause.assert_called_once()
