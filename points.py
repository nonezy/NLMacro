"""Translate measured controls into screen coordinates for a single client.

The pixels that identify a control never authorize an input on their own.
Each action is responsible for checking the current panel and enabled state.
"""

from dataclasses import dataclass, replace
import time

import cv2
import numpy as np

import buy_layout
import control_layout
import dialogue_layout
import game
import legacy_layout
import merchant_layout
import panel_anchors
import play_layout
import purchase_panel
import shop_confirmation_layout
from localization import tr


_ICON = "mainInterfaceInventory"
_TABS = {"inventoryItemsTab", "auraStorageAuraRegularTab", "fishingShopSellTab"}


@dataclass(frozen=True)
class _Observation:
    window: object
    bounds: tuple[int, int, int, int]
    expires: float


# A short-lived refinement is local to the exact control and window. Never
# persist a guessed scale or transfer it to another tab or transaction.
_seen: dict[str, _Observation] = {}


def sizes():
    return legacy_layout.sizes()


def _on_screen(window, rect):
    if rect is None:
        return None
    l, t, r, b = rect
    return window.x + l, window.y + t, window.x + r, window.y + b


@dataclass(frozen=True)
class Panel:
    """Several fields from one capture. Never cache across pointer moves."""
    window: object
    image: np.ndarray
    regions: dict

    def box(self, key):
        area = self.regions.get(key)
        if area is not None:
            x, y, r, b = area
            if 0 <= x < r <= self.window.width and 0 <= y < b <= self.window.height:
                return _on_screen(self.window, area)
        return None

    def crop(self, key):
        area = self.box(key) if isinstance(key, str) else key
        if area is None:
            return None
        x, y, r, b = area
        w = self.window
        if x < r and y < b and w.contains(x, y) and w.contains(r - 1, b - 1):
            return self.image[y-w.y:b-w.y, x-w.x:r-w.x]
        return None


def _capture(window, *, play=False):
    if not window or window.width < 320 or window.height < 240:
        return None
    if game.desktop.foreground() != window:
        return None
    area = _on_screen(window, (0, 0, window.width, window.height))
    if play and not (game.desktop.point_on_screen(*area[:2])
                     and game.desktop.point_on_screen(area[2] - 1, area[3] - 1)):
        raise game.NotFocused(tr(
            "Кнопка Play за пределами экрана. Перемести или уменьши окно игры и запусти макрос снова."))
    frame = game.desktop.grab(area) if play else game.grab(area)
    if (isinstance(frame, np.ndarray) and frame.dtype == np.uint8
            and frame.shape == (window.height, window.width, 3)
            and game.roblox_window() == window and game.desktop.foreground() == window):
        return frame
    return None


def _read_panel(detector):
    window = game.roblox_window()
    rgb = _capture(window)
    if rgb is None:
        return None
    fields = detector(rgb)
    if fields and game.roblox_window() == window and game.desktop.foreground() == window:
        return Panel(window, rgb, fields)
    return None


def merchant_panel():
    view = _read_panel(merchant_layout.locate)
    if view and view.regions.keys() in (merchant_layout.NAMES, merchant_layout.STACKED_NAMES):
        return view
    return None


def merchant_close_hover(view):
    """Revalidate the visible X after the pointer crosses the corner below it."""
    def confirm(image):
        if merchant_layout.same_close(image, view.regions):
            return view.regions

    return _read_panel(confirm) if game.roblox_window() == view.window else None


def buy_page():
    def fields(rgb):
        boxes = buy_layout.locate(rgb)
        if not boxes:
            return None
        h, w = rgb.shape[:2]
        # Header, tabs and selection must belong to the same image as the card.
        for key in ("fishingShopBuyProductName", "fishingShopCloseButton",
                    "fishingShopSellAllButton", "fishingShopBuyTab", "fishingShopSellTab"):
            boxes[key] = control_layout.local_bounds(key, w, h)
        return boxes

    return _read_panel(fields)


