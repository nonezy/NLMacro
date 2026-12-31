"""Client launch tests. No real Flatpak, window manager or game is started."""
import json
import os
from subprocess import TimeoutExpired
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import desktop_config
import nightcap_launch
from private_server import PLACE_ID
import recovery
from linux_desktop import client_name


class DesktopLaunchTests(unittest.TestCase):
    def setUp(self):
        self.config = {"desktop_mode": "auto",
                       "private_server": f"https://www.roblox.com/games/{PLACE_ID}?privateServerLinkCode=fake"}
        self.enterContext(patch.object(desktop_config, "load", return_value=self.config))
        self.which = self.enterContext(patch("shutil.which", return_value="/usr/bin/flatpak"))
        self.run = self.enterContext(patch("subprocess.run", return_value=SimpleNamespace(stdout="", returncode=0)))
        self.spawn = self.enterContext(patch("subprocess.Popen"))
        self.spawn.return_value.wait.side_effect = TimeoutExpired("test", 1)

    def test_auto_flatpak_clients_and_recovery_use_same_x11_display(self):
        for desktop in ("GNOME", "X-Cinnamon", "COSMIC", "niri", "sway", "mango", "KDE",
                        "labwc", "XFCE", "LXQt", "i3", "openbox"):
            with self.subTest(desktop=desktop):
                env = {"DISPLAY": ":3", "XDG_CURRENT_DESKTOP": desktop}
                if desktop not in ("XFCE", "LXQt", "i3", "openbox"):
                    env["WAYLAND_DISPLAY"] = "wayland-7"
                for cmd in (nightcap_launch.launch_command(env),
                            recovery.launch_command("nightcap", self.config, False, env)):
                    self.assertTrue(set(nightcap_launch.X11_FLAGS).issubset(cmd))
                    self.assertIn("--nosocket=fallback-x11", cmd)
                    self.assertIn("--socket=x11", cmd)
                    self.assertIn("--env=SDL_VIDEODRIVER=x11", cmd)
                    self.assertIn("--env=SDL_VIDEO_DRIVER=x11", cmd)

    def test_native_hyprland_and_background_remain_distinct(self):
        env = {"XDG_CURRENT_DESKTOP": "Hyprland", "WAYLAND_DISPLAY": "wayland-1"}
        self.assertNotIn("--socket=x11", nightcap_launch.launch_command(env))
        self.assertNotIn("--socket=x11", recovery.launch_command("nightcap", self.config, False, env))
        self.assertIn("--socket=x11", recovery.launch_command("nightcap", self.config, True, env))
        self.config["desktop_mode"] = "kde"
        with self.assertRaisesRegex(ValueError, "DISPLAY"):
            nightcap_launch.launch_command(env)
        self.spawn.assert_not_called()

    def test_native_mocktail_is_foreground_only_and_does_not_change_controller(self):
        self.which.side_effect = {"mocktail": "/usr/bin/mocktail"}.get
        with patch.dict(os.environ, {"DISPLAY": ":3", "XDG_CURRENT_DESKTOP": "GNOME",
                                     "WAYLAND_DISPLAY": "wayland-1", "SDL_VIDEODRIVER": "wayland"}, clear=True):
            with patch("builtins.print"):
                self.assertEqual(nightcap_launch.main([]), 0)
            self.assertEqual(self.spawn.call_args.args[0], ["/usr/bin/mocktail"])
            child = self.spawn.call_args.kwargs["env"]
            self.assertEqual(child["SDL_VIDEODRIVER"], "x11")
            self.assertEqual(child["SDL_VIDEO_DRIVER"], "x11")
            self.assertEqual(child["GDK_BACKEND"], "x11")
            self.assertEqual(child["DISPLAY"], ":3")
            self.assertEqual(json.loads(child["MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON"]), nightcap_launch.CHAT_TRACE)
            self.assertEqual(os.environ["SDL_VIDEODRIVER"], "wayland")
            with self.assertRaisesRegex(ValueError, "Flatpak"):
                nightcap_launch.launch_command(dict(os.environ), proxy=True)
            with self.assertRaisesRegex(ValueError, "Flatpak"):
                nightcap_launch.launch_command(dict(os.environ, NLMACRO_WINDOW_PID="2"))
        self.run.assert_not_called()

    def test_native_when_flatpak_installed_without_nightcap(self):
        self.which.side_effect = {"flatpak": "/usr/bin/flatpak", "nightcap": "/usr/bin/nightcap"}.get
        self.run.side_effect = [SimpleNamespace(stdout=""), SimpleNamespace(returncode=1)]
        env = {"XDG_CURRENT_DESKTOP": "Hyprland", "WAYLAND_DISPLAY": "wayland-1"}
        self.assertEqual(nightcap_launch.launch_command(env), ["/usr/bin/nightcap"])
        self.assertNotIn("SDL_VIDEODRIVER", env)
        self.assertNotIn("GDK_BACKEND", env)

    def test_proxy_stays_in_flatpak_and_rejects_duplicate_session(self):
        env = {"DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}
        cmd = nightcap_launch.launch_command(env, proxy=True)
        self.assertEqual(cmd[-1], nightcap_launch.NIGHTCAP_APP_ID)
        self.assertIn("--share=network", cmd)
        self.assertIn("--env=GIO_USE_PROXY_RESOLVER=dummy", cmd)
        self.assertIn("--socket=x11", cmd)
        self.run.return_value = SimpleNamespace(stdout=nightcap_launch.NIGHTCAP_APP_ID + "\n")
        with self.assertRaisesRegex(ValueError, "SOCKS5"):
            nightcap_launch.launch_command(env, proxy=True)

    def test_retired_clients_are_never_valid_targets(self):
        self.assertEqual(client_name({"mocktail", nightcap_launch.NIGHTCAP_APP_ID.lower()}), "nightcap")
        for names in ({"org.vinegarhq.sober"}, {"sober"}, {"roblox"}, {"mocktail"}, {"nightcap-old"}):
            self.assertIsNone(client_name(names))
        with self.assertRaises(ValueError):
            recovery.launch_command("sober", self.config, False)
        self.spawn.assert_not_called()

    def test_direct_launch_cannot_modify_the_display_or_account_handlers(self):
        for desktop in ("XFCE", "GNOME", "niri", "Sway", "Hyprland"):
            env = {"DISPLAY": ":55", "XAUTHORITY": "/tmp/private", "XDG_CURRENT_DESKTOP": desktop}
            before = env.copy()
            command = nightcap_launch.launch_command(env)
            self.assertEqual(env, before)
            self.assertEqual(command[-1], nightcap_launch.NIGHTCAP_APP_ID)
            self.assertEqual([x.args[0][:2] for x in self.run.call_args_list],
                             [["flatpak", "ps"], ["flatpak", "info"]])
            self.run.reset_mock()
        self.spawn.assert_not_called()
