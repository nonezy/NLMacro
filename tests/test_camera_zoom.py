from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import numpy as np

import game


class CameraZoomTests(unittest.TestCase):
    def setUp(self):
        window = SimpleNamespace(x=81, y=46, width=1808, height=1018)
        self.focus = self.enterContext(patch.object(game, 'take_foreground', return_value=window))
        self.move = self.enterContext(patch.object(game, 'move_to'))
        self.scroll = self.enterContext(patch.object(game.desktop, 'scroll'))
        self.enterContext(patch.object(game, '_sleep'))
        scene = np.indices((48, 120), dtype=np.uint8)[1]
        self.enterContext(patch.object(game, 'grab', return_value=np.repeat(scene[..., None], 3, axis=2)))
        self.enterContext(patch.object(game, 'stopped', return_value=False))
        self.enterContext(patch.object(game, 'align_fails', 0))
        self.enterContext(patch.object(game, 'after_align', None))

    def test_tilt_uses_one_drag_and_releases_on_stop(self):
        for steps, cancel in ((20, False), (19, False), (19, True)):
            with (self.subTest(steps=steps, cancel=cancel),
                  patch.object(game, 'button') as button, patch.object(game, '_mouse') as mouse,
                  patch.object(game, 'paced'), patch.object(game.time, 'sleep')):
                def stop():
                    return cancel and mouse.call_count == 4

                kwargs = {} if steps == 20 else {'steps': steps}
                self.assertEqual(game.tilt_up(stop, **kwargs), not cancel)
                self.assertEqual(mouse.call_args_list, [call(0x0001, dy=10)] * (4 if cancel else steps))
                self.assertEqual(button.call_args_list, [call('right', True), call('right', False)])

    def test_zoom_after_collection_closes(self):
        with patch.object(game, 'collection_open', side_effect=[True, False, False]), \
                patch.object(game, 'press_point') as press:
            self.assertTrue(game.align_camera())
        press.assert_called_once_with('exit_collection', settle=0.5)
        self.move.assert_called_once_with(985, 555, settle=0.1)
        self.assertEqual(self.scroll.call_args_list, [call(-1)] * game.ZOOM_OUT_STEPS)

    def test_collection_point_delivers_motion_and_checks_final_position(self):
        with (patch.object(game, 'find_roblox_window', return_value=self.focus.return_value),
              patch.object(game, 'daily_state', return_value=None),
              patch.object(game, 'point_at', return_value=(140, 320)),
              patch.object(game, 'glide'),
              patch.object(game, 'paced'),
              patch.object(game, 'button', return_value=False),
              patch.object(game.desktop, 'click_at', side_effect=[True, False]) as click):
            self.assertTrue(game.press_point('collection'))
            self.assertFalse(game.press_point('exit_collection'))
            self.assertEqual(click.call_args_list, [call(140, 320)] * 2)
            self.assertTrue(all(c.kwargs['device_motion'] for c in self.move.call_args_list))
            self.assertEqual(self.move.call_count, 2)

    def test_collection_stuck(self):
        with patch.object(game, 'collection_open', return_value=True), \
                patch.object(game, 'press_point'), patch.object(game, 'press_chat'):
            self.assertFalse(game.align_camera())
        self.scroll.assert_not_called()

    def test_check_for_chat_after_one_obstructed_collection_exit(self):
        order = []
        with (patch.object(game, 'collection_open', side_effect=[True, True, True, False, False]),
              patch.object(game, 'press_point', side_effect=lambda *a, **k: order.append("exit") or True),
              patch.object(game, 'press_chat', side_effect=lambda: order.append("chat") or True)):
            self.assertTrue(game.align_camera())
        self.assertEqual(order, ["exit", "chat", "exit"])

    def test_collection_disappeared_while_dismissing_chat(self):
        with (patch.object(game, 'collection_open', side_effect=[True, True, None]),
              patch.object(game, 'press_point', return_value=True) as press,
              patch.object(game, 'press_chat', return_value=True) as chat):
            self.assertFalse(game.align_camera())
        chat.assert_called_once()
        press.assert_called_once_with("exit_collection", settle=.5)
        self.scroll.assert_not_called()

    def test_locked_first_person_cursor_zooms_out_before_retrying_collection(self):
        with (patch.object(game, 'collection_open', side_effect=[False, False, True, False, False]),
              patch.object(game, 'press_point', side_effect=[False, True, True]) as press,
              patch.object(game, 'cursor', return_value=(985, 555)),
              patch.object(game, 'glide') as glide,
              patch.object(game, 'zoom_out_camera', return_value=True) as zoom):
            self.assertTrue(game.align_camera())
            self.assertEqual(zoom.call_count, 2)
            self.assertEqual([x.args[0] for x in press.call_args_list],
                             ['collection', 'collection', 'exit_collection'])
            glide.assert_not_called()

    def test_stop_during_zoom(self):
        self.assertFalse(game.zoom_out_camera(lambda: self.scroll.call_count >= 2))
        self.assertEqual(self.scroll.call_count, 2)

    def test_focus_lost(self):
        self.focus.return_value = None
        self.assertFalse(game.zoom_out_camera(lambda: False))
        self.move.assert_not_called()
        self.scroll.assert_not_called()
