"""Find a complete merchant panel in one RGB client frame, without screen I/O.

Both the observed stacked shop and the original single-row layout require a
complete set of frames. Verify merchant, item, price, amount and button
labels on the same image before acting.
No position or previous detection is used as a fallback.
"""
from itertools import chain

import cv2
import numpy as np

from panel_frames import Box, frames


_CLOSE = "merchantShopCloseButton"
_DETAIL = "merchantShopproductDetailPanel"
_ROW = "merchantShopProductListRoot"
_CONTROLS = ("merchantShopPurchaseButton", "merchantShopPurchaseAmountBox",
             "merchantShopSetToMaxButton")
_CARDS = tuple(f"merchantShopItem[{i}]" for i in range(1, 6))
NAMES = frozenset((_CLOSE, _DETAIL, _ROW, *_CONTROLS, *_CARDS))
STOCK = "merchantShopStock"
STACKED_NAMES = NAMES | {STOCK}


def _lettering(mask, box, *, amount=False):
    """Return ink width/height inside a border, excluding empty or solid fills."""
    pad = max(3, round(.10 * min(box.h, box.w)))
    body = mask[box.t+pad:box.b-pad, box.l+pad:box.r-pad]
    x, y, w, h = cv2.boundingRect(body)
    if h < 5 or w < 2 or not .03*w*h <= cv2.countNonZero(body) <= .74*w*h:
        return 0.
    if amount:
        # A Max batch can have several digits. Require one centred row of
        # intact glyphs; event_inventory still verifies the exact number,
        # currency and total in both the quote and the post-hover frame.
        height, width = body.shape
        if (min(x, y, width-x-w, height-y-h) <= 0 or w > .92*width
                or not .23*height <= h <= .78*height or abs(2*x+w-width) > .20*width
                or abs(2*y+h-height) > .22*height):
            return 0.
        letters = cv2.connectedComponentsWithStats(body)[2][1:]
        if not 1 <= len(letters) <= 9 or any(ch < .75*h or cw > 1.15*h
                                            for _, _, cw, ch, _ in letters):
            return 0.
    return w/h


def _rows(boxes, count):
    """Group controls by matching top and bottom edges, including any extras."""
    for first in boxes:
        tolerance = max(2, round(.10 * first.h))
        peers = [box for box in boxes if abs(first.t-box.t) <= tolerance
                 and abs(first.b-box.b) <= tolerance]
        if len(peers) != count or peers[0] != first:
            continue
        gaps = [b.l-a.r for a, b in zip(peers, peers[1:])]
        if min(gaps) > 0 and max(gaps) <= .08 * (peers[-1].r-first.l):
            yield peers


def _crosses(mask, row, detail):
    """Look for a detached diagonal X above the right edge of the details."""
    left = row.r - round(.12 * row.w)
    top = max(0, detail.t - round(.18 * row.w))
    strip = mask[top:detail.t, left:min(mask.shape[1], row.r + round(.04*row.w))]
    if not strip.size:
        return
    _, labels, stats, _ = cv2.connectedComponentsWithStats(strip)
    for i, stat in enumerate(stats[1:], 1):
        x, y, w, h, area = map(int, stat)
        if not (max(8, .012*row.w) <= h <= .095*row.w and .55 <= w/h <= 1.45
                and .08 <= area/(w*h) <= .63):
            continue
        yy, xx = np.nonzero(labels[y:y+h, x:x+w] == i)
        u, v = xx/(w-1), yy/(h-1)
        if (np.mean(np.minimum(abs(u-v), abs(1-u-v)) < .20) < .84
                or not all(np.any((abs(u-a) < .25) & (abs(v-b) < .25))
                           for a in (0, 1) for b in (0, 1))):
            continue
        yield Box(left+x, top+y, left+x+w, top+y+h)


