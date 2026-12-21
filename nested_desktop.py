"""XTEST input restricted to the private Xwayland process owned by the launcher."""
import os
import re
import socket
import struct
import time

from Xlib import X, XK, error
from Xlib.ext import xtest

from linux_desktop import KEYS, NotFocused, Window, client_name
from localization import tr
from nested_display import CLIENT_KEY, PID_KEY, SIZE_KEY, SIZES
from xwayland_desktop import XWaylandDesktop


SYMBOLS = {
    " ": "space", "shift": "Shift_L", "ctrl": "Control_L", "esc": "Escape",
    "enter": "Return", "backspace": "BackSpace", "left": "Left", "delete": "Delete",
    "-": "minus", "=": "equal", ".": "period", "/": "slash", "\\": "backslash",
}
BUTTONS = {"left": 1, "middle": 2, "right": 3}


def _visible(target, root):
    return (0 <= target.x <= root.width - target.width
            and 0 <= target.y <= root.height - target.height)


def _verify(connection, pid):
    """Linux reports the actual server process for the connected Unix socket."""
    sock = connection.display.socket
    if sock.family == socket.AF_UNIX:
        peer = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        owner, user, _ = struct.unpack("3i", peer)
        if str(owner) == pid and user == os.getuid() and connection.has_extension("XTEST"):
            return
    raise RuntimeError(tr("Не удалось подтвердить отдельный дисплей. Ввод отключён."))


