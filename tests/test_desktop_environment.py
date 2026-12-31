"""Public desktop names, XDG aliases, backend choices and read-only reports."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desktop_config
import desktop_environment as de
import diagnostics
from linux_desktop import Desktop, create_desktop
from nested_desktop import NestedDesktop
from x11_desktop import X11Desktop
from xwayland_desktop import XWaylandDesktop


class DesktopEnvironmentTests(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.backend = path / ".desktop-backend"
        self.enterContext(patch.object(de, "resource", return_value=self.backend))
        self.enterContext(patch.object(desktop_config, "CONFIG", path / "settings.json"))

    def test_all_labels_and_ids_round_trip(self):
        for mode, label in de.DESKTOP_MODES.items():
            with self.subTest(mode=mode):
                if mode != "auto":
                    for name in (label, mode):
                        self.assertEqual(de.detect_desktop({"XDG_CURRENT_DESKTOP": name}), mode)
                desktop_config.save(dict(desktop_config.DEFAULTS, desktop_mode=mode))
                self.assertEqual(desktop_config.load()["desktop_mode"], mode)

    def test_xdg_aliases_and_sessions(self):
        groups = {
            "gnome": ["ubuntu:GNOME", "GNOME-Classic:GNOME", "gnome-xorg", "gnome-shell", "gnome-wayland"],
            "kde": ["KDE", "KDE;Plasma", "plasmax11", "plasmawayland", "KDE-Plasma"],
            "xfce": ["XFCE", "xfce4", "Xfce-wayland", "/usr/share/xsessions/xfce.desktop", "xfwm4"],
            "cinnamon": ["X-Cinnamon", "cinnamon2d", "cinnamon-wayland", "Muffin"],
            "cosmic": ["COSMIC", "cosmic-comp", "cosmic-session"],
            "lxqt": ["LXQt", "LXQt:labwc", "Lubuntu", "lxqt-wayland"],
            "mangowm": ["mango:wlroots", "Mango WM", "mango-wm", "MangoWM", "mango-uwsm"],
            "sway": ["Sway:wlroots", "sway-uwsm"], "labwc": ["labwc;wlroots"],
            "niri": ["niri-session", "niri:wlroots"], "hyprland": ["Hyprland-gd", "hyprland-uwsm"],
            "mate": ["marco", "mate-session"], "budgie": ["Budgie:GNOME"],
            "i3": ["i3-with-shmlog", "i3-gaps"], "qtile": ["qtile-wayland"],
        }
        for mode, names in groups.items():
            for value in names:
                for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION", "GDMSESSION"):
                    with self.subTest(key=key, value=value):
                        self.assertEqual(de.detect_desktop({key: value}), mode)

    def test_only_hyprland_uses_hyprctl(self):
        for mode in de.DESKTOP_MODES:
            with self.subTest(mode=mode):
                env = {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": mode, "DISPLAY": ":3"}
                self.assertEqual(de.uses_xwayland(env), mode != "hyprland")
                if mode not in ("hyprland", "x11"):
                    self.assertEqual(de.backend_name(env), "XWayland")
                self.assertEqual(de.background_server(env), "Xwayland")

    def test_display_protocol_and_explicit_compatibility(self):
        for desktop in ("XFCE", "LXQt", "Cinnamon", "KDE", "GNOME", "Qtile"):
            x = dict(XDG_CURRENT_DESKTOP=desktop, DISPLAY=":4")
            self.assertEqual(de.backend_name(x), "X11")
            self.assertEqual(de.background_server(x), "Xephyr")
            self.assertEqual(de.backend_name(dict(x, WAYLAND_DISPLAY="wayland-7")), "XWayland")
            self.assertEqual(de.backend_name(dict(x, WAYLAND_DISPLAY="old", XDG_SESSION_TYPE="X11")), "X11")
        wayland = dict(WAYLAND_DISPLAY="wayland-1", XDG_CURRENT_DESKTOP="Hyprland")
        self.assertEqual(de.backend_name(wayland, mode="xwayland"), "XWayland")
        self.assertEqual(de.backend_name(wayland, mode="x11"), "X11")

    def test_unrecognized_environment_is_not_hyprland(self):
        for env in ({}, {"WAYLAND_DISPLAY": "wayland-7"}, {"XDG_CURRENT_DESKTOP": "custom"},
                    {"XDG_CURRENT_DESKTOP": "foo-hyprland"}, {"XDG_SESSION_TYPE": "tty"}):
            self.assertEqual(de.detect_desktop(env), "xwayland")
        self.assertEqual(de.detect_desktop({"DISPLAY": ":7"}), "x11")
        self.assertEqual(de.detect_desktop({"DISPLAY": ":7", "HYPRLAND_INSTANCE_SIGNATURE": "stale"}), "x11")
        self.assertEqual(de.detect_desktop({"XDG_CURRENT_DESKTOP": "GNOME", "SWAYSOCK": "stale"}), "gnome")

    def test_legacy_config_and_socket_markers(self):
        self.backend.write_text("labwc\n")
        self.assertEqual(de.detect_desktop({}), "labwc")
        self.assertEqual(de.detect_desktop({"DESKTOP_SESSION": "xfce"}), "xfce")
        for marker, mode in (("NIRI_SOCKET", "niri"), ("SWAYSOCK", "sway"), ("WAYFIRE_SOCKET", "wayfire"),
                             ("I3SOCK", "i3"), ("BSPWM_SOCKET", "bspwm"), ("KDE_SESSION_VERSION", "kde"),
                             ("HYPRLAND_INSTANCE_SIGNATURE", "hyprland")):
            self.assertEqual(de.detect_desktop({marker: "yes"}), mode)
        self.backend.write_bytes(b"\xff")
        self.assertEqual(de.detect_desktop({}), "xwayland")

    def test_create_desktop_does_not_open_a_device(self):
        for env, expected in (({"DISPLAY": ":1"}, X11Desktop), ({"SWAYSOCK": "ok"}, X11Desktop),
                              ({"XDG_CURRENT_DESKTOP": "Hyprland"}, Desktop),
                              ({"NLMACRO_WINDOW_PID": "678"}, NestedDesktop)):
            with patch.dict(os.environ, env, clear=True), patch("os.access", return_value=False), \
                    patch("linux_desktop.UInput") as uinput, \
                    patch("xwayland_desktop.display.Display") as x:
                self.assertIs(type(create_desktop()), expected)
                uinput.assert_not_called()
                x.assert_not_called()

    def test_existing_xwayland_uses_hybrid_input_when_enabled(self):
        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "KDE"}, clear=True):
            with patch("os.access", return_value=True):
                self.assertIs(type(create_desktop()), XWaylandDesktop)
            with patch("os.access", return_value=False):
                self.assertIs(type(create_desktop()), X11Desktop)

    def test_read_only_reports_do_not_contain_paths(self):
        for name, hint in (("niri", "xwayland-satellite"), ("Sway", "xwayland enable"),
                           ("COSMIC", "DISPLAY"), ("MangoWM", "DISPLAY")):
            with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": name, "WAYLAND_DISPLAY": "private-value",
                                         "DESKTOP_SESSION": "private-value"}, clear=True):
                text = "\n".join(diagnostics.display_report("auto"))
                self.assertIn(hint, text)
                self.assertNotIn("private-value", text)
                self.assertNotIn("hyprctl", text)
        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "LXQt", "DISPLAY": ":41"}, clear=True), \
                patch("shutil.which", return_value=None):
            text = "\n".join(diagnostics.display_report("auto"))
            self.assertIn("X11", text)
            self.assertIn("XTEST", text)
            self.assertIn("Xephyr", text)
            self.assertNotIn("/dev/uinput", text)
            self.assertNotIn(":41", text)
