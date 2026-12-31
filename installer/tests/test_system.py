"""Exercise the same client and display choices that the packaged macro uses."""
import os
import subprocess
import unittest
from unittest.mock import patch

from installer import system


class SystemTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(system.release, "installation_state", return_value="absent"))
        self.enterContext(patch.object(system.release, "alongside", return_value=False))
        self.inventory = self.enterContext(patch.object(system, "discover_clients", return_value=[]))
        self.which = self.enterContext(patch.object(system.shutil, "which", return_value=None))
        self.access = self.enterContext(patch.object(os, "access", return_value=False))
        self.mode = self.enterContext(patch("desktop_config.load", return_value={"desktop_mode": "auto"}))

    def test_native_client_package_needs_a_foreground_executable(self):
        native = dict(name="Nightcap", package="nightcap", source="foreign", version="0.7.2-1")
        self.inventory.return_value = [native]
        report = system.check()
        self.assertEqual(report["clients"], [native])
        self.assertFalse(report["launchable"])
        for name in ("nightcap", "mocktail"):
            with self.subTest(name=name):
                self.which.side_effect = {name: "/usr/bin/" + name}.get
                self.assertTrue(system.check()["launchable"])

    def test_native_sober_has_no_built_in_launcher(self):
        self.inventory.return_value = [dict(name="Sober", package="sober", source="pacman", version="1")]
        self.which.side_effect = {"sober": "/usr/bin/sober"}.get
        self.assertFalse(system.check()["launchable"])

    def test_only_nightcap_can_provide_the_flatpak_launcher(self):
        for name, app_id in (("Sober", "org.vinegarhq.Sober"), ("Nightcap", "io.github.CoderDayton.nightcap")):
            with self.subTest(name=name):
                clients = [
                    dict(name="Nightcap", package="nightcap", source="foreign", version="0.7.2-1"),
                    dict(name=name, package=app_id, source="flatpak", version=""),
                ]
                self.inventory.return_value = clients
                report = system.check()
                self.assertEqual(report["clients"], clients)
                self.assertEqual(report["launchable"], name == "Nightcap")

    def test_no_display_does_not_probe_or_claim_desktop_support(self):
        with patch.object(subprocess, "run") as run:
            report = system.check()
        self.assertFalse(report["desktop"]["supported"])
        self.assertIn("DISPLAY", report["desktop"]["missing"])
        self.assertEqual(report["input"], dict(name="XTEST", supported=False))
        run.assert_not_called()

    def test_usable_x11_or_xwayland_does_not_need_uinput_or_a_local_server_binary(self):
        names = ("GNOME", "KDE", "Xfce", "LXQt", "X-Cinnamon", "COSMIC", "MangoWM", "niri", "Sway", "labwc")
        os.environ["DISPLAY"] = ":7"
        for protocol, backend in (("x11", "X11"), ("wayland", "XWayland")):
            for name in names:
                with self.subTest(protocol=protocol, name=name), \
                        patch.object(system, "_x11", return_value=(True, True)):
                    os.environ.update(XDG_CURRENT_DESKTOP=name, XDG_SESSION_TYPE=protocol)
                    report = system.check()
                    self.assertTrue(report["desktop"]["supported"])
                    self.assertEqual(report["desktop"]["backend"], backend)
                    self.assertFalse(report["uinput"])
                    self.assertEqual(report["input"], dict(name="XTEST", supported=True))

    def test_xwayland_still_needs_xtest_when_uinput_is_available(self):
        os.environ.update(XDG_SESSION_TYPE="wayland", DISPLAY=":0")
        self.access.return_value = True
        with patch.object(system, "_x11", return_value=(True, False)):
            report = system.check()
        self.assertFalse(report["desktop"]["supported"])
        self.assertEqual(report["desktop"]["missing"], ["XTEST"])
        self.assertFalse(report["input"]["supported"])

    def test_hyprland_needs_tools_uinput_and_tk_display_but_not_xtest(self):
        os.environ.update(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="Hyprland")
        self.assertEqual(set(system.desktop()["missing"]), {"grim", "hyprctl", "DISPLAY"})
        self.which.side_effect = {"grim": "/usr/bin/grim", "hyprctl": "/usr/bin/hyprctl"}.get
        os.environ["DISPLAY"] = ":0"
        with patch.object(system, "_x11", return_value=(True, False)):
            report = system.check()
            self.assertTrue(report["desktop"]["supported"])
            self.assertEqual(report["desktop"]["backend"], "Hyprland")
            self.assertEqual(report["input"], dict(name="/dev/uinput", supported=False))
            self.access.return_value = True
            self.assertTrue(system.check()["input"]["supported"])

    def test_manual_backend_keeps_actual_session_name(self):
        os.environ.update(XDG_CURRENT_DESKTOP="Hyprland", XDG_SESSION_TYPE="wayland", DISPLAY=":9")
        self.mode.return_value["desktop_mode"] = "xwayland"
        with patch.object(system, "_x11", return_value=(True, True)):
            info = system.desktop()
        self.assertEqual(info["name"], "Hyprland")
        self.assertEqual(info["backend"], "XWayland")
        self.assertTrue(info["supported"])

    def test_stalled_or_invalid_display_does_not_claim_xtest(self):
        os.environ.update(DISPLAY=":777", XDG_SESSION_TYPE="x11")
        for err in (OSError(), subprocess.TimeoutExpired("probe", 2)):
            with self.subTest(error=err), patch.object(subprocess, "run", side_effect=err):
                report = system.check()
                self.assertFalse(report["desktop"]["supported"])
                self.assertEqual(report["desktop"]["missing"], ["DISPLAY"])
                self.assertFalse(report["input"]["supported"])
