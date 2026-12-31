"""Optional Xvfb integration test with real Openbox, i3, and Xephyr.

Run with tests/verify_wm.sh tests/verify_x11_session.py. Add --extra for
Xfce, MATE, and Cinnamon window managers. All windows and XTEST events
stay on authenticated, temporary test displays. No live game or uinput.
"""
import argparse
from contextlib import contextmanager, closing, ExitStack
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from Xlib import X, Xatom, display

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop_environment import backend_name, detect_desktop
from linux_desktop import create_desktop
from nested_desktop import _verify
from nested_display import _authority, _display_start, _finish, _number
import verify_nested_input as fixture


@contextmanager
def xvfb():
    with tempfile.TemporaryDirectory(prefix="nlm-x11-") as home:
        root = Path(home)
        env = dict(PATH=os.environ["PATH"], HOME=home, XDG_RUNTIME_DIR=home, XDG_SESSION_TYPE="x11")
        if "LD_LIBRARY_PATH" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        cookie = secrets.token_bytes(16)
        auth = root / "auth"
        auth.write_bytes(_authority(cookie))
        auth.chmod(0o600)
        server = None
        reader, writer = os.pipe()
        try:
            try:
                server = subprocess.Popen(
                    ["Xvfb", _display_start(), "-displayfd", str(writer), "-screen", "0", "1600x900x24",
                     "-auth", str(auth), "-nolisten", "tcp", "-noreset"],
                    pass_fds=(writer,), env=env, cwd=home, stdin=subprocess.DEVNULL)
            finally:
                os.close(writer)
            number = _number(reader)
            address = ":" + number.decode("ascii")
            if server.poll() is not None or address == os.environ.get("DISPLAY", "").split(".")[0]:
                raise RuntimeError("Missing or non-isolated test display")
            client = root / "client"
            client.write_bytes(_authority(cookie, number))
            client.chmod(0o600)
            env.update(DISPLAY=address, XAUTHORITY=str(client))
            with patch.dict(os.environ, env, clear=True), patch("linux_desktop.UInput", side_effect=AssertionError):
                with patch.dict(os.environ, XAUTHORITY="/dev/null"):
                    fixture.rejected(display.Display)
                with closing(display.Display()) as conn:
                    _verify(conn, str(server.pid))
                    yield conn, str(server.pid)
        finally:
            os.close(reader)
            _finish(server)


def wait_for(predicate, failure):
    until = time.monotonic() + 5
    while time.monotonic() < until:
        result = predicate()
        if result:
            return result
        time.sleep(0.03)
    raise RuntimeError(failure)


DESKTOP_WMS = {
    "xfwm4": ("xfce", "--compositor=off"),
    "marco": ("mate", "--sm-disable", "--no-composite"),
    "muffin": ("cinnamon", "--x11", "--sm-disable"),
}


def manager_command(wm, stack):
    home = Path.home()
    config = home / "config"
    binary = shutil.which(wm)
    if not binary:
        raise RuntimeError(f"Missing test window manager: {wm}")
    prefix = Path(binary).resolve().parents[1]
    os.environ["XDG_DATA_DIRS"] = f"{prefix}/share:/usr/share"
    if wm == "openbox":
        config.write_text("<openbox_config><theme><name>Clearlooks</name></theme></openbox_config>")
        return ["openbox", "--config-file", str(config)]
    if wm == "i3":
        config.write_text("# i3 config file (v4)\nfont pango:monospace 10\nfocus_follows_mouse no\n")
        return ["i3", "-c", str(config)]
    os.environ.update(GSETTINGS_BACKEND="memory", GIO_USE_VFS="local", LIBGL_ALWAYS_SOFTWARE="1", NO_AT_BRIDGE="1")
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                           stdout=subprocess.PIPE, text=True)
    stack.callback(_finish, bus)
    with bus.stdout:
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
    if wm == "marco" and (prefix / "share/themes/Atlanta").is_dir():
        # Marco's own package includes Atlanta but the default Menta theme is optional.
        (home / ".themes").mkdir()
        (home / ".themes/Menta").symlink_to(prefix / "share/themes/Atlanta", target_is_directory=True)
    return [wm, *DESKTOP_WMS[wm][1:]]


