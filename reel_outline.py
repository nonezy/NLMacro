"""Recognize the thin progress rail in a padded fishing HUD crop."""
from __future__ import annotations

import numpy as np


def visible(rgb: np.ndarray | None, new: bool = False) -> bool | None:
    """Check a rail cropped with one rail-height of padding on either side.

    None means there was no capture. A missing or clipped pair of edges is
    inconclusive and cannot establish a bite. Once the reel is active the
    interior may be filled, so only the two exterior transitions are required.
    """
    if rgb is None:
        return None
    if not isinstance(rgb, np.ndarray) or rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        return False
    height, width = rgb.shape[:2]
    if height < 12 or not 4 * height <= width <= 20 * height:
        return False

    # Both borders run nearly the full width. Look for an upwards and a
    # downwards step against the *outside* of the rail, wherever it has
    # moved within the padding. A bright floor has no such pair.
    white = np.minimum(np.minimum(rgb[:, :, 0], rgb[:, :, 1]), rgb[:, :, 2])
    levels = white.mean(axis=1)
    span = height / 3
    # Snow can lift the mean of a few white caption strokes above 100.
    # Count an extra stripe only if it also covers most of the row.
    bright = np.flatnonzero((levels >= 100) & ((white >= 100).mean(axis=1) > .5))
    if not bright.size or bright[-1] - bright[0] > 1.3 * span:
        return False
    pad = max(2, round(span / 6))
    changes = levels[pad:] - levels[:-pad]
    tops = np.flatnonzero(changes >= 32) + pad
    bottoms = np.flatnonzero(changes <= -32)
    for top in tops:
        for bottom in bottoms:
            if not 0.78 * span <= bottom - top <= 1.2 * span:
                continue
            # A scaled-down border can be spread across adjacent rows.
            # Accept a weaker second line only if both agree column by column.
            upper = white[top].astype(np.int16)
            lower = white[bottom].astype(np.int16)
            strong = upper if levels[top] > levels[bottom] else lower
            if (strong >= 120).mean() < 0.88:
                continue
            aligned = (upper - white[top - pad] >= 32) & (lower - white[bottom + pad] >= 32)
            if new:
                # A narrow target tick may interrupt the dark interior.
                # Compare all colours so saturated progress isn't called empty.
                centre = rgb[top + pad:bottom - pad + 1].max(axis=0).max(axis=1)
                aligned &= (upper - centre >= 32) & (lower - centre >= 32)
            if aligned.mean() >= 0.82:
                return True
    return False
