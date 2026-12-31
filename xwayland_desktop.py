"""Game window capture and pointer positioning on X11 and XWayland."""
import time

import numpy as np
from PIL import Image
from Xlib import X, Xatom, display, error
from Xlib.ext import xtest

from linux_desktop import Desktop, NotFocused, Window, client_name
from localization import tr


class XWaylandDesktop(Desktop):
    commands = ()
    game_window_label = "Nightcap через X11 или XWayland. Используй кнопки запуска NLMacro."

    def __init__(self):
        super().__init__()
        self._xtest_held = set()
        self._display = None
        self._root = None
        self._active_atom = None

    def _connect(self):
        if self._display is None:
            try:
                connection = display.Display()
                root = connection.screen().root
                active_atom = connection.intern_atom("_NET_ACTIVE_WINDOW")
            except (error.DisplayError, error.ConnectionClosedError, OSError) as exc:
                raise RuntimeError(tr("Нет доступа к X11 или XWayland. Запусти NLMacro из графического сеанса.")) from exc
            self._display, self._root, self._active_atom = connection, root, active_atom
        return self._display

    def _xwindow(self, address):
        return self._connect().create_resource_object("window", int(address, 16))

    def foreground(self):
        self._connect()
        try:
            # A minimal WM may not publish EWMH. A published None, on the
            # other hand, explicitly means there is no active X client.
            active = self._root.get_full_property(self._active_atom, Xatom.WINDOW)
            if active is not None:
                # Xfwm4 may append a zero word to the 32-bit client XID.
                ids = active.value
                if not (len(ids) == 1 or (len(ids) == 2 and ids[1] == 0)) or not ids[0]:
                    return None
            window = self._display.get_input_focus().focus
            for _ in range(16):
                if window in (X.NONE, X.PointerRoot, self._root):
                    return None
                names = window.get_wm_class()
                if names:
                    break
                window = window.query_tree().parent
            else:
                return None
            if active is not None and window.id != active.value[0]:
                return None
            address = hex(window.id)
            if self._target is not None and address != self._target:
                return None
            client = client_name({name.casefold() for name in names})
            if not client or window.get_wm_transient_for() not in (None, X.NONE, self._root):
                return None
            attrs = window.get_attributes()
            if attrs.map_state != X.IsViewable or attrs.override_redirect:
                return None
            geometry = window.get_geometry()
            position = self._root.translate_coords(window, 0, 0)
        except (error.BadWindow, error.BadDrawable, error.BadMatch, AttributeError):
            return None
        if min(geometry.width, geometry.height) <= 3:
            return None
        return Window(address, position.x, position.y, geometry.width, geometry.height, client)

    def arm(self, expected=None):
        if not self._connect().has_extension("XTEST"):
            raise RuntimeError(tr("Для точных кликов через X11 или XWayland нужно расширение XTEST."))
        super().arm(expected)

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

    def point_on_screen(self, x, y):
        self._connect()
        try:
            root = self._root.get_geometry()
        except (error.BadWindow, error.BadDrawable, error.BadMatch, error.ConnectionClosedError) as exc:
            raise NotFocused(tr("Игровое окно исчезло или изменило размер во время захвата")) from exc
        return 0 <= x < root.width and 0 <= y < root.height

    def move_for_click(self, x, y):
        self.move(x, y)

    def _pointer_over(self, window, point=None):
        # A reparenting WM puts one or more frames between the root and the
        # client. Follow the actual hit-test path, including any occlusion.
        node = self._root
        target = int(window.address, 16)
        try:
            for _ in range(16):
                pointer = node.query_pointer()
                position = (pointer.root_x, pointer.root_y)
                if not pointer.same_screen or not window.contains(*position):
                    return False
                if point is None:
                    point = position
                elif position != point:
                    return False
                node = pointer.child
                if not node:
                    return False
                if node.id == target:
                    return True
        except (error.BadWindow, error.BadDrawable, AttributeError):
            return False
        return False

    def _xtest(self, press, code, pressed):
        event = press, code
        if pressed:
            self.check_input()
        elif event not in self._xtest_held:
            return
        release = X.KeyRelease if press == X.KeyPress else X.ButtonRelease
        xtest.fake_input(self._display, press if pressed else release, detail=code)
        if pressed:
            self._xtest_held.add(event)
        self._display.sync()
        if not pressed:
            self._xtest_held.discard(event)

    def click_at(self, x, y):
        """Check focus and the actual pointer destination again after motion."""
        window = self.require_foreground()
        if (window.address != self._target or not self._display.has_extension("XTEST")
                or not self._pointer_over(window, (x, y))):
            return False
        xtest.fake_input(self._display, X.MotionNotify, root=self._root, x=x, y=y)
        if self.require_foreground() != window or not self._pointer_over(window, (x, y)):
            return False
        try:
            self._xtest(X.ButtonPress, 1, True)
            time.sleep(0.14)
        finally:
            self._xtest(X.ButtonPress, 1, False)
        return True

    def button(self, name, pressed):
        if pressed and not self._pointer_over(self.require_foreground()):
            raise NotFocused(tr("Указатель вышел за границы игрового окна"))
        return super().button(name, pressed)

    def scroll(self, steps):
        if not self._pointer_over(self.require_foreground()):
            raise NotFocused(tr("Указатель вышел за границы игрового окна"))
        super().scroll(steps)

    def grab(self, box):
        left, top, right, bottom = map(int, box)
        width, height = max(1, right - left), max(1, bottom - top)
        window = self.window()
        if window is None:
            raise NotFocused(tr("Игровое окно должно быть на переднем плане"))
        x, y = max(left, window.x), max(top, window.y)
        r, b = min(right, window.x + window.width), min(bottom, window.y + window.height)
        if r <= x or b <= y:
            return np.zeros((height, width, 3), np.uint8)
        try:
            image = self._xwindow(window.address).get_image(
                x - window.x, y - window.y, r - x, b - y, X.ZPixmap, 0xFFFFFF)
        except (error.BadDrawable, error.BadMatch, error.BadWindow) as exc:
            self._cached_until = time.monotonic()
            if isinstance(exc, error.BadMatch) and (
                    not self.point_on_screen(x, y) or not self.point_on_screen(r - 1, b - 1)):
                raise NotFocused(tr("Часть окна игры за пределами экрана. Перемести или уменьши окно и повтори проверку.")) from exc
            raise NotFocused(tr("Игровое окно исчезло или изменило размер во время захвата")) from exc
        if image is None or len(image.data) != (r - x) * (b - y) * 4:
            raise RuntimeError(tr("X11 или XWayland вернул неожиданный формат снимка игры"))
        rgb = np.asarray(Image.frombytes("RGB", (r - x, b - y), image.data, "raw", "BGRX"))
        if (x, y, r, b) == (left, top, right, bottom):
            return rgb
        padded = np.zeros((height, width, 3), np.uint8)
        padded[y - top:b - top, x - left:r - left] = rgb
        return padded

    def close(self):
        try:
            for press, code in tuple(self._xtest_held):
                try:
                    self._xtest(press, code, False)
                except (OSError, error.ConnectionClosedError):
                    continue
            self._xtest_held.clear()
            super().close()
        finally:
            if self._display is not None:
                try:
                    self._display.close()
                except (OSError, error.ConnectionClosedError):
                    pass
                finally:
                    self._display = self._root = self._active_atom = None
