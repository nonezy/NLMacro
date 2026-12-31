"""Read and cross-check the Fish Points totals in the shop and on the HUD."""
import re

import cv2
import numpy as np

import game
import ocr
import points
from linux_desktop import NotFocused
from localization import tr


def parse(word):
    # Reject abbreviated values, ungrouped thousands and overlapping digits mid-roll.
    clean = (word or "").strip()
    if not re.fullmatch(r"0|[1-9][0-9]{0,2}(?:,[0-9]{3}){0,3}", clean):
        return None
    return int(clean.replace(",", ""))


def _digits(region, *, header=False):
    """Read only the cyan total. A long blank tail can turn 453 into '4.53'."""
    if not region.size:
        return None
    r, g, b = region.astype(np.int16).transpose(2, 0, 1)
    cyan = (b > 155) & (g > 120) & (b - r > 85) & (b - g < 75) & (g - r > 55)
    x, y, w, h = cv2.boundingRect(cyan.astype(np.uint8))
    if h < max(6, .34 * len(region)):
        return None
    # The shop label can start flush left. The independent HUD must have all four margins.
    if (not header and x == 0) or y == 0 or y + h >= len(region) or x + w >= region.shape[1]:
        return None
    crop = region[y-1:y+h+1, max(0, x-1):x+w+1]
    scale = 50 / len(crop)
    enlarged = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    # A single zero can look like a square. Retry with vertical space only,
    # still requiring a numeric OCR result and agreement with the other counter.
    if w < 1.25 * h:
        value = parse(ocr.read_word(enlarged))
        if value is not None:
            return value
        vertical, side = 8, 0
    else:
        vertical, side = 4, 6
    return parse(ocr.read_word(cv2.copyMakeBorder(enlarged, vertical, vertical, side, side, cv2.BORDER_CONSTANT)))


def balance(rgb, *, window_width=0):
    if rgb is None or rgb.size == 0:
        return None
    h, w = rgb.shape[:2]
    # The cyan icon reaches the first fifth of the crop, or farther on ultrawide clients.
    # First pixel strictly beyond one fifth. At 1808x1018 rounding up twice
    # consumed the blank column at x=43 before the leading digit.
    left = max(w // 5 + 1, round(.019 * window_width))
    # Round outwards at the top so 720p digits keep a blank row above them.
    return _digits(rgb[int(.27 * h):round(.75 * h), left:round(.84 * w)])


def read_both(window):
    """The same total appears in the shop header and the bottom left of the game."""
    header = points.rule_box("fishingShopCurrencyText")
    x, y, h = window.x, window.y, window.height
    # Leave room for grouped totals on 32:9 clients as well.
    hud_width = max(round(.21 * h), round(.085 * window.width))
    if not header or window.width < hud_width:
        return None
    top = game.grab(header)
    hud = game.grab((x, y + round(.88 * h), x + hud_width, y + round(.935 * h)))
    if game.desktop.foreground() != window:
        raise NotFocused(tr("Игровое окно потеряло фокус"))
    if not top.size:
        return None
    try:
        if window.width > 2 * h:
            shop = _digits(top, header=True)
        else:
            shop = parse(ocr.read_word(cv2.resize(top, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))
            if shop is None:
                # Short totals can pick up spurious symbols from an empty margin.
                # Only retry a failed parse, never a valid but conflicting value.
                shop = _digits(top, header=True)
        return shop if shop is not None and shop == balance(hud, window_width=window.width) else None
    except (cv2.error, IndexError, ValueError, RuntimeError):
        # A failed optional numeric read has no effect on a verified transaction.
        return None


def steady(halt, nap, *, above=-1):
    if halt():
        return None
    window = game.desktop.require_foreground()
    last = None
    for attempt in range(7):
        if (attempt and not nap(.3, halt)) or halt():
            return None
        if game.desktop.foreground() != window:
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        value = read_both(window)
        if value is not None and value > above and value == last:
            return value
        last = value
    return None
