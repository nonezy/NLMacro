"""Recognize seven centred game headings from RGB pixels, without I/O or OCR.

All boxes are (left, top, right, bottom) in the original window, right and
bottom excluded. A title says nothing about buttons being safe to press.
"""

from functools import lru_cache

import cv2
import numpy as np


Box = tuple[int, int, int, int]

# Generous vertical bounds for the three different rows of modal headings.
_BANDS = {
    "Inventory": (.18, .325),
    "Aura Storage": (.18, .325),
    "Memory Match": (.18, .325),
    "Fish Caught!": (.26, .43),
    "Fishing Failed": (.26, .43),
    "Fishing": (.60, .76),
}
_DAILY = frozenset({"Daily Rewards"})
TITLES = frozenset(_BANDS) | _DAILY
_CUTOFF = .80


def _wanted(only):
    if only is None:
        return TITLES
    return TITLES.intersection((only,) if isinstance(only, str) else only)


def region(width: int, height: int, *, only=None) -> Box:
    """Smallest capture area used by detect_region for the requested titles."""
    wanted = _wanted(only)
    if not wanted or width <= 0 or height <= 0:
        return 0, 0, 0, 0
    # Daily's centred window scales with width even on ultrawide displays.
    boxes = []
    if wanted & _DAILY:
        boxes.append((round(.425 * width), max(0, round(.5 * height - .091 * width)),
                      round(.575 * width), max(0, round(.5 * height - .058 * width))))
    others = wanted - _DAILY
    if others:
        half = min(.18 * width, .16 * height)
        top = min(_BANDS[key][0] for key in others)
        bottom = max(_BANDS[key][1] for key in others)
        boxes.append((round(width / 2 - half), round(height * top),
                      round(width / 2 + half), round(height * bottom)))
    left, top, right, bottom = zip(*boxes)
    return min(left), min(top), max(right), max(bottom)


def _signature(ink):
    """Low spatial frequencies of tightly bounded lettering, without the DC term."""
    small = cv2.resize(ink, (128, 24), interpolation=cv2.INTER_AREA)
    signal = cv2.dct(small.astype(np.float32))[:6, :40].ravel()[1:]
    return signal / max(float(np.linalg.norm(signal)), 1e-6)


@lru_cache(maxsize=1)
def _models():
    from panel_title_features import FEATURES

    return tuple((name, aspect, np.asarray(coefficients, np.float32) / np.float32(np.linalg.norm(coefficients)))
                 for name, aspect, coefficients in FEATURES)


