from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase
from unittest.mock import call, Mock, patch

import numpy as np

import fishing
import fish_points as fp
import game
from linux_desktop import NotFocused, Window
import ocr
import session_stats


W = Window("game", -1280, 40, 1920, 1080, "nightcap")


def running():
    return False


def hud():
    img = np.zeros((60, 227, 3), np.uint8)
    img[22:36, 47:135:3] = 81, 218, 255
    return img


class FishPointsTests(TestCase):
    def test_exact_value_rejects_abbreviations_and_rolling_digits(self):
        for label, amount in (("0", 0), (" 20 ", 20), ("124,797", 124797), ("2,054,906", 2054906)):
            self.assertEqual(fp.parse(label), amount)
        for label in (None, "", "-1", "99+", "01", "1234", "1.2m", "15k", "1,23", "12,34,567",
                      "x 12", "124,8792", "1O0", "१", "0,000", "1,000,000,000,000", "123,000 FP"):
            with self.subTest(label=label):
                self.assertIsNone(fp.parse(label))

    def test_hud_excludes_icon_and_other_currency_colours(self):
        for colour in ((0, 0, 0), (252, 219, 97), (179, 91, 220), (255, 255, 255), (81, 218, 255)):
            rgb = np.zeros_like(hud())
            rgb[20:35, 20:38] = (81, 218, 255)
            rgb[20:35, 43:113] = colour  # left edge is clipped even if cyan
            with patch.object(ocr, "read_word") as read:
                self.assertIsNone(fp.balance(rgb))
                read.assert_not_called()
        self.assertIsNone(fp.balance(np.empty((0, 0, 3))))
        self.assertIsNone(fp.balance(None))

    def test_both_counters_must_agree_and_follow_the_window(self):
        top = np.zeros((35, 163, 3), np.uint8)
        for results, value in ((["124,797", "124,797"], 124797), (["0", "0"], 0),
                               (["124,797", "124,798"], None), (["9", ""], None),
                               (["bad"], None), (RuntimeError("OCR failed"), None)):
            with (self.subTest(results=results), patch.object(game.desktop, "foreground", return_value=W),
                  patch.object(game, "roblox_window", return_value=W),
                  patch.object(game, "grab", side_effect=[top, hud()]) as grab,
                  patch.object(ocr, "read_word", side_effect=results)):
                self.assertEqual(fp.read_both(W), value)
                self.assertEqual(grab.call_args_list, [call((-32, 290, 131, 325)), call((-1280, 990, -1053, 1050))])

    def test_focus_changes_cannot_feed_a_reading(self):
        with (patch.object(game.desktop, "foreground", return_value=None),
              patch.object(game, "roblox_window", return_value=W),
              patch.object(game, "grab", return_value=hud()), patch.object(ocr, "read_word") as read):
            with self.assertRaises(NotFocused):
                fp.read_both(W)
            read.assert_not_called()

    def test_two_consecutive_readings_ignore_old_total_during_animation(self):
        with (patch.object(game.desktop, "require_foreground", return_value=W),
              patch.object(game.desktop, "foreground", return_value=W),
              patch.object(fp, "read_both", side_effect=[80, 80, 90, None, 90, 92, 92]) as read):
            self.assertEqual(fp.steady(running, lambda *_: True, above=80), 92)
            self.assertEqual(read.call_count, 7)

    def test_retries_are_bounded_and_cancel_immediately(self):
        stop = Event()
        with (patch.object(game.desktop, "require_foreground", return_value=W),
              patch.object(game.desktop, "foreground", return_value=W), patch.object(fp, "read_both", return_value=7) as read):
            self.assertIsNone(fp.steady(stop.is_set, lambda *_: True, above=8))
            self.assertEqual(read.call_count, 7)
            read.reset_mock()
            self.assertIsNone(fp.steady(stop.is_set, lambda *_: stop.set()))
            self.assertIsNone(fp.steady(stop.is_set, lambda *_: True))
            read.assert_called_once()

    def test_focus_lost_between_samples(self):
        with (patch.object(game.desktop, "require_foreground", return_value=W),
              patch.object(game.desktop, "foreground", side_effect=[W, None]),
              patch.object(fp, "read_both", return_value=8) as read, self.assertRaises(NotFocused)):
            fp.steady(running, lambda *_: True)
        read.assert_called_once()

    def test_storage_accepts_large_gains_but_never_a_balance_or_negative_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "stats.sqlite3"
            rec = session_stats.Recorder(file, print)
            rec.record("points", 125000)
            rec.record("points", -17)
            rec.record("points", 10 ** 12)
            rec.record("points", 72)
            rec.record("unpriced")
            rec.record("balance", 90)
            rec.close()
            result = session_stats.summary(file=file)
            self.assertEqual(result.counts, {"points": 125072, "unpriced": 1})
            self.assertIn("125072", session_stats.display(result))


class SalesTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(fishing, "result_state", return_value=None))
        self.open_shop = self.enterContext(patch.object(fishing, "open_sell_dialogue", return_value=True))
        self.groups = self.enterContext(patch.object(fishing, "sell_groups", return_value=(2, True)))
        self.read = self.enterContext(patch.object(fp, "steady"))
        self.income = Mock()
        self.say = Mock()

    def test_partial_sale_with_confirmed_gain(self):
        self.read.side_effect = [124797, 124869]
        self.groups.return_value = (1, False)
        self.assertEqual(fishing.sell(running, say=self.say, income=self.income), (1, False))
        self.income.assert_called_once_with("points", 72)
        self.assertEqual(self.read.call_args.kwargs["above"], 124797)
        self.assertNotIn("124797", str(self.say.call_args))
        self.groups.assert_called_once()

    def test_missing_or_unexpected_delta_never_repeats_a_sale(self):
        for values in ([None], [10, None], [10, 10], [10, 8]):
            with self.subTest(values=values):
                self.read.side_effect = values
                self.income.reset_mock()
                self.groups.reset_mock()
                self.assertEqual(fishing.sell(running, say=self.say, income=self.income), (2, True))
                self.income.assert_called_once_with("unpriced")
                self.groups.assert_called_once()

    def test_disabled_or_unopened_shop_skips_reads(self):
        fishing.sell(running, say=self.say)
        self.open_shop.return_value = False
        self.assertEqual(fishing.sell(running, say=self.say, income=self.income), (0, False))
        self.read.assert_not_called()
        self.income.assert_not_called()
        self.groups.assert_called_once()

    def test_empty_bag_has_no_delta(self):
        self.read.return_value = 120
        self.groups.return_value = (0, True)
        self.assertEqual(fishing.sell(running, say=self.say, income=self.income), (0, True))
        self.read.assert_called_once()
        self.income.assert_not_called()
