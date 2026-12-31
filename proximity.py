"""Read Roblox proximity prompts from one RGB frame, anchored on the keycap."""

import cv2

import ocr


def keys(rgb, key, *, talk=False):
    """Yield the centre and height of a bright outlined E/F key in image pixels."""
    if rgb is None or not rgb.size:
        return
    mask = cv2.inRange(rgb, (190, 190, 190), (255, 255, 255))
    for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]:
        # At native scale the rounded rectangle is 28 x 30, with a thicker
        # lower edge. Don't OCR glyphs unless all four edges are visible.
        if not (19 <= h <= 55 and .82 <= w/h <= 1.05 and .16 < area/(w*h) < .4):
            continue
        box = mask[y:y+h, x:x+w]
        if min(box[0].mean(), box[-1].mean(), box[:, 0].mean()) < 100:
            continue
        if box[:, -1].mean() < 100:
            # At Lime in Sand Storm the right stroke is antialiased. For
            # E/Talk only, require both the bright inner edge and the
            # lighter grey outer edge. Other interactions stay strict.
            if not talk or key != "e" or box[:, -2].mean() < 100:
                continue
            edge = rgb[y:y+h, x+w-1].min(axis=1)
            if (edge >= 170).mean() < .4:
                continue
        cx, cy = x + w//2, y + h//2
        radius = round(h * .23)
        glyph = rgb[cy-radius:cy+radius, cx-radius:cx+radius]
        if ocr.read_word(cv2.resize(glyph, (70, 70))).strip().casefold() == key:
            yield cx, cy, h


def labels(rgb, key, *, scale=2, right=7.83, talk=False):
    """Only OCR the two rows immediately beside a unique keycap."""
    found = list(keys(rgb, key, talk=talk))
    if len(found) != 1:
        return []
    return labels_at(rgb, found[0], scale=scale, right=right)


def labels_at(rgb, keycap, *, scale=2, right=7.83):
    """Read the rows beside a keycap already located in this same frame."""
    cx, cy, h = keycap
    top, bottom = cy - round(.7*h), cy + round(.77*h)
    if top < 0 or bottom > rgb.shape[0]:
        return []
    crop = rgb[top:bottom, cx + round(.97*h):cx + round(right*h)]
    if not crop.size:
        return []
    if scale != 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return ocr.read_lines(crop)


def prompt(rgb, key, title, action):
    """Require an exact caption and action. The OCR can drop or insert spaces."""
    # The long "x1 ... required" captions at the Grail need a wider crop.
    # For the short prompts, exclude unrelated text outside the tooltip.
    lines = labels(rgb, key, right=4.4, talk=action.casefold() == "talk")
    text = "".join("".join(lines).casefold().split())
    # A distant leaderboard can show through the gap between the two
    # words. Accept this one measured OCR variant only for the board.
    if (key, title, action) == ("e", "Quest Board", "See Quests") and text == "quest.boardseequests":
        return len(lines) >= 2
    return len(lines) >= 2 and text == "".join((title + action).casefold().split())
