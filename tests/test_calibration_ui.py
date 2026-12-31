"""Exercise the controller without opening a game, recording input or touching a live profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import calibration
from calibration_ui import CalibrationSession
import desktop_config


class CalibrationDialog(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(desktop_config, "CONFIG", self.home / "test.json"))
        self.owner = SimpleNamespace(child=None, closing=False, root=Mock(),
                                     background=SimpleNamespace(busy=False, environment=lambda: {}))
        self.send = Mock()
        self.dialog = CalibrationSession(self.owner, self.send)
        self.request("open")
        self.example = ["nightcap", 1808, 1018, 500, 300]

    def request(self, op, **options):
        self.dialog.request(dict(op=op, dialog=1, **options))
        return self.send.call_args.kwargs["calibration"]

    def test_close_cancels_the_countdown_and_stale_dialog_cannot_write(self):
        self.assertTrue(self.request("measure")["measuring"])
        timer = self.dialog.timer
        self.request("close")
        self.owner.root.after_cancel.assert_called_once_with(timer)
        self.assertIsNone(self.dialog.pending)
        self.dialog.request(dict(op="open", dialog=2))
        self.dialog.finish(self.example)
        self.request("save")
        self.assertFalse(calibration.path().exists())
        self.dialog.request(dict(op="save", dialog=2))
        self.assertEqual(calibration.load(), {"collection": [self.example]})

    def test_measurement_is_explicit_and_never_uses_renderer_coordinates(self):
        self.request("save", point=self.example)
        self.assertFalse(calibration.path().exists())
        self.dialog.finish(self.example)
        self.request("choose", key="play")
        self.request("save")
        self.assertFalse(calibration.path().exists())
        self.dialog.finish(["unknown", 1920, 1080, 400, 200])
        self.assertIsNone(self.dialog.pending)
        self.dialog.finish(self.example)
        self.request("save", point=["sober", 1280, 720, 1, 1])
        self.assertEqual(calibration.load(), {"play": [self.example]})
        for index in (-1, 1, False, "0"):
            self.request("reset", index=index)
            self.assertTrue(calibration.load())
        self.request("reset", index=0)
        self.assertEqual(calibration.load(), {})

    def test_running_macro_blocks_measurement_save_and_reset(self):
        self.dialog.finish(self.example)
        self.owner.child = object()
        self.assertFalse(self.request("save")["measured"])
        self.assertFalse(calibration.path().exists())
        self.assertFalse(self.request("measure")["measuring"])
        self.owner.root.after.assert_not_called()
        calibration.save("collection", self.example)
        self.request("open")
        self.request("reset", index=0)
        self.assertEqual(calibration.load(), {"collection": [self.example]})
