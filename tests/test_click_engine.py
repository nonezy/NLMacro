import subprocess
import unittest
from unittest.mock import Mock, call, patch

import desktop_config
from linux_desktop import Desktop, YdotoolDesktop, Window, NotFocused, create_desktop


class ClickEngineTests(unittest.TestCase):
    def setUp(self):
        self.adapter = YdotoolDesktop()
        self.adapter.ydotool = '/test/ydotool'
        self.window = Window('0x123', 0, 0, 1920, 1080, 'nightcap')
        self.enterContext(patch.object(self.adapter, 'require_foreground', return_value=self.window))
        self.enterContext(patch.object(self.adapter, 'cursor', return_value=(200, 300)))
        self.run = self.enterContext(patch('linux_desktop.subprocess.run'))

    def test_click_preserves_press_hold_release(self):
        with patch('linux_desktop.time.sleep') as wait:
            self.assertTrue(self.adapter.click_at(200, 300))
        self.assertEqual([x.args[0] for x in self.run.call_args_list], [
            ['/test/ydotool', 'click', '0x40'], ['/test/ydotool', 'click', '0x80']])
        wait.assert_called_once_with(.14)
        self.assertFalse(self.adapter.mouse_held)

    def test_release_after_focus_loss_and_close(self):
        self.adapter.button('right', True)
        with patch.object(self.adapter, 'require_foreground', side_effect=NotFocused('lost')):
            self.adapter.close()
        self.assertEqual(self.run.call_args.args[0], ['/test/ydotool', 'click', '0x81'])
        self.assertFalse(self.adapter.mouse_held)

    def test_no_press_when_pointer_misses(self):
        self.assertFalse(self.adapter.click_at(400, 300))
        self.run.assert_not_called()

    def test_daemon_error_is_reported_and_release_remains_pending(self):
        self.run.side_effect = subprocess.TimeoutExpired('ydotool', 2)
        with self.assertRaises(RuntimeError):
            self.adapter.button('left', True)
        self.assertIn('left', self.adapter.mouse_held)
        self.run.side_effect = None
        self.adapter.close()
        self.assertFalse(self.adapter.mouse_held)

    def test_arm_requires_daemon_before_opening_evdev(self):
        with patch('linux_desktop.shutil.which', return_value='/test/ydotool'), \
                patch('linux_desktop.Path.is_socket', return_value=False), \
                patch.object(Desktop, 'arm') as arm:
            with self.assertRaises(RuntimeError):
                self.adapter.arm()
            arm.assert_not_called()

    def test_choice_does_not_override_x11_or_background(self):
        with patch.dict('os.environ', {}, clear=True), \
                patch.object(desktop_config, 'load', return_value=dict(desktop_config.DEFAULTS, click_engine='ydotool')), \
                patch('linux_desktop.backend_name', return_value='Hyprland'):
            self.assertIsInstance(create_desktop(), YdotoolDesktop)
        with patch.dict('os.environ', {}, clear=True), \
                patch.object(desktop_config, 'load', return_value=dict(desktop_config.DEFAULTS, click_engine='ydotool')), \
                patch('linux_desktop.backend_name', return_value='XWayland'):
            self.assertNotIsInstance(create_desktop(), YdotoolDesktop)
