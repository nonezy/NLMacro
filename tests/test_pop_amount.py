"""Auto Pop amount preparation on an isolated, simulated inventory panel."""
import unittest
from unittest.mock import Mock, patch

import numpy as np

import event_inventory as inv
import game
from linux_desktop import Window


ITEM = "Lucky Potion"
FIELD = (513, 565, 621, 596)
USE = (629, 565, 737, 596)


class AmountReader(unittest.TestCase):
    def test_only_plain_positive_digits_from_the_amount_field(self):
        image = np.zeros((31, 108, 3), dtype=np.uint8)
        image[8:22, 50:58] = 220
        with (patch.object(inv.points, "grab", return_value=image) as grab,
              patch.object(inv.ocr, "read_word") as word):
            for value, expected in (("9", 9), (" 10 ", 10), ("99999", 99999), ("0", None),
                                    ("09", None), ("x9", None), ("1O", None), ("100000", None),
                                    ("9\n1", None), ("", None)):
                with self.subTest(value=value):
                    word.return_value = value
                    self.assertEqual(inv._read_amount(), expected)
                    grab.assert_called_with("inventoryUseAmount")
            word.reset_mock()
            for frame in (None, image[:0], image[:10, :35], image[:, :40], np.zeros_like(image),
                          np.roll(image, 24, axis=1), image * 0 + 80):
                grab.return_value = frame
                self.assertIsNone(inv._read_amount())
            word.assert_not_called()


class PrepareAmount(unittest.TestCase):
    def setUp(self):
        def fake(module, name, **kwargs):
            return self.enterContext(patch.object(module, name, **kwargs))

        self.window = Window("nightcap", 0, 0, 1808, 1018)
        self.halt = Mock(return_value=False)
        self.boxes = {"inventoryUseAmount": FIELD, "inventoryUseButton": USE}
        fake(inv.points, "box", side_effect=self.boxes.get)
        self.focus = fake(game, "take_foreground", return_value=self.window)
        fake(game, "move_to")
        fake(game, "park_pointer")
        fake(game, "held")
        self.daily = fake(game, "daily_state", return_value=None)
        self.read = fake(inv, "_read_amount", return_value=9)
        self.stack = fake(inv, "stack", return_value=31368)
        self.identity = fake(inv, "_potion_identity", return_value=True)
        self.one = fake(game, "controller_amount_one", return_value=False)
        self.type = fake(game, "type_term", side_effect=self.enter_one)
        self.click = fake(game, "desktop").click_at
        self.click.side_effect = self.click_field_or_preview

    def enter_one(self, value):
        self.assertEqual(value, "1")
        self.assertEqual(self.click.call_count, 1)
        self.one.return_value = True
        return True

    def test_cutscene_interrupts_amount_edit_before_blur(self):
        self.type.side_effect = None
        self.type.return_value = False
        self.assertFalse(self.prepare())
        self.assertEqual(self.click.call_count, 1)

    def click_field_or_preview(self, x, y):
        self.assertFalse(USE[0] <= x < USE[2] and USE[1] <= y < USE[3], "Clicked Use during preparation")
        self.assertTrue(FIELD[0] <= x < FIELD[2])
        if self.click.call_count == 1:
            self.assertTrue(FIELD[1] <= y < FIELD[3])
        else:
            self.assertLess(y, FIELD[1])
        return True

    def prepare(self):
        return inv.prepare_amount(0, ITEM, self.halt)

    def test_already_one_needs_no_keyboard_or_mouse(self):
        self.one.return_value = True
        self.assertTrue(self.prepare())
        self.one.assert_called_once_with(0, "lucky potion")
        self.read.assert_not_called()
        self.click.assert_not_called()
        self.type.assert_not_called()

    def test_remembered_nine_becomes_one_without_using_an_item(self):
        self.assertTrue(self.prepare())
        self.type.assert_called_once_with("1")
        self.assertEqual(self.click.call_count, 2)
        self.assertGreaterEqual(self.one.call_count, 2)
        self.identity.assert_called_with(0, ITEM)
        self.stack.assert_called_with(0, ITEM)

    def test_missing_or_untrusted_amount_cannot_start_input(self):
        for value in (None, 0, 1, 100000):
            with self.subTest(value=value):
                self.read.return_value = value
                self.assertFalse(self.prepare())
        self.click.assert_not_called()
        self.type.assert_not_called()

    def test_missing_overlapping_or_misaligned_button_blocks_input(self):
        for use in (None, FIELD, (600, 565, 708, 596), (629, 557, 737, 588)):
            self.boxes["inventoryUseButton"] = use
            self.assertFalse(self.prepare())
        self.click.assert_not_called()
        self.type.assert_not_called()

    def test_stopped_unreadable_or_wrong_potion_never_gets_focus(self):
        for mock, value in ((self.halt, True), (self.focus, None), (self.stack, None),
                            (self.identity, False), (self.daily, "claim")):
            with self.subTest(value=value), patch.object(mock, "return_value", value):
                self.assertFalse(self.prepare())
        self.click.assert_not_called()
        self.type.assert_not_called()

    def test_changes_after_focus_cancel_typing(self):
        for name, value in (("halt", True), ("focus", Window("other", 0, 0, 1808, 1018)),
                            ("identity", False), ("stack", 31367), ("daily", "claim")):
            with self.subTest(change=name):
                target = getattr(self, name)
                previous = target.return_value

                def change_panel(x, y):
                    target.return_value = value
                    return True

                self.click.side_effect = change_panel
                self.assertFalse(self.prepare())
                self.click.assert_called_once()
                self.type.assert_not_called()
                target.return_value = previous
                self.click.reset_mock()

    def test_moved_panel_cancels_typing(self):
        def move_panel(x, y):
            self.boxes["inventoryUseAmount"] = (514, 565, 622, 596)
            return True

        self.click.side_effect = move_panel
        self.assertFalse(self.prepare())
        self.type.assert_not_called()

    def test_rejected_input_is_not_repeated(self):
        self.type.side_effect = None
        self.assertFalse(self.prepare())
        self.type.assert_called_once_with("1")
        self.assertEqual(self.click.call_count, 2)
