"""Find a single centred dialogue response without mistaking a middle option for one."""

import cv2
import numpy as np
import ocr


SINGLE = "dialogueChoice[1 of 1]"


def flarg_response(dialog, row_top):
    """Return one choice relative to the dialogue, never a quest's Exit."""
    if (not isinstance(dialog, np.ndarray) or dialog.dtype != np.uint8
            or dialog.ndim != 3 or dialog.shape[2] != 3
            or not 0 < row_top < dialog.shape[0]):
        return None
    result = locate(dialog[row_top:])
    if result is None:
        return None
    # In the laptop samples the caption starts just past the portrait.
    # The game font consistently renders 'a' as 'o' to the OCR model.
    w = dialog.shape[1]
    title = dialog[round(.022*w):round(.067*w), round(.242*w):round(.508*w)]
    if not title.size:
        return None
    word = "".join(ocr.read_word(title).lower().split()).replace("a", "o")
    if word != "coptoinflorg":
        return None
    l, t, r, b = result
    return l, t + row_top, r, b + row_top


def locate(rgb):
    """Inspect the entire response strip, including both sides of the choice."""
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3):
        return None
    h, w = rgb.shape[:2]
    if h < 13 or w < 120 or not 11 < w / h < 23:
        return None
    # Each choice has a labelled interior and four bright corner strokes.
    # Check all colours together. A differently coloured Leave must count.
    hi = np.max(rgb, axis=2)
    lo = np.min(rgb, axis=2)
    ink = (hi >= 135) & ((hi - lo >= 47) | (lo >= 161))
    distance = max(2, round(.18 * h))
    near = cv2.dilate(ink.astype(np.uint8), np.ones((1, distance), np.uint8))
    top = near[:max(2, h // 5)].any(axis=0)
    bottom = near[-max(2, h // 5):].any(axis=0)
    bars = ink.sum(axis=0) >= max(3, round(.33 * h))
    candidates = np.flatnonzero(top & bottom & bars)
    if len(candidates) < 2:
        return None

    left, right = int(candidates[0]), int(candidates[-1]) + 1
    if right - left < .23 * w or abs(left + right - w) > .06 * w:
        return None
    # A row with internal corners is a group of choices. The two outer
    # edges alone say nothing about the number of options.
    band = max(2, h // 4)
    if np.any((candidates >= left+band) & (candidates < right-band)):
        return None
    centre = ink[band:h-band, left+band:right-band]
    if not centre.size or not .018 < centre.mean() < .60:
        return None
    # No neighbouring label or panel may be clipped off the returned box.
    outside = np.hstack((ink[band:h-band, :max(0, left-band)], ink[band:h-band, right+band:]))
    if outside.size and outside.mean() > .025:
        return None
    return left, 0, right, h
