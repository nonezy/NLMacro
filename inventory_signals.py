"""Visual cues in local Inventory captures. Inputs are RGB, with no screen I/O.

The caller still needs to check the Inventory title and selected item. A search
can replace the grid while the old item remains selected and Use stays bright.
"""

import cv2
import numpy as np


def _rgb(image):
    return (isinstance(image, np.ndarray) and image.dtype == np.uint8
            and image.ndim == 3 and image.shape[2] == 3 and image.size > 0)


def _framed(light, depth):
    """Look for the horizontal and vertical arms of at least three brackets."""
    hits = 0
    for y in (slice(depth), slice(-depth, None)):
        for x in (slice(depth), slice(-depth, None)):
            mark = light[y, x] >= 145
            horizontal = mark.sum(axis=1).max()
            vertical = mark.sum(axis=0).max()
            # Solid blocks have no empty space between the two strokes.
            if (min(horizontal, vertical) >= depth * .4
                    and .04 <= mark.mean() <= .45
                    and mark.sum() < .8 * horizontal * vertical):
                hits += 1
    return hits >= 3


def has_box(centre, rgb, pitch):
    """Check a complete card at a slot centre. Pitch is centre-to-centre."""
    if not _rgb(rgb):
        return False
    h, w = rgb.shape[:2]
    try:
        x, y = map(round, centre)
        if not 48 <= pitch <= min(w, h):
            return False
        radius = round(.49 * pitch)
    except (TypeError, ValueError, OverflowError):
        return False
    if not (radius <= x <= w - radius and radius <= y <= h - radius):
        return False
    card = rgb[y-radius:y+radius, x-radius:x+radius]
    # Potions have orange, violet or blue edges. Controllers have white edges.
    return _framed(card.max(axis=2), round(.20 * pitch))


def items_tab(rgb):
    """Read 'Use' from inventoryUseButton, including when its text is dim."""
    if not _rgb(rgb):
        return False
    h, w = rgb.shape[:2]
    if h < 16 or not 2.9 <= w / h <= 3.9:
        return False
    if not _framed(rgb.min(axis=2), round(.40 * h)):
        return False

    from ocr import read_word

    # The pointer can overlap the left stem of U. Try a tighter vertical
    # crop first, keeping the original inset for other render sizes.
    tight = rgb[round(.18 * h):round(.85 * h), round(.25 * w):round(.75 * w)]
    for crop in (tight, rgb[h // 8:7 * h // 8, w // 4:3 * w // 4]):
        word = read_word(cv2.resize(crop, None, fx=3, fy=3))
        if word.strip().casefold() == "use":
            return True
    # Near the Grail, faint world text shows through a disabled Use button.
    # Isolate grey strokes only on this dim label. The enabled state below
    # always uses the unmodified pixels and still requires bright white ink.
    if not 60 <= tight.max() <= 115:
        return False
    ink = tight.min(axis=2) >= 40
    if not .025 <= ink.mean() <= .48:
        return False
    clean = cv2.cvtColor(ink.astype(np.uint8) * 255, cv2.COLOR_GRAY2RGB)
    return read_word(cv2.resize(clean, None, fx=3, fy=3)).strip().casefold() == "use"


def use_lit(rgb):
    """Confirm bright lettering on a Use button, independently of its corners."""
    if not items_tab(rgb):
        return False
    h, w = rgb.shape[:2]
    # A pointer on the U is bright even over a disabled button. Require
    # white strokes in both remaining letters. The disabled word is grey.
    ink = rgb[round(.30*h):round(.80*h)].min(axis=2) > 215
    for left, right in ((.45, .56), (.56, .72)):
        letter = ink[:, round(left*w):round(right*w)]
        if np.count_nonzero(letter) < max(3, .05 * letter.size):
            return False
    return True
