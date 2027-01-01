"""Read the merchant shop from a single verified Panel, without input."""
import re

import cv2
import numpy as np

import merchant_layout
import ocr


# Keep the observed font substitutions local to these words. Never edit
# the amount, the currency, an item tier, or a Roman numeral.
_CARD_SPELLINGS = {
    "heovenly potion": "heavenly potion",
    "stronge potion i": "strange potion i",
    "stronge potion ii": "strange potion ii",
    "rune of roinstorm": "rune of rainstorm",
}
_NUMBER = re.compile(r"[1-9](?:[0-9]{0,8}|[0-9]{0,2}(?:,[0-9]{3}){1,2})")


def stacked(view):
    fields = getattr(view, "regions", None)
    return isinstance(fields, dict) and merchant_layout.STOCK in fields


def _trim(image, threshold=130):
    if image is None or not image.size:
        return None
    x, y, w, h = cv2.boundingRect((image.max(2) > threshold).astype(np.uint8))
    return image[y:y+h, x:x+w] if w and h else None


def _line(image, *, threshold=130, top=.15, bottom=.11):
    """Exclude the frame and the space below the text used for hovering."""
    if image is None or min(image.shape[:2]) < 12:
        return None
    h = len(image)
    start = max(2, round(top * h))
    end = max(2, round(bottom * h))
    side = max(2, round(.10 * h))
    tile = image[start:-end, side:-side]
    x, y, width, height = cv2.boundingRect((tile.max(2) > threshold).astype(np.uint8))
    if (min(x, y, tile.shape[0]-y-height, tile.shape[1]-x-width) <= 0
            or not .20*h <= height <= .65*h):
        return None
    return tile[y:y+height, x:x+width]


