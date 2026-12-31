"""XTEST input restricted to the private Xwayland or Xephyr process owned by the launcher."""
import os
import re
import socket
import struct
import time

from Xlib import X, error

from linux_desktop import NotFocused, Window, client_name
from localization import tr
from nested_display import CLIENT_KEY, PID_KEY, SIZE_KEY, SIZES
from x11_desktop import X11Desktop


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


class NestedDesktop(X11Desktop):
    background = True
    game_window_label = "Nightcap в фоновом окне NLMacro"

    def __init__(self):
        super().__init__()
        self.client = os.environ.get(CLIENT_KEY)
        self.pid = os.environ.get(PID_KEY)
        self.explicit_size = os.environ.get(SIZE_KEY) in SIZES[1:]

    def _connect(self):
        if self._display is not None:
            return self._display
        if not (self.client == "nightcap" and self.pid and self.pid.isdigit()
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