def _close(mask, boxes, row, detail):
    crosses = list(_crosses(mask, row, detail))
    if len(crosses) != 1:
        return None
    mark = crosses[0]
    pad = max(2, round(.23 * mark.h))
    button = Box(mark.l-pad, mark.t-pad, mark.r+pad, mark.b+pad)
    for box in boxes:
        if (box.l < mark.l and box.r > mark.r and box.t < mark.t and box.b > mark.b
                and .7 <= box.w/box.h <= 1.4 and box.h <= 3*mark.h):
            button = box
            break
    if button.t <= 0 or button.r >= mask.shape[1] or button.b > detail.t:
        return None

    # Require a central heading aligned to the cross. Avoid long horizontal
    # separators and isolated indicators in an otherwise empty title bar.
    margin = round(.10 * row.w)
    bar = mask[button.t:detail.t, row.l+margin:row.r-margin]
    stats = cv2.connectedComponentsWithStats(bar)[2][1:]
    glyphs = [(int(x), int(x+w)) for x, y, w, h, _ in stats
              if .4*mark.h <= h <= 1.9*mark.h and 1 < w <= .25*row.w
              and abs(2*(y+button.t)+h-mark.t-mark.b) <= mark.h]
    if len(glyphs) < 2:
        return None
    start, end = min(l for l, _ in glyphs), max(r for _, r in glyphs)
    if end-start < mark.w or abs(start+end-bar.shape[1]) > .30*row.w:
        return None
    return button


def _layouts(mask, boxes):
    controls = list(_rows(boxes, 3))
    for cards in _rows(boxes, 5):
        row = Box(cards[0].l, min(c.t for c in cards), cards[-1].r, max(c.b for c in cards))
        if (row.w < .30 * min(mask.shape)
                or max(c.w for c in cards) > 1.15 * min(c.w for c in cards)
                or not all(.7 <= c.w/c.h <= 7 and _lettering(mask, c) for c in cards)):
            continue
        align = max(3, round(.026 * row.w))
        for buttons in controls:
            purchase, amount, maximum = buttons
            if (abs(maximum.r-row.r) > align or not 0 < row.t-max(c.b for c in buttons) <= .10*row.w
                    or purchase.w <= amount.w or purchase.w <= maximum.w
                    or _lettering(mask, purchase) < 1.4 or not _lettering(mask, amount, amount=True)
                    or _lettering(mask, maximum) < 1.1):
                continue
            for detail in boxes:
                if (abs(detail.r-row.r) > align or not .34 <= detail.w/row.w <= .84
                        or not 0 < purchase.t-detail.b <= .10*row.w
                        or not .10*row.w <= detail.h <= row.w
                        or min(abs(purchase.l-row.l), abs(purchase.l-detail.l)) > align
                        or not _lettering(mask, detail)):
                    continue
                previews = [box for box in boxes if abs(box.l-row.l) <= align
                            and abs(box.t-detail.t) <= align and 0 < detail.l-box.r <= 2*align
                            and min(abs(box.b-detail.b), abs(box.b-purchase.b)) <= align]
                if len(previews) != 1:
                    continue
                close = _close(mask, boxes, row, detail)
                if close:
                    yield {_ROW: row, _CLOSE: close, _DETAIL: detail,
                           **dict(zip(_CONTROLS, buttons)), **dict(zip(_CARDS, cards))}


def _brackets(brightness, rect, scale, *, coloured=False, under_cursor=False):
    """The Close hover alone can obscure the top right of the detail frame."""
    l, t, r, b = rect
    size = max(4, round(5 * scale))
    edge = max(2, round(2.4 * scale))
    pad = max(1, round(.7 * scale))
    tile = brightness[t-pad:b+pad, l-pad:r+pad]
    if min(tile.shape) < 3 * size:
        return False
    corners = (tile, tile[::-1], tile[::-1, ::-1], tile[:, ::-1])
    for part in corners[:3 if under_cursor else 4]:
        # A scale change can round the projected frame in either direction.
        # Both strokes must survive across the interior span of each corner.
        stop = pad + edge
        span = slice(pad+1, pad+size)
        vertical = part[span, :stop]
        horizontal = part[:stop, span]
        pivot = int(part[:stop, :stop].max())
        if pivot < (80 if coloured else 145):
            return False
        middle = int(np.median(part[stop+1:pad+size+2, stop+1:pad+size+2]))
        floor = max(middle + 30, pivot * .55)
        if (min(horizontal.max(axis=0).min(), vertical.max(axis=1).min()) < floor
                or middle >= pivot * .76):
            return False
    return True