def _word(image, pad=2, scale=2):
    if image is None or not image.size:
        return ""
    padded = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    enlarged = cv2.resize(padded, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return " ".join(ocr.read_word(enlarged).casefold().split())


def _gaps(line, size):
    columns = (line.max(2) > 130).any(0)
    runs = np.flatnonzero(np.diff(np.r_[False, columns, False])).reshape(-1, 2)
    return [(int(a), int(b)) for a, b in zip(runs[:-1, 1], runs[1:, 0]) if b-a > size * len(line)]


def _label(line, pad):
    """Recheck the two observed a/o ambiguities without guessing the label."""
    text = _word(line, pad).replace("’", "'")
    expected = {"mori's shop": "mari's shop", "purchose for": "purchase for"}.get(text)
    if not expected:
        return text
    gaps = _gaps(line, .34)
    if len(gaps) != 1:
        return ""
    end, start = gaps[0]
    # The scene is visible through the shop. Suppress the translucent
    # background before reading the words, leaving all numeric fields untouched.
    ink = cv2.subtract(line.max(2), 70)
    mono = cv2.cvtColor(cv2.convertScaleAbs(ink, alpha=255/185), cv2.COLOR_GRAY2RGB)
    words = [_word(_trim(part), 1).replace("’", "'") for part in (mono[:, :end], mono[:, start:])]
    if words == ["purchose", "for"] and expected == "purchase for":
        # Small anti-aliased captions can close the 'a'. Require both
        # contrast levels to independently recover the entire verb.
        verb = _trim(mono[:, :end])
        if (verb is not None and .10 < (verb > 130).mean() < .80
                and all(_word(cv2.threshold(verb, level, 255, cv2.THRESH_BINARY)[1], 1)
                        == "purchase" for level in (75, 190))):
            return expected
    return expected if words == expected.split() else ""


def _integer(line):
    """Require two numeric reads AND a matching full-height stroke group per digit."""
    crop = _trim(line)
    if crop is None or len(crop) < 6:
        return None
    text = _word(crop, 1, 2)
    if not _NUMBER.fullmatch(text) or _word(crop, 2, 3) != text:
        return None
    ink = crop.max(2) > 130
    edges = np.flatnonzero(np.diff(np.r_[False, ink.any(0), False])).reshape(-1, 2)
    if len(edges) != len(text):
        return None
    for char, (l, r) in zip(text, edges):
        ys = np.flatnonzero(ink[:, l:r].any(1))
        if char == ",":
            if ys[0] < .45*len(ink) or r-l > .48*len(ink):
                return None
        elif ys[-1]-ys[0]+1 < .68*len(ink) or r-l > 1.12*len(ink):
            return None
    return int(text.replace(",", ""))


STOCK_LINE = re.compile(rf"stock left:\s*({_NUMBER.pattern})", re.ASCII | re.I)


def stock(view, *, panel=()):
    if not stacked(view):
        # The older shop has no dedicated field. Only an isolated balance
        # in the selected product panel can authorize Max.
        matches = [m for line in panel if (m := STOCK_LINE.fullmatch(line))]
        return int(matches[0][1].replace(",", "")) if len(matches) == 1 else None
    line = _line(view.crop(merchant_layout.STOCK))
    if line is None:
        return None
    gaps = _gaps(line, .40)
    if len(gaps) != 2:
        return None
    end, start = gaps[-1]
    mono = cv2.cvtColor(line.max(2), cv2.COLOR_GRAY2RGB)
    caption = _word(mono[:, :end], 1)
    if caption != "stock left:" and not (caption == "stockleft:" and _word(mono[:, :end], 2) == "stock left:"):
        return None
    # Zero and an unreadable balance are both unavailable for purchase.
    return _integer(mono[:, start:])


def amount(view):
    return _integer(_line(view.crop("merchantShopPurchaseAmountBox")))


def _parenthesis(part):
    """Both ends of the opening bracket bend to the right. Mirror for ')'."""
    brightness = part.min(2)
    ink = brightness > 130
    # Allow one antialiased tip row at a large scale. Never bridge a gap
    # in the middle or extend this exception to the numeric field.
    if len(ink) >= 25:
        for edge in (0, -1):
            if not ink[edge].any():
                ink[edge] = brightness[edge] > 105
    if not ink.any(1).all():
        return False
    top, mid, bottom = [np.nonzero(chunk)[1].mean() for chunk in np.array_split(ink, 3)]
    return min(top, bottom) - mid >= .08 * part.shape[1]


def cost(view, merchant):
    """Read 'Purchase for (N Points)' separately from item effects and bonuses.

    The OCR of a whole sentence can drop the 1 or read 35 as 'as'. Read
    the label, currency and numeric field independently. Do not infer the
    price from stock, configured limits or a previous frame.
    """
    line = _line(view.crop("merchantShopPurchaseButton"), top=.25)
    if line is None:
        return None
    gaps = _gaps(line, .28)
    if len(gaps) != 3:
        return None
    _, (label_end, left), (right, currency_start) = gaps
    cap = round(.34 * len(line))
    if (left + cap >= right or not _parenthesis(line[:, left:left+cap])
            or not _parenthesis(line[:, -cap:][:, ::-1])):
        return None
    prefix = _label(_trim(line[:, :label_end]), 1)
    currency = _word(_trim(line[:, currency_start:-cap]), 1)
    if (prefix != "purchase for"
            or currency != {"Jester": "points", "Mari": "coins"}.get(merchant)):
        return None
    # Anti-aliasing can extend the bracket tips by a pixel. Only
    # skip that fringe if the middle is empty, keeping the first digit.
    h = len(line)
    start = left + cap
    while start < min(right, left + round(.38*h)):
        if (line[round(.2*h):round(.8*h), start] > 130).any():
            break
        start += 1
    return _integer(line[:, start:right])


def name(view):
    l, _, _, _ = view.box("merchantShopProductListRoot")
    right, top, _, bottom = view.box("merchantShopCloseButton")
    mid = (top+bottom)//2
    radius = round(.018 * (right-l))
    header = _line(view.crop((l, mid-radius, right, mid+radius)))
    match = re.fullmatch(r"(jester|mari)'s shop", _label(header, 2))
    return match[1].capitalize() if match else None


def max_label(view):
    text = _word(_line(view.crop("merchantShopSetToMaxButton"), bottom=.23))
    return text.replace(" ", "") in ("settomax", "settomox")


def _contrast_word(line, threshold, pad):
    bright = cv2.threshold(line.max(2), threshold, 255, cv2.THRESH_BINARY)[1]
    return _word(cv2.cvtColor(bright, cv2.COLOR_GRAY2RGB), pad)


def card(view, key):
    # Ignore the glow along the top edge of the frame. The lower edge
    # of a common item is grey on a charcoal background.
    line = _line(view.crop(key), threshold=80, top=.24)
    text = _word(line, 3)
    if text in ("geor a", "geor b"):
        expected = "gear " + text[-1]
        if all(_contrast_word(line, level, pad) == expected for level, pad in ((155, 2), (190, 1))):
            return expected
        return ""
    if line is not None and re.fullmatch(r"str[oa]nge potion *!", text):
        # Never substitute a punctuation mark for a tier. Two independent
        # full-name reads and the selected panel must agree before buying.
        pad = 3 if len(line) < 16 else 5
        for scale in (3, 4) if pad == 3 else (2, 3):
            full = _word(line, pad, scale)
            if _CARD_SPELLINGS.get(full, full) != "strange potion i":
                return ""
        return "strange potion i"
    return _CARD_SPELLINGS.get(text, text)


def selected(view):
    detail = view.crop("merchantShopproductDetailPanel")
    if detail is None:
        return ""
    # The first full-width line always includes a rarity separator. A
    # truncated name, dropped rank or second currency cannot replace it.
    line = _line(detail[:round(.165 * len(detail))])
    if line is None:
        return ""
    # The vertical bar is taller than any roman numeral in an item name.
    ink = line.max(2) > 130
    edges = np.flatnonzero(np.diff(np.r_[False, ink.any(0), False])).reshape(-1, 2)
    bars = [(l, r) for l, r in edges if .07*len(line) <= r-l <= .25*len(line)
            and ink[:, l:r].any(1).all() and ink[:, l:r].mean() > .83]
    if len(bars) != 1:
        return ""
    l, r = bars[0]
    if not l or r == line.shape[1]:
        return ""
    suffix = _trim(line[:, r:])
    rarity = _word(suffix, 3)
    if rarity == "rore" and _contrast_word(suffix, 130, 3) == "rare":
        rarity = "rare"
    if rarity not in ("common", "uncommon", "rare", "epic", "legendary", "legendory", "mythical"):
        return ""
    item = _word(_trim(line[:, :l]), 3)
    return _CARD_SPELLINGS.get(item, item)
