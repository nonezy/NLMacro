"""Stella preflight with synthetic button colors and controlled OCR."""
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import event_crafting as stella
import game
import heavenly_stella as heavenly
from linux_desktop import Window


class LuckyCounterTests(TestCase):
    def test_exact_row_only(self):
        for rows, expected in (
            (["luckypotion", "（250/250]"], 250),
            (["Lucky Potion (0 / 250)"], 0),
            (["Lucky Potion", "（o/250）"], 0),
            (["Lucky Potion", "O/250"], None),
            (["Lucky Potion", "249 / 250"], 249),
            (["Lucky Potion XL", "(1/250)"], None),
            (["Lucky Potion L", "(1/250)"], None),
            (["Lucky Potion", "Celestial", "(1/250)"], None),
            (["Speed Potion", "(1/250)"], None),
            (["Lucky Potion", "(1/250)", "(2/250)"], None),
            ([], None),
            (None, None),
        ):
            with self.subTest(rows=rows):
                self.assertEqual(heavenly._lucky_count(rows), expected)

    def test_malformed_partial_and_ambiguous_numbers(self):
        for value in ("(251/250)", "(2/5)", "1/2500", "(o1/250)", "(10/25o)", "(1/250",
                      "(1/250)2", "(1/250/250)", "1.5/250", "-1/250", "1 0/250", "(01/250)"):
            with self.subTest(value=value):
                self.assertIsNone(heavenly._lucky_count(["Lucky Potion", value]))


