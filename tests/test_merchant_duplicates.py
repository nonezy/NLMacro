from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from merchant_watch import MerchantWatch

LINE = "[Merchant]: Jester has arrived on the island"


class MerchantTests(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(TemporaryDirectory())) / "recent.json"
        self.now = self.enterContext(patch("merchant_watch.time.time", return_value=1000))
        self.frames = self.enterContext(patch("merchant_watch.time.monotonic", return_value=0))
        self.job = "private-job"
        self.log = []
        self.alerts = []

    def watch(self):
        return MerchantWatch({"Jester", "Mari"}, self.alerts.append, cache=self.cache,
                             report=self.log.append, job=lambda: self.job)

    def test_ocr_never_dispatches_even_with_expchat_enabled(self):
        arrivals = Mock()
        watch = MerchantWatch({"Jester"}, self.alerts.append, job=lambda: self.job,
                              arrivals=arrivals, expchat_trips=True)
        watch.observe_chat(set())
        for t in (3, 6, 9):
            self.frames.return_value = t
            watch.observe_chat({"Jester"})
        watch.read_log(LINE, allow_undated=True)
        self.assertEqual(self.alerts, ["Jester"])
        arrivals.offer.assert_not_called()

    def test_log_then_chat_restart_and_expiry(self):
        w = self.watch()
        w.observe_chat(set())
        w.read_log(LINE, allow_undated=True)
        self.now.return_value += 95
        w.observe_chat({"Jester"})
        self.assertIn("source=LOG", self.log[0])
        self.assertIn("source=OCR reason=cooldown", self.log[1])
        self.watch().read_log(LINE, allow_undated=True)
        self.assertEqual(self.alerts, ["Jester"])
        self.assertNotIn(self.job, self.cache.read_text())
        self.now.return_value += 85
        self.watch().read_log(LINE, allow_undated=True)
        self.assertEqual(self.alerts, ["Jester", "Jester"])

    def test_chat_before_join_and_new_server(self):
        w = self.watch()
        self.job = None
        w.observe_chat(set())
        w.observe_chat({"Jester"})
        self.job = "one"
        w.read_log(LINE, allow_undated=True)
        w.arrived("Mari")
        self.job = "two"
        w.read_log(LINE, allow_undated=True)
        self.assertEqual(self.alerts, ["Jester", "Mari", "Jester"])

    def test_ocr_flicker_after_cooldown(self):
        w = self.watch()
        w.observe_chat(set())
        w.observe_chat({"Mari"})
        self.now.return_value += 200
        w.observe_chat(set())
        w.observe_chat({"Mari"})
        self.assertEqual(self.alerts, ["Mari"])
        for t in range(3, 34, 3):
            self.frames.return_value = t
            w.observe_chat(set())
        w.observe_chat({"Mari"})
        self.assertEqual(self.alerts, ["Mari", "Mari"])

    def test_racing_sources_and_replayed_timestamp(self):
        w = self.watch()
        stamp = w.started_at + timedelta(seconds=1)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda ts: w.arrived("Jester", ts, source="LOG" if ts else "OCR"), [stamp, None]))
        self.now.return_value += 200
        w.arrived("Jester", stamp, source="LOG")
        self.assertIn("replayed_log", self.log[-1])
        self.assertEqual(self.alerts, ["Jester"])
