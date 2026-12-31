"""Find one framed, blue Play label paired with Changelogs in a client RGB frame.

The header can have its own set of separate corner strokes. Neither label
has a default screen position.
"""
from __future__ import annotations

import cv2
import numpy as np

import ocr
from panel_frames import frames as corner_frames


def _word(mask, allowed, channel=None):
    """Recognize the entire foreground, including any adjoining label suffix."""
    x, y, w, h = cv2.boundingRect(mask)
    if h < 7 or w < 12:
        return False
    ink = mask[y:y+h, x:x+w]
    if not .08 < cv2.countNonZero(ink) / ink.size < .72:
        return False
    pad = max(2, h // 8)
    line = cv2.copyMakeBorder(ink, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    text = ocr.read_word(cv2.cvtColor(line, cv2.COLOR_GRAY2RGB))
    if isinstance(text, str) and text.strip().casefold() in allowed:
        return True
    # A hard threshold can erase the thin strokes of the smaller font.
    # Re-read the same full word with its antialiased edge pixels intact.
    if channel is None or h > 25:
        return False
    pixels = channel[max(0, y-2):y+h+2, max(0, x-2):x+w+2]
    text = ocr.read_word(cv2.cvtColor(pixels, cv2.COLOR_GRAY2RGB))
    return isinstance(text, str) and text.strip().casefold() in allowed


def _labels(rgb, box):
    left, top, right, bottom = box
    w, h = right - left, bottom - top
    inset = max(3, h // 9)
    inner = rgb[top+inset:bottom-inset, left+inset:right-inset]
    red, green, blue = cv2.split(inner)
    ink = ((blue >= 165) & (cv2.subtract(blue, red) >= 70) & (blue > green)).astype(np.uint8) * 255
    x, y, tw, th = cv2.boundingRect(ink)
    if not (.1 * w <= tw <= .48 * w and .2 * h <= th <= .84 * h
            and 1.2 * th <= tw <= 4.7 * th
            and abs(x + tw / 2 + inset - w / 2) <= .075 * w
            and abs(y + th / 2 + inset - h / 2) <= .15 * h
            and x + inset >= max(.28 * w, w // 5 + 13)):
        return False
    # The colour mask alone would silently drop a differently coloured
    # suffix. Leave the left padding clear for a rendered hover cursor.
    suffix = inner[y:y+th, x+tw+max(2, th // 6):]
    if suffix.size and np.count_nonzero(suffix.max(axis=2) >= 165) > th:
        return False
    if not _word(ink, ("play", "ploy"), blue):
        return False

    # A separate, smaller label above the left part of the Play frame.
    # Exclude enclosing strokes but retain the first and last characters
    # even when the text spans nearly the full width of a narrow tile.
    above = rgb[top-h:top, left:left + round(.62 * w)]
    light = cv2.inRange(above, (115, 115, 115), (255, 255, 255))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(light)
    keep = ((stats[:, cv2.CC_STAT_AREA] >= 3) & (stats[:, cv2.CC_STAT_HEIGHT] <= .73 * h)
            & (stats[:, cv2.CC_STAT_WIDTH] <= .58 * w))
    keep[0] = False
    # In the current menu the left corners of the Changelogs frame sit
    # exactly on the crop boundary. Padding lets the detector see all four
    # joints. Only discard small corner strokes of this verified frame.
    padded = cv2.copyMakeBorder(light, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
    headers = [b for b in corner_frames(padded) if abs(b.l - 2) <= .04*w
               and .48*w <= b.w <= .61*w and .42*h <= b.h <= .65*h]
    if len(headers) == 1:
        frame = headers[0]
        x, y, cw, ch = stats[:, :4].T
        edge_x = (abs(x+2-frame.l) <= 2) | (abs(x+cw+2-frame.r) <= 2)
        edge_y = (abs(y+2-frame.t) <= 2) | (abs(y+ch+2-frame.b) <= 2)
        keep &= ~(edge_x & edge_y & (cw < .35*frame.h) & (ch < .35*frame.h))
    text = keep[labels].astype(np.uint8) * 255
    x, y, tw, th = cv2.boundingRect(text)
    if not (.19 * w <= tw <= .59 * w and 3.2 * th <= tw <= 10 * th
            and .13 * w < x + tw / 2 < .42 * w and .16 * h < y + th / 2 < .84 * h):
        return False
    return _word(text, ("changelogs", "chongelogs"), above.min(axis=2))


def locate(rgb: np.ndarray) -> tuple[int, int, int, int] | None:
    """Return one verified button in exclusive client coordinates, or None."""
    if (not isinstance(rgb, np.ndarray) or rgb.ndim != 3 or rgb.shape[2] != 3
            or rgb.dtype != np.uint8 or rgb.shape[0] < 60 or rgb.shape[1] < 120):
        return None

    # Outer and inner contours of a thick stroke can describe the same frame.
    # Try its outermost candidate first and count nearly identical outlines once.
    mask = cv2.bitwise_not(cv2.inRange(rgb, (0, 0, 0), (150, 150, 150)))
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    frames = set()
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if (w >= 110 and h >= 20 and 2.2 * h <= w <= 9 * h and y >= h
                and x > 0 and x + w < rgb.shape[1] and y + h < rgb.shape[0]
                and cv2.contourArea(c) >= .82 * w * h):
            frames.add((x, y, x + w, y + h))

    # The loading screen also uses separated corner strokes. They still
    # need four corners and the very same two labels as a continuous frame.
    for box in corner_frames(mask):
        if (box.w >= 110 and box.h >= 20 and 2.2 * box.h <= box.w <= 9 * box.h
                and box.t >= box.h):
            frames.add(tuple(box))

    found = None
    for box in sorted(frames, key=lambda b: b[2] - b[0], reverse=True):
        if found and max(abs(a - b) for a, b in zip(found, box)) <= max(3, (found[3] - found[1]) // 8):
            continue
        if _labels(rgb, box):
            if found:
                return None
            found = box
    return found
