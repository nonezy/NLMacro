"""Client-relative shop confirmations seen in full-window context."""

import cv2
import numpy as np

# The two Sell Confirm captures share a client size and crop origin. The
# opposite edge of Cancel was clipped. The caller mirrors Sell about the
# client centre and verifies both labels and the title with OCR.
_SELL = "fishingShopSellConfirmSellButton"


def bounds(name, width, height):
    """Return a measured, right/bottom-exclusive rect, or None if unverified."""
    if name == _SELL and (width, height) == (1808, 1018):
        return 620, 557, 889, 616

    # Buy uses a frame-relative transform in purchase_panel, never a fixed
    # client position. The original crop had no recorded client size.
    return None


def _colour(tile, primary):
    channel = tile[:, :, primary]
    others = cv2.max(tile[:, :, 1 - primary], tile[:, :, 2])
    return ((channel > 94) & (cv2.subtract(channel, others) > 40)).astype(np.uint8)


def button_text(tile, *, sell):
    """Keep only the green Sell or red Cancel text over translucent scenery."""
    mask = _colour(tile, 1 if sell else 0)
    x, y, w, h = cv2.boundingRect(mask)
    if not w or not h:
        return None
    if sell:
        word = mask * 255
    else:
        # Binarizing the thin red l makes it read as t on hover. Use the
        # same colour bounds, retaining the strength of the red strokes.
        red, green, blue = cv2.split(tile)
        word = cv2.subtract(red, cv2.max(green, blue))
    ink = cv2.copyMakeBorder(word[y:y+h, x:x+w], 4, 4, 5, 5, cv2.BORDER_CONSTANT)
    return cv2.cvtColor(ink, cv2.COLOR_GRAY2RGB)


def _button(mask, expected):
    """Four coloured corners surrounding a centred word, excluding the cursor."""
    h, w = mask.shape
    arm = round(.30 * h)
    for row in (mask[:arm], mask[-arm:]):
        if any(corner.sum() < .025 * arm * arm for corner in (row[:, :arm], row[:, -arm:])):
            return False
    pad = h // 2
    # A one-pixel coloured border may join the two lower corners.
    # Check corners above, but measure only the interior lettering.
    edge = max(1, round(.05 * h))
    word = mask[edge:-edge, pad:w - pad]
    x, y, width, height = cv2.boundingRect(word)
    return (abs(width / h - expected) <= .25 and .24 * h <= height <= .48 * h
            and abs(2*x + width - word.shape[1]) < .24 * h
            and abs(2*y + height - word.shape[0]) < .26 * h
            and .20 < word.sum() / (width * height) < .80)


def _pair(rgb, divider):
    """Measure Sell in the lower half and check its mirrored Cancel."""
    height, width = rgb.shape[:2]
    cx = width // 2
    # The separator above both actions is 0.42 button heights below the
    # centre. Its offset only seeds a search, including during animation.
    estimate = (divider - height / 2) / .42
    # Measure width separately: the client can be ultrawide. Require
    # a continuous rule with approximately symmetric sides.
    dark = np.flatnonzero(rgb[divider].min(axis=1) < 70)
    edges = np.searchsorted(dark, cx)
    if edges == 0 or edges == dark.size:
        return None
    x0, x1 = int(dark[edges - 1]) + 1, int(dark[edges])
    half_span = cx - x0
    if half_span < 3 * estimate or abs((x1 - cx) - half_span) > .10 * half_span:
        return None
    y0 = divider + round(.20 * estimate)
    y1 = divider + round(1.62 * estimate)
    if y1 > height or estimate < 15:
        return None
    green = _colour(rgb[y0:y1, x0:cx], 1)
    x, y, w, h = cv2.boundingRect(green)
    left, top = x0 + x, y0 + y
    right, bottom = left + w, top + h
    if (not .82 * estimate < h < 1.18 * estimate or not 3.8 * h < w < 7.0 * h
            or not .84 * half_span < w < .98 * half_span
            or not .038 * w < cx - right < .084 * w
            or not .29 * h < top - divider < .51 * h or top < 3*h):
        return None
    if not _button(green[y:y+h, x:x+w], .96):
        return None
    cancel = _colour(rgb[y0:y1, cx:x1], 0)
    # Hover expands one outline, sometimes by an odd number of pixels.
    # Both original rectangles must still line up: an edge may grow, but
    # the whole button cannot translate. Measure centres in half-pixels.
    rx, ry, rw, rh = cv2.boundingRect(cancel)
    mirrored_x2 = 2 * cx - (2 * rx + rw)
    limit = max(2, round(.05 * h))
    if (abs(w - rw) > .05 * w or abs(h - rh) > .06 * h
            or abs(left + right - mirrored_x2) > min(limit, max(1, abs(w - rw)))
            or abs(2*y + h - (2*ry + rh)) > min(limit, max(1, abs(h - rh)))
            or not _button(cancel[ry:ry+rh, rx:rx+rw], 1.82)):
        return None

    # An opaque central caption above the prompt distinguishes a fully
    # drawn confirmation from the dim shop visible during a transition.
    row, radius = top - round(2.62 * h), round(1.70 * h)
    band = rgb[row-round(.30*h):row+round(.30*h), cx-radius:cx+radius]
    # A fading modal can still show both words while the fish list is
    # moving behind them. Only use the bright, fully drawn caption.
    ink = cv2.inRange(band, (200, 200, 200), (255, 255, 255))
    ink[np.count_nonzero(ink, axis=1) < max(3, h // 8)] = 0
    tx, _, tw, th = cv2.boundingRect(ink)
    if not (2.50*h < tw < 3.15*h and .21*h < th < .42*h
            and abs(2*tx + tw - 2*radius) < .20*h
            and .2 < cv2.countNonZero(ink) / (tw*th) < .76):
        return None
    # Anchor to the unexpanded button. Before hovering, prefer Cancel so
    # an animation on Sell leaves both exact confirmation targets intact.
    if rw > w + 1:
        x2, y2 = left + right, top + bottom
    else:
        x2, y2 = mirrored_x2, 2 * (y0 + ry) + rh
    side = round((y2 / 2 - divider) / .91)
    edge = cx - round(.105 * (cx - x2 / 2))
    start = divider + round(.4 * side)
    return 2 * round(x2 / 2) - edge, start, edge, start + side


def locate(rgb: np.ndarray) -> tuple[int, int, int, int] | None:
    """Find a visible Sell button in a full RGB client. OCR is still required."""
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 240):
        return None
    h, w = rgb.shape[:2]
    # The bright horizontal rule between the question and both buttons
    # crosses the middle even if the outer panel edges are clipped.
    cy, cx, span = h // 2, w // 2, min(h, w) // 8
    band = rgb[cy:cy + span // 2, cx-span:cx+span]
    bright = cv2.inRange(band, (86, 86, 86), (255, 255, 255))
    lines = np.flatnonzero(np.count_nonzero(bright, axis=1) > .94 * bright.shape[1])
    hits = set()
    if not lines.size:
        return None
    for stripe in np.split(lines, np.flatnonzero(np.diff(lines) > 1) + 1):
        if len(stripe) > max(3, h // 175):
            continue
        line = stripe[band[stripe].mean(axis=(1, 2)).argmax()]
        hit = _pair(rgb, cy + int(line))
        if hit is not None:
            hits.add(hit)
    return hits.pop() if len(hits) == 1 else None
