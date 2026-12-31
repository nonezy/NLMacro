"""Toolbar and inventory recovery tests run without an input device."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import game
from linux_desktop import Window
from panel_anchors import open_chat


def toolbar(dy=0, filled=True):
    bar = np.zeros((100, 300, 3), np.uint8)
    for y in (27, 33, 40):
        bar[y+dy:y+dy+2, 84:105] = 235
    bubble = bar[25+dy:44+dy, 128:149]
    bubble[:15] = 241
    for i in range(4):
        bubble[15+i, 6+i:15-i] = 241
    if not filled:
        bubble[2:14, 2:19] = 0
    bubble[5:7, 6:15] = 0
    bubble[9:10, 8:13] = 0
    return bar


class ClientTests(TestCase):
    def setUp(self):
        self.window = Window("sample", -1920, -20, 1920, 1052, "nightcap")
        self.focus = self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.grab = self.enterContext(patch.object(game, "grab", return_value=toolbar()))
        self.move = self.enterContext(patch.object(game, "move_to"))
        self.press = self.enterContext(patch.object(game.desktop, "click_at", return_value=True))
        self.top = self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.collection = self.enterContext(patch.object(game, "collection_open", return_value=True))
        self.enterContext(patch.object(game, "stopped", return_value=False))
        self.enterContext(patch.object(game, "_sleep"))

    def test_chat_follows_menu_rows_relative_to_a_window_on_another_monitor(self):
        for dy in (0, 10):
            self.grab.return_value = toolbar(dy)
            self.assertTrue(game.press_chat())
            self.press.assert_called_with(self.window.x+138, self.window.y+47+dy)

    def test_closed_chat_and_a_plain_white_square_cannot_be_clicked(self):
        plain = toolbar()
        plain[25:44, 128:149] = 255
        menu_missing = toolbar()
        menu_missing[26:31, 81:109] = 0
        for image in (toolbar(filled=False), plain, menu_missing, None, np.zeros((99, 221), np.uint8)):
            self.assertIsNone(open_chat(image))
            self.grab.return_value = image
            self.assertFalse(game.press_chat())
        self.move.assert_not_called()
        self.press.assert_not_called()

    def test_recheck_on_hover(self):
        for changed in (toolbar(filled=False), toolbar(10)):
            self.grab.side_effect = [toolbar(), changed]
            self.assertFalse(game.press_chat())
        self.grab.side_effect = None
        self.top.return_value = 'claim'
        self.assertFalse(game.press_chat())
        self.top.return_value = None
        self.collection.side_effect = [True, False]
        self.assertFalse(game.press_chat())
        self.press.assert_not_called()

    def test_focus_changes_while_verifying_chat(self):
        def switch(*args, **kwargs):
            self.focus.return_value = replace(self.window, address="other")
        self.move.side_effect = switch
        self.assertFalse(game.press_chat())
        self.press.assert_not_called()

    def test_inventory_must_come_back_in_the_same_window(self):
        with patch.object(game, "storage_title") as title, patch.object(game, "open_by_click") as reopen:
            for panel in ("Aura Storage", "blocked"):
                title.return_value = panel
                self.assertFalse(game.reopened(lambda: False))
            title.side_effect = [None, "Inventory"]
            self.assertTrue(game.reopened(lambda: False))
            title.side_effect = lambda: setattr(self.focus, "return_value", None)
            self.assertFalse(game.reopened(lambda: False))
            reopen.assert_not_called()

    def test_timeout_rechecks_overlay_and_cancellation(self):
        with (patch.object(game, "BACK_S", 0), patch.object(game, "storage_title", return_value=None),
              patch.object(game, "open_by_click", return_value=True) as reopen):
            self.top.return_value = "covered"
            self.assertFalse(game.reopened(lambda: False))
            self.assertFalse(game.reopened(lambda: True))
            reopen.assert_not_called()
            self.top.return_value = None
            self.assertTrue(game.reopened(lambda: False))
            self.focus.return_value = None
            self.assertTrue(reopen.call_args.args[1]())

    def test_invalid_timing_cannot_corrupt_a_running_profile(self):
        before = game.PACE, game.MOUSE_PACE, game.LIMIT
        for value in (None, float("nan"), float("inf"), -.5, 0, "1", True, 2.5):
            with self.assertRaises(ValueError):
                game.set_pace(value)
        self.assertEqual((game.PACE, game.MOUSE_PACE, game.LIMIT), before)
