"""The 1080p FishSol HUD measurements, used with MMacro's window capture."""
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


def reel_geometry(rgb):
    """Read the white arrow and the colored target interval from one HUD frame."""
    if rgb.shape[1::-1] != HUD_SIZE:
        rgb = cv2.resize(rgb, HUD_SIZE, interpolation=cv2.INTER_NEAREST)
    white = rgb.min(axis=2) >= 220
    markers = [(left + right - 1) / 2 for left, right in runs(white[7]) if 4 <= right - left <= 14]
    if len(markers) != 1:
        return None
    marker = markers[0]
    x = int(marker)
    if not white[16, max(0, x - 2):x + 3].any():
        return None
    track = rgb[[34, 49]].astype(np.int16)
    highlighted = (track.max(axis=2) >= 65) & (np.ptp(track, axis=2) >= 32)
    if marker > 31:
        highlighted &= np.abs(track - track[:, 15:16]).max(axis=2) > 24
    zone = highlighted.any(axis=0)
    zone[:10] = zone[415:] = False
    merged = []
    for left, right in runs(zone):
        if merged and left - merged[-1][1] <= 5:
            merged[-1] = merged[-1][0], right
        else:
            merged.append((left, right))
    plausible = [(left, right) for left, right in merged if 25 <= right - left <= 105]
    if not plausible:
        return None
    left, right = max(plausible, key=lambda pair: pair[1] - pair[0])
    return marker, left, right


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
