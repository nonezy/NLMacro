import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from Xlib import X

import app
import diagnostics
from linux_desktop import create_desktop, NotFocused, Window
from nested_desktop import NestedDesktop, _verify
from nested_display import CLIENT_KEY, CLIENTS, PID_KEY, GameWindow, _number, _display_start, viewport, _float_on_hyprland
import private_server


SHARE = "https://www.roblox.com/share?code=LOCAL_TEST_FIXTURE&type=Server"
DIRECT = "https://roblox.com/games/15532962292/Sols-RNG?privateServerLinkCode=fake-only"


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.home),
            "XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-7", "DISPLAY": ":1", "HYPRLAND_INSTANCE_SIGNATURE": "host-only"}))
        self.w = GameWindow()
        self.addCleanup(self.w.close)
        self.which = self.enterContext(patch("shutil.which", return_value="/usr/bin/fake"))
        self.run = self.enterContext(patch("subprocess.run", return_value=Mock(returncode=0, stdout="")))
        self.popen = self.enterContext(patch("subprocess.Popen", side_effect=self.spawn))
        self.enterContext(patch("nested_display._float_on_hyprland"))
        self.number = b"92"
        self.server = Mock(pid=7311)
        self.server.poll.return_value = None
        self.player = Mock()
        self.player.poll.return_value = None
        self.player.wait.side_effect = subprocess.TimeoutExpired("game", 1)
        self.player.kill.side_effect = lambda: setattr(self.player.wait, "side_effect", None)

    def spawn(self, args, **k):
        if args[0] == "Xwayland":
            self.assertNotIn("-ac", args)
            self.assertNotIn("-host-grab", args)
            self.assertEqual(args[args.index("-nolisten") + 1], "tcp")
            self.assertEqual(k["pass_fds"], (int(args[args.index("-displayfd") + 1]),))
            self.server_file = Path(args[args.index("-auth") + 1])
            self.assertTrue(self.server_file.is_file())
            os.write(k["pass_fds"][0], self.number + b"\n")
            return self.server
        self.assertEqual(args[:2], ["flatpak", "run"])
        return self.player

    def test_start_search_above_host_display(self):
        for host, start in ((":0", ":1"), (":1.0", ":2"), (":12", ":13")):
            with self.subTest(host=host), patch.dict(os.environ, DISPLAY=host), \
                    patch("os.path.lexists", return_value=False):
                self.assertEqual(_display_start(), start)

    def test_skip_existing_socket_compositor_socket_and_lock(self):
        occupied = {"/tmp/.X11-unix/X1", "/tmp/.X11-unix/X2_", "/tmp/.X3-lock"}
        with patch.dict(os.environ, DISPLAY=":0"), patch("os.path.lexists", side_effect=occupied.__contains__):
            self.assertEqual(_display_start(), ":4")

    def test_auto_does_not_force_server_geometry(self):
        self.w.open("nightcap", "Auto")
        self.assertNotIn("-geometry", self.popen.call_args.args[0])

    def test_scoped_x11_and_private_cookie(self):
        env = self.w.open("nightcap", "1280x720")
        self.assertEqual(env["DISPLAY"], ":92")
        self.assertEqual(os.environ["DISPLAY"], ":1")
        self.assertEqual(env[PID_KEY], "7311")
        self.assertEqual(env[CLIENT_KEY], "nightcap")
        self.assertFalse({"WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE"} & env.keys())
        auth = Path(env["XAUTHORITY"])
        self.assertEqual(auth.stat().st_mode & 0o777, 0o600)
        self.assertEqual(auth.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(auth.read_bytes()[-16:], self.server_file.read_bytes()[-16:])
        self.assertIn(b"MIT-MAGIC-COOKIE-1", auth.read_bytes())
        self.w.close()
        self.w.close()
        self.server.terminate.assert_called_once_with()
        self.assertFalse(auth.parent.exists())

    def test_host_display_wrong_server_and_bad_response_fail_closed(self):
        for number in (b"1", b"", b":5", b"host", b"100000"):
            with self.subTest(number=number), self.assertRaises(RuntimeError):
                self.number = number
                self.w.open("nightcap", "1600x900")
            self.assertIsNone(self.w.environment)
            self.assertFalse(self.server_file.parent.exists())
        with patch("select.select", return_value=([], [], [])), self.assertRaises(RuntimeError):
            _number(-1)

    def test_display_number_waits_for_the_terminating_newline(self):
        with patch("select.select", return_value=([7], [], [])), \
                patch("os.read", side_effect=[b"1", b"23", b"\n"]) as read:
            self.assertEqual(_number(7), b"123")
            self.assertEqual(read.call_count, 3)

    def test_display_number_rejects_malformed_and_truncated_replies(self):
        with patch("select.select", return_value=([7], [], [])):
            for parts in ([b"42", b""], [b" ", b"32\n"], [b"+2\n"], [b"1\n2\n"],
                          [b"1234", b"56\n"], [b"\n"], [b"2\r\n"]):
                with self.subTest(parts=parts), patch("os.read", side_effect=parts), self.assertRaises(RuntimeError):
                    _number(7)

    def test_partial_display_reply_has_one_startup_deadline(self):
        with patch("time.monotonic", side_effect=[10, 10, 17.5, 18]), \
                patch("select.select", return_value=([7], [], [])) as wait, \
                patch("os.read", side_effect=[b"4", b"2"]), self.assertRaises(RuntimeError):
            _number(7)
        self.assertEqual([call.args[-1] for call in wait.call_args_list], [8, 0.5])

    def test_flatpak_settings_not_routing_wayland_or_leaking_uri(self):
        self.w.launch("nightcap", "1600x900", DIRECT)
        self.assertTrue(self.w.running())
        argv, kw = self.popen.call_args
        command, = argv
        self.assertEqual(command[-2], CLIENTS["nightcap"])
        self.assertEqual(command[-1], "roblox://experiences/start?placeId=15532962292&linkCode=fake-only")
        self.assertIn("--nosocket=wayland", command)
        self.assertIn("--socket=x11", command)
        self.assertIn("--env=SDL_VIDEODRIVER=x11", command)
        self.assertTrue(any("MOCKTAIL_CLIENT_SETTINGS" in arg for arg in command))
        self.assertNotIn("fake-only", str(kw["env"]))
        self.assertEqual(kw["env"]["DISPLAY"], ":92")
        self.assertEqual(kw["env"]["NLMACRO_WINDOW_SIZE"], "1600x900")
        fit = self.run.call_args
        self.assertEqual(fit.args[0][-1], "--fit-background")
        self.assertEqual(fit.kwargs["env"], kw["env"])
        self.assertNotIn("fake-only", str(fit))
        self.assertEqual(kw["stdout"], subprocess.DEVNULL)
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.assertEqual(self.popen.call_count, 2)
        self.assertNotIn("kill", sum((a.args[0] for a in self.run.call_args_list), []))

    def test_nightcap_no_server_by_default(self):
        self.w.launch("nightcap", "1920x1080")
        cmd = self.popen.call_args.args[0]
        self.assertEqual(cmd[-1], CLIENTS["nightcap"])
        self.assertFalse(any("roblox://" in arg for arg in cmd))
        self.assertTrue(any("MOCKTAIL_CLIENT" in arg for arg in cmd))
        self.player.poll.return_value = 1
        self.assertFalse(self.w.running())

    def test_nightcap_requires_a_direct_link(self):
        for value in (SHARE, SHARE.replace("share", "share-links")):
            with self.assertRaises(ValueError) as rejected:
                self.w.launch("nightcap", "1600x900", value)
            self.assertIn("privateServerLinkCode", str(rejected.exception))
            self.assertNotIn("LOCAL_TEST_FIXTURE", str(rejected.exception))
        self.popen.assert_not_called()

    def test_retired_client_cannot_be_launched_in_the_background(self):
        for method in (self.w.launch, self.w.open):
            with self.assertRaises(ValueError):
                method("sober", "1280x720")
        self.popen.assert_not_called()

    def test_no_kill_or_second_launch_with_existing_client(self):
        for app_id in CLIENTS.values():
            self.run.return_value.stdout = "other.app\n" + app_id
            with self.assertRaises(RuntimeError):
                self.w.launch("nightcap", "1600x900")
        self.popen.assert_not_called()

    def test_launch_cleans_up_if_game_exits_immediately(self):
        self.player.wait.side_effect = None
        self.player.poll.return_value = 1
        with self.assertRaises(RuntimeError):
            self.w.launch("nightcap", "1600x900")
        self.server.terminate.assert_called_once()
        self.assertFalse(self.w.running() or self.server_file.parent.exists())

    def test_unsupported_client_size_or_service(self):
        for client, size in (("app", "1280x720"), ("nightcap", "1x1"), ("sober", "1280x720"), ("nightcap", "--flag")):
            with self.assertRaises(ValueError):
                self.w.launch(client, size)
        self.which.return_value = None
        with self.assertRaises(RuntimeError):
            self.w.launch("nightcap", "1280x720")
        with self.assertRaises(RuntimeError):
            self.w.open("nightcap", "1280x720")
        self.popen.assert_not_called()

    def test_link_must_stay_a_valid_private_server(self):
        for client in CLIENTS:
            self.assertEqual(private_server.game_uri(DIRECT, client),
                             "roblox://experiences/start?placeId=15532962292&linkCode=fake-only")
        for url in (DIRECT, SHARE, SHARE.replace("share", "share-links")):
            with self.assertRaises(ValueError):
                private_server.game_uri(url, "sober")
        for bad in ("", "roblox://placeId=1", DIRECT.replace("15532962292", "52"),
                    SHARE.replace("roblox.com", "example.org"), SHARE.replace("Server", "Game"), SHARE + "&code=bad"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.w.launch("nightcap", "1280x720", bad)
        self.popen.assert_not_called()


class DisplayTests(unittest.TestCase):
    def test_float_only_the_owned_window_on_hyprland(self):
        windows = ('[{"pid":76,"mapped":true,"class":"org.freedesktop.Xwayland","monitor":0},'
                   '{"pid":88,"mapped":true,"class":"org.freedesktop.Xwayland","monitor":1}]')
        screen = '[{"id":1,"width":1920,"height":1080,"scale":1.5}]'
        process = Mock(pid=88)
        process.poll.return_value = None
        with patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE="demo"), patch("shutil.which", return_value="hyprctl"), \
                patch("subprocess.check_output", side_effect=[windows, screen]), patch("subprocess.run") as dispatch:
            _float_on_hyprland(process, "Auto")
        self.assertEqual(dispatch.call_count, 1)
        for call in dispatch.call_args_list:
            self.assertIn('window="pid:88"', call.args[0][-1])
        self.assertNotIn("resize", dispatch.call_args.args[0][-1])
        self.assertNotIn("center", dispatch.call_args.args[0][-1])

    def test_explicit_size_survives_tiling_and_respects_monitor_scale(self):
        windows = '[{"pid":88,"mapped":true,"class":"org.freedesktop.Xwayland","monitor":1,"size":[1112,1438]}]'
        process = Mock(pid=88)
        process.poll.return_value = None
        for scale, width, height in ((1, 1920, 1080), (1.5, 1280, 720)):
            screen = '[{"id":1,"width":1920,"height":1080,"scale":%s}]' % scale
            with self.subTest(scale=scale), patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE="demo"), \
                    patch("shutil.which", return_value="hyprctl"), \
                    patch("subprocess.check_output", side_effect=[windows, screen]), patch("subprocess.run") as dispatch:
                _float_on_hyprland(process, "1920x1080")
            actions = [call.args[0][-1] for call in dispatch.call_args_list]
            self.assertIn("window.float", actions[0])
            self.assertTrue(any("window.resize" in action and f"x={width}, y={height}" in action for action in actions))
            self.assertTrue(all('window="pid:88"' in action for action in actions))

    def test_no_dispatch_for_other_clients_or_missing_server(self):
        process = Mock(pid=88)
        process.poll.side_effect = [None, 1]
        with patch.dict(os.environ, HYPRLAND_INSTANCE_SIGNATURE="demo"), patch("shutil.which", return_value="hyprctl"), \
                patch("subprocess.check_output", return_value='[{"pid":88,"class":"other","mapped":true}]'), \
                patch("subprocess.run") as dispatch:
            _float_on_hyprland(process, "1280x720")
        dispatch.assert_not_called()

    def test_exact_and_decorated_sizes_keep_game_fully_visible(self):
        for width, height in ((1280,720), (1600,900), (1920,1080), (1278,692), (1024,768), (3440,1440)):
            x, y, w, h = viewport(width, height)
            self.assertEqual(9 * w, 16 * h)
            self.assertGreaterEqual(min(x, y), 0)
            self.assertIn(width - w - x * 2, (0,1))
            self.assertIn(height - h - y * 2, (0,1))
        self.assertEqual(viewport(1278, 692), (31, 4, 1216, 684))
        with self.assertRaises(RuntimeError):
            viewport(638, 370)

    def test_identity_verification_is_mandatory(self):
        d = Mock()
        conn = d.display.socket
        conn.family = socket.AF_UNIX
        conn.getsockopt.return_value = struct.pack("3i", 472, os.getuid(), 1)
        d.has_extension.return_value = True
        _verify(d, "472")
        with self.assertRaises(RuntimeError):
            _verify(d, "509")
        conn.getsockopt.return_value = struct.pack("3i", 472, os.getuid() + 1, 1)
        with self.assertRaises(RuntimeError):
            _verify(d, "472")
        conn.getsockopt.return_value = struct.pack("3i", 472, os.getuid(), 1)
        d.has_extension.return_value = False
        with self.assertRaises(RuntimeError):
            _verify(d, "472")
        conn.family = socket.AF_INET
        d.has_extension.return_value = True
        with self.assertRaises(RuntimeError):
            _verify(d, "472")

    def test_incomplete_settings_never_select_host_input(self):
        for env in ({CLIENT_KEY: "sober"}, {PID_KEY:"5"},
                    {CLIENT_KEY:"nightcap",PID_KEY:"1","DISPLAY":"tcp:12","XAUTHORITY":"/unused"}):
            with patch.dict(os.environ, env, clear=True), patch("linux_desktop.UInput") as device:
                adapter = create_desktop()
                self.assertIsInstance(adapter, NestedDesktop)
                with self.assertRaises(RuntimeError):
                    adapter.arm()
                adapter.close()
                device.assert_not_called()

    def test_driver_must_match_requested_mode(self):
        with patch.object(app.sys, "argv", ["mmacro", "run", "--background-window"]), patch.object(
            app, "run_instance") as runner, patch.object(app, "say"):
            self.assertEqual(app.main(), 1)
            runner.assert_not_called()
        with patch.object(app.sys, "argv", ["mmacro", "run"]), patch.object(
            app.game, "desktop", NestedDesktop()), patch.object(app, "say"):
            self.assertEqual(app.main(), 1)

    def test_nested_move_uses_xtest_and_keeps_coordinates_inside_game(self):
        adapter = NestedDesktop()
        adapter._display = Mock()
        adapter._root = Mock()
        target = Window("0x123", 10, 20, 1280, 720, "nightcap")
        with patch.object(adapter, '_require_active', return_value=target), \
                patch.object(adapter, 'require_foreground', return_value=target), \
                patch('x11_desktop.xtest.fake_input') as send:
            adapter.move(-100, 9999)
            send.assert_called_once_with(adapter._display, 6, root=adapter._root, x=12, y=737)
            adapter._root.warp_pointer.assert_not_called()
            adapter._display.sync.assert_called_once_with()

    def test_arm_preserves_existing_window_size_and_position(self):
        adapter = NestedDesktop()
        adapter._display = Mock()
        adapter._root = Mock()
        adapter._root.get_geometry.return_value = Mock(width=1280, height=900)
        target = Window("0x123", 30, 20, 1000, 750, "nightcap")
        window = Mock()
        with patch.object(adapter, "require_foreground", return_value=target), \
                patch.object(adapter, "_xwindow", return_value=window):
            adapter.arm(target)
        window.configure.assert_not_called()
        self.assertEqual(adapter._bounds, target)
        self.assertTrue(adapter.active)

    def nested_game(self, size="1920x1080", x=320, y=180, width=1714, height=1428):
        with patch.dict(os.environ, NLMACRO_WINDOW_CLIENT="nightcap", NLMACRO_WINDOW_SIZE=size):
            adapter = NestedDesktop()
        adapter._display = Mock()
        adapter._root = root = Mock()
        root.get_geometry.return_value = Mock(width=1920, height=1080)
        window = adapter._display.create_resource_object.return_value
        window.id = 42
        window.query_tree.return_value.parent = root
        window.get_wm_class.return_value = ("mocktail", "io.github.CoderDayton.nightcap")
        window.get_wm_transient_for.return_value = root
        window.get_attributes.return_value = SimpleNamespace(map_state=X.IsViewable, override_redirect=False)
        root.query_tree.return_value.children = [window]
        adapter._display.get_input_focus.return_value.focus = window
        rect = SimpleNamespace(x=x, y=y, width=width, height=height)
        window.get_geometry.return_value = root.translate_coords.return_value = rect
        window.configure.side_effect = lambda **changes: vars(rect).update(changes)
        return adapter, window

    def test_launch_fits_restored_nightcap_before_start_without_input(self):
        adapter, window = self.nested_game()
        attrs = window.get_attributes.return_value
        attrs.map_state = X.IsUnmapped
        with patch("time.sleep", side_effect=lambda _: setattr(attrs, "map_state", X.IsViewable)):
            self.assertTrue(adapter.fit_on_launch())
        window.configure.assert_called_once_with(x=0, y=0, width=1920, height=1080)
        window.set_input_focus.assert_not_called()
        self.assertFalse(adapter.active)
        self.assertIsNone(adapter._bounds)
        self.assertEqual(adapter.foreground(), Window("0x2a", 0, 0, 1920, 1080, "nightcap"))

    def test_arm_recovers_late_restores_and_rechecks_actual_geometry(self):
        for x, y, w, h in ((320, 180, 1714, 1428), (320, 180, 1280, 720), (-50, -30, 1920, 1080)):
            with self.subTest(x=x, y=y, w=w, h=h):
                adapter, window = self.nested_game("1920x1080", x, y, w, h)
                adapter.arm(adapter.foreground())
                self.assertEqual(adapter._bounds, Window("0x2a", 0, 0, 1920, 1080, "nightcap"))
                window.configure(x=-10)
                self.assertIsNone(adapter.foreground())
                with self.assertRaises(NotFocused):
                    adapter.move(100, 100)

    def test_auto_repairs_only_clipping_without_upscaling(self):
        adapter, window = self.nested_game("Auto", -32, 180, 1280, 720)
        adapter.arm()
        self.assertEqual(adapter._bounds, Window("0x2a", 0, 0, 1280, 720, "nightcap"))
        adapter, window = self.nested_game("Auto", 30, 20, 1000, 750)
        adapter.fit_on_launch()
        window.configure.assert_not_called()

    def test_explicit_size_uses_real_display_after_decorations(self):
        adapter, window = self.nested_game()
        adapter._root.get_geometry.return_value = SimpleNamespace(width=1278, height=692)
        adapter.arm()
        self.assertEqual(adapter._bounds, Window("0x2a", 0, 0, 1278, 692, "nightcap"))
        window.configure.assert_called_once()

    def test_fit_does_not_run_on_the_host(self):
        with patch.object(app.sys, "argv", ["mmacro", "--fit-background"]), \
                patch.object(app.game, "desktop", Mock()) as desktop:
            self.assertEqual(app.main(), 1)
            desktop.fit_on_launch.assert_not_called()

    def test_never_resize_dialog_or_start_with_rejected_geometry(self):
        adapter, window = self.nested_game()
        window.get_wm_transient_for.return_value = Mock()
        with self.assertRaises(NotFocused):
            adapter.arm()
        window.configure.assert_not_called()
        adapter, window = self.nested_game()
        window.configure.side_effect = None
        with self.assertRaises(NotFocused):
            adapter.arm()
        self.assertFalse(adapter.active)

    def test_no_input_before_arm_and_no_actions_on_lost_focus(self):
        adapter = NestedDesktop()
        with patch("linux_desktop.UInput") as device, patch("x11_desktop.xtest.fake_input") as xtest:
            for operation in (lambda:adapter.move(1,1), lambda:adapter.click_at(1,1), lambda:adapter.relative(1,1),
                              lambda:adapter.button("left",True), lambda:adapter.scroll(1)):
                with self.assertRaises(NotFocused):
                    operation()
            game = Window("0x1", 0, 0, 1280, 720, "nightcap")
            adapter._display = Mock()
            adapter._root = Mock()
            adapter._root.get_geometry.return_value = game
            with patch.object(adapter, "foreground", return_value=game):
                adapter.arm(game)
            with patch.object(adapter, "foreground", return_value=None), self.assertRaises(NotFocused):
                adapter.button("left",True)
            adapter.close()
            device.assert_not_called()
            xtest.assert_not_called()

    def test_diagnostics_uses_nested_backend_label(self):
        with patch.object(diagnostics.game, "desktop", NestedDesktop()), patch.object(
            diagnostics, "active_window", return_value=None), patch.object(diagnostics, "log_summary", return_value=""):
            text = diagnostics.report()
        self.assertIn("XTEST", text)
        self.assertNotIn("/dev/uinput", text)
