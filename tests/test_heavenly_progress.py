"""Receipt tracking between Stella and Flarg, using a separate read-only display."""
from threading import Event
import time
from unittest import TestCase
from unittest.mock import Mock, patch

import game
import heavenly_fish as shop
import heavenly_progress as progress
from linux_desktop import NotFocused, Window


WINDOW = Window("0x1", 0, 0, 1280, 720, "nightcap")
ADDED = ["PotionAutoAdded", "Your 7LuckyPotion(s)was", "outomaticallyoddedtoHeovenlyPotion"]
CRAFTED = ["Auto Crofted", "YourHeovenlyPotionwosoutomoticolly", "crofted!"]
ACTUAL = ["Auto Crafted", "Your Heavenly Potion was automatically", "crafted!"]


class ProgressTests(TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))
        self.source = self.enterContext(patch.object(game, "create_desktop")).return_value
        self.source.require_foreground.return_value = WINDOW
        self.read = self.enterContext(patch.object(progress.ocr, "read_lines", return_value=[]))
        self.enterContext(patch.object(game, "roblox_window", return_value=WINDOW))
        self.enterContext(patch.object(game.desktop, "require_foreground", return_value=WINDOW))

    def test_only_heavenly_and_lucky_receipts_count(self):
        for lines in ([], ["Lucky Potion", "Heavenly Potion"],
                      ["Potion Auto Added", "Your 7 Lucky Potion(s) was", "automatically added to Fortune Potion I"],
                      ["Potion Auto Added", "Your Quartz was", "automatically added to Heavenly Potion"],
                      ["Auto Crafted", "Your Fortune Potion I was automatically", "crafted!"]):
            with self.subTest(lines=lines):
                self.assertFalse(progress._additions(lines))
        self.assertEqual(progress._additions(ADDED), {7: 1})
        self.assertEqual(progress._additions(ADDED * 2), {7: 2})
        self.assertEqual(progress._additions(CRAFTED), {250: 1})
        self.assertEqual(progress._additions([ADDED[0], "Your ? Lucky Potion(s)", ADDED[2]]), {250: 1})

    def test_repeated_frame_only_counts_once_but_later_addition_counts(self):
        for frames, missing in (([ADDED, ADDED], 8), ([ADDED, [], ADDED], 15)):
            self.read.side_effect = frames
            finish = Mock()
            finish.is_set.side_effect = [False] * (len(frames) - 1) + [True]
            progress._watch(WINDOW, (0, 0, 1, 1), missing, finish, Event())
        self.read.side_effect = [ADDED, [], ADDED]
        finish.is_set.side_effect = [False, False, True]
        with self.assertRaises(game.DialogError):
            progress._watch(WINDOW, (0, 0, 1, 1), 14, finish, Event())

    def test_final_receipt_cancels_before_click_without_arming_input(self):
        for lines, missing in ((ADDED, 7), (CRAFTED, 250)):
            self.read.return_value = lines
            with self.assertRaises(game.DialogError), progress.watch_progress(missing) as check:
                check()
        self.source.arm.assert_not_called()
        self.assertEqual(self.source.close.call_count, 2)

    def test_finishes_an_inflight_read_and_checks_once_more(self):
        started = Event()

        def read(_):
            if started.is_set():
                return CRAFTED
            started.set()
            return []

        self.read.side_effect = read
        with progress.watch_progress(100) as check:
            self.assertTrue(started.wait(2))
            with self.assertRaises(game.DialogError):
                check()
        self.source.close.assert_called_once()
        self.source.arm.assert_not_called()

    def test_cancellation_releases_reader_without_requesting_another_frame(self):
        started = Event()
        self.read.side_effect = lambda _: started.set() or []
        with progress.watch_progress(25):
            self.assertTrue(started.wait(2))
        self.source.close.assert_called_once()
        self.source.arm.assert_not_called()

    def test_changed_window_is_not_used_for_receipts(self):
        self.source.require_foreground.return_value = Window("0x2", 0, 0, 1280, 720, "nightcap")
        with self.assertRaises(NotFocused), progress.watch_progress(200) as check:
            check()
        self.source.grab.assert_not_called()
        self.source.close.assert_called_once()

    def test_unavailable_capture_cannot_authorize_payment(self):
        self.source.grab.return_value = None
        with self.assertRaises(game.DialogError), progress.watch_progress(100) as check:
            check()

    def test_completion_or_unclear_progress_during_final_quote_prevents_payment(self):
        # Exercise the actual order of the OCR worker and Flarg's final price check.
        for lines in (ACTUAL, ACTUAL[:1], ACTUAL[1:], [" ".join(ACTUAL)],
                      ["Heavenly Potion was automatically crafted!"], ADDED, ADDED[:2],
                      ADDED[1:], [" ".join(ADDED)], ["Your 7 Lucky Potion(s) was automatically added to"]):
            self.read.return_value = []

            def quote(panel):
                self.read.return_value = lines
                return True

            with (self.subTest(lines=lines), patch.object(shop, "_quote", side_effect=quote),
                  patch.object(shop.points, "order_form", return_value=Mock(box=Mock(return_value=(0, 0, 100, 50)))),
                  patch.object(shop.fish_points, "steady", return_value=7000),
                  patch.object(shop.points, "box", return_value=(0, 0, 100, 50)),
                  patch.object(game, "move_to"), patch.object(game.desktop, "click_at", return_value=False) as click,
                  progress.watch_progress(7) as check):
                with self.assertRaises(game.DialogError):
                    shop._confirm(7000, lambda: False, Mock(), check)
                click.assert_not_called()

    def test_unrelated_fortune_i_receipt_does_not_cancel(self):
        self.read.return_value = [
            "PotionAutoAdded", "Your 7LuckyPotion(s)was", "outomaticallyoddedtoFortunePotion1",
            "AutoCrofted", "YourFortunePotionIwosoutomoticolly", "crofted!",
        ]
        with progress.watch_progress(1) as check:
            check()

    def test_incomplete_ingredient_name_and_target_block_but_quartz_is_safe(self):
        for lines in (["Potion Auto Added", "Your 7 ???(s) was", "automatically added to Heavenly Potion"],
                      ["Potion Auto Added", "Your 7 Lucky Potion(s) was", "automatically added to ?"],
                      ["Potion Auto Added", "Your 7 Lucky Potion(s) was", "Heavenly Potion"]):
            with self.subTest(lines=lines), self.assertRaises(game.DialogError):
                progress.checked_additions(lines)
        self.assertFalse(progress.checked_additions(
            ["Potion Auto Added", "Your Quartz was", "automatically added to Heavenly Potion"]))

    def test_heavenly_progress_can_interrupt_travel_before_the_shop(self):
        self.read.return_value = ACTUAL
        with progress.watch_progress(100) as check:
            with self.assertRaises(game.DialogError):
                check.before.result(timeout=3)
            with self.assertRaises(game.DialogError):
                check.check_route()
            self.assertFalse(check.finish.is_set())
        self.source.arm.assert_not_called()

    def test_post_click_requires_exact_heading_and_complete_heavenly_body(self):
        for lines in (ACTUAL, CRAFTED, ["AutoCrafted", "Your Heavenly Potion was automatically crafted."],
                      ADDED + ACTUAL + ["Purchase Complete"]):
            with self.subTest(lines=lines):
                self.assertTrue(progress._crafted(lines))
        for lines in ([], ADDED, ACTUAL[1:], ["Auto Crafted?", *ACTUAL[1:]], ["Auto Crafted", "Heavenly Potion"],
                      ["Auto Crafted", "Your Fortune Potion I was automatically crafted!"],
                      ["Auto Crafted", "Your Heavenly Potion II was automatically crafted!"],
                      ["Auto Crafted", "Your Heavenly Potion was not automatically crafted!"],
                      ["Auto Crafted", "Your Heavenly Potion was automatically crafted twice!"],
                      ["Auto Crafted", "Your Fortune Potion I was automatically", "crafted!", *ACTUAL[1:]],
                      ["Auto Crafted", "Potion Auto Added", "Your Heavenly Potion was automatically crafted!"],
                      ["Auto Crafted", "Your Heavenly Potion was automatically"]):
            with self.subTest(lines=lines):
                self.assertFalse(progress._crafted(lines))

    def observe(self, frames, stale=False):
        self.read.side_effect = frames
        cancel = Mock()
        cancel.is_set.return_value = False
        # Two clock reads per poll. The last read enforces an absolute deadline.
        with patch.object(progress.time, "monotonic", side_effect=[0] * (len(frames) * 2) + [9]):
            return progress._observe_craft(WINDOW, (0, 0, 1, 1), stale, 8, cancel)

    def test_two_consecutive_matches_and_timeout(self):
        self.assertTrue(self.observe([ADDED, CRAFTED, ACTUAL]))
        for frames in ([ACTUAL], [ACTUAL, [], ACTUAL], [[], ADDED, []]):
            with self.subTest(frames=frames):
                self.assertFalse(self.observe(frames))
        self.source.arm.assert_not_called()

    def test_stale_toast_must_clear_before_a_new_receipt(self):
        self.assertFalse(self.observe([ACTUAL, ACTUAL, [], ACTUAL, ACTUAL], stale=True))
        self.assertTrue(self.observe([ACTUAL, [], [], CRAFTED, ACTUAL], stale=True))
        for fragment in (ACTUAL[:1], ACTUAL[1:]):
            self.read.side_effect = None
            self.read.return_value = fragment
            with (self.subTest(fragment=fragment), self.assertRaises(game.DialogError),
                  progress.watch_progress(100) as check):
                check()

    def test_early_receipt_survives_slow_balance_check(self):
        with progress.watch_progress(15) as check:
            check()
            self.read.return_value = ACTUAL
            check.after_click()
            self.assertTrue(check.after.result(timeout=3))
            self.read.return_value = []
            self.assertTrue(check.crafted(lambda: False))
        self.source.arm.assert_not_called()
        self.assertEqual(self.source.close.call_count, 2)

    def test_stop_while_awaiting_receipt_releases_reader(self):
        started = Event()
        with progress.watch_progress(15) as check:
            check()
            self.read.side_effect = lambda _: started.set() or []
            check.after_click()
            self.assertTrue(started.wait(2))
            self.assertFalse(check.crafted(started.is_set))
        self.assertFalse(check.after.result())
        self.assertEqual(self.source.close.call_count, 2)

    def test_receipt_ocr_error_is_unconfirmed_but_changed_focus_stops_runner(self):
        for error in (RuntimeError("OCR failed"), NotFocused("lost focus")):
            self.read.side_effect = None
            with self.subTest(error=error), progress.watch_progress(15) as check:
                check()
                self.read.side_effect = error
                check.after_click()
                if isinstance(error, NotFocused):
                    with self.assertRaises(NotFocused):
                        check.crafted(lambda: False)
                else:
                    self.assertFalse(check.crafted(lambda: False))

    def test_changed_window_or_expired_deadline_cannot_confirm_craft(self):
        self.source.require_foreground.return_value = Window("0x2", 0, 0, 1280, 720, "nightcap")
        with self.assertRaises(NotFocused):
            self.observe([ACTUAL, ACTUAL])
        self.source.grab.assert_not_called()
        self.assertFalse(progress._observe_craft(WINDOW, (0, 0, 1, 1), False, time.monotonic() - 1, Event()))
        self.source.grab.assert_not_called()
