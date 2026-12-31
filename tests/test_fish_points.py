from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase
from unittest.mock import call, Mock, patch

import cv2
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
        # Header area measured relative to the shop panel, before the screen offset.
        top = np.zeros((33, 160, 3), np.uint8)
        for results, value in ((["124,797", "124,797"], 124797), (["0", "0"], 0),
                               (["124,797", "124,798"], None), (["9", ""], None),
                               (["bad"], None), (RuntimeError("OCR failed"), None)):
            with (self.subTest(results=results), patch.object(game.desktop, "foreground", return_value=W),
                  patch.object(game, "roblox_window", return_value=W),
                  patch.object(game, "grab", side_effect=[top, hud()]) as grab,
                  patch.object(ocr, "read_word", side_effect=results)):
                self.assertEqual(fp.read_both(W), value)
                self.assertEqual(grab.call_args_list, [call((-36, 291, 124, 324)), call((-1280, 990, -1053, 1050))])

    def test_720p_hud_excludes_icon_without_clipping_the_top_of_the_amount(self):
        win = Window("game", 0, 0, 1280, 720, "nightcap")
        # At 720p the last cyan icon pixel is x=30. The amount starts at (35, 11).
        top = np.zeros((23, 109, 3), np.uint8)
        bottom = np.zeros((39, 151, 3), np.uint8)
        cyan = (81, 218, 255)
        bottom[7:22, 15:31] = cyan
        bottom[11:21, 35:98:2] = cyan
        bottom[20:22, 67] = cyan  # comma
        for label, amount in (("250,729", 250729), ("250,728", None), ("250729", None)):
            with (self.subTest(label=label), patch.object(game.desktop, "foreground", return_value=win),
                  patch.object(game, "roblox_window", return_value=win),
                  patch.object(game, "grab", side_effect=[top, bottom]),
                  patch.object(ocr, "read_word", side_effect=["250,729", label]) as read):
                self.assertEqual(fp.read_both(win), amount)
                self.assertEqual(read.call_count, 2)

        for x, y in ((31, 11), (35, 10)):
            clipped = np.zeros_like(bottom)
            clipped[y:y+11, x:x+63] = cyan
            with self.subTest(x=x, y=y), patch.object(ocr, "read_word") as read:
                self.assertIsNone(fp.balance(clipped, window_width=win.width))
                read.assert_not_called()

    def test_1018p_hud_keeps_a_margin_before_the_leading_one(self):
        win = Window("game", 0, 0, 1808, 1018, "nightcap")
        top = np.zeros((34, 154, 3), np.uint8)
        bottom = np.zeros((56, 214, 3), np.uint8)
        cyan = (81, 218, 255)
        # Native Nightcap: the icon ends at x=39 and the 1 begins at x=44.
        bottom[14:36, 17:40] = cyan
        bottom[19:33, 44:50] = cyan
        bottom[30:36, 53:56] = cyan
        bottom[19:33, 59:100:3] = cyan
        for label, expected in (("1,329", 1329), ("329", None)):
            with (self.subTest(label=label), patch.object(game.desktop, "foreground", return_value=win),
                  patch.object(game, "roblox_window", return_value=win),
                  patch.object(game, "grab", side_effect=[top, bottom]),
                  patch.object(ocr, "read_word", side_effect=["1,329", label])):
                self.assertEqual(fp.read_both(win), expected)

        bottom[19:33, 43] = cyan
        with patch.object(ocr, "read_word") as read:
            self.assertIsNone(fp.balance(bottom, window_width=win.width))
            read.assert_not_called()

    def test_small_total_retries_with_cyan_crop_and_requires_matching_hud(self):
        top = np.zeros((35, 163, 3), np.uint8)
        top[9:26, 60:107] = (81, 218, 255)
        for labels, expected in ((["¥750時", "750", "750"], 750), (["。", "0", "0"], 0),
                                 (["¥750時", "750", "751"], None), (["751", "750"], None),
                                 (["¥750時", "75O"], None)):
            with (self.subTest(labels=labels), patch.object(game.desktop, "foreground", return_value=W),
                  patch.object(game, "roblox_window", return_value=W),
                  patch.object(game, "grab", side_effect=[top, hud()]),
                  patch.object(ocr, "read_word", side_effect=labels) as read):
                self.assertEqual(fp.read_both(W), expected)
                self.assertEqual(read.call_count, len(labels))

    def test_focus_changes_cannot_feed_a_reading(self):
        with (patch.object(game.desktop, "foreground", return_value=None),
              patch.object(game, "roblox_window", return_value=W),
              patch.object(game, "grab", return_value=hud()), patch.object(ocr, "read_word") as read):
            with self.assertRaises(NotFocused):
                fp.read_both(W)
            read.assert_not_called()

    def test_ultrawide_counters_exclude_icon_and_unused_header_space(self):
        # The FP icon is placed by client width. The HUD crop height still follows height.
        for width, height in ((2560, 1080), (3424, 1424), (3440, 1440), (3840, 1600), (5120, 1440)):
            win = Window("game", -width, 40, width, height, "nightcap")
            icon_end, digits = round(.0175 * width), round(.022 * width)
            cyan = (81, 218, 255)
            bottom = np.zeros((round(.935 * height) - round(.88 * height), width, 3), np.uint8)
            bottom[round(.018 * height):round(.037 * height), round(.009 * width):icon_end] = cyan
            bottom[round(.021 * height):round(.035 * height), digits:digits + round(.044 * height)] = cyan
            # On the shop side a leading four can begin at the very first pixel.
            top = np.zeros((46, round(.085 * width), 3), np.uint8)
            top[14:35, :63] = cyan

            def grab(box, window=win, hud_image=bottom, header=top):
                return hud_image[:, :box[2] - box[0]] if box[0] == window.x else header

            def read(crop):
                # Extra space around 453 made the original header OCR return "4.53".
                return "453" if crop.shape[1] < 200 else "4.53"

            with (self.subTest(size=(width, height)), patch.object(game.desktop, "foreground", return_value=win),
                  patch.object(game, "roblox_window", return_value=win), patch.object(game, "grab", side_effect=grab),
                  patch.object(ocr, "read_word", side_effect=read)):
                self.assertEqual(fp.read_both(win), 453)

    def test_wide_shop_captures_with_bundled_ocr(self):
        # Two independent RGB crops per value from 3440x1440. No user or chat data.
        win = Window("game", 0, 0, 3440, 1440, "nightcap")
        with (np.load(Path(__file__).parent / "fixtures/flarg_wide.npz") as crops,
              patch.object(game.desktop, "foreground", return_value=win),
              patch.object(game, "roblox_window", return_value=win)):
            for name, value in (("zero", 0), ("three", 453), ("thousands", 1329)):
                with (self.subTest(value=value), patch.object(game, "grab",
                      side_effect=[crops[name + "_top"], crops[name + "_hud"]])):
                    self.assertEqual(fp.read_both(win), value)
            # The wider crop read "T Sell All 2" through the translucent shop.
            with patch.object(fishing.points, "grab", return_value=crops["sell"]):
                self.assertTrue(fishing.sell_page())

    def test_scaled_wide_hud_keeps_zero_and_thousands_separator(self):
        # A comma can reach the last row of the previous crop at 2560x1080.
        with np.load(Path(__file__).parent / "fixtures/flarg_wide.npz") as crops:
            for name, value in (("zero", 0), ("three", 453), ("thousands", 1329)):
                for width, size in ((2560, (227, 60)), (3840, (336, 88))):
                    with self.subTest(width=width, value=value):
                        scaled = cv2.resize(crops[name + "_hud"], size, interpolation=cv2.INTER_CUBIC)
                        self.assertEqual(fp.balance(scaled, window_width=width), value)

    def test_single_symbol_retry_does_not_guess_zero(self):
        with np.load(Path(__file__).parent / "fixtures/flarg_wide.npz") as crops:
            rgb = crops["zero_hud"]
        for retry, expected in (("0", 0), ("口", None), ("D", None), ("", None)):
            with self.subTest(retry=retry), patch.object(ocr, "read_word", side_effect=["口", retry]) as read:
                self.assertEqual(fp.balance(rgb, window_width=3440), expected)
                self.assertEqual(read.call_count, 2)

    def test_missing_or_unusable_crop_is_not_zero(self):
        blank = np.zeros((0, 0, 3), np.uint8)
        with (patch.object(game.desktop, "foreground", return_value=W),
              patch.object(game, "roblox_window", side_effect=[None, W]),
              patch.object(game, "grab", side_effect=[blank, hud()]) as grab,
              patch.object(ocr, "read_word") as read):
            self.assertIsNone(fp.read_both(W))
            grab.assert_not_called()
            self.assertIsNone(fp.read_both(W))
            self.assertIsNone(fp.balance(hud(), window_width=20000))
            read.assert_not_called()

    def test_wide_zero_keeps_a_tight_crop_and_still_requires_agreement(self):
        win = Window("game", 0, 0, 3440, 1440, "nightcap")
        bottom = np.zeros((79, 302, 3), np.uint8)
        bottom[23:54, 29:60] = bottom[30:50, 76:94] = (81, 218, 255)
        top = np.zeros((46, 291, 3), np.uint8)
        top[14:35, 1:19] = (81, 218, 255)
        with (patch.object(game.desktop, "foreground", return_value=win),
              patch.object(game, "roblox_window", return_value=win),
              patch.object(game, "grab", side_effect=[top, bottom] * 2),
              patch.object(ocr, "read_word", side_effect=["0", "0", "0", "8"]) as read):
            self.assertEqual(fp.read_both(win), 0)
            self.assertTrue(all(c.args[0].shape[1] < 50 for c in read.call_args_list))
            self.assertIsNone(fp.read_both(win))

    def test_ultrawide_shift_never_accepts_truncated_hud_digits(self):
        win = Window("game", 0, 0, 3440, 1440, "nightcap")
        top = np.zeros((46, 291, 3), np.uint8)
        top[14:35, :63] = (81, 218, 255)
        for x, y in ((65, 30), (200, 30), (75, 21), (75, 39)):
            bottom = np.zeros((79, 302, 3), np.uint8)
            bottom[y:y+20, x:x+60] = (81, 218, 255)
            with (self.subTest(x=x, y=y), patch.object(game.desktop, "foreground", return_value=win),
                  patch.object(game, "roblox_window", return_value=win),
                  patch.object(game, "grab", side_effect=[top, bottom]),
                  patch.object(ocr, "read_word", return_value="453")):
                self.assertIsNone(fp.read_both(win))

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

    def test_stop_after_a_confirmed_group_keeps_unpriced_sale_without_more_reads(self):
        stop = Event()

        def partial_sale(*_):
            stop.set()
            return 1, False

        self.read.return_value = 120
        self.groups.side_effect = partial_sale
        self.assertEqual(fishing.sell(stop.is_set, say=self.say, income=self.income), (1, False))
        self.income.assert_called_once_with("unpriced")
        self.read.assert_called_once()
        self.groups.assert_called_once()

    def test_stop_during_balance_read_keeps_unpriced_sale(self):
        stop = Event()
        self.read.side_effect = lambda *_, **options: stop.set() if "above" in options else 120
        self.assertEqual(fishing.sell(stop.is_set, say=self.say, income=self.income), (2, True))
        self.income.assert_called_once_with("unpriced")
        self.assertEqual(self.read.call_count, 2)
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
