"""Sober XWayland window capture and pointer positioning under KDE Plasma and labwc."""
import time

import numpy as np
from PIL import Image
from Xlib import X, Xatom, display, error
from Xlib.ext import xtest

from linux_desktop import Desktop, NotFocused, SOFTWARE_IDS, Window
from localization import tr


class XWaylandDesktop(Desktop):
    commands = ()
    game_window_label = "Sober или Nightcap в XWayland. Используй кнопки запуска NLMacro."

    def __init__(self):
        super().__init__()
        self._display = None
        self._root = None
        self._active_atom = None

    def _connect(self):
        if self._display is None:
            try:
                self._display = display.Display()
                self._root = self._display.screen().root
                self._active_atom = self._display.intern_atom("_NET_ACTIVE_WINDOW")
            except (error.DisplayError, OSError) as exc:
                raise RuntimeError(tr("Нет доступа к XWayland. Запусти NLMacro из графического сеанса.")) from exc
        return self._display

    def _xwindow(self, address):
        return self._connect().create_resource_object("window", int(address, 16))

    def foreground(self):
        self._connect()
        active = self._root.get_full_property(self._active_atom, Xatom.WINDOW)
        if active is None or not len(active.value) or not active.value[0]:
            return None
        address = hex(int(active.value[0]))
        if self._target is not None and address != self._target:
            return None
        window = self._xwindow(address)
        try:
            names = {name.casefold() for name in window.get_wm_class() or ()}
            if not SOFTWARE_IDS.intersection(names) or window.get_attributes().map_state != X.IsViewable:
                return None
            geometry = window.get_geometry()
            position = self._root.translate_coords(window, 0, 0)
        except (error.BadWindow, error.BadDrawable, AttributeError):
            return None
        if min(geometry.width, geometry.height) <= 3:
            return None
        return Window(address, position.x, position.y, geometry.width, geometry.height)

    def cursor(self):
        self._connect()
        pointer = self._root.query_pointer()
        return pointer.root_x, pointer.root_y

    def move(self, x, y):
        window = self.require_foreground()
        x = max(window.x + 2, min(int(x), window.x + window.width - 3))
        y = max(window.y + 2, min(int(y), window.y + window.height - 3))
        self._root.warp_pointer(x, y)
        self._display.sync()

    def move_for_click(self, x, y):
        self.move(x, y)

    def click_at(self, x, y):
        """Send the click through the same XWayland pointer used for positioning."""
        window = self.require_foreground()
        pointer = self._root.query_pointer()
        if (not self._display.has_extension("XTEST")
                or getattr(pointer.child, "id", None) != int(window.address, 16)
                or (pointer.root_x, pointer.root_y) != (x, y)):
            return False
        xtest.fake_input(self._display, X.MotionNotify, root=self._root, x=x, y=y)
        xtest.fake_input(self._display, X.ButtonPress, detail=1)
        try:
            self._display.sync()
            time.sleep(0.14)
        finally:
            xtest.fake_input(self._display, X.ButtonRelease, detail=1)
            self._display.sync()
        return True

    def button(self, name, pressed):
        if pressed:
            window = self.require_foreground()
            pointer = self._root.query_pointer()
            if getattr(pointer.child, "id", None) != int(window.address, 16):
                # A decoration frame can wrap the actual client in XWayland.
                hover = self._xwindow(window.address).query_pointer()
                if not (0 <= hover.win_x < window.width and 0 <= hover.win_y < window.height):
                    raise NotFocused(tr("Указатель вышел за границы окна Sober"))
        return super().button(name, pressed)

    def grab(self, box):
        left, top, right, bottom = map(int, box)
        width, height = max(1, right - left), max(1, bottom - top)
        window = self.window()
        if window is None:
            raise NotFocused(tr("Окно Sober должно быть на переднем плане"))
        x, y = max(left, window.x), max(top, window.y)
        r, b = min(right, window.x + window.width), min(bottom, window.y + window.height)
        if r <= x or b <= y:
            return np.zeros((height, width, 3), np.uint8)
        try:
            image = self._xwindow(window.address).get_image(
                x - window.x, y - window.y, r - x, b - y, X.ZPixmap, 0xFFFFFF)
        except (error.BadDrawable, error.BadMatch, error.BadWindow) as exc:
            self._cached_until = time.monotonic()
            raise NotFocused(tr("Окно Sober исчезло или изменило размер во время захвата")) from exc
        if image is None or len(image.data) != (r - x) * (b - y) * 4:
            raise RuntimeError(tr("XWayland вернул неожиданный формат изображения Sober"))
        rgb = np.asarray(Image.frombytes("RGB", (r - x, b - y), image.data, "raw", "BGRX"))
        if (x, y, r, b) == (left, top, right, bottom):
            return rgb
        padded = np.zeros((height, width, 3), np.uint8)
        padded[y - top:b - top, x - left:r - left] = rgb
        return padded

    def close(self):
        try:
            super().close()
        finally:
            if self._display is not None:
                self._display.close()
                self._display = self._root = self._active_atom = None
