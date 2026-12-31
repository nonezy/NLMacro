"""Eden detection and privacy checks. No external files or running game required."""
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

import aura_clips
import aura_features
import eden_watch as eden
from linux_desktop import Window


class EdenTests(TestCase):
    def setUp(self):
        self.stopped = Event()
        self.report, self.notifier, self.recorder = Mock(), Mock(), Mock()
        self.log = SimpleNamespace()
        self.watch = eden.Watcher(self.stopped, self.log, self.report, self.notifier, self.recorder)
        self.desktop = Mock(client="nightcap")
        self.window = Window("0x10", 0, 0, 640, 360, "nightcap")
        self.desktop.foreground.return_value = self.window
        self.live = self.enterContext(patch.object(eden, "live_game", return_value=(1, 2, "private")))
        self.match = self.enterContext(patch.object(eden, "matches", return_value=True))

    def test_confirm_then_suppress_repeats(self):
        self.watch.tick(self.desktop, 3)
        self.report.assert_not_called()
        for when in (6, 9, 70):
            self.watch.tick(self.desktop, when)
        self.report.assert_called_once()
        self.recorder.request.assert_called_once_with("Eden")
        self.assertIn("Eden", aura_clips.NAMES)
        key, payload = self.notifier._emit.call_args.args
        self.assertEqual(key, "notify_eden")
        data = payload("secret")
        self.assertNotIn("secret", str(data))
        self.assertNotIn("private", str(data))
        self.assertEqual(data["allowed_mentions"]["parse"], [])
        self.assertEqual(set(data), {"allowed_mentions", "embeds"})
        self.match.return_value = False
        for when in (73, 76):
            self.watch.tick(self.desktop, when)
        self.match.return_value = True
        for when in (79, 82):
            self.watch.tick(self.desktop, when)
        self.assertEqual(self.report.call_count, 2)

    def test_missed_second_frame_invalidates_hit(self):
        self.match.side_effect = [True, False, True]
        for when in (3, 6, 9):
            self.watch.tick(self.desktop, when)
        self.report.assert_not_called()

    def test_session_change_or_missing_window_discards_result(self):
        self.watch.tick(self.desktop, 3)
        self.live.side_effect = [(1, 2, "private"), (3, 4, "other")]
        self.watch.tick(self.desktop, 6)
        self.live.side_effect = None
        self.watch.tick(self.desktop, 9)
        self.desktop.foreground.return_value = None
        self.watch.tick(self.desktop, 12)
        self.watch.tick(self.desktop, 15)
        self.assertEqual(self.desktop.grab.call_count, 3)
        self.report.assert_not_called()

    def test_no_capture_without_live_game(self):
        self.live.return_value = None
        self.watch.tick(self.desktop, 3)
        self.live.return_value = (1, 2, "private")
        self.stopped.set()
        self.watch.tick(self.desktop, 6)
        self.desktop.grab.assert_not_called()

    def test_opt_in_required_for_clips_and_alerts(self):
        args = SimpleNamespace(eden_watch=True)
        with patch.object(eden.Watcher, "start"), patch.object(aura_clips, "Recorder") as rec:
            workers = aura_features.start(args, self.stopped, self.log, self.report, self.notifier, ())
            self.assertIsNone(workers.watcher.notifier)
            self.assertIsNone(workers.watcher.recorder)
            rec.assert_not_called()
            args.clip_eden = True
            workers = aura_features.start(args, self.stopped, self.log, self.report, self.notifier, {"notify_eden"})
            self.assertIs(workers.watcher.notifier, self.notifier)
            self.assertIs(workers.watcher.recorder, rec.return_value)

    def test_eden_requires_private_game_display_and_source(self):
        args = SimpleNamespace(eden_watch=True, mode="run", log_file=None, log_dir=None, background_window=False)
        with self.assertRaises(ValueError):
            aura_features.validate(args)
        args.background_window = True
        aura_features.validate(args)
        args.log_file = "/tmp/example"
        with self.assertRaises(ValueError):
            aura_features.validate(args)


class VisualFeatures(TestCase):
    def test_synthetic_double_arc_and_partial_silhouettes(self):
        # Two hand-drawn polygons. Exercise the real contour and density
        # checks after downsampling without storing an in-game screenshot.
        upper = [(0, 20), (11, 14), (34, 13), (51, 0), (69, 7), (84, 18), (114, 17),
                 (119, 25), (91, 46), (85, 31), (70, 26), (44, 24), (21, 30), (10, 49), (4, 29)]
        lower = [(6, 63), (17, 56), (28, 68), (45, 79), (63, 85), (82, 76),
                 (98, 55), (111, 64), (90, 83), (69, 99), (46, 91), (26, 87)]
        frame = np.zeros((540, 960, 3), np.uint8)
        for part in (upper, lower):
            cv2.fillPoly(frame, [np.array(part, np.int32) + (430, 210)], (255, 255, 255))
            if part is upper:
                self.assertFalse(eden.matches(frame))
        for h in (540, 720, 1018, 1080, 1440):
            with self.subTest(height=h):
                self.assertTrue(eden.matches(cv2.resize(frame, (round(h*16/9), h))))
        frame[210:260] = 0
        self.assertFalse(eden.matches(frame))

    def test_empty_and_busy_frames_do_not_match(self):
        rng = np.random.default_rng(42)
        for frame in (np.zeros((360, 640, 3), np.uint8), np.full((360, 640, 3), 255, np.uint8),
                      rng.integers(0, 256, (360, 640, 3), dtype=np.uint8)):
            self.assertFalse(eden.matches(frame))