class StellaTests(TestCase):
    def setUp(self):
        self.window = self.enterContext(patch.object(
            game, "roblox_window", return_value=Window("0x1", 0, 0, 1280, 720, "nightcap")))
        self.boxes = stella.layout()
        self.open = self.enterContext(patch.object(stella, "_open", return_value=True))
        self.choose = self.enterContext(patch.object(stella, "_choose_recipe", return_value=True))
        self.visible = True
        self.enterContext(patch.object(stella, "_screen", side_effect=lambda boxes: self.visible))
        self.modal = self.enterContext(patch.object(stella, "_modal", return_value=False))
        self.title = self.enterContext(patch.object(
            stella, "_recipe_label", side_effect=lambda box, item: self.visible and item == "Heavenly Potion"))
        self.read = Mock(return_value=["Lucky Potion", "(24/250)"])
        self.receipts = Mock(return_value=[])
        self.enterContext(patch.object(stella, "read", side_effect=lambda box:
            self.receipts() if box == self.boxes["toast"] else self.read(box)))
        self.grab = self.enterContext(patch.object(
            game, "grab", return_value=np.full((28, 79, 3), [23, 71, 62], np.uint8)))
        self.held = self.enterContext(patch.object(game, "held"))
        self.click = self.enterContext(patch.object(stella, "click", side_effect=self.close))
        self.enterContext(patch.object(stella, "wait", side_effect=lambda check, halt, seconds: check()))
        self.halt = Mock(return_value=False)
        self.report = Mock()

    def close(self, box, halt, confirm):
        self.assertEqual(box, self.boxes["close"])
        self.assertTrue(confirm())
        self.visible = False
        return True

    def run_check(self):
        return heavenly.visit_stella_and_check_lucky(True, self.halt, self.report)

    def test_incomplete_requires_two_views_and_verified_exit(self):
        self.assertEqual(self.run_check(), 226)
        self.open.assert_called_once_with(self.boxes, True, True, self.halt, self.report)
        self.choose.assert_called_once_with(self.boxes, "Heavenly Potion", self.halt)
        self.assertEqual(self.read.call_count, 2)
        self.assertEqual(self.read.call_args.args[0], (38, 404, 339, 423))
        self.assertEqual(self.grab.call_count, 2)
        self.assertEqual(self.grab.call_args.args[0], (247, 532, 326, 560))
        self.click.assert_called_once()
        self.assertFalse(self.visible)

    def test_full_returns_without_purchase_and_closes(self):
        self.read.return_value = ["luckypotion", "（250/250]"]
        self.assertFalse(self.run_check())
        self.assertFalse(self.visible)
        self.assertIn("250/250", self.report.call_args.args[0])

    def test_already_crafted_at_stella_does_not_order_for_the_reset_recipe(self):
        receipt = ["Auto Crafted", "Your Heavenly Potion was automatically crafted!"]
        self.read.return_value = ["Lucky Potion (0/250)"]
        for frames in ([receipt], [[], receipt]):
            self.visible = True
            self.receipts.side_effect = frames
            with self.subTest(frames=frames), self.assertRaises(game.DialogError):
                self.run_check()
            self.assertTrue(self.visible)

    def test_partial_lucky_addition_blocks_departure_even_with_an_unchanged_count(self):
        # If this toast fades before the route observer starts, one more
        # addition on the way could fill the recipe without a craft receipt.
        receipt = ["Potion Auto Added", "Your 1 Lucky Potion(s) was", "automatically added to Heavenly Potion"]
        self.read.return_value = ["Lucky Potion (248/250)"]
        for frames in ([receipt, []], [[], receipt]):
            with self.subTest(frames=frames):
                self.visible = True
                self.receipts.side_effect = frames
                with self.assertRaises(game.DialogError):
                    self.run_check()
                self.assertTrue(self.visible)

    def test_other_ingredients_and_recipes_do_not_change_lucky_shortfall(self):
        self.read.return_value = ["Lucky Potion (248/250)"]
        self.receipts.side_effect = [
            ["Potion Auto Added", "Your Quartz was", "automatically added to Heavenly Potion"],
            ["Potion Auto Added", "Your 1 Lucky Potion(s) was", "automatically added to Fortune Potion I"],
        ]
        self.assertEqual(self.run_check(), 2)
        self.assertFalse(self.visible)

    def test_disabled_blue_dark_and_insufficient_turquoise_are_rejected(self):
        for rgb in ([23, 73, 22], [8, 9, 9], [0, 70, 255], [0, 26, 25], [255, 255, 255]):
            with self.subTest(rgb=rgb):
                self.grab.return_value[:] = rgb
                with self.assertRaises(game.DialogError):
                    self.run_check()
        self.grab.return_value[:9] = [23, 71, 62]
        with self.assertRaises(game.DialogError):
            self.run_check()
        self.click.assert_not_called()

    def test_wide_window_keeps_auto_next_to_open_recipe(self):
        self.window.return_value = Window("0x1", 120, 55, 2560, 720, "nightcap")
        self.assertTrue(heavenly._auto_enabled(stella.layout()))
        self.grab.assert_called_once_with((399, 587, 478, 615))

    def test_change_between_reads_blocks_departure(self):
        self.read.side_effect = [["Lucky Potion", "(249/250)"], ["Lucky Potion", "(250/250)"]]
        with self.assertRaises(game.DialogError):
            self.run_check()
        self.assertTrue(self.visible)

    def test_auto_disabled_while_moving_to_close_blocks_departure(self):
        self.grab.side_effect = [self.grab.return_value, np.full((28, 79, 3), [23, 73, 22], np.uint8)]
        with self.assertRaises(game.DialogError):
            self.run_check()
        self.assertTrue(self.visible)

    def test_incomplete_ocr_never_counts_as_zero(self):
        for value in ([], ["Lucky Potion"], ["Lucky Potion", "(?/250)"]):
            with self.subTest(value=value), self.assertRaises(game.DialogError):
                self.read.return_value = value
                self.run_check()
        self.click.assert_not_called()

    def test_wrong_recipe_and_modal_never_click(self):
        self.title.side_effect = None
        self.title.return_value = False
        with self.assertRaises(game.DialogError):
            self.run_check()
        self.title.return_value = True
        self.modal.return_value = True
        with self.assertRaises(game.DialogError):
            self.run_check()
        self.click.assert_not_called()

    def test_unverified_close_cannot_authorize_travel(self):
        self.click.side_effect = None
        self.click.return_value = True
        with self.assertRaises(game.DialogError):
            self.run_check()

    def test_stop_between_checks_prevents_close_or_travel(self):
        self.held.side_effect = lambda _: setattr(self.halt, "return_value", True)
        self.assertFalse(self.run_check())
        self.click.assert_not_called()
