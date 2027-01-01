"""Find visible inventory, aura and shop controls in a local RGB capture.

Rectangles use pixel edges (right/bottom exclusive). Allow half an icon on
each side of the inventory button. For tabs, allow 35% of the width and
1.5 times the height on either side. Clip the search to the capture. A
visible tab is an anchor for geometry, not evidence that it is selected.
"""

import math

import cv2
import numpy as np


_ICON = "mainInterfaceInventory"
_ITEMS = "inventoryItemsTab"
_REGULAR = "auraStorageAuraRegularTab"
_SELL = "fishingShopSellTab"


def open_chat(rgb):
    """Find a filled speech bubble next to the three lines in the top toolbar.

    An outlined bubble, with or without a blue unread badge, means that the
    chat panel is closed. Returning no target preserves that state.
    """
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 22):
        return None
    white = cv2.inRange(rgb, (140,) * 3, (255,) * 3)
    stats = cv2.connectedComponentsWithStats(white)[2][1:].tolist()
    targets = []
    for x, y, w, h, area in stats:
        if not (14 <= w <= 40 and .75*w <= h <= 1.1*w and .64 < area/(w*h) < .92):
            continue
        # A dark line of text and a much narrower tail distinguish the
        # speech bubble from the client menu icon and a plain white box.
        patch = white[y:y+h, x:x+w]
        body = patch[h//5:h//2, w//4:3*w//4]
        if (body == 0).mean() < .08 or (patch[-2:] > 0).mean() > .52:
            continue
        strokes = sorted(b + (height-1)/2 for a, b, width, height, ink in stats
                         if 1.82*w <= x-a <= 2.4*w and .8*w <= width <= 1.2*w
                         and y <= b < y+h and height <= .19*h and ink >= width*.9)
        if len(strokes) == 3 and all(.22*h < hi-lo < .47*h for lo, hi in zip(strokes, strokes[1:])):
            # The lower part of the button leaves the glyph clear on hover.
            target = (x+w//2, y+h+round(.18*h))
            if target[1] < rgb.shape[0]:
                targets.append(target)
    return targets[0] if len(targets) == 1 else None


def _ridges(profile, distance):
    """Thin strokes that rise above the background on both sides."""
    left = profile[:-2 * distance]
    right = profile[2 * distance:]
    middle = profile[distance:-distance]
    peaks = np.flatnonzero(middle > np.maximum(left, right) + 10) + distance
    if not peaks.size:
        return []
    groups = np.split(peaks, np.flatnonzero(np.diff(peaks) > 1) + 1)
    return [int(group[profile[group].argmax()]) for group in groups]


def _label(key, rgb, gray, height):
    # Use ink width, colour and runs of letters. The counter after Regular
    # changes length, and a pointer can join the two middle letters in Sell.
    ink = gray > 130
    columns = np.flatnonzero(ink.any(axis=0))
    if not columns.size:
        return
    breaks = np.flatnonzero(np.diff(columns) > .36 * height) + 1
    for part in np.split(columns, breaks):
        x1, x2 = int(part[0]), int(part[-1]) + 1
        width = (x2 - x1) / height
        if not .70 <= width <= 5.7:
            continue
        mask = ink[:, x1:x2]
        runs = np.flatnonzero(np.diff(np.r_[False, mask.any(axis=0), False]))
        lengths = np.diff(runs.reshape(-1, 2), axis=1).ravel() / height
        rows = np.flatnonzero(mask.any(axis=1))
        if not .23 * height <= rows[-1] - rows[0] + 1 <= .63 * height:
            continue
        red, green, blue = np.median(rgb[:, x1:x2][mask], axis=0)
        if key == _ITEMS:
            match = (1.55 <= width <= 2.15 and 4 <= len(lengths) <= 7
                     and lengths[0] < .16 and max(lengths) > .37
                     and min(red, green, blue) > 160 and abs(red - blue) < 25)
        elif key == _REGULAR:
            match = (3.55 <= width <= 5.7 and len(lengths) >= 11
                     and blue - green > 12 and abs(green - red) < 24)
        else:
            match = (width <= 1.14 and 3 <= len(lengths) <= 6
                     and lengths[-1] < .18 and lengths[0] >= .07
                     and green - red > 21 and blue - red > 30)
        if match:
            yield (x1 + x2) / 2


def _arm(gray, row, x1, x2):
    if x1 < 0 or x2 <= x1 or x2 > gray.shape[1]:
        return False
    return gray[row:row + 3, x1:x2].max(axis=0).mean() > 65


def _frames(gray, top, bottom, sides, x, width, height):
    """Match frame sides around the label, tolerating a clipped right edge."""
    h = bottom - top + 1
    arm = max(4, round(.18 * h))
    for left in sides:
        estimated = 2 * (x - left)
        if not .7 * width <= estimated <= 1.35 * width:
            continue
        # The arms extend into this tab, away from the adjacent control.
        if not all(_arm(gray, row, left + 2, left + arm) for row in (top, bottom - 2)):
            continue
        target = left + estimated
        right = min(sides, key=lambda p: abs(p + 1 - target)) + 1
        paired = abs(right - target) <= .24 * h
        if not paired and target < gray.shape[1] - max(2, round(.09 * height)):
            # A partly covered far edge still needs a visible corner.
            right = round(target)
            if not _arm(gray, bottom - 2, right - arm, right - 2):
                continue
        w = right - left if paired else estimated
        error = abs(w / width - h / height)
        if error <= .15:
            confidence = (.99 if paired else .89) - .3 * error
            yield left + w / 2, top + h / 2, w / width, confidence


def _tabs(key, rgb, gray, cx, cy, width, height):
    size_x = gray.shape[1]
    x1, x2 = max(0, round(cx - .28 * width)), min(size_x, round(cx + .28 * width))
    if x2 - x1 < .25 * width:
        return
    distance = max(2, round(.09 * height))
    horizontal = _ridges(np.median(gray[:, x1:x2], axis=1), distance)
    for i, top in enumerate(horizontal):
        for bottom in horizontal[i + 1:]:
            h = bottom - top + 1
            if h > height * 1.35:
                break
            if h < .70 * height or abs((top + bottom + 1) / 2 - cy) > height:
                continue
            rows = slice(top + round(.2 * h), bottom + 1 - round(.22 * h))
            label_area = (rows, slice(x1, x2))
            for center in _label(key, rgb[label_area], gray[label_area], h):
                x = x1 + center
                if abs(x - cx) > .20 * width:
                    continue
                sides = _ridges(np.median(gray[rows], axis=0), distance)
                yield from _frames(gray, top, bottom, sides, x, width, height)


def _icon(gray, cx, cy, width, height, *, threshold=162):
    # The short detached stroke above the book sets a first size estimate.
    white = (gray > threshold).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(white)
    for x, y, w, h, area in stats[1:].tolist():
        side = 2.5 * w
        if not .68 * width <= side <= 1.40 * width or not 4 <= w / h <= 15:
            continue
        if area < .65 * w * h:
            continue
        left, top = x - .21 * side, y - .18 * side
        if abs(left + side / 2 - cx) > width * .50 or abs(top + side / 2 - cy) > height * .50:
            continue
        # Refine the estimate on the four bright L-shaped corners.
        pad = round(.12 * side)
        x0, y0 = max(0, round(left) - pad), max(0, round(top) - pad)
        roi = white[y0:round(top + side) + pad, x0:round(left + side) + pad]
        if min(roi.shape) < .8 * side:
            continue
        yy = np.arange(roi.shape[0]) + y0 - top
        corner_rows = abs(abs(yy / side - .5) - .39) < .06
        counts = roi[corner_rows].sum(axis=0)
        borders = np.flatnonzero(counts >= .55 * corner_rows.sum())
        if not borders.size:
            continue
        x1, x2 = x0 + int(borders[0]), x0 + int(borders[-1]) + 1
        size = x2 - x1
        if abs(size - side) > .10 * side:
            continue
        frame = white[:, x1:x2]
        cols = abs(abs(np.arange(size) / size - .5) - .39) < .06
        bars = np.flatnonzero(frame[:, cols].mean(axis=1) > .55)
        if not bars.size:
            continue
        t = int(bars[np.argmin(abs(bars - top))])
        b = int(bars[np.argmin(abs(bars - top - size + 1))]) + 1
        if abs(b - t - size) > .06 * size or abs(t - top) > .07 * size:
            continue
        if not .70 <= size / width <= 1.35 or not .70 <= (b - t) / height <= 1.35:
            continue
        # A book spine on the left and a bright round bottle on the right.
        glyph = frame[t:b]
        spine = glyph[round(.31 * size):round(.69 * size), round(.19 * size):round(.35 * size)]
        u, v = np.ogrid[:b - t, :size]
        radius = np.hypot(u / size - .61, v / size - .64)
        disc = glyph[radius < .14].mean()
        ring = glyph[(radius > .17) & (radius < .20)].mean()
        if spine.mean() >= .4 and disc > .50 and disc > ring + .12:
            yield (x1 + x2) / 2, (t + b) / 2, size / width, .85 + .14 * (disc - ring)


def locate(key, rgb, expected):
    """Return local (x, y, width scale, confidence) or None when uncertain."""
    if key not in (_ICON, _ITEMS, _REGULAR, _SELL):
        return None
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        return None
    try:
        x1, y1, x2, y2 = map(float, expected)
    except (TypeError, ValueError, OverflowError):
        return None
    width, height = x2 - x1, y2 - y1
    if not (math.isfinite(width) and math.isfinite(height) and width >= 18 and height >= 14):
        return None
    pad_x, pad_y = (.5, .5) if key == _ICON else (.35, 1.5)
    x0 = max(0, round(x1 - width * pad_x))
    y0 = max(0, round(y1 - height * pad_y))
    right = min(rgb.shape[1], round(x2 + width * pad_x))
    bottom = min(rgb.shape[0], round(y2 + height * pad_y))
    if right - x0 < .65 * width or bottom - y0 < .65 * height:
        return None
    crop = rgb[y0:bottom, x0:right]
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    shape = ((x1 + x2) / 2 - x0, (y1 + y2) / 2 - y0, width, height)
    if key == _ICON:
        hits = _icon(gray, *shape)
    else:
        hits = _tabs(key, crop, gray, *shape)
    best = max(hits, key=lambda hit: hit[3], default=None)
    if best is None and key == _ICON:
        # Snow can obscure the corners, and midtones on a dark background
        # can join the book to its top stroke. Recheck the same geometry
        # in brighter ink regardless of the surrounding pixels.
        best = max(_icon(gray, *shape, threshold=202), key=lambda hit: hit[3], default=None)
    if best is None and key == _ICON:
        # A bright band behind the sidebar can join the stroke at 162
        # while the frame fades below 202. Require one consistent glyph.
        low, high = (list(_icon(gray, *shape, threshold=level)) for level in (180, 190))
        if (len(low) == len(high) == 1 and abs(low[0][2] - high[0][2]) <= .05
                and math.dist(low[0][:2], high[0][:2]) <= 1.5):
            best = low[0]
    if best is None:
        return None
    x, y, scale, confidence = best
    return x + x0, y + y0, scale, float(confidence)
