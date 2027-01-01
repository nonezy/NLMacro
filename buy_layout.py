"""Read the Buy tab of the Fishing Shop in one client frame.

The Sell page has a similar header and square fish tiles. Look for an active
Buy label, its enclosing list, and a complete top-left offer. A grid alone
cannot identify the action that opens the order form.
"""
import cv2
import numpy as np

import ocr
from panel_frames import Box, frames
import shop_layout


GRID = "fishingShopBuyPageFrame"
SLOT = "fishingShopBuyItem[1,1]"
PURCHASE = "fishingShopBuyPurchaseButton"
NAMES = frozenset((GRID, SLOT, PURCHASE))


def _tab(rgb, area, name, active):
    mid = (area.l + area.r) // 2
    pad = max(2, round(.10 * area.h))
    tile = rgb[area.t+pad:area.b-pad, mid-area.h:mid+area.h]
    if not tile.size:
        return False
    r, g, b = cv2.split(tile)
    white = (r > 165) & (g > 165) & (b > 165)
    aqua = (b > 145) & (g > 115) & (cv2.subtract(b, r) > 35) & (cv2.subtract(g, r) > 24)
    if active:
        if aqua.mean() < .018 or aqua.sum() < white.sum():
            return False
    elif white.mean() < .018 or aqua.sum() > white.sum():
        return False
    return ocr.read_word(tile).strip().lower() == name


def _action(rgb, button):
    pad = max(3, round(.15 * button.h))
    inside = rgb[button.t+pad:button.b-pad, button.l+pad:button.r-pad]
    # A white hand next to the turquoise label can be read as "+Purchase".
    # Find the text by colour but still OCR the original full word.
    r, g, b = cv2.split(inside)
    ink = (b > 145) & (g > 115) & (cv2.subtract(b, r) > 35) & (cv2.subtract(g, r) > 24)
    x, y, w, h = cv2.boundingRect(ink.astype(np.uint8))
    if not (.20 * button.h < h < .70 * button.h and 2.3*h < w < 8*h):
        return False
    label = inside[max(0, y-3):y+h+3, max(0, x-4):x+w+4]
    return ocr.read_word(label).strip().lower() in ("purchase", "purchose")


def _tabs(grid, boxes, w, h):
    seen = [tab for tab in boxes if .41*grid.w < tab.w < .54*grid.w
            and .03*grid.h < tab.h < .09*grid.h and 0 <= grid.t-tab.b < .04*grid.h
            and grid.l-4 <= tab.l and tab.r <= grid.r+4]
    if len(seen) == 2:
        return sorted(seen)
    if len(seen) > 2:
        return None
    # In real Sell captures the tabs have much dimmer outlines than the
    # grid. Use the measured header only when the grid matches it. Both
    # labels and their selected states are still mandatory.
    expected = [shop_layout.bounds(key, w, h) for key in ("fishingShopBuyTab", "fishingShopSellTab")]
    if not all(expected):
        return None
    left, right = (Box(*area) for area in expected)
    if (abs(grid.l-left.l) > 4 or abs(grid.r-right.r) > 4 or not 0 <= grid.t-left.b < .04*grid.h
            or any(min(abs(box.l-left.l), abs(box.l-right.l)) > 4 for box in seen)):
        return None
    return left, right


def _layout(rgb, boxes):
    h, w = rgb.shape[:2]
    for grid in boxes:
        if not (.25*w < grid.w < .55*w and .32*h < grid.h < .63*h
                and grid.l < w//2 < grid.r and grid.t < h//2 < grid.b):
            continue
        tabs = _tabs(grid, boxes, w, h)
        if not tabs:
            continue
        left, right = tabs
        if (left.r >= right.l or abs(left.t-right.t) > 3 or abs(left.b-right.b) > 3
                or not _tab(rgb, left, "buy", True) or not _tab(rgb, right, "sell", False)):
            continue
        # The card visible behind the local Lucky order is 116 x 149.
        # Locate its actual four corners, never click a projected centre.
        cards = [cell for cell in boxes if 0 < cell.l-grid.l < .05*grid.w
                 and 0 < cell.t-grid.t < .07*grid.h and .18*grid.w < cell.w < .26*grid.w
                 and 1.10*cell.w < cell.h < 1.5*cell.w and cell.b < grid.b]
        if len(cards) != 1:
            continue
        result = {GRID: tuple(grid), SLOT: tuple(cards[0])}
        buttons = [box for box in boxes if box.r <= grid.l and grid.l-box.r < .10*grid.w
                   and .20*grid.w < box.w < .50*grid.w and .045*grid.h < box.h < .13*grid.h
                   and abs(box.b-grid.b) < .05*grid.h and _action(rgb, box)]
        if len(buttons) == 1:
            result[PURCHASE] = tuple(buttons[0])
        yield result


def locate(rgb):
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 360):
        return None
    # At 900p the scenery and item description show through at 135–150.
    # Keep them separate from the brighter grid and Purchase corners.
    mask = cv2.bitwise_not(cv2.inRange(rgb, (0, 0, 0), (164, 164, 164)))
    layouts = _layout(rgb, frames(mask))
    first = next(layouts, None)
    if first is None or next(layouts, None) is not None:
        return None
    return first
