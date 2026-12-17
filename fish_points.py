"""Read the blue fish points total without using it to drive any clicks."""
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


def balance(rgb):
    if rgb is None or rgb.size == 0:
        return None
    # Narrow the crop to the digits, excluding the currency icon, frame and purple counter.
    h, w = rgb.shape[:2]
    region = rgb[round(.27 * h):round(.705 * h), round(.19 * w):round(.84 * w)]
    r, g, b = region.astype(np.int16).transpose(2, 0, 1)
    cyan = (b > 155) & (g > 120) & (b - r > 85) & (b - g < 75) & (g - r > 55)
    y, x = np.where(cyan)
    if not len(y) or y.max() - y.min() < .15 * h:
        return None
    if y.min() < 1 or x.min() < 1 or y.max() >= len(region) - 1 or x.max() >= region.shape[1] - 1:
        return None
    crop = region[y.min() - 1:y.max() + 2, x.min() - 1:x.max() + 2]
    scale = 50 / len(crop)
    enlarged = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return parse(ocr.read_word(cv2.copyMakeBorder(enlarged, 4, 4, 6, 6, cv2.BORDER_CONSTANT)))


def read_both(window):
    """The same total appears in the shop header and the bottom left of the game."""
    header = points.rule_box("fishingShopCurrencyText")
    x, y, h = window.x, window.y, window.height
    if not header or window.width < round(.21 * h):
        return None
    top = game.grab(header)
    hud = game.grab((x, y + round(.88 * h), x + round(.21 * h), y + round(.935 * h)))
    if game.desktop.foreground() != window:
        raise NotFocused(tr("Игровое окно потеряло фокус"))
    if not top.size:
        return None
    try:
        shop = parse(ocr.read_word(cv2.resize(top, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))
        return shop if shop is not None and shop == balance(hud) else None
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