def sale_prompt():
    def fields(rgb):
        rect = shop_confirmation_layout.locate(rgb)
        if rect:
            return {control_layout.SELL_CONFIRM: rect}
    return _read_panel(fields)


def _reader(name):
    if name in merchant_layout.NAMES:
        return merchant_panel
    if name in buy_layout.NAMES:
        return buy_page
    if name == control_layout.SELL_CONFIRM:
        return sale_prompt
    return None


def _expected(name, window):
    if window is None or not isinstance(name, str):
        return None
    reader = _reader(name)
    if reader:
        view = reader()
        return view.box(name) if view and view.window == window else None
    if name == control_layout.PLAY:
        rgb = _capture(window, play=True)
        if rgb is None:
            return None
        local = play_layout.locate(rgb)
        if game.roblox_window() != window or game.desktop.foreground() != window:
            return None
        return _on_screen(window, local)
    if name == dialogue_layout.SINGLE:
        row = _expected("dialogueChoicesFrame", window)
        if row is None or game.desktop.foreground() != window:
            return None
        x, y, r, b = row
        top = window.y + round(.625 * window.height)
        dialog = game.grab((x, top, r, b))
        if (not isinstance(dialog, np.ndarray) or dialog.shape != (b-top, r-x, 3)
                or game.roblox_window() != window):
            return None
        rect = dialogue_layout.flarg_response(dialog, y-top)
        if rect and game.desktop.foreground() == window:
            return x+rect[0], top+rect[1], x+rect[2], top+rect[3]
        return None
    local = control_layout.bounds(name, window.width, window.height)
    return _on_screen(window, local)


def rule_box(name):
    """Resolve the current control without using any previous observation."""
    return _expected(name, game.roblox_window())


def order_form():
    """Keep the product, geometry and all price fields in one capture."""
    window = game.roblox_window()
    if window is None:
        return None
    w, h = window.width, window.height
    dx, dy = max(0, (w-round(1.25*h))//2), h//10
    title = control_layout.local_bounds("fishingShopBuyProductName", w, h)
    if title:
        dx = min(dx, title[0], w-title[2])
    area = _on_screen(window, (dx, dy, w-dx, h-dy))
    frame = game.grab(area)
    if (not isinstance(frame, np.ndarray) or frame.shape != (h-2*dy, w-2*dx, 3)
            or game.roblox_window() != window):
        return None
    panel = purchase_panel.locate(frame, area[:2])
    if panel and title:
        l, t, r, b = title
        if dx <= l < r <= w-dx and dy <= t < b <= h-dy:
            return replace(panel, product=frame[t-dy:b-dy, l-dx:r-dx])
    return panel


def box(name):
    """Return a short-lived measured tab position or its expected crop."""
    if name in purchase_panel.NAMES:
        panel = order_form()
        return panel.box(name) if panel else None
    sample = _seen.get(name)
    if sample is not None:
        if sample.expires > time.monotonic() and sample.window == game.roblox_window():
            return sample.bounds
        _seen.pop(name, None)
    return rule_box(name)


def _observe(window, key, expected):
    l, t, r, b = expected
    pad_x = round((r-l) * (.5 if key == _ICON else .35))
    pad_y = round((b-t) * (.5 if key == _ICON else 1.5))
    x0, y0 = max(0, l-pad_x), max(0, t-pad_y)
    x1, y1 = min(window.width, r+pad_x), min(window.height, b+pad_y)
    target = l-x0, t-y0, r-x0, b-y0
    region = _on_screen(window, (x0, y0, x1, y1))
    first = None
    for _ in range(2):
        rgb = game.grab(region)
        if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
                or rgb.shape != (y1-y0, x1-x0, 3) or game.roblox_window() != window):
            return None
        match = panel_anchors.locate(key, rgb, target)
        if match is None:
            return None
        cx, cy, scale, confidence = match
        if confidence < .8 or not .8 <= scale <= 1.2:
            return None
        center = round(x0+cx), round(y0+cy)
        if first is None:
            first = center
            time.sleep(.045)
        elif max(abs(a-b) for a, b in zip(center, first)) > 2:
            return None
    # Keep the existing crop dimensions and apply a translation only.
    dx, dy = center[0] - (l+r)//2, center[1] - (t+b)//2
    if not (0 <= l+dx < r+dx <= window.width and 0 <= t+dy < b+dy <= window.height):
        return None
    return _on_screen(window, (l+dx, t+dy, r+dx, b+dy))


