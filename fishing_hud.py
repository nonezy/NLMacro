"""Fishing panel signals. Reel measurements use a normalized client crop."""
import re

import cv2
import numpy as np

import ocr


HUD_SIZE = (428, 53)


def ui_word(label):
    return re.sub(r"[^a-z]", "", label.casefold())


def panel_heading(rgb):
    enlarged = cv2.resize(rgb, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return ui_word(ocr.read_word(enlarged)) == "fishing"


def button_ink(rgb):
    """Measure Fish, Exit and neutral ink in one RGB crop, without integer wrap-around."""
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 8):
        return 0., 0., 0.
    r, g, b = cv2.split(rgb)
    blue = (b >= 140) & (cv2.subtract(b, cv2.max(r, g)) > 30)
    red = (r >= 140) & (cv2.subtract(r, g) > 50) & (cv2.subtract(r, b) > 20)
    white = cv2.inRange(rgb, (225,) * 3, (255,) * 3)
    return float(blue.mean()), float(red.mean()), cv2.countNonZero(white)/white.size


def button_word(rgb):
    """Only a legible Fish or Exit label identifies the fishing button."""
    height, width = rgb.shape[:2]
    if height < 8 or width < 24:
        return None
    centre = rgb[height // 6:height * 5 // 6, width // 4:width * 3 // 4]
    bright = centre.max(axis=2) >= 145
    if bright.mean() < 0.012:
        return None
    enlarged = cv2.resize(centre, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    label = ui_word(ocr.read_word(enlarged))
    if label not in ("fish", "exit"):
        mask = np.repeat((bright.astype(np.uint8) * 255)[..., None], 3, axis=2)
        label = ui_word(ocr.read_word(cv2.resize(mask, None, fx=3, fy=3)))
    return {"fish": "fish", "exit": "line"}.get(label)


def runs(mask):
    edges = np.diff(np.r_[False, mask, False].astype(np.int8))
    return zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))


def _pointer(frame):
    """Locate the foot of the arrow even when its top diamond is still rising."""
    white = cv2.inRange(frame[:37], (172,) * 3, (255,) * 3)
    # The pointer is a small bright glyph against a shaded panel. Snow and
    # studded floors can also leave a diamond-like island above a coloured edge.
    if cv2.countNonZero(white) > .20 * white.size:
        return None
    ledges = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((1, 15), np.uint8))
    _, _, components, _ = cv2.connectedComponentsWithStats(ledges)
    found = []
    for x, y, width, height, area in components[1:].tolist():
        if not (15 <= width <= 29 and height <= 4 and 14 <= y <= 34):
            continue
        mid = x + width // 2
        # The short horizontal foot has a pair of white chevrons above it.
        chevrons = white[y-14:y, mid-6:mid+6]
        if chevrons.any(axis=1).sum() >= 8 and cv2.countNonZero(chevrons) > 24:
            found.append((x + (width-1)/2, y + height))
    if found:
        return found[0] if len(found) == 1 else None

    # In a low-detail frame the bright core may be the only connected mark.
    # Require an isolated compact shape and use the settled track position.
    _, _, components, _ = cv2.connectedComponentsWithStats(white[:25])
    cores = [x + (w-1)/2 for x, y, w, h, area in components[1:].tolist()
             if 5 <= w <= 15 and 8 <= h <= 16 and y <= 9 and area > .45 * w * h]
    if len(cores) != 1:
        return None
    center = round(cores[0])
    area = frame[:25, max(0, center-18):center+19].min(axis=2)
    if np.count_nonzero(area >= 210) < 15 or np.median(area) > 140:
        return None
    return cores[0], 30


def reel_geometry(rgb):
    """Return pointer X and [left, right) of a single unambiguous colour zone.

    Read just below the arrow to avoid the Ready caption. The target changes
    colour where it crosses the progress fill, so each side needs its own
    estimate of the background. Every input here comes from the same frame.
    """
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.ndim != 3
            or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 12):
        return None
    if rgb.shape[1::-1] != HUD_SIZE:
        rgb = cv2.resize(rgb, HUD_SIZE, interpolation=cv2.INTER_AREA)
    position = _pointer(rgb)
    if position is None:
        return None
    marker, baseline = position
    # The median suppresses one-pixel borders and isolated particle effects.
    row = np.median(rgb[baseline+4:baseline+7], axis=0)
    coloured = (np.ptp(row, axis=1) > 24) & (row.max(axis=1) >= 70)
    mid = round(marker)
    fill = np.median(row[20:35], axis=0)
    coloured[:mid] &= np.abs(row[:mid] - fill).max(axis=1) > 22
    # A target can cover the entire right edge. Sample only uncoloured
    # pixels of the remaining track. If there are none, reject a seamless
    # continuation of the fill instead of treating the target as background.
    empty = row[mid:409][~coloured[mid:409]]
    background = np.median(empty, axis=0) if len(empty) else fill
    coloured[mid:] &= np.abs(row[mid:] - background).max(axis=1) > 22
    coloured[:19] = coloured[409:] = False
    connected = cv2.morphologyEx(coloured[None, :].astype(np.uint8),
                                 cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))
    zones = [(int(l), int(r)) for l, r in runs(connected[0]) if 18 <= r-l <= 116]
    if len(zones) != 1:
        return None
    return (marker, *zones[0])


def result_frame(rgb, close):
    """Check the four result-panel corners and the white close X."""
    if min(rgb.shape[:2]) < 20:
        return False
    light = rgb.min(axis=2) >= 165
    height, width = light.shape
    long = max(8, round(width * 0.029))
    thick = max(5, round(height * 0.016))
    top, bottom = light[:thick], light[-thick:]
    if not all((zone.sum(axis=1) >= long * 0.7).any() for zone in
               (top[:, :long], top[:, -long:], bottom[:, :long], bottom[:, -long:])):
        return False
    x, y = close
    rad = max(3, round(width * 0.018))
    if not (rad + 2 <= x < width - rad - 2 and rad + 2 <= y < height - rad - 2):
        return False
    return all(
        sum(light[y + dy * r, x + dx * r] for r in range(rad - 2, rad + 1)) >= 2
        for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1))
    )