def _scroll_line(rgb, strip, y):
    """The hover cursor can put one narrow halo across the dark scrollbar."""
    row = rgb[y, strip.l:strip.r]
    if row[0].max() >= 135:
        return False
    changed = np.flatnonzero((row != row[0]).any(axis=1))
    if not len(changed):
        return True
    start, end = int(changed[0]), int(changed[-1]) + 1
    span = end - start
    if (span != len(changed) or not 8 <= span <= .035 * strip.w
            or min(start, strip.w-end) < span):
        return False
    # Require the glow's peak to line up with a single compact white
    # cursor below the bar. A gap or a stray bright pixel is not enough.
    patch = rgb[y:y+span, strip.l+start:strip.l+end].min(axis=2)
    peak = int(patch[0].argmax())
    if patch[0, peak] < int(row[0].max()) + 30:
        return False
    parts = cv2.connectedComponentsWithStats((patch >= 225).astype(np.uint8))[2][1:]
    if len(parts) != 1:
        return False
    x, top, w, h, area = parts[0]
    return (0 < x <= peak < x+w < span and 0 < top < top+h < len(patch)
            and 3 <= min(w, h) <= max(w, h) <= .7 * span and area >= .08 * span**2)


def _scroll_strip(rgb, white, strip):
    """A one-pixel scrollbar can interrupt both lower corner strokes."""
    left, top = strip.l - 4, strip.t - 4
    if left < 0 or top < 0 or strip.b + 4 > len(white) or strip.r + 4 > white.shape[1]:
        return []
    bottom = range(strip.b - round(.18 * strip.h), strip.b)
    gaps = [y for y in bottom if _scroll_line(rgb, strip, y)]
    if len(gaps) != 1:
        return []
    y = gaps[0]
    # Bridge only existing strokes on both sides of this exact line. Keep
    # the original mask for all buttons, product cards and text checks.
    strokes = white[y-1] & white[y+1]
    if not (strokes[strip.l] and strokes[strip.r-1]):
        return []
    # The translucent tips of the lower horizontal arms reach 162–164
    # over dark scenes. Account for that only in the strip detector.
    tile = cv2.inRange(rgb[top:strip.b + 4, left:strip.r + 4], (160,) * 3, (255,) * 3)
    tile[y-top, 4:-4] = strokes[strip.l:strip.r]
    return [Box(b.l + left, b.t + top, b.r + left, b.b + top) for b in frames(tile)]


