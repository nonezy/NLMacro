"""X11 focus and hit-testing without opening the real display or input devices."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from Xlib import X, error

from linux_desktop import NotFocused, Window
from xwayland_desktop import XWaylandDesktop


def pointer(child, x=220, y=180, same_screen=True):
    return SimpleNamespace(child=child, root_x=x, root_y=y, same_screen=same_screen)


class X11FocusTests(unittest.TestCase):
    def setUp(self):
        self.x = XWaylandDesktop()
        self.x._root = self.root = Mock(id=100)
        self.x._display = self.display = Mock()
        self.display.has_extension.return_value = True
        self.client = Mock(id=42)
        self.client.get_wm_class.return_value = ("mocktail", "io.github.CoderDayton.nightcap")
        self.client.get_wm_transient_for.return_value = None
        self.client.get_attributes.return_value = SimpleNamespace(map_state=X.IsViewable, override_redirect=False)
        self.client.get_geometry.return_value = SimpleNamespace(width=1280, height=720)
        self.client.query_tree.return_value.parent = self.root
        self.root.translate_coords.return_value = SimpleNamespace(x=100, y=50)
        self.root.get_full_property.return_value = SimpleNamespace(value=[42])
        self.display.get_input_focus.return_value.focus = self.client
        self.root.query_pointer.return_value = pointer(self.client)
        self.window = Window("0x2a", 100, 50, 1280, 720, "nightcap")
        self.x._target = self.window.address
        self.send = self.enterContext(patch("xwayland_desktop.xtest.fake_input"))
        self.enterContext(patch("xwayland_desktop.time.sleep"))

    def test_point_on_screen_uses_the_current_root_not_the_game_size(self):
        self.root.get_geometry.return_value = SimpleNamespace(width=1280, height=720)
        for point in [(0, 0), (1279, 719)]:
            self.assertTrue(self.x.point_on_screen(*point))
        for point in [(-1, 0), (0, -1), (1280, 719), (0, 720), (236, 972)]:
            self.assertFalse(self.x.point_on_screen(*point))
        self.root.get_geometry.return_value = SimpleNamespace(width=1920, height=1080)
        self.assertTrue(self.x.point_on_screen(236, 972))
        self.root.get_geometry.side_effect = error.BadDrawable.__new__(error.BadDrawable)
        with self.assertRaises(NotFocused):
            self.x.point_on_screen(236, 972)

    def test_capture_distinguishes_two_off_screen_rows_from_a_stale_drawable(self):
        self.root.get_geometry.return_value = SimpleNamespace(width=1440, height=768)
        self.client.get_image.side_effect = error.BadMatch.__new__(error.BadMatch)
        with patch.object(self.x, "_xwindow", return_value=self.client):
            with self.assertRaisesRegex(NotFocused, "за пределами экрана|off screen"):
                self.x.grab((100, 50, 1380, 770))
            with self.assertRaisesRegex(NotFocused, "изменило размер|resized"):
                self.x.grab((100, 50, 1380, 768))

    def test_child_focus_with_and_without_ewmh(self):
        child = Mock(id=43)
        child.get_wm_class.return_value = None
        child.query_tree.return_value.parent = self.client
        self.display.get_input_focus.return_value.focus = child
        self.assertEqual(self.x.foreground(), self.window)
        self.root.get_full_property.return_value = None
        self.assertEqual(self.x.foreground(), self.window)
        self.root.translate_coords.assert_called_with(self.client, 0, 0)
        child.get_wm_class.return_value = ("other", "Other")
        self.assertIsNone(self.x.foreground())

    def test_missing_ewmh_nightcap_transient_for_root(self):
        self.client.get_wm_class.return_value = ("mocktail", "io.github.CoderDayton.Nightcap")
        self.client.get_wm_transient_for.return_value = self.root
        self.root.get_full_property.return_value = None
        self.assertEqual(self.x.foreground().client, "nightcap")
        self.client.get_wm_transient_for.return_value = Mock(id=88)
        self.assertIsNone(self.x.foreground())

    def test_xfwm4_zero_padded_active_id_still_requires_matching_focus(self):
        self.root.get_full_property.return_value = SimpleNamespace(value=[42, 0])
        self.assertEqual(self.x.foreground(), self.window)
        self.display.get_input_focus.return_value.focus = X.NONE
        self.assertIsNone(self.x.foreground())

    def test_disagreeing_or_explicitly_empty_ewmh_blocks_input(self):
        for value in ([], [0], [0, 0], [88], [88, 0], [42, 43], [42, 0, 0]):
            with self.subTest(value=value):
                self.root.get_full_property.return_value = SimpleNamespace(value=value)
                self.assertIsNone(self.x.foreground())
        self.root.get_full_property.return_value = None
        self.x._target = "0xaa"
        self.assertIsNone(self.x.foreground())

    def test_stale_active_window_cannot_replace_keyboard_focus(self):
        other = Mock(id=99)
        other.query_tree.return_value.parent = self.root
        for focus in (X.NONE, X.PointerRoot, self.root, other):
            self.display.get_input_focus.return_value.focus = focus
            with self.assertRaises(NotFocused):
                self.x.click_at(220, 180)
        self.send.assert_not_called()

    def test_unmapped_override_or_vanished_window(self):
        attrs = self.client.get_attributes.return_value
        attrs.map_state = X.IsUnmapped
        self.assertIsNone(self.x.foreground())
        attrs.map_state = X.IsViewable
        attrs.override_redirect = True
        self.assertIsNone(self.x.foreground())
        attrs.override_redirect = False
        self.client.get_geometry.side_effect = error.BadDrawable.__new__(error.BadDrawable)
        self.assertIsNone(self.x.foreground())

    def test_missing_xtest_blocks_arming_and_click(self):
        self.display.has_extension.return_value = False
        with patch("linux_desktop.UInput") as device, self.assertRaisesRegex(RuntimeError, "XTEST"):
            self.x.arm()
        device.assert_not_called()
        self.assertFalse(self.x.click_at(220, 180))
        self.send.assert_not_called()

    def test_decorated_client_may_receive_click(self):
        outer, inner = Mock(id=101), Mock(id=102)
        self.root.query_pointer.return_value = pointer(outer)
        outer.query_pointer.return_value = pointer(inner)
        inner.query_pointer.return_value = pointer(self.client)
        self.assertTrue(self.x.click_at(220, 180))
        self.assertEqual([call.args[1] for call in self.send.call_args_list],
                         [X.MotionNotify, X.ButtonPress, X.ButtonRelease])

    def test_overlapping_window_blocks_click_button_and_scroll(self):
        overlay = Mock(id=101)
        self.root.query_pointer.return_value = pointer(overlay)
        overlay.query_pointer.return_value = pointer(X.NONE)
        self.x.device = Mock()
        self.assertFalse(self.x.click_at(220, 180))
        with self.assertRaises(NotFocused):
            self.x.button("left", True)
        with self.assertRaises(NotFocused):
            self.x.scroll(-1)
        self.x.device.write.assert_not_called()
        self.send.assert_not_called()

    def test_pointer_must_stay_on_client_and_screen(self):
        for response in (pointer(self.client, same_screen=False), pointer(X.NONE),
                         pointer(self.client, x=225), pointer(self.client, y=190)):
            self.root.query_pointer.return_value = response
            self.assertFalse(self.x.click_at(220, 180))
        self.root.query_pointer.return_value = pointer(self.client, x=50)
        self.assertFalse(self.x.click_at(50, 180))
        self.send.assert_not_called()

    def test_motion_cannot_redirect_click(self):
        self.root.query_pointer.side_effect = [pointer(self.client), pointer(X.NONE)]
        self.assertFalse(self.x.click_at(220, 180))
        self.send.assert_called_once_with(self.display, X.MotionNotify, root=self.root, x=220, y=180)

    def test_focus_loss_on_motion_prevents_press(self):
        self.display.get_input_focus.side_effect = [SimpleNamespace(focus=self.client), SimpleNamespace(focus=X.NONE)]
        with self.assertRaises(NotFocused):
            self.x.click_at(220, 180)
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.send.call_args.args[1], X.MotionNotify)

    def test_unarmed_click_sends_no_motion_or_button(self):
        self.x._target = None
        self.assertFalse(self.x.click_at(220, 180))
        self.send.assert_not_called()
