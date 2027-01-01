"""Read the labelled sale price from a single local RGB crop."""

import re

import cv2
import numpy as np

import ocr


def _word(crop, pad, scale):
    framed = cv2.copyMakeBorder(crop, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    if scale != 1:
        framed = cv2.resize(framed, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    try:
        return (ocr.read_word(framed) or "").strip()
    except (cv2.error, IndexError, ValueError, RuntimeError):
        return ""


def square_zero(digit):
    """The small square font has a single tall rectangular hole in a zero."""
    h, w = digit.shape[:2]
    if not .65 * h <= w <= 1.05 * h:
        return False
    # The top stroke can be a single antialiased pixel thick.
    dark = (digit.min(axis=2) < 95).astype(np.uint8)
    x, y, width, height = cv2.boundingRect(dark)
    return (0 < x and x + width < w and 0 < y and y + height < h
            and height >= .62 * h and width <= .5 * w
            and abs(2*x + width - w) <= 1 and abs(2*y + height - h) <= 1
            and dark.sum() >= .92 * width * height)


def _eight(digit):
    """Look for two enclosed, vertically aligned holes in the square font."""
    h, w = digit.shape[:2]
    if not .65 * h <= w <= 1.05 * h:
        return False
    dark = (digit.min(axis=2) < 95).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(dark)
    if count != 3:  # background and two holes
        return False
    upper, lower = sorted(stats[1:], key=lambda box: box[1])
    for x, y, width, height, area in (upper, lower):
        if not (0 < x and x + width < w and 0 < y and y + height < h
                and abs(2*x + width - w) <= 1 and width <= .5 * w
                and height >= .22 * h and area >= .9 * width * height):
            return False
    return upper[1] + upper[3] < lower[1] and upper[1] < h / 2 <= lower[1]


def _runs(columns):
    edges = np.flatnonzero(np.diff(np.r_[False, columns, False]))
    return edges.reshape(-1, 2)


def _amount(crop, ink):
    h = crop.shape[0]
    # Check that OCR accounts for every visible glyph. A comma can only
    # occur at the baseline, between full-height digits.
    columns = ink.any(axis=0)
    # In the compact font, dim antialiasing can bridge two digits. Only
    # split an oversized run at isolated faint pixels inside its bounds.
    # Keep every original glyph, including thin leading digits and commas.
    for left, right in _runs(columns):
        if right - left > 1.15 * h:
            middle = slice(left + 1, right - 1)
            faint = crop[:, middle].min(axis=2).max(axis=0) < 165
            columns[middle] &= ~(faint & (ink[:, middle].sum(axis=0) == 1))
    runs = _runs(columns)
    if not 1 <= len(runs) <= 15:
        return None
    pattern = []
    for left, right in runs:
        rows = np.flatnonzero(ink[:, left:right].any(axis=1))
        if rows[-1] - rows[0] + 1 >= .68 * h and right - left <= 1.15 * h:
            pattern.append("d")
        elif rows[0] > .45 * h and right - left < .5 * h:
            pattern.append(",")
        else:
            return None
    # At eight pixels high, one pixel of margin can make a trailing 3
    # read as 9. Keep two independent scales and require exact agreement.
    margin = 3 if h <= 8 and len(runs) > 1 else 1
    text = _word(crop, margin, 4)
    if len(runs) == 1 and square_zero(crop):
        # A detached square is often read as a box instead of a number.
        return 0 if text in ("0", "□", "口") else None
    if text == "B" and pattern == ["d"] and _eight(crop):
        # A tight crop can make an isolated 8 look like a letter. Never
        # substitute B directly, require two new numeric reads with margin.
        return 8 if _word(crop, 4, 3) == _word(crop, 4, 5) == "8" else None
    if not re.fullmatch(r"[1-9][0-9]*|[1-9][0-9]{0,2}(?:,[0-9]{3})+", text):
        return None
    if re.sub("[0-9]", "d", text) != "".join(pattern) or _word(crop, 2, 3) != text:
        return None
    return int(text.replace(",", ""))


def read(rgb: np.ndarray) -> int | None:
    """Return the integer in 'Sells for [FP] N', including zero, or None."""
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        return None
    height, width = rgb.shape[:2]
    if height < 16 or width < 4 * height:
        return None

    # The cyan FP emblem separates the white caption from the value.
    red, green, blue = rgb.astype(np.int16).transpose(2, 0, 1)
    cyan = (blue > 78) & (green > 55) & (blue - red > 25) & (green - red > 14)
    x, y, w, h = cv2.boundingRect(cyan.astype(np.uint8))
    if (not .33 * width < x < .55 * width or not .42 * height < h < .82 * height
            or not .70 * h < w < 1.35 * h or not .20 < cyan.sum() / (w*h) < .80):
        return None

    white = rgb.min(axis=2) > 135
    lx, ly, lw, lh = cv2.boundingRect(white[:, :x].astype(np.uint8))
    nx, ny, nw, nh = cv2.boundingRect(white[:, x+w:].astype(np.uint8))
    nx += x + w
    # Measured 3:2 footer. The 25px FP emblem has an 8px left gap.
    # Losing a leading 1 would give a 15px right gap, so narrow that side.
    tall = (width, height, x, w, h) == (182, 38, 80, 25, 25)
    min_label_gap = 8 if tall else int(.45 * h)
    max_amount_gap = 10 if tall else .76 * h
    if (not .22 * height <= lh <= .48 * height or not 4.5 * lh < lw < 7.5 * lh
            or not .75 * lh <= nh <= 1.4 * lh or abs(ly - ny) > .3 * lh
            or min(lx, ly, ny, height - ly - lh, height - ny - nh, width - nx - nw) < 1
            # A larger gap can be a hidden leading 1 in e.g. 18.
            or not .25 * h <= nx - (x + w) <= max_amount_gap
            # At 1018 px the 15 px emblem has a 6 px caption gap.
            # Round only this margin down. The price side still needs
            # the full gap check to reject hidden leading digits.
            or not min_label_gap <= x - (lx + lw) <= 1.75 * h
            or abs(ny + nh / 2 - (y + h / 2)) > .3 * h):
        return None
    label = _word(rgb[ly:ly+lh, lx:lx+lw], 1, 1)
    if "".join(label.casefold().split()) != "sellsfor":
        return None
    area = (slice(ny, ny + nh), slice(nx, nx + nw))
    return _amount(rgb[area], white[area])
