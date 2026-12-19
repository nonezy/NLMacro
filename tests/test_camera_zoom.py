from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import game


class CameraZoomTests(unittest.TestCase):
    def setUp(self):
        window = SimpleNamespace(x=81, y=46, width=1808, height=1018)
        self.focus = self.enterContext(patch.object(game, 'take_foreground', return_value=window))
        self.move = self.enterContext(patch.object(game, 'move_to'))
        self.scroll = self.enterContext(patch.object(game.desktop, 'scroll'))
        self.enterContext(patch.object(game, '_sleep'))
        self.enterContext(patch.object(game, 'stopped', return_value=False))
        self.enterContext(patch.object(game, 'align_fails', 0))
        self.enterContext(patch.object(game, 'after_align', None))

    def test_zoom_after_collection_closes(self):
        with patch.object(game, 'collection_open', side_effect=[True, False]), \
                patch.object(game, 'press_point') as press:
            self.assertTrue(game.align_camera())
        press.assert_called_once_with('exit_collection', settle=0.5)
        self.move.assert_called_once_with(985, 555, settle=0.1)
        self.assertEqual(self.scroll.call_args_list, [call(-1)] * game.ZOOM_OUT_STEPS)

    def test_collection_stuck(self):
        with patch.object(game, 'collection_open', return_value=True), \
                patch.object(game, 'press_point'), patch.object(game, 'press_chat'):
            self.assertFalse(game.align_camera())
        self.scroll.assert_not_called()

    def test_stop_during_zoom(self):
        self.assertFalse(game.zoom_out_camera(lambda: self.scroll.call_count >= 2))
        self.assertEqual(self.scroll.call_count, 2)

    def test_focus_lost(self):
        self.focus.return_value = None
        self.assertFalse(game.zoom_out_camera(lambda: False))
        self.move.assert_not_called()
        self.scroll.assert_not_called()
