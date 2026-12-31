"""Hyprland window geometry, screencopy and Linux input devices."""
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

import desktop_config
from desktop_environment import backend_name, uses_uinput
from evdev import UInput, ecodes
import numpy as np
from PIL import Image
from localization import tr


class NotFocused(RuntimeError):
    pass


@dataclass(frozen=True)
class Window:
    address: str
    x: int
    y: int
    width: int
    height: int
    client: str | None = None

    def contains(self, x, y):
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


def client_name(names):
    if "io.github.coderdayton.nightcap" in names:
        return "nightcap"
    return None


BUTTONS = {name: getattr(ecodes, "BTN_" + name.upper()) for name in ("left", "right", "middle")}
KEYS = {
    " ": ecodes.KEY_SPACE, "shift": ecodes.KEY_LEFTSHIFT, "ctrl": ecodes.KEY_LEFTCTRL,
    "esc": ecodes.KEY_ESC, "enter": ecodes.KEY_ENTER, "backspace": ecodes.KEY_BACKSPACE,
    "left": ecodes.KEY_LEFT,
    "delete": ecodes.KEY_DELETE, "-": ecodes.KEY_MINUS, "=": ecodes.KEY_EQUAL,
    ".": ecodes.KEY_DOT, "/": ecodes.KEY_SLASH, "\\": ecodes.KEY_BACKSLASH,
    **{c: getattr(ecodes, "KEY_" + c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}


def command(*args):
    try:
        return subprocess.run(args, check=True, capture_output=True, timeout=2).stdout
    except subprocess.CalledProcessError as exc:
        message = (exc.stderr or exc.stdout).decode(errors="replace").strip()
        raise RuntimeError(tr("{command} завершился с кодом {code}: {detail}",
                              command=args[0], code=exc.returncode, detail=message)) from exc


def window_from(info):
    client = client_name({str(info.get(key, "")).casefold() for key in ("class", "initialClass")})
    if not info.get("mapped", True) or info.get("hidden") or not client:
        return None
    address = info.get("address", "")
    if not re.fullmatch(r"0x[0-9a-fA-F]+", address):
        return None
    x, y = info["at"]
    width, height = info["size"]
    if min(width, height) <= 3:
        return None
    return Window(address, x, y, width, height, client)


class Desktop:
    keyboard_layout = "QWERTY"
    window_type = Window
    commands = ("hyprctl", "grim")
    game_window_label = "Nightcap"

    def __init__(self):
        self.device = None
        self.held = set()
        self.cancelled = None
        self._target = None
        self._cached_window = None
        self._cached_until = 0.0

    def foreground(self):
        window = window_from(json.loads(command("hyprctl", "-j", "activewindow")))
        if window and (self._target is None or window.address == self._target):
            return window
        return None

    def window(self):
        now = time.monotonic()
        if now >= self._cached_until:
            self._cached_window = self.foreground()
            self._cached_until = now + 0.07
        return self._cached_window

    def require_foreground(self):
        window = self.foreground()
        if window is None:
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        self.check_input()
        return window

    def check_input(self):
        # Stop may arrive during a blocking focus or pointer query. Releases
        # must remain possible after cancellation and after the focus changes.
        if self.cancelled and self.cancelled():
            raise NotFocused(tr("Выполнение остановлено"))

    def arm(self, expected=None):
        window = self.require_foreground()
        if expected and (window.address, window.client) != (expected.address, expected.client):
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        if not os.access("/dev/uinput", os.W_OK):
            raise RuntimeError(tr("Нет доступа на запись к /dev/uinput"))
        if self.device is None:
            self.device = UInput({
                ecodes.EV_KEY: sorted(set(KEYS.values()) | set(BUTTONS.values())),
                ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL],
            }, name="MMacro Linux", phys="mmacro-linux")
            time.sleep(0.25)
        self._target = window.address

    def cursor(self):
        coords = json.loads(command("hyprctl", "-j", "cursorpos"))
        return round(coords["x"]), round(coords["y"])

    def move(self, x, y):
        window = self.require_foreground()
        x = max(window.x + 2, min(int(x), window.x + window.width - 3))
        y = max(window.y + 2, min(int(y), window.y + window.height - 3))
        command("hyprctl", "dispatch", f"hl.dsp.cursor.move({{x={x}, y={y}}})")

    def point_on_screen(self, x, y):
        # Native Wayland outputs can have negative origins. There is no X root.
        return True

    def move_for_click(self, x, y):
        """Deliver a pointer motion event after the Hyprland warp."""
        window = self.require_foreground()
        dx = 9 if x >= window.x + 11 else -9
        self.move(x - dx, y)
        time.sleep(0.07)
        if self.require_foreground() != window:
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        self.relative(dx, 0)
        # Relative evdev units can be scaled by the compositor. Correct small
        # misses in logical coordinates before the caller rechecks the UI.
        time.sleep(.04)
        px, py = self.cursor()
        if 0 < max(abs(px - x), abs(py - y)) <= 18 and window.contains(px, py):
            if self.require_foreground() != window:
                raise NotFocused(tr("Игровое окно потеряло фокус"))
            self.move(x, y)

    def click_at(self, x, y):
        """Click only if the pointer actually reached the requested point."""
        px, py = self.cursor()
        if max(abs(x - px), abs(y - py)) > 2:
            return False
        self.button("left", True)
        try:
            time.sleep(0.14)
        finally:
            self.button("left", False)
        return True

    def _press(self, code, pressed):
        if self.device is None:
            raise RuntimeError(tr("Устройство ввода ещё не запущено"))
        if pressed:
            self.require_foreground()
        elif code not in self.held:
            return
        self.device.write(ecodes.EV_KEY, code, int(pressed))
        if pressed:
            self.held.add(code)
        self.device.syn()
        if not pressed:
            self.held.discard(code)

    def text_key(self, character):
        """Map inventory text to physical evdev keys, never movement or hotkeys."""
        if self.keyboard_layout == "QWERTZ":
            return {"y": "z", "z": "y"}.get(character, character)
        return character

    def key(self, key, pressed):
        self._press(KEYS[key], pressed)

    def button(self, name, pressed):
        if pressed:
            window = self.require_foreground()
            if not window.contains(*self.cursor()):
                raise NotFocused(tr("Указатель вышел за границы игрового окна"))
        self._press(BUTTONS[name], pressed)

    def relative(self, dx, dy):
        self.require_foreground()
        self.device.write(ecodes.EV_REL, ecodes.REL_X, dx)
        self.device.write(ecodes.EV_REL, ecodes.REL_Y, dy)
        self.device.syn()

    def scroll(self, steps):
        self.require_foreground()
        self.device.write(ecodes.EV_REL, ecodes.REL_WHEEL, steps)
        self.device.syn()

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
        data = command("grim", "-s", "1", "-t", "ppm", "-g", f"{x},{y} {r-x}x{b-y}", "-")
        with Image.open(io.BytesIO(data)) as image:
            pixels = np.asarray(image.convert("RGB"))
        if pixels.shape[:2] != (b - y, r - x):
            raise RuntimeError(tr("Размер снимка не совпал с геометрией Hyprland"))
        if (x, y, r, b) == (left, top, right, bottom):
            return pixels
        output = np.zeros((height, width, 3), np.uint8)
        output[y-top:b-top, x-left:r-left] = pixels
        return output

    def close(self):
        self._target = None
        self._cached_until = 0.0
        if self.device is not None:
            device, self.device = self.device, None
            try:
                failure = None
                for code in self.held:
                    try:
                        device.write(ecodes.EV_KEY, code, 0)
                    except OSError as exc:
                        failure = exc
                device.syn()
                if failure:
                    raise failure
            finally:
                self.held.clear()
                device.close()


class YdotoolDesktop(Desktop):
    """Use ydotool for mouse buttons; retain the existing keyboard and motion."""

    def __init__(self):
        super().__init__()
        self.mouse_held = set()
        self.ydotool = None

    def arm(self, expected=None):
        tool = shutil.which("ydotool")
        if not tool:
            private = Path.home() / ".local/lib/nlmacro-ydotool/bin/ydotool"
            tool = str(private) if os.access(private, os.X_OK) else None
        runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        socket = Path(os.environ.get("YDOTOOL_SOCKET", str(Path(runtime) / ".ydotool_socket")))
        if tool is None or not socket.is_socket():
            raise RuntimeError(tr("Для кликов ydotool установи ydotool и запусти ydotoold."))
        self.ydotool = tool
        super().arm(expected)

    def button(self, name, pressed):
        if self.ydotool is None:
            raise RuntimeError(tr("Устройство ввода ещё не запущено"))
        if pressed:
            window = self.require_foreground()
            if not window.contains(*self.cursor()):
                raise NotFocused(tr("Указатель вышел за границы игрового окна"))
        elif name not in self.mouse_held:
            return
        index = {"left": 0, "right": 1, "middle": 2}[name]
        if pressed:
            # Retain this until a release succeeds, including command timeouts.
            self.check_input()
            self.mouse_held.add(name)
        try:
            subprocess.run([self.ydotool, "click", hex(index | (0x40 if pressed else 0x80))],
                           check=True, capture_output=True, timeout=2)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(tr("Не удалось отправить клик через ydotool. Проверь ydotoold.")) from exc
        if not pressed:
            self.mouse_held.discard(name)

    def close(self):
        try:
            failure = None
            for name in tuple(self.mouse_held):
                try:
                    self.button(name, False)
                except RuntimeError as exc:
                    failure = exc
            if failure:
                raise failure
        finally:
            super().close()


def create_desktop():
    if "NLMACRO_WINDOW_PID" in os.environ or "NLMACRO_WINDOW_CLIENT" in os.environ:
        from nested_desktop import NestedDesktop
        return NestedDesktop()
    settings = desktop_config.load()
    backend = backend_name(mode=settings["desktop_mode"])
    if not uses_uinput(backend):
        from x11_desktop import X11Desktop
        return X11Desktop()
    if backend == "XWayland":
        from xwayland_desktop import XWaylandDesktop
        return XWaylandDesktop()
    if settings["click_engine"] == "ydotool":
        return YdotoolDesktop()
    return Desktop()
