"""Optional Sway smoke test. Requires sway, Xwayland and the normal application dependencies.

Run with tests/verify_wm.sh tests/verify_sway_session.py. Uses only synthetic Xlib windows
inside a disposable headless Wayland session with no host input devices.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from Xlib import X, display

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def wait_for(check, reason):
    until = time.monotonic() + 6
    while time.monotonic() < until:
        result = check()
        if result:
            return result
        time.sleep(0.05)
    raise RuntimeError(reason)


@contextmanager
def sway():
    with tempfile.TemporaryDirectory(prefix="nlm-sway-") as home:
        root = Path(home)
        config = root / "config"
        config.write_text('xwayland force\noutput * mode 1600x900\n'
                          'exec printenv DISPLAY WAYLAND_DISPLAY SWAYSOCK > "$HOME/session"\n')
        (root / ".Xauthority").touch(mode=0o600)
        env = dict(PATH=os.environ["PATH"], HOME=home, XDG_RUNTIME_DIR=home,
                   XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="sway",
                   WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1")
        if "LD_LIBRARY_PATH" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        with subprocess.Popen(["sway", "-c", str(config)], cwd=home, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as proc:
            try:
                session = root / "session"
                wait_for(lambda: session.is_file() and len(session.read_text().splitlines()) == 3,
                         "Headless Sway did not report its own displays")
                x11, wayland, ipc = session.read_text().splitlines()
                if (proc.poll() is not None or not re.fullmatch(r":[0-9]+", x11)
                        or x11 == os.environ.get("DISPLAY", "").split(".")[0]
                        or not re.fullmatch(r"wayland-[0-9]+", wayland)
                        or not (root / wayland).is_socket() or Path(ipc).parent != root
                        or not Path(ipc).is_socket()):
                    raise RuntimeError("Could not verify an isolated Sway session")
                env.update(DISPLAY=x11, WAYLAND_DISPLAY=wayland, SWAYSOCK=ipc)
                with patch.dict(os.environ, env, clear=True):
                    yield
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()


@contextmanager
def check_window(*, nested, label="Sway"):
    from linux_desktop import create_desktop
    from nested_desktop import NestedDesktop
    from x11_desktop import X11Desktop

    backend = create_desktop()
    assert type(backend) is (NestedDesktop if nested else X11Desktop)
    connection = display.Display()
    try:
        root = connection.screen().root
        events = X.ButtonPressMask | X.ButtonReleaseMask | X.KeyPressMask | X.KeyReleaseMask
        window = root.create_window(0, 0, 800, 450, 0, X.CopyFromParent,
                                    background_pixel=0x235BAC, event_mask=events)
        window.set_wm_class("mocktail", "io.github.CoderDayton.nightcap")
        window.set_wm_name("NLMacro fixture")
        window.map()
        connection.sync()
        game = wait_for(backend.foreground, "Nightcap fixture not focused")
        assert game.address == hex(window.id) and game.client == "nightcap"
        geom = window.get_geometry()
        assert (game.width, game.height) == (geom.width, geom.height)
        window.clear_area()
        connection.sync()
        x, y = game.x + 10, game.y + 10
        image = backend.grab((x, y, x + 20, y + 20))
        assert image.shape == (20, 20, 3) and (image == (35, 91, 172)).all()
        assert os.path.ismount("/tmp") and not Path("/dev/uinput").exists()
        backend.arm(game)
        backend.move_for_click(x, y)
        assert backend.click_at(x, y), (game, backend.cursor())
        backend.key("w", True)
        backend.key("w", False)
        connection.sync()
        events = [connection.next_event().type for _ in range(connection.pending_events())]
        assert [e for e in events if e in (X.ButtonPress, X.ButtonRelease)] == [X.ButtonPress, X.ButtonRelease], events
        assert [e for e in events if e in (X.KeyPress, X.KeyRelease)] == [X.KeyPress, X.KeyRelease], events
        yield backend
        window.unmap()
        connection.sync()
        wait_for(lambda: backend.foreground() is None, "Unmapped window kept focus")
        print(f"{label} · {'nested' if nested else 'host'} · {game.width}×{game.height} · capture, XTEST and focus OK")
    finally:
        backend.close()
        connection.close()


def check_pair(label):
    from linux_desktop import NotFocused
    from nested_display import GameWindow

    with check_window(nested=False, label=label) as foreground:
        host = GameWindow()
        try:
            with patch.dict(os.environ, host.open("nightcap", "1280x720"), clear=True):
                with check_window(nested=True, label=label):
                    wait_for(lambda: foreground.foreground() is None,
                             f"{label} did not withdraw focus from the X11 client")
                    try:
                        foreground.key("w", True)
                    except NotFocused:
                        pass
                    else:
                        raise AssertionError("Input accepted while the game was inactive")
        finally:
            host.close()
        wait_for(foreground.foreground, f"{label} did not restore X11 focus")


if __name__ == "__main__":
    from wm_isolation import require_isolated_session
    require_isolated_session()
    with sway():
        from desktop_environment import backend_name, detect_desktop
        assert detect_desktop() == "sway" and backend_name() == "XWayland"
        check_pair("Sway")
