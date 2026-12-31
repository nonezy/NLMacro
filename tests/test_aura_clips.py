from contextlib import redirect_stderr
from dataclasses import replace
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

import app
import biome
import aura_clips as clips
import desktop_config as config
from linux_desktop import NotFocused, Window
from roblox_session import RobloxSession


class ClipTests(TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(self.tmp)))
        self.enterContext(patch.dict(biome.PLAYER_LOG_SOURCES, nightcap=self.tmp))
        self.enterContext(patch.object(clips.shutil, "disk_usage", return_value=SimpleNamespace(free=2**32)))
        self.path = self.tmp / "Player.log"
        self.path.touch()
        info = self.path.stat()
        self.log = SimpleNamespace(session=RobloxSession(job="test", ready=True, accepted=True),
                                   identity=(info.st_dev, info.st_ino), path=self.path)
        self.stop, self.report = threading.Event(), Mock()
        self.rec = clips.Recorder(self.stop, self.log, self.report)
        self.win = Window("0x12", 8, 10, 640, 360, "nightcap")
        self.d = Mock(client="nightcap")
        self.d.foreground.return_value = self.win
        self.d.grab.return_value = np.full((360, 640, 3), (246, 21, 12), np.uint8)
        self.pic = clips.encode(self.d.grab.return_value)
        self.pair = [(0, self.pic), (1 / clips.FPS, self.pic)]

    def test_seconds_count_and_bytes_are_bounded(self):
        buf = clips.Buffer()
        for i in range(500):
            buf.append(i / 10, self.pic)
        self.assertEqual(len(buf.frames), 300)
        buf.append(99, self.pic)
        self.assertEqual(len(buf.frames), 11)
        with patch.object(clips, "RAM_LIMIT", 2 * self.pic.nbytes):
            buf.append(100, self.pic)
            self.assertEqual(len(buf.frames), 2)
            self.assertEqual(buf.size, 2 * self.pic.nbytes)

    def test_private_playable_video_with_capped_resolution_fps_and_color(self):
        data = np.zeros((900, 1600, 3), np.uint8)
        frames = []
        for i in range(8):
            data[:, :, 0] = 15 + i * 31
            frames.append((i / 5, clips.encode(data)))
        path = clips.folder() / clips.save("Twilight", frames, self.stop)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(path.parent.iterdir()), [path])
        reader = cv2.VideoCapture(str(path))
        try:
            self.assertAlmostEqual(reader.get(cv2.CAP_PROP_FPS), 5, delta=.01)
            for i in range(8):
                ok, image = reader.read()
                self.assertTrue(ok)
                self.assertEqual(image.shape, (720, 1280, 3))
                self.assertAlmostEqual(int(image[0, 0, 2]), 15 + i * 31, delta=12)
                self.assertLess(int(image[0, 0, 0]), 8)
            self.assertFalse(reader.read()[0])
        finally:
            reader.release()

    def test_no_overwrites_or_moving_older_files_when_space_runs_out(self):
        previous = clips.prepare() / "previous.mp4"
        previous.write_bytes(b"abc")
        for limit in (3, 5):
            with patch.object(clips, "DISK_LIMIT", limit), self.assertRaises(OverflowError):
                clips.save("Common", self.pair, self.stop)
        with patch.object(clips, "MIN_FREE", 2**33), self.assertRaises(OverflowError):
            clips.save("Common", self.pair, self.stop)
        self.assertEqual(list(clips.folder().iterdir()), [previous])
        self.assertEqual(previous.read_bytes(), b"abc")

    def test_cancel_corrupt_frames_and_unknown_names_leave_no_files(self):
        self.assertIsNone(clips.save("../test", self.pair, self.stop))
        self.assertIsNone(clips.save("Origin", self.pair[:1], self.stop))
        self.assertIsNone(clips.save("Origin", [(0, self.pic), (4, self.pic)], self.stop))
        with self.assertRaises(OSError):
            clips.save("Origin", [(0, self.pic), (.2, np.zeros(3, np.uint8))], self.stop)
        self.stop.set()
        self.assertIsNone(clips.save("Origin", self.pair, self.stop))
        self.assertEqual(list(clips.folder().iterdir()), [])

    def test_avoid_symlinks_and_shared_folders(self):
        directory = clips.prepare()
        directory.chmod(0o755)
        with self.assertRaises(OSError):
            clips.prepare()
        directory.rmdir()
        directory.symlink_to(self.tmp)
        with self.assertRaises(OSError):
            clips.prepare()

    def test_only_the_expected_recent_live_session_may_be_recorded(self):
        self.assertTrue(biome.live_game(self.log, "nightcap"))
        self.assertIsNone(biome.live_game(self.log, "sober"))
        for changes in (dict(accepted=False), dict(job=None), dict(ready=False)):
            with patch.object(self.log, "session", replace(self.log.session, **changes)):
                self.rec.tick(self.d, 0)
                self.assertIsNone(self.rec.target)
        with patch.object(self.log, "identity", (1, 0)):
            self.assertIsNone(biome.live_game(self.log, "nightcap"))
        for delta in (-61, 20):
            now = time.time() + delta
            os.utime(self.path, (now, now))
            self.assertIsNone(biome.live_game(self.log, "nightcap"))
        self.d.foreground.assert_not_called()
        self.d.grab.assert_not_called()

    def test_change_in_focus_client_geometry_or_game_discards_capture(self):
        for change in (None, replace(self.win, client="sober"), replace(self.win, width=900), "job", "lost"):
            self.d.foreground.side_effect = None
            self.d.grab.side_effect = None
            self.rec.tick(self.d, 0)
            self.rec.tick(self.d, .2)
            self.assertTrue(self.rec.buffer.frames)
            self.rec.request("Origin")
            if change == "job":
                self.log.session = replace(self.log.session, generation=2)
            elif change == "lost":
                self.d.grab.side_effect = NotFocused()
            else:
                self.d.foreground.side_effect = [self.win, change]
            self.rec.tick(self.d, .4)
            self.assertFalse(self.rec.buffer.frames)
            self.assertTrue(self.rec.requests.empty())
            self.assertIsNone(self.rec.pending)
        self.d.arm.assert_not_called()

    def test_exact_game_rectangle_burst_coalescing_and_five_seconds_after(self):
        self.rec.request("Origin")
        self.assertTrue(self.rec.requests.empty())
        self.rec.tick(self.d, 0)
        self.rec.tick(self.d, .2)
        self.d.grab.assert_called_once_with((8, 10, 648, 370))
        with patch.object(clips.time, "monotonic", return_value=.4):
            self.rec.request("../file")
            self.rec.request("Origin")
            self.rec.request("Common")
        for i in range(2, 27):
            self.rec.tick(self.d, i / 5)
        self.report.assert_not_called()
        self.assertFalse(clips.folder().exists())
        self.rec.tick(self.d, 5.4)
        self.report.assert_called_once()
        self.assertEqual(len(list(clips.folder().glob("*-Origin.mp4"))), 1)
        self.assertFalse(self.rec.buffer.frames)
        self.d.arm.assert_not_called()

    def test_capture_error_is_local_and_closes_the_display(self):
        self.d.foreground.side_effect = RuntimeError("PRIVATE")
        with patch.object(clips, "NestedDesktop", return_value=self.d):
            self.rec.run()
        self.d.close.assert_called_once()
        self.report.assert_called_once()
        self.assertNotIn("PRIVATE", self.report.call_args.args[0])
        self.assertFalse(self.stop.is_set())

    def test_storage_and_notification_thresholds_filter_independently(self):
        def replay(args, stop, log, **_):
            for name in ("_None_", "Common", "meta", "Origin", "meta"):
                log.auras.read("Equipped " + name, "NORMAL", fresh=True)
            return 0

        for clip, notify in ((10_000, 1_000_000), (1_000_000, 10_000)):
            args = SimpleNamespace(clip_aura=clip, aura_floor=notify, record_stats=False,
                                   pc_speed=1, summary_minutes=0, stop_at=None, keep_aura=None)
            with (patch.object(app, "RUNTIME", self.tmp / "run"), patch.object(app, "say"),
                  patch.object(app, "run_macro", replay), patch.object(app, "follow"), patch.object(app, "control"),
                  patch.object(clips, "Recorder") as record, patch.object(app.discord_notify, "Notifier") as webhook):
                result = app.run_instance(args, threading.Event(), self.log, ["local"], {"notify_aura"})
            self.assertEqual(result, 0)
            record.return_value.join.assert_called_once()
            self.assertEqual([x.args[0] for x in record.return_value.request.call_args_list],
                             (["meta"] if clip == 10_000 else []) + ["Origin"])
            self.assertEqual([x.args[0] for x in webhook.return_value.emit_aura.call_args_list],
                             (["meta"] if notify == 10_000 else []) + ["Origin"])

    def test_unequipped_roll_is_invisible_and_manual_equip_is_indistinguishable(self):
        args = SimpleNamespace(clip_aura=1_000_000, aura_floor=1, keep_aura=0)
        with patch.object(clips, "Recorder") as recorder:
            app.aura_features.start(args, self.stop, self.log, self.report, None, ())
            watch = self.log.auras
            watch.read("Equipped Common", "NORMAL", fresh=False)
            # A roll that leaves presence unchanged cannot be inferred. Even
            # a hypothetical roll label isn't an authenticated equip signal.
            for state in ("Equipped Common", "Rolled Origin", "Equipped Common"):
                watch.read(state, "NORMAL", fresh=True)
            recorder.return_value.request.assert_not_called()
            watch.read("Equipped Origin", "NORMAL", fresh=True)
            recorder.return_value.request.assert_called_once_with("Origin")

    def test_cli_must_specify_background_and_native_log(self):
        self.assertFalse(config.DEFAULTS.get("clip_aura"))
        for flags in ("run", "monitor --background-window", "run --background-window --log-file file",
                      "run --background-window --log-dir folder", "run --background-window --clip-aura 23"):
            with (patch.object(app.sys, "argv", ["mmacro", "--clip-aura", "1", *flags.split()]),
                  patch.object(app, "run_instance") as start, redirect_stderr(StringIO()), self.assertRaises(SystemExit),
                  patch.object(app.game, "desktop", Mock(client="nightcap", background="--background-window" in flags))):
                app.main()
            start.assert_not_called()
        with (patch.object(app.sys, "argv", ["mmacro", "run", "--background-window", "--clip-aura", "10000"]),
              patch.object(app.game, "desktop", Mock(client="nightcap", background=True, commands=())),
              patch.object(app, "run_instance", return_value=0) as start, patch.object(config, "load", return_value=config.DEFAULTS),
              patch.object(app.signal, "signal"), patch.object(app.game, "ABORT", False), patch.object(app, "say")):
            self.assertEqual(app.main(), 0)
            args, _, log = start.call_args.args[:3]
            self.assertEqual(args.clip_aura, 10000)
            self.assertEqual(log.paths, biome.player_sources("nightcap"))
            self.assertTrue(log.track_session)