def test_manager(wm, profile=None):
    with xvfb() as (conn, pid), ExitStack() as stack:
        os.environ["XDG_CURRENT_DESKTOP"] = profile or wm
        expected = profile.casefold() if profile else DESKTOP_WMS.get(wm, (wm,))[0]
        assert detect_desktop() == expected and backend_name() == "X11"
        args = manager_command(wm, stack)
        manager = subprocess.Popen(args, cwd=Path.home(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        try:
            root = conn.screen().root
            check = conn.intern_atom("_NET_SUPPORTING_WM_CHECK")
            wait_for(lambda: root.get_full_property(check, Xatom.WINDOW), f"{wm} did not start")
            if wm == "openbox":
                # The support window exists before theme loading and initial mapping.
                # A fixed delay races startup on machines with cold font caches.
                clients = conn.intern_atom("_NET_CLIENT_LIST")
                wait_for(lambda: root.get_full_property(clients, Xatom.WINDOW) is not None,
                         "Openbox did not publish its client list")
            window = fixture.game_window(conn, width=800, height=450, managed=True)
            with closing(create_desktop()) as game:
                _verify(game._connect(), pid)
                target = wait_for(game.foreground, f"{wm} did not focus the game")
                assert target.address == hex(window.id) and target.client == "nightcap"
                geometry = window.get_geometry()
                position = root.translate_coords(window, 0, 0)
                assert (geometry.width, geometry.height) == (target.width, target.height)
                assert (position.x, position.y) == (target.x, target.y)
                assert window.query_tree().parent != root
                x, y = target.x + 80, target.y + 60
                window.clear_area()
                conn.sync()
                image = game.grab((x, y, x + 20, y + 20))
                assert image.shape == (20, 20, 3) and (image == (32, 48, 64)).all()
                fixture.drain(conn)
                game.arm(target)
                game.move(x, y)
                assert game.cursor() == (x, y)
                assert game.click_at(x, y)
                game.key("w", True)
                game.key("w", False)
                game.scroll(1)
                # Xfwm4 replays the wheel event on its own X connection.
                # A round trip on the test connection need not include it.
                events = []

                def delivered():
                    conn.sync()
                    events.extend((kind, key) for kind, key, *_ in fixture.drain(conn) if kind != X.MotionNotify)
                    return len(events) >= 6

                wait_for(delivered, f"{wm} did not deliver the click, key and wheel events")
                keys = [kind for kind, _ in events if kind in (X.KeyPress, X.KeyRelease)]
                buttons = [(kind, code) for kind, code in events if kind in (X.ButtonPress, X.ButtonRelease)]
                assert keys == [X.KeyPress, X.KeyRelease], events
                assert buttons == [(X.ButtonPress, 1), (X.ButtonRelease, 1),
                                   (X.ButtonPress, 4), (X.ButtonRelease, 4)], events
                other = fixture.game_window(conn, "Editor", 640, 360, managed=True)
                wait_for(lambda: game.foreground() is None, "lost focus was not detected")
                assert conn.get_input_focus().focus == other
                fixture.drain(conn)
                fixture.rejected(lambda: game.key("w", True))
                fixture.rejected(lambda: game.click_at(x, y))
                conn.sync()
                assert not any(t in (X.KeyPress, X.ButtonPress) for t, *_ in fixture.drain(conn))
                label = f"{profile} profile on {wm}" if profile else wm
                print(f"{label} · {target.width}×{target.height} · capture, focus, XTEST and input stop OK")
        finally:
            _finish(manager)


if __name__ == "__main__":
    from wm_isolation import require_isolated_session
    require_isolated_session()
    parser = argparse.ArgumentParser()
    parser.add_argument("--extra", action="store_true", help="also test Xfwm4, Marco and Muffin")
    args = parser.parse_args()
    with xvfb():
        os.environ["NLMACRO_NESTED_TEST"] = "1"
        fixture.check()
    for manager in ("openbox", "i3"):
        test_manager(manager)
    if args.extra:
        test_manager("openbox", "LXQt")
        for manager in DESKTOP_WMS:
            test_manager(manager)
