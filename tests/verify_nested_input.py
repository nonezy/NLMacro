"""Private Wayland session only. Confirm that game keys never cross the Xwayland boundary."""
import os
from pathlib import Path
import time
from unittest.mock import patch

from Xlib import X, display, error
from linux_desktop import KEYS, NotFocused, Window
from nested_display import GameWindow, PID_KEY
from nested_desktop import NestedDesktop


def game_window(d, client="io.github.CoderDayton.nightcap", width=1280, height=720, *, managed=False):
    screen = d.screen()
    masks = X.KeyPressMask | X.KeyReleaseMask | X.PointerMotionMask | X.ButtonPressMask | X.ButtonReleaseMask
    win = screen.root.create_window(0, 0, width, height, 0, screen.root_depth, X.InputOutput,
                                    X.CopyFromParent, background_pixel=0x203040, event_mask=masks)
    win.set_wm_class(client, client)
    win.map()
    d.sync()
    # A window can be viewable for an instant before Openbox unmaps it
    # to install its frame. Focusing it then generates X11 BadMatch.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if (not managed or win.query_tree().parent != screen.root) and win.get_attributes().map_state == X.IsViewable:
            break
        time.sleep(.02)
    else:
        raise RuntimeError(f"Test window {client} did not become viewable")
    win.set_input_focus(X.RevertToParent, X.CurrentTime)
    d.sync()
    return win


def drain(d):
    result = []
    while d.pending_events():
        event = d.next_event()
        if event.type in (X.KeyPress, X.KeyRelease, X.ButtonPress, X.ButtonRelease, X.MotionNotify):
            result.append((event.type, event.detail, event.root_x, event.root_y))
    return result


def rejected(function):
    try:
        function()
    except (RuntimeError, error.DisplayConnectionError):
        return
    raise AssertionError("Expected refusal")


def check():
    assert os.environ.get("NLMACRO_NESTED_TEST") == "1"
    host_env = os.environ.copy()
    host = display.Display()
    env = None
    private = GameWindow()
    d = None
    try:
        env = private.open("nightcap", "1280x720")
        assert "WAYLAND_DISPLAY" not in env
        assert env["DISPLAY"] != host_env["DISPLAY"]
        with patch.dict(os.environ, env, clear=True), patch("linux_desktop.UInput", side_effect=AssertionError):
            with patch.dict(os.environ, XAUTHORITY="/dev/null"):
                rejected(lambda: display.Display())
            with patch.dict(os.environ, {PID_KEY: str(os.getpid())}):
                rejected(NestedDesktop().foreground)
            d = display.Display()
            window = game_window(d)
            game = NestedDesktop()
            w = game.require_foreground()
            assert w == Window(hex(window.id), 0, 0, 1280, 720, "nightcap"), w
            assert list(game.grab((0, 0, 2, 2))[0, 0]) == [0x20, 0x30, 0x40]
            assert game.grab((-1, -1, 1, 1))[0, 0].sum() == 0
            rejected(lambda: game.key("w", True))
            rejected(lambda: game.arm(Window("0xdead", 0, 0, 1, 1, "nightcap")))
            # A saved desktop rectangle can extend past both display edges.
            window.configure(x=320, y=180, width=1714, height=1428)
            d.sync()
            assert game.fit_on_launch() and not game.active
            assert game.require_foreground() == w
            assert list(game.grab((1279, 719, 1280, 720))[0, 0]) == [0x20, 0x30, 0x40]
            game.arm(w)
            assert game.device is None
            hostwin = game_window(host, "Editor", 900, 600)
            time.sleep(.35)
            hostwin.set_input_focus(X.RevertToParent, X.CurrentTime)
            host.sync()
            pointer = host.screen().root.query_pointer()
            hostfocus = host.get_input_focus().focus
            assert hostfocus == hostwin, hostfocus
            drain(host)
            drain(d)
            game.move(220, 280)
            assert game.cursor() == (220, 280)
            game.relative(-18, 19)
            assert game.cursor() == (202, 299), game.cursor()
            assert not game.click_at(220, 280)
            assert game.click_at(202, 299)
            game.scroll(1)
            game.scroll(-1)
            for button in ("left", "right", "middle"):
                game.button(button, True)
                game.button(button, False)
            for key in KEYS:
                game.key(key, True)
                game.key(key, False)
            assert not game.held
            d.sync()
            events = drain(d)
            assert sum(t == X.KeyPress for t, *_ in events) == len(KEYS), events[:20]
            assert sum(t == X.KeyRelease for t, *_ in events) == len(KEYS)
            assert [b for t,b,*_ in events if t==X.ButtonPress] == [1,4,5,1,3,2]
            game.key("w", True)
            game.button("left", True)
            bad = game_window(d, "Other")
            rejected(lambda: game.key("w", True))
            rejected(lambda: game.move(33, 2))
            rejected(lambda: game.scroll(1))
            rejected(lambda: game.button("left", True))
            rejected(lambda: game.click_at(202, 299))
            game.close()
            assert not game.held
            d.sync()
            events = drain(d)
            assert any(t==X.KeyRelease for t,*_ in events)
            assert any(t==X.ButtonRelease for t,*_ in events)
            # Nightcap leaves focus on the root when the server picker closes.
            root = d.screen().root
            root.set_input_focus(X.RevertToParent, X.CurrentTime)
            d.sync()
            rejected(game.arm)
            bad.destroy()
            d.sync()
            assert game.require_foreground().address == hex(window.id)
            assert d.get_input_focus().focus == root
            game.arm()
            assert d.get_input_focus().focus == window
            root.set_input_focus(X.RevertToParent, X.CurrentTime)
            d.sync()
            rejected(lambda: game.key("w", True))
            assert d.get_input_focus().focus == root
            game.close()
            game.arm()
            window.configure(width=705, height=435)
            d.sync()
            assert game.foreground() is None
            rejected(lambda: game.key("w", True))
            game.close()
            host.sync()
            assert not drain(host)
            current = host.screen().root.query_pointer()
            assert (pointer.root_x, pointer.root_y) == (current.root_x, current.root_y)
            assert hostfocus == host.get_input_focus().focus
            print("Isolated",len(KEYS),"keys, pointer, scroll, 3 buttons, capture, wrong PID, focus loss and cleanup passed.")
    finally:
        if d:
            d.close()
        host.close()
        private.close()
        if env:
            assert not Path(env["XAUTHORITY"]).parent.exists()


if __name__ == "__main__":
    check()
