"""XTEST input on an X11 server. Only a verified nested server may set focus."""
from Xlib import X, XK
from Xlib.ext import xtest

from linux_desktop import KEYS, NotFocused
from localization import tr
from xwayland_desktop import XWaylandDesktop


SYMBOLS = {
    " ": "space", "shift": "Shift_L", "ctrl": "Control_L", "esc": "Escape",
    "enter": "Return", "backspace": "BackSpace", "left": "Left", "delete": "Delete",
    "-": "minus", "=": "equal", ".": "period", "/": "slash", "\\": "backslash",
}
BUTTONS = {"left": 1, "middle": 2, "right": 3}


class X11Desktop(XWaylandDesktop):
    def __init__(self):
        super().__init__()
        self.held = self._xtest_held  # X11 uses XTEST for every key and button.
        self.active = False
        self._bounds = None

    def arm(self, expected=None):
        target = self.require_foreground()
        if expected and (target.address, target.client) != (expected.address, expected.client):
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        if not self._connect().has_extension("XTEST"):
            raise RuntimeError(tr("Для точных кликов через X11 или XWayland нужно расширение XTEST."))
        self._target = target.address
        self._cached_until = 0.0
        self.active = True

    def _require_active(self):
        if not self.active:
            raise NotFocused(tr("Устройство ввода ещё не запущено"))
        return self.require_foreground()

    def move(self, x, y):
        target = self._require_active()
        x = max(target.x + 2, min(int(x), target.x + target.width - 3))
        y = max(target.y + 2, min(int(y), target.y + target.height - 3))
        previous = None if getattr(self, "background", False) else self.cursor()
        # Rootful Xwayland can clear the pointer's child after WarpPointer.
        # XTEST motion preserves hit testing inside the private display.
        xtest.fake_input(self._display, X.MotionNotify, root=self._root, x=x, y=y)
        self._display.sync()
        # Older rootless Xwayland on Sway can silently ignore XTEST motion.
        # Only retry a completely stationary pointer, never fight other motion.
        if (previous is not None and previous != (x, y) and self.cursor() == previous
                and self._require_active() == target):
            self._root.warp_pointer(x, y)
            self._display.sync()

    def click_at(self, x, y):
        self._require_active()
        return super().click_at(x, y)

    def _send(self, press, code, pressed):
        if pressed:
            self._require_active()
        self._xtest(press, code, pressed)

    def text_key(self, character):
        # The X server resolves symbols via keysym_to_keycode itself.
        return character

    def key(self, key, pressed):
        if key not in KEYS:
            raise KeyError(key)
        if not pressed and not self.active:
            return
        code = self._connect().keysym_to_keycode(XK.string_to_keysym(SYMBOLS.get(key, key)))
        if not code:
            raise RuntimeError(tr("На этом дисплее нет нужной клавиши."))
        self._send(X.KeyPress, code, pressed)

    def _pointer(self):
        target = self._require_active()
        if not self._pointer_over(target):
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
        self.active = False
        self._bounds = None
        super().close()