class NestedDesktop(XWaylandDesktop):
    background = True
    game_window_label = "Sober или Nightcap в фоновом окне NLMacro"

    def __init__(self):
        super().__init__()
        self.client = os.environ.get(CLIENT_KEY)
        self.pid = os.environ.get(PID_KEY)
        self.explicit_size = os.environ.get(SIZE_KEY) in SIZES[1:]
        self.active = False
        self._bounds = None

    def _connect(self):
        if self._display is not None:
            return self._display
        if not (self.client in ("nightcap", "sober") and self.pid and self.pid.isdigit()
                and re.fullmatch(r":[0-9]+", os.environ.get("DISPLAY", "")) and os.environ.get("XAUTHORITY")):
            raise RuntimeError(tr("Не удалось подтвердить отдельный дисплей. Ввод отключён."))
        connection = super()._connect()
        try:
            _verify(connection, self.pid)
        except BaseException:
            super().close()
            raise
        return connection

    def _initial_window(self):
        # A rootful Xwayland display has no window manager. Grant initial
        # focus only to a single full-size game, never to a secondary dialog.
        candidates = []
        for child in self._root.query_tree().children:
            attributes = child.get_attributes()
            if attributes.map_state != X.IsViewable or attributes.override_redirect:
                continue
            geometry = child.get_geometry()
            if geometry.width < 640 or geometry.height < 360:
                continue
            candidates.append(child)
        if len(candidates) != 1:
            return None
        game = candidates[0]
        if client_name({s.casefold() for s in game.get_wm_class() or ()}) != self.client:
            return None
        # Nightcap marks its main window transient for the root. A dialog
        # transient for a different client window must never be resized.
        if game.get_wm_transient_for() not in (None, X.NONE, self._root):
            return None
        return game

    def foreground(self):
        d = self._connect()
        try:
            focus = d.get_input_focus().focus
            # Closing the Nightcap Servers dialog can leave X focus on the
            # display root. Only consider recovering at the start of a run.
            if not self._target and focus in (X.NONE, X.PointerRoot, self._root):
                focus = self._initial_window()
            if not getattr(focus, "id", None):
                return None
            window = focus
            for _ in range(8):
                parent = window.query_tree().parent
                if parent == self._root:
                    break
                window = parent
            else:
                return None
            address = hex(window.id)
            if self._target and self._target != address:
                return None
            if window.get_attributes().map_state != X.IsViewable:
                return None
            if client_name({s.casefold() for s in window.get_wm_class() or ()}) != self.client:
                return None
            size = window.get_geometry()
            position = self._root.translate_coords(window, 0, 0)
            if size.width < 640 or size.height < 360:
                return None
            result = Window(address, position.x, position.y, size.width, size.height, self.client)
            if self._bounds:
                if result != self._bounds or not _visible(result, self._root.get_geometry()):
                    return None
            return result
        except (error.BadWindow, error.BadDrawable, AttributeError):
            return None

    def _fit(self, target, window):
        # Xwayland's -geometry sizes the root, not the client. Nightcap may
        # restore a saved desktop rectangle even on a brand new X display.
        root = self._root.get_geometry()
        width, height = root.width, root.height
        if width < 640 or height < 360:
            raise NotFocused(tr("Фоновое окно слишком мало для игры."))
        if not self.explicit_size:
            if _visible(target, root):
                return target
            width, height = min(width, target.width), min(height, target.height)
        fitted = Window(target.address, 0, 0, width, height, target.client)
        if target != fitted:
            if self._initial_window() != window:
                raise NotFocused(tr("Игровое окно потеряло фокус"))
            window.configure(x=0, y=0, width=width, height=height)
            self._display.sync()
            self._cached_until = 0.0
            if self.foreground() != fitted:
                raise NotFocused(tr("Фоновое окно изменило размер. Запусти макрос ещё раз."))
        return fitted

    def fit_on_launch(self):
        """Wait for the game to map, without taking focus or enabling input."""
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            target = self.foreground()
            if target:
                try:
                    self._fit(target, self._xwindow(target.address))
                    return True
                except (NotFocused, error.BadWindow, error.BadDrawable):
                    pass  # The client may still be replacing its startup window.
            time.sleep(.1)
        return False

    def arm(self, expected=None):
        target = self.require_foreground()
        if expected and (target.address, target.client) != (expected.address, expected.client):
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        window = self._xwindow(target.address)
        target = self._fit(target, window)
        if self._display.get_input_focus().focus in (X.NONE, X.PointerRoot, self._root):
            if self._initial_window() != window:
                raise NotFocused(tr("Игровое окно потеряло фокус"))
            window.set_input_focus(X.RevertToParent, X.CurrentTime)
        self._display.sync()
        self._cached_until = 0.0
        self._target = target.address
        self._bounds = target
        if self.require_foreground() != self._bounds:
            raise NotFocused(tr("Фоновое окно изменило размер. Запусти макрос ещё раз."))
        self.active = True

    def _require_active(self):
        if not self.active:
            raise NotFocused(tr("Устройство ввода ещё не запущено"))
        return self.require_foreground()

    def move(self, x, y):
        target = self._require_active()
        x = max(target.x + 2, min(int(x), target.x + target.width - 3))
        y = max(target.y + 2, min(int(y), target.y + target.height - 3))
        # Rootful Xwayland can clear the pointer's child after WarpPointer.
        # XTEST motion preserves hit testing inside the private display.
        xtest.fake_input(self._display, X.MotionNotify, root=self._root, x=x, y=y)
        self._display.sync()

    def click_at(self, x, y):
        self._require_active()
        return super().click_at(x, y)

    def _send(self, press, code, pressed):
        if pressed:
            self._require_active()
        elif (press, code) not in self.held:
            return
        release = X.KeyRelease if press == X.KeyPress else X.ButtonRelease
        xtest.fake_input(self._display, press if pressed else release, detail=code)
        if pressed:
            self.held.add((press, code))
        else:
            self.held.discard((press, code))
        self._display.sync()

    def text_key(self, character):
        # The private X server resolves symbols via keysym_to_keycode itself.
        return character

    def key(self, key, pressed):
        if key not in KEYS:
            raise KeyError(key)
        if not pressed and not self.active:
            return
        code = self._connect().keysym_to_keycode(XK.string_to_keysym(SYMBOLS.get(key, key)))
        if not code:
            raise RuntimeError(tr("В фоновом окне нет нужной клавиши."))
        self._send(X.KeyPress, code, pressed)

    def _pointer(self):
        target = self._require_active()
        pointer = self._root.query_pointer()
        if getattr(pointer.child, "id", None) != int(target.address, 16):
            raise NotFocused(tr("Указатель вышел за границы игрового окна"))

    def button(self, name, pressed):
        if pressed:
            self._pointer()
        self._send(X.ButtonPress, BUTTONS[name], pressed)

    def relative(self, dx, dy):
        self._require_active()
        xtest.fake_input(self._display, X.MotionNotify, detail=1, x=int(dx), y=int(dy))
        self._display.sync()

    def scroll(self, steps):
        self._pointer()
        for _ in range(abs(steps)):
            code = 4 if steps > 0 else 5
            self._send(X.ButtonPress, code, True)
            self._send(X.ButtonPress, code, False)

    def close(self):
        try:
            for press, code in tuple(self.held):
                self._send(press, code, False)
        except (OSError, error.ConnectionClosedError):
            pass
        finally:
            self.active = False
            self._bounds = None
            self.held.clear()
            try:
                super().close()
            except (OSError, error.ConnectionClosedError):
                self._display = self._root = self._active_atom = None
