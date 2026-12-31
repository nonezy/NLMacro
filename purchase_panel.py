"""Locate Flarg's order form from its visible frame, independent of resolution.

The reference is a partial capture, not a full client. The top border and
both sides supply the transform. Never infer a click from the client size.
"""
from dataclasses import dataclass

import cv2
import numpy as np


PREFIX = "fishingShopBuyConfirm"
# Measurements relative to the 424 px top border in the Lucky Potion capture.
_CONTROLS = {
    PREFIX + "Header": (122, 3, 304, 27),
    PREFIX + "CloseButton": (400, 6, 420, 24),
    PREFIX + "AmountBox": (269, 69, 365, 107),
    PREFIX + "AmountLabel": (271, 115, 363, 136),
    PREFIX + "Button": (231, 143, 402, 177),
}
NAMES = frozenset(_CONTROLS)


@dataclass(frozen=True)
class Dialog:
    image: np.ndarray
    x: int
    y: int
    width: int
    product: np.ndarray | None = None

    def scaled(self, rect):
        return tuple(round(p * self.width / 424) for p in rect)

    def box(self, name):
        left, top, right, bottom = self.scaled(_CONTROLS[name])
        return self.x + left, self.y + top, self.x + right, self.y + bottom

    def crop(self, name):
        left, top, right, bottom = self.scaled(_CONTROLS[name])
        return self.image[top:bottom, left:right]


def _plausible(frame):
    # Check the vertical sides, item preview, and editable amount box.
    # This rejects the smaller two-button Sell Confirm frame, text-only
    # banners, and a clipped page behind an overlay.
    panel = cv2.resize(frame, (424, 202), interpolation=cv2.INTER_LINEAR)
    light = cv2.inRange(panel, (90,) * 3, (255,) * 3)

    def tall(x, y, end, threshold=90):
        # Downsampling a 598 px dialog can turn a one-pixel field edge
        # from 94 to 40. Measure contrast on the original scanlines.
        height, width = frame.shape[:2]
        top, bottom = round(y * height / 202), round(end * height / 202)
        left, right = max(0, round((x-3) * width / 424)), round((x+4) * width / 424)
        strip = frame[top:bottom, left:right].min(axis=2)
        # A bright background alone is not a border.
        contrast = np.ptp(strip, axis=1)
        return ((strip.max(axis=1) >= threshold) & (contrast > 32)).mean() > .70

    if not (tall(0, 3, 195) and tall(423, 3, 195)
            and tall(22, 36, 185) and tall(202, 36, 185)):
        return False
    # The field uses a dimmer, single-pixel outline than the outer frame.
    if not (tall(269, 72, 104, 48) and tall(364, 72, 104, 48)):
        return False
    title = light[7:24, 114:310]
    x_icon = light[7:23, 402:418]
    return (.09 < title.mean()/255 < .62 and .04 < x_icon.mean()/255 < .55
            and light[30:37, 26:198].any(axis=0).mean() > .72)


def locate(rgb, origin=(0, 0)):
    """Find a single intact order dialog, rejecting ambiguous candidates."""
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3):
        return None
    h, w = rgb.shape[:2]
    if h < 130 or w < 260:
        return None
    edges = cv2.inRange(rgb, (115,) * 3, (255,) * 3)
    # A border may contain short gaps in a compressed capture.
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((1, 3), np.uint8))
    bars = cv2.morphologyEx(edges, cv2.MORPH_OPEN, np.ones((1, 251), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(bars, connectivity=8)
    found = None
    for left, top, width, thick, _ in stats[1:].tolist():
        if width < 260 or thick > .018 * width:
            continue
        y = top + thick // 2
        bottom = y + round(202 * width / 424)
        if bottom > h:
            continue
        frame = rgb[y:bottom, left:left+width]
        if _plausible(frame):
            if found is not None:
                return None
            found = Dialog(frame, origin[0] + left, origin[1] + y, width)
    return found