def centre(name):
    """Resolve a point from a bounded calibration or a verified local anchor."""
    window = game.roblox_window()
    if window is None:
        return None
    expected = _expected(name, window)
    if expected is None:
        return None
    if name == _ICON or name in _TABS:
        predicted = control_layout.bounds(name, window.width, window.height)
        _seen.pop(name, None)
        measured = _observe(window, name, predicted)
        if measured is None or game.roblox_window() != window:
            return None
        expected = measured
        _seen[name] = _Observation(window, measured, time.monotonic() + .25)
    l, t, r, b = expected
    user_key = next((k for k, control in game.BUILT_IN.items() if control == name), None)
    if user_key:
        saved = game.load_points().get(user_key)
        if saved:
            x = window.x + round(saved[0] * window.width)
            y = window.y + round(saved[1] * window.height)
            if l < x < r-1 and t < y < b-1 and game.roblox_window() == window:
                return x, y
    if game.roblox_window() != window:
        return None
    if name == "fishingShopSellAllButton":
        # The hand cursor can cover the middle of "Sell All" during the second
        # OCR check. Stay inside the button and respect a saved point above.
        return l + round((r-l)*.87), t + round((b-t)*.78)
    return (l+r)//2, (t+b)//2


def grab(name):
    reader = _reader(name)
    if reader:
        view = reader()
        return view.crop(name) if view else None
    if name in purchase_panel.NAMES:
        panel = order_form()
        return panel.crop(name) if panel else None
    rect = box(name)
    if rect:
        return game.grab(rect)
    return None


def click(name, settle=.3, *, verify=None, halt=game.stopped):
    if halt():
        return False
    window = game.take_foreground()
    if window is None:
        return False
    point = centre(name)
    if point is None or not window.contains(*point):
        return False

    def valid():
        return (not halt() and (verify is None or verify())
                and game.unobstructed(window, halt))

    if game.click(*point, park=False, verify=valid):
        game.paced(settle)
        return True
    return False


def dialogue_choices():
    """Confirm both coloured options from the same frame and row."""
    rgb = grab("dialogueChoicesFrame")
    if rgb is None or rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 8:
        return False
    h, w = rgb.shape[:2]

    def text_y(tile, primary):
        layers = cv2.split(tile)
        channel = layers[primary]
        rest = cv2.max(layers[2], layers[1-primary])
        ink = (channel > 125) & (cv2.subtract(channel, rest) > 40)
        ys, xs = np.nonzero(ink)
        if len(ys) < max(12, .012 * ink.size) or len(ys) > .85 * ink.size:
            return None
        if np.ptp(xs) < .07 * tile.shape[1] or np.ptp(ys) < .08 * h:
            return None
        # A patch of vivid scenery has no gaps or dark space inside the text.
        area = (np.ptp(xs) + 1) * (np.ptp(ys) + 1)
        if len(ys) > .85 * area:
            return None
        return float(np.median(ys))

    # Ignore border lines and the neighbouring column. A lone red shape
    # behind a transparent dialog cannot mean that a Leave option exists.
    inside = rgb[h//9:h-h//9]
    left = text_y(inside[:, w//60:round(.29*w)], 1)
    right = text_y(inside[:, round(.71*w):w-w//60], 0)
    return left is not None and right is not None and abs(left-right) <= .32*h