def _headings(mask, height):
    # Join letters across horizontal gaps while keeping the title bar separate.
    gap = max(3, round(height * .017) | 1)
    joined = cv2.dilate(mask, np.ones((1, gap), np.uint8))
    contours = cv2.findContours(joined, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if not max(9, .012 * height) <= h <= .044 * height:
            continue
        if abs(2*x + w - mask.shape[1]) > .06 * height:
            continue
        left, right = x + gap//2, x + w - gap//2
        if not max(38, 3.4*h) <= right - left <= 12.5*h:
            continue
        dx, dy, width, size = cv2.boundingRect(mask[y:y+h, left:right])
        if size >= 9 and width >= 38:
            yield left + dx, y + dy, left + dx + width, y + dy + size


def _bar(mask, crop, rows, columns, *, faint):
    if not mask[rows, columns].size:
        return False
    if mask[rows, columns].mean(axis=1).max() > .80 * 255:
        return True
    if not faint:
        return False
    # Downsampling can turn a one-pixel white rule into a thin grey one.
    # Require the lighter line to stand out against a dark background.
    dark = cv2.inRange(crop[rows, columns], (0, 0, 0), (69, 69, 69))
    coverage = dark.mean(axis=1)
    return coverage.min() < .20 * 255 and np.median(coverage) > .70 * 255


def _has_context(name, mask, crop, box):
    left, top, right, bottom = box
    size = bottom - top
    if name == "Fishing":
        # The very same word also begins the message "Fishing Failed".
        tail = mask[top:bottom, right+2:right+size+2]
        return bool(tail.size and cv2.countNonZero(tail) <= .05 * tail.size)
    if name in ("Daily Rewards", "Memory Match"):
        # A floating Memory Match sign in the world has no window border.
        columns = slice(max(0, left-2*size), right+2*size)
        daily = name == "Daily Rewards"
        above = slice(max(0, top-size), top)
        below = slice(bottom, bottom+size)
        return (_bar(mask, crop, above, columns, faint=daily)
                or daily and _bar(mask, crop, below, columns, faint=True))
    return True


def _scan(crop, x, y, scale, wanted):
    if not crop.size:
        return {}
    # The private replay strips quantize max(R,G,B) down to multiples of 8.
    # A strip threshold >168 is exactly a raw RGB threshold >=176.
    mask = cv2.inRange(crop, (0, 0, 0), (175, 175, 175))
    cv2.bitwise_not(mask, dst=mask)
    if cv2.countNonZero(mask) < 38:
        return {}
    refs = [row for row in _models() if row[0] in wanted]
    result = {}
    best = {}
    for box in _headings(mask, scale):
        left, top, right, bottom = box
        aspect = (right - left) / (bottom - top)
        signal = None
        for name, ratio, prototype in refs:
            if name in _BANDS:
                low, high = _BANDS[name]
                if not (low * scale <= y+top and y+bottom <= high * scale):
                    continue
            if abs(aspect / ratio - 1) > .18:
                continue
            if signal is None:
                signal = _signature(mask[top:bottom, left:right])
            score = float(prototype @ signal)
            end = right
            # A gap between the dot and the cap of the last '?' can otherwise
            # truncate the alternate catch caption just before its right edge.
            if name == "Fish Caught!" and aspect > 7 and score < .9:
                extra = mask[top:bottom, right:right+round(.42*(bottom-top))]
                if extra.size and cv2.countNonZero(extra):
                    dx, _, width, _ = cv2.boundingRect(extra)
                    edge = right + dx + width
                    if abs((edge-left) / (bottom-top) / ratio - 1) < .05:
                        updated = float(prototype @ _signature(mask[top:bottom, left:edge]))
                        if updated > score:
                            score, end = updated, edge
            if score > best.get(name, _CUTOFF) and _has_context(name, mask, crop, box):
                best[name] = score
                result[name] = x+left, y+top, x+end, y+bottom
    return result


def _detect(crop, bounds, width, height, wanted):
    x, y, right, bottom = bounds
    if (not wanted or not isinstance(crop, np.ndarray) or crop.dtype != np.uint8
            or not crop.size or crop.shape != (bottom-y, right-x, 3)):
        return {}
    result = {}
    # Use the same separate daily crop and width-derived letter spacing for
    # both full-window classification and the frequent single-title check.
    for names, scale in ((wanted & _DAILY, .60 * width), (wanted - _DAILY, height)):
        if not names:
            continue
        l, t, r, b = bounds if names == wanted else region(width, height, only=names)
        result.update(_scan(crop[t-y:b-y, l-x:r-x], l, t, scale, names))
    return result


def detect_region(crop, width: int, height: int, *, only=None) -> dict[str, Box]:
    """Accept an RGB capture of exactly region(width, height, only=only)."""
    wanted = _wanted(only)
    return _detect(crop, region(width, height, only=wanted), width, height, wanted)


def detect(rgb, *, only=None) -> dict[str, Box]:
    """Find requested headings in a full-window uint8 RGB array."""
    if not isinstance(rgb, np.ndarray) or rgb.ndim != 3:
        return {}
    height, width = rgb.shape[:2]
    wanted = _wanted(only)
    bounds = region(width, height, only=wanted)
    left, top, right, bottom = bounds
    return _detect(rgb[top:bottom, left:right], bounds, width, height, wanted)
