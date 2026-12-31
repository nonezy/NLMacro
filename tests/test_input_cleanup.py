"""Interruption at the last input boundary, without opening a display or uinput."""
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from Xlib import X
from evdev import ecodes

from linux_desktop import Desktop, KEYS, NotFocused, Window, YdotoolDesktop
from x11_desktop import X11Desktop
from xwayland_desktop import XWaylandDesktop


class InputCleanupTests(TestCase):
    def setUp(self):
        self.target = Window("0x42", 0, 0, 1280, 720, "nightcap")
        self.send = self.enterContext(patch("xwayland_desktop.xtest.fake_input"))
        self.enterContext(patch("xwayland_desktop.time.sleep"))

    def adapter(self, cls):
        d = cls()
        d.foreground = Mock(return_value=self.target)
        d._target = self.target.address
        d.cursor = Mock(return_value=(10, 10))
        if isinstance(d, XWaylandDesktop):
            d._display = Mock()
            d._pointer_over = Mock(return_value=True)
        if isinstance(d, X11Desktop):
            d.active = True
        else:
            d.device = Mock()
        return d

    def test_ignored_xtest_motion_falls_back_only_with_unchanged_focus_and_pointer(self):
        for position, retry in (((10, 10), True), ((100, 200), False), ((25, 30), False)):
            desktop = self.adapter(X11Desktop)
            desktop._root = Mock()
            desktop.cursor.side_effect = [(10, 10), position]
            desktop.move(100, 200)
            if retry:
                desktop._root.warp_pointer.assert_called_once_with(100, 200)
            else:
                desktop._root.warp_pointer.assert_not_called()
        desktop = self.adapter(X11Desktop)
        desktop._root = Mock()
        desktop.foreground.side_effect = [self.target, None]
        with self.assertRaises(NotFocused):
            desktop.move(100, 200)
        desktop._root.warp_pointer.assert_not_called()

    def test_last_pointer_check_cannot_authorize_a_press_after_stop(self):
        for cls in (XWaylandDesktop, X11Desktop):
            with self.subTest(adapter=cls):
                d = self.adapter(cls)
                stop = Event()
                d.cancelled = stop.is_set
                d._pointer_over.side_effect = [True, True]
                self.send.reset_mock()
                self.send.side_effect = lambda *a, **k: stop.set()
                with self.assertRaises(NotFocused):
                    d.click_at(10, 10)
                self.assertEqual([c.args[1] for c in self.send.call_args_list], [X.MotionNotify])
                d.close()

    def test_native_sync_failure_does_not_forget_a_held_key(self):
        d = self.adapter(Desktop)
        device = d.device
        device.syn.side_effect = [OSError(), None]
        with self.assertRaises(OSError):
            d.key("w", True)
        d.foreground.return_value = None
        d.close()
        device.write.assert_any_call(ecodes.EV_KEY, KEYS["w"], 0)

    def test_one_failed_release_does_not_skip_other_keys_and_buttons(self):
        d = self.adapter(X11Desktop)
        d._display.keysym_to_keycode.return_value = 25
        d.key("w", True)
        d.button("right", True)
        d.foreground.return_value = None
        self.send.reset_mock()
        self.send.side_effect = [OSError(), None, None]
        d.close()
        self.assertEqual({c.args[1] for c in self.send.call_args_list}, {X.KeyRelease, X.ButtonRelease})
        self.assertFalse(d.held)

    def test_close_releases_failed_xtest_click_without_another_press(self):
        d = self.adapter(XWaylandDesktop)
        self.send.side_effect = [None, None, OSError(), None]
        with self.assertRaises(OSError):
            d.click_at(10, 10)
        d.foreground.return_value = None
        d.close()
        self.assertEqual([c.args[1] for c in self.send.call_args_list],
                         [X.MotionNotify, X.ButtonPress, X.ButtonRelease, X.ButtonRelease])

    def test_ydotool_cleanup_attempts_both_buttons_on_a_daemon_error(self):
        d = self.adapter(YdotoolDesktop)
        d.ydotool = "/test/ydotool"
        d.mouse_held.update(("right", "left"))
        with patch("linux_desktop.subprocess.run", side_effect=[OSError(), None]) as run:
            with self.assertRaises(RuntimeError):
                d.close()
            self.assertEqual({c.args[0][-1] for c in run.call_args_list}, {"0x80", "0x81"})