def _stacked(rgb, *, closing=None):
    """Two enclosing brackets anchor the shop observed in Nightcap.

    At 1808 x 1018 the main frame measures 895 x 305. Its product strip
    is a separate 895 x 50 frame. Locate both, then verify every inner
    frame before exposing any control. Screen coordinates are never fixed.
    """
    white = cv2.inRange(rgb, (165,) * 3, (255,) * 3)
    boxes = frames(white)
    bodies = boxes
    if closing:
        # Only the X may use this path. With a hand over the outer join,
        # frames() loses the body even when all four outer brackets remain.
        row = Box(*closing[_ROW])
        scale = row.w / 895
        body = Box(row.l, closing[_DETAIL][1] - round(4*scale), row.r,
                   closing[_CONTROLS[0]][3] + round(5*scale))
        if not _brackets(rgb.max(axis=2), body, scale):
            return
        bodies = [body]
    for body in bodies:
        if body.w < .30 * min(white.shape) or not .334 < body.h/body.w < .348:
            continue
        scale = body.w / 895

        def measured(x, y, w, h):
            return Box(body.l + round(x*scale), body.t + round(y*scale),
                       body.l + round((x+w)*scale), body.t + round((y+h)*scale))

        strip = measured(0, 308, 895, 50)

        def aligned(box):
            return all(abs(a-b) <= max(2, 2*scale) for a, b in zip(box, strip))

        rows = [box for box in boxes if aligned(box)]
        if not rows:
            rows = [box for box in _scroll_strip(rgb, white, strip) if aligned(box)]
        if len(rows) != 1 or body.t <= 32*scale:
            continue
        row = rows[0]
        preview = measured(5, 4, 207, 208)
        detail = measured(219, 4, 672, 208)
        amount = measured(5, 218, 335, 30)
        maximum = measured(349, 218, 188, 30)
        purchase = measured(5, 254, 576, 46)
        stock = measured(25, 181, 166, 20)
        cards = [measured(5+179*i, 313, 170, 40) for i in range(5)]
        brightness = rgb.max(axis=2)
        if (not _brackets(brightness, detail, scale, under_cursor=bool(closing))
                or not all(_brackets(brightness, box, scale)
                           for box in (preview, amount, maximum, purchase, stock))
                or not all(_brackets(brightness, box, scale, coloured=True) for box in cards)):
            continue
        ink = (brightness > 125).astype(np.uint8)
        if (not _lettering(white, amount, amount=True)
                or not all(_lettering(ink, box) for box in (detail, stock, maximum, purchase, *cards))):
            continue
        close = _close(white, boxes, row, detail)
        if close:
            # The close target fills the end of the title bar. Stay below
            # and to the left of the glyph when rechecking its diagonal.
            close = close._replace(l=close.l-round(3*scale))
            yield {_ROW: row, _CLOSE: close, _DETAIL: detail, STOCK: stock,
                   **dict(zip(_CONTROLS, (purchase, amount, maximum))), **dict(zip(_CARDS, cards))}


def locate(rgb) -> dict[str, tuple[int, int, int, int]] | None:
    """Return one complete layout or None if absent or ambiguous."""
    if (not isinstance(rgb, np.ndarray) or rgb.ndim != 3 or rgb.shape[2] != 3
            or rgb.dtype != np.uint8 or min(rgb.shape[:2]) < 160):
        return None
    mask = cv2.bitwise_not(cv2.inRange(rgb, (0, 0, 0), (134, 134, 134)))
    layouts = chain(_stacked(rgb), _layouts(mask, frames(mask)))
    first = next(layouts, None)
    if first is None or next(layouts, None) is not None:
        return None
    return {name: tuple(rect) for name, rect in first.items()}


def same_close(rgb, regions):
    """Require the same X, title, strip, cards and controls after hover."""
    if regions.keys() != STACKED_NAMES:
        return False
    close = Box(*regions[_CLOSE])
    # Only the white hand under the left edge of the X can account for a
    # missing inner corner. Require one compact shape below the actual X.
    tile = rgb[close.t:close.b+2*close.h, close.l-close.w:close.r]
    if tile.shape[:2] != (close.h*3, close.w*2):
        return False
    parts = cv2.connectedComponentsWithStats((tile.min(2) > 223).astype(np.uint8))[2][1:]
    if sum(.55*close.w <= x <= close.w and .5*close.h <= y <= close.h
           and .5*close.w <= w <= close.w and .8*close.h <= h <= 1.5*close.h
           and .35*w*h < area < .8*w*h for x, y, w, h, area in parts) != 1:
        return False
    # A second full panel, including an ambiguous pair, invalidates this check.
    mask = cv2.bitwise_not(cv2.inRange(rgb, (0, 0, 0), (134, 134, 134)))
    if next(_stacked(rgb), None) or next(_layouts(mask, frames(mask)), None):
        return False
    return next(_stacked(rgb, closing=regions), None) == regions
