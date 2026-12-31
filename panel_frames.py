"""Locate rectangular frames by matching oriented corner strokes in a binary mask."""

from typing import NamedTuple

import cv2
import numpy as np


class Box(NamedTuple):
    l: int
    t: int
    r: int
    b: int

    @property
    def w(self):
        return self.r - self.l

    @property
    def h(self):
        return self.b - self.t


def frames(mask):
    """Pair four oriented corner strokes. The long edges can be translucent."""
    height, width = mask.shape
    arm = 7 if min(height, width) >= 900 else 5
    horizontal = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, arm), np.uint8))
    vertical = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((arm, 1), np.uint8))
    joints = cv2.bitwise_and(horizontal, vertical)
    contours = cv2.findContours(joints, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    if len(contours) > 2500:
        return []
    corners = [[], [], [], []]
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if max(w, h) >= arm or x < 1 or y < 1 or x+w >= width or y+h >= height:
            continue
        row, col = horizontal[y+h//2], vertical[:, x+w//2]
        if row[x-1] == row[x+w] or col[y-1] == col[y+h]:
            continue  # a crossing, straight stroke or blob
        right = bool(row[x-1])
        bottom = bool(col[y-1])
        corners[right + 2*bottom].append((x+w if right else x, y+h if bottom else y))
    tl, tr, bl, br = corners
    if not all(corners) or max(map(len, corners)) > 250:
        return []

    # Allow one pixel of antialiasing at a joint. Use the nearest complete
    # rectangle at each origin, never a union of neighbouring card corners.
    ends = {(x+dx, y+dy) for x, y in br for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    boxes = []
    for l, t in tl:
        rights = [x for x, y in tr if abs(y-t) <= 1 and x-l >= 2*arm]
        bottoms = [y for x, y in bl if abs(x-l) <= 1 and y-t >= 2*arm]
        options = [Box(l, t, r, b) for r in rights for b in bottoms
                   if (r, b) in ends and .4 <= (r-l)/(b-t) <= 20]
        if options:
            boxes.append(min(options, key=lambda a: a.w*a.h))
    return sorted(boxes)
