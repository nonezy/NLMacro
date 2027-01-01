"""Confirm each purchase or single item use. Batches require explicit per-item opt-in."""
import re
import time

import cv2
import numpy as np

from event_actions import MERCHANT_CURRENCY, MERCHANT_PRODUCTS, PRODUCTS, message
import game
import merchant_offer
import ocr
import points


def wait(check, halt, seconds=3):
    deadline = time.monotonic() + game.LIMIT * seconds
    while not halt():
        result = check()
        if result or time.monotonic() >= deadline:
            return result
        time.sleep(.15)
    return False


def read(area):
    image = points.grab(area) if isinstance(area, str) else game.grab(area)
    return read_pixels(image)


def read_pixels(image):
    """Read an existing capture so related fields do not span multiple frames."""
    if image is None or not image.size:
        return []
    if image.shape[0] < 160:
        image = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return [" ".join(line.lower().split()) for line in ocr.read_lines(image) if line.strip()]


def matches(line, item):
    # A card may append a rarity but never accept a longer name or another tier.
    line = re.sub(r"\s*\|\s*(common|uncommon|rare|epic|legendary|mythical)\s*$", "", line.lower())
    return "".join(line.split()) == "".join(item.lower().split())


def click(box, halt, confirmed=lambda: True, *, before_press=None):
    """Move first, re-check the screen for irreversible operations, then verify the pointer."""
    if box is None or halt():
        return False
    x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    window = game.take_foreground()
    if window is None or not window.contains(x, y):
        return False
    game.move_to(x, y, settle=.18, device_motion=True)
    return (not halt() and confirmed() and game.unobstructed(window, halt)
            and (before_press is None or before_press())
            and not halt()
            and game.desktop.click_at(x, y))


def stack(slot, item):
    if game.find_item(item.lower())[0] != slot:
        return None
    box = points.box(game.BUILT_IN[f"slot{slot + 1}"])
    if box is None:
        return None
    left, top, right, bottom = box
    w, h = right - left, bottom - top
    # Counts are right aligned. Five-digit stacks extend past the midpoint.
    crop = game.grab((left + round(w * .09), top + round(h * .67),
                      right - round(w * .07), bottom - round(h * .07)))
    if crop is None or not crop.size:
        return None
    # The dim Memory Match prompt can show through a short stack as
    # "Marmox527". Keep the whole row and still require an explicit x.
    crop = np.where(crop.min(axis=2, keepdims=True) >= 90, crop, 0)
    # Preserve the bottom of 7 and all strokes of the x while removing the
    # large blank left margin that OCR can turn into an extra symbol.
    ys, xs = np.nonzero(crop.any(axis=2))
    if not len(xs):
        return None
    crop = np.pad(crop[ys.min():ys.max() + 1, xs.min():xs.max() + 1], ((2, 2), (2, 2), (0, 0)))
    text = ocr.read_word(cv2.resize(crop, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC))
    match = re.fullmatch(r"[xX×]\s*([1-9][0-9]{0,5})", text.strip())
    return int(match[1]) if match else None


def _preview_names(box, item):
    """Exclude dim scenery visible behind the bottle on icon-only previews."""
    ranked = game.RANKED_POTION.fullmatch(item)
    if item not in ("Lucky Potion", "Speed Potion") and not ranked:
        return read(box)
    rgb = game.grab(box)
    if rgb is None or not rgb.size:
        return None
    h, w = rgb.shape[:2]
    # The transparent preview can cover a world leaderboard. Remove only
    # low light behind it and the panel brackets. Keep coloured item text.
    margin = h // 10 if ranked else h // 14
    front = rgb[margin:h - margin, w // 12:w - w // 12].copy()
    front[front.max(axis=2) < 90] = 0
    if ranked:
        # A floating bottle alone can read as "7" or "中". Only bypass
        # text OCR for a single compact silhouette of the matching colour.
        height, width = front.shape[:2]
        y, x = np.nonzero(front.any(axis=2))
        if (len(x) and .32 * width <= x.min() and x.max() < .68 * width
                and .12 * height <= y.min() and y.max() < .74 * height
                and .21 <= (np.ptp(x) + 1) / width <= .32
                and .35 <= (np.ptp(y) + 1) / height <= .52
                and .53 <= len(x) / ((np.ptp(x) + 1) * (np.ptp(y) + 1)) <= .82):
            middle = front[round(.43 * height):round(.55 * height),
                           round(.45 * width):round(.55 * width)]
            r, g, b = np.median(middle, axis=(0, 1))
            matching = ((b - r > 25 and b >= g - 8) if ranked[1].lower() == "haste"
                        else g - max(r, b) > 25)
            return [] if matching else None
    return read_pixels(front)


def _effect_tag(row, h, count):
    """Require the I strokes between a word gap and the taller closing bracket."""
    if h <= 0 or not row.size or row.max() < 30:
        return False
    columns = (row > max(16, .45 * row.max())).sum(axis=0)
    parts = list(game.runs(np.flatnonzero(columns >= .15 * h), 1))
    if len(parts) < count + 2:
        return False
    strokes = parts[-count - 1:-1]
    gap = strokes[0][0] - parts[-count - 2][1] - 1
    bracket = parts[-1]
    if (not .12 <= gap / h <= .25 or columns[bracket[0]:bracket[1] + 1].max() < .34 * h
            or not 0 < bracket[0] - strokes[-1][1] - 1 <= .14 * h):
        return False
    for i, (start, end) in enumerate(strokes):
        if (not .03*h <= end-start+1 <= round(.11*h)
                or not .23*h <= columns[start:end + 1].max() <= round(.335*h)
                or (i and not .08 <= (start - strokes[i - 1][0]) / h <= .18)):
            return False
    return True


def _effect_pane(amount, use):
    h = use[3] - use[1]
    # At 900p the second line's descenders need three more pixels.
    return game.grab((amount[0] - round(.87*h), use[3] + round(.5*h),
                      use[2] + round(.93*h), use[3] + round((1.85 if h == 26 else 1.73)*h)))


def _effect_lines(pane, scale=1):
    """Keep the full 900p duration and bonus, excluding the next heading."""
    def word(line):
        if scale != 1:
            line = cv2.resize(line, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        return "".join(ocr.read_word(line).casefold().split())

    return word(pane[:18]) + word(pane[18:35])


def _ranked_effect(amount, use, family, rank):
    """Verify the two-line effect when the preview shows only a bottle."""
    h = use[3] - use[1]
    pane = _effect_pane(amount, use)
    if pane is None or not pane.size or len(pane) < 2:
        return False
    compact = pane.shape[:2] == (35, 234) and h == 26
    original = pane
    if compact:
        pane = pane[:32]
    r, g, b = cv2.split(pane)
    haste = family.lower() == "haste"
    ink = cv2.subtract(b, cv2.max(r, g)) if haste else cv2.subtract(g, cv2.max(r, b))
    # Boost the dim blue/green effect tags separately from the bright
    # "Luck" or "Roll Speed" text to their right on the second line.
    mid = (len(ink) + 1) // 2
    ink[:mid, :round(.425 * ink.shape[1])] = 0
    ink[mid:, round(.375 * ink.shape[1]):] = 0
    n = len(rank)
    if not (_effect_tag(ink[:mid], h, n) and _effect_tag(ink[mid:], h, n)):
        return False
    body = pane.copy()
    body[ink > max(16, .40 * ink.max())] = 220
    family = family.lower()
    # OCR can lose a stroke in either tag. Both measured ranks, the
    # independently checked card and the exact bonus must all agree.
    effect = (("20", "25", "30")[n - 1] + "%rollspeed" if haste
              else ("50", "75", "100")[n - 1] + "%luck")
    tag = rf"\[{family}[il1]{{1,{n}}}\]"
    expected = rf"givesyou5minutesof{tag}{tag}:\+{effect}"
    empty = rf"\[{family}\]"
    partial = rf"givesyou5minutesof(?:{tag}{empty}|{empty}{tag}):\+{effect}"
    if compact:
        text = _effect_lines(original)
        if re.fullmatch(partial, text):
            text = _effect_lines(original, 2)
        return bool(re.fullmatch(expected, text))
    for scale in (3, 2):
        lines = ocr.read_lines(cv2.resize(body, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC))
        text = "".join("".join(lines).lower().split())
        if re.fullmatch(expected, text):
            return True
        # OCR can lose every stroke of one dim Fortune III tag. Only
        # re-read missing text, never override a conflicting effect.
        if not re.fullmatch(partial, text):
            return False
    return False


# At 1600x900 these previews show a rotating icon in place of a title.
# Each entry gives the number of flavour lines, bottle colour and exact effect.
_ICON_EFFECTS = {
    "Heavenly Potion": (0, (255, 255, 255), "givesyou[heavenly][heavenly]:+150,000luckfornext1roll"),
    "Warp Potion": (0, (164, 255, 255), "setstherollingcooltimetoinstantfornext2,000rolls"),
    "Jewelry Potion": (2, (198, 255, 255), "givesyou10minutesof[brilliant][brilliant]:+120%luck"),
    "Zombie Potion": (1, (50, 255, 44), "givesyou10minutesof[undying][undying]:+150%luck"),
    "Diver Potion": (1, (31, 196, 255), "givesyou10minuteof[dived][dived]:+40%rollspeed"),
    "Rage Potion": (2, (255, 39, 39), "givesyou10minutesof[raged][raged]:+35%rollspeed"),
}


def _icon_effect(amount, use, item):
    """Read a centred bottle and the entire effect twice from one compact panel."""
    skip, colour, expected = _ICON_EFFECTS[item]
    height = 53 if item == "Heavenly Potion" else 35
    top = amount[1] - 182
    bottom = use[3] + 13 + 16 * skip + height
    panel = game.grab((amount[0] - 23, top, use[2] + 24, bottom))
    if panel is None or panel.shape != (bottom - top, 234, 3):
        return False
    icon = panel[18:164, 21:212]
    x, y, w, h = cv2.boundingRect((icon.max(axis=2) >= 90).astype(np.uint8))
    if not (32 <= w <= 148 and 45 <= h <= 120 and abs(x + w/2 - 96) < 18
            and y >= 5 and y + h <= 130):
        return False
    centre = np.median(icon[66:80, 85:105], axis=(0, 1))
    if np.max(np.abs(centre - colour)) > 52:
        return False
    effect = panel[-height:].copy()
    effect[effect.max(axis=2) < 90] = 0
    for scale in (1, 1.5):
        image = effect if scale == 1 else cv2.resize(effect, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        text = "".join("".join(ocr.read_lines(image)).casefold().split())
        if (scale != 1 and item == "Heavenly Potion" and text == expected.replace("givesyou", "givesyyou")):
            # The enlarged first word sometimes swallows the y of "you".
            # Recheck each line at native size, including the isolated "Roll".
            text = _effect_lines(effect) + "".join(ocr.read_word(effect[35:]).casefold().split())
        if text != expected:
            return False
    return True


def _potion_identity(slot, item):
    amount, use = points.box("inventoryUseAmount"), points.box("inventoryUseButton")
    if amount is None or use is None or not game.items_shown() or not game.use_lit():
        return False
    h = use[3] - use[1]
    title = (amount[0] - round(h * .8), amount[1] - round(h * 7), use[2] + round(h * .8), amount[1])
    names = _preview_names(title, item)
    # The white Heavenly bottle can itself be read as a question mark.
    # Never discard a conflicting name, or use the icon as sole evidence.
    if (item in _ICON_EFFECTS and h == 26 and use[2] - amount[0] == 187
            and (names == [] or (item == "Heavenly Potion" and names == ["?"]))):
        return _icon_effect(amount, use, item) and game.find_item(item.lower())[0] == slot
    if names is None or (names and (len(names) != 1 or not matches(names[0], item))):
        return False
    ranked = game.RANKED_POTION.fullmatch(item)
    if ranked:
        return (game.find_item(item.lower())[0] == slot
                and _ranked_effect(amount, use, ranked[1], ranked[2]))
    if item not in ("Lucky Potion", "Speed Potion"):
        return bool(names)
    # The current UI shows only an icon above Use. The ordinary potion
    # lasts one minute, while L and XL last five and ten minutes.
    if game.find_item(item.lower())[0] != slot:
        return False
    if h == 26 and use[2] - amount[0] == 187:
        pane = _effect_pane(amount, use)
        if pane is None or pane.shape[:2] != (35, 234):
            return False
        description = _effect_lines(pane)
        if item == "Lucky Potion" and re.fullmatch(r"givesyou1minuteof\[lucky\]\[lucky\]:\+25%luck[*+]{1,3}",
                                                   description):
            # Empty space after the short second line can read as stars.
            # Confirm the entire untrimmed effect with the multiline reader.
            effect = pane.copy()
            effect[effect.max(axis=2) < 90] = 0
            description = "".join("".join(ocr.read_lines(effect)).casefold().split())
    else:
        description = "".join(game.selected_description(short=True).casefold().split())
    if item == "Lucky Potion":
        # At 1808x1018 the next section's heading fits in the same OCR box.
        return description.removesuffix("totalluck") == "givesyou1minuteof[lucky][lucky]:+25%luck"
    # At 720p the Quick Roll description can be read as "Givesy you".
    return description in ("givesyou1minuteof[quickroll][quickroll]:+10%rollspeed",
                           "givesyyou1minuteof[quickroll][quickroll]:+10%rollspeed")


def selected_potion(slot, item):
    return game.controller_amount_one(slot, item.lower()) and _potion_identity(slot, item)


def _read_amount():
    rgb = points.grab("inventoryUseAmount")
    if rgb is None or not rgb.size:
        return None
    h, w = rgb.shape[:2]
    if h < 16 or not 2.8 <= w / h <= 3.9:
        return None
    crop = rgb[h // 7:h * 6 // 7, w // 9:w * 8 // 9]
    ys, xs = np.nonzero(crop.min(axis=2) > 150)
    if not len(xs) or np.ptp(ys) < h * .25 or abs((xs.min() + xs.max()) / 2 - crop.shape[1] / 2) > w * .1:
        return None
    glyphs = crop[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    crop = np.pad(glyphs, ((2, 2), (2, 2), (0, 0)))
    value = ocr.read_word(cv2.resize(crop, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)).strip()
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,4}", value) else None


def prepare_amount(slot, item, halt):
    """Clear a remembered multi-use amount once, before the first dose. Never submit the form."""
    if halt():
        return False
    if game.controller_amount_one(slot, item.lower()):
        return True
    window = game.take_foreground()
    amount = points.box("inventoryUseAmount")
    use = points.box("inventoryUseButton")
    if (not window or not amount or not use or amount[2] >= use[0]
            or amount[1] != use[1] or amount[3] != use[3]):
        return False
    current = _read_amount()
    if current is None or not 2 <= current <= 99999:
        return False
    count = stack(slot, item)

    def unchanged():
        return (not halt() and game.take_foreground() == window
                and points.box("inventoryUseAmount") == amount and points.box("inventoryUseButton") == use
                and _potion_identity(slot, item) and stack(slot, item) == count and not halt())

    if not count or not unchanged() or not click(amount, halt, unchanged):
        return False
    game.held(.25)
    if not unchanged() or not game.unobstructed(window, halt):
        return False
    if not game.type_term("1"):
        return False
    # Blur in the inert preview pane, never on Use or via Enter.
    left, top, right, bottom = amount
    h = bottom - top
    if not click((left, top - 2*h, right, top - h), halt, unchanged):
        return False
    game.held(.3)
    if halt() or game.take_foreground() != window:
        return False
    game.park_pointer(window)
    return unchanged() and selected_potion(slot, item) and not halt()


def _ready_stock(slot, item, halt):
    """Re-read a flickering card once, without pressing Use."""
    attempts = 2 if (item in ("Lucky Potion", "Speed Potion") or item in _ICON_EFFECTS
                     or game.RANKED_POTION.fullmatch(item)) else 1
    before = None
    for attempt in range(attempts):
        if halt():
            return None
        if attempt:
            game.held(.15)
            if halt():
                return None
        current = stack(slot, item)
        if before is not None and current != before:
            return None
        before = current
        if current and not halt() and selected_potion(slot, item) and not halt():
            return current
    return None


def _consume_one(slot, item, halt):
    """True for a verified use, False for a blocked click, None for a missing receipt."""
    before = _ready_stock(slot, item, halt)
    if not before or halt():
        return False

    def last_use_receipt():
        # Empty OCR after the last unit is not confirmation. A receipt still
        # visible from the previous dose must disappear before another click.
        return any(re.fullmatch(rf"(?:used|consumed) (?:1x? )?{re.escape(item.lower())}[.!]?", line)
                   for line in read(game.client_box((.76, .40, 1, .90))))

    if before == 1 and not wait(lambda: not last_use_receipt(), halt, 6):
        return False

    def confirmed():
        # A floating bottle or a transient overlay can upset OCR after hover.
        # Only re-read before the click, and only with the same one-dose field and stock.
        verified = selected_potion(slot, item)
        if (not verified and item in ("Lucky Potion", "Speed Potion") and not halt()
                and game.controller_amount_one(slot, item.lower()) and stack(slot, item) == before):
            game.held(.15)
            verified = not halt() and selected_potion(slot, item)
        return (verified and not halt() and stack(slot, item) == before
                and (before > 1 or not last_use_receipt()))

    use = points.box("inventoryUseButton")
    if not click(game.use_area(use), halt, lambda: points.box("inventoryUseButton") == use and confirmed()):
        return False

    def decreased():
        if not game.items_shown():
            return False
        if before == 1:
            return last_use_receipt()
        return stack(slot, item) == before - 1

    return True if wait(decreased, halt) else None


def _still_at_water(window, halt):
    """The idle Fish button must return twice in the same unobstructed client."""
    import fishing
    for frame in range(2):
        if frame:
            game.held(.15)
        if (halt() or game.take_foreground() != window or game.storage_title() is not None
                or points.merchant_panel() is not None or fishing.window_state() != "fish"
                or not game.unobstructed(window, halt)):
            return False
    return True


def consume(orders, same_biome, halt, report, *, check_fishing=False):
    """Return True only when all doses and the original fishing spot are confirmed."""
    # A missing log entry or a short biome change ends this whole queue even
    # if the original biome returns during an inventory search.
    cancelled = False

    def interrupted():
        nonlocal cancelled
        cancelled = cancelled or halt() or not same_biome()
        return cancelled

    if interrupted():
        return
    window = game.take_foreground() if check_fishing else None
    closed = False
    try:
        if not game.open_by_click("inventory", interrupted) or not game.select_items(interrupted):
            if interrupted():
                return
            raise game.DialogError(message("Auto Pop · не вижу инвентарь.", "Auto Pop · inventory unavailable."))
        for order in orders:
            if interrupted():
                return
            slot = game.search_item(order.item.lower(), report, interrupted, game.paced)
            if slot is None or interrupted():
                if not interrupted():
                    report(f"Auto Pop · {order.item} · " + message("нет предмета", "item unavailable"))
                return
            box = points.box(game.BUILT_IN[f"slot{slot + 1}"])
            if not box:
                return
            # The game's hand cursor extends below its hotspot. Hover below
            # the name and tier, then park outside before reading the count.
            left, top, right, bottom = box
            lower = left, top + round((bottom - top) * .6), right, bottom
            if not click(lower, interrupted, lambda: game.find_item(order.item.lower())[0] == slot):
                if not interrupted():
                    report(f"Auto Pop · {order.item} · " + message(
                        "не удалось подтвердить карточку", "could not verify the item card"))
                return
            game.held(.5)
            if interrupted():
                return
            game.park_pointer(game.desktop.require_foreground())
            if not prepare_amount(slot, order.item, interrupted):
                if not interrupted():
                    report(f"Auto Pop · {order.item} · " + message(
                        "не удалось выставить 1 шт. Проверь количество в инвентаре.",
                        "Could not set quantity to 1. Check the inventory amount."))
                return
            for i in range(order.count):
                if interrupted():
                    return
                result = _consume_one(slot, order.item, interrupted)
                if not result:
                    if not interrupted():
                        reason = (message("расход не подтверждён, повтор отключён",
                                          "unconfirmed use, no retry") if result is None else
                                  message("проверка перед нажатием не прошла, расход остановлен",
                                          "pre-click check failed, use stopped"))
                        report(f"Auto Pop · {order.item} · {i}/{order.count} · {reason}")
                    return
                report(f"Auto Pop · {order.item} · {i + 1}/{order.count}")
    finally:
        if not halt() and game.inventory_shown():
            closed = game.close_inventory()
            if not closed:
                raise game.DialogError(message("Auto Pop · закрой инвентарь.", "Auto Pop · close the inventory."))
    if window and closed and not interrupted():
        return _still_at_water(window, interrupted)


# The two currencies are never interchangeable, even for an item sold by both merchants.
_PURCHASE = "merchantShopPurchaseButton"
_MAX = "merchantShopSetToMaxButton"
_AMOUNT = "merchantShopPurchaseAmountBox"
_DETAIL = "merchantShopproductDetailPanel"
_CLOSE = "merchantShopCloseButton"
_VALUE = r"[1-9](?:\d{0,8}|\d{0,2}(?:,\d{3}){1,2})"
_PRICE = re.compile(
    r"(?:(?:price|cost|purchase)\s*:?\s*)?(?P<paren>\()?"
    rf"(?:\$\s*(?P<cash>{_VALUE})|(?P<coins>{_VALUE})\s*coins?|(?P<points>{_VALUE})\s*(?:dark points?|p))"
    r"(?(paren)\))", re.IGNORECASE | re.ASCII)
_AMBIGUOUS_PRICE = re.compile(
    # OCR often joins digits and words, e.g. 5Robux, 1VoidCoin or 12DarkPoints.
    r"(?<![a-z])(?:price|cost|purchase|(?:void\s*)?coins?|robux|tokens?|"
    r"(?:(?:dark|fish)\s*)?points?|exchange|trade|gems?|gold|dollars?|[dfvx]?p)(?![a-z])|[$+×0-9]",
    re.I | re.ASCII)
_SHOP_TITLE = re.compile(r"(?:merchant[: ]+)?(mari|jester)(?:(?:['’]s)? (?:shop|store))?", re.I | re.ASCII)


def price(lines, merchant):
    value = None
    for line in lines:
        match = _PRICE.fullmatch(line)
        if match:
            if value is not None:
                return None
            value = {"Mari": match["cash"] or match["coins"], "Jester": match["points"]}.get(merchant)
            if not value:
                return None
        elif line.lower() != "purchase" and _AMBIGUOUS_PRICE.search(line):
            return None
    return int(value.replace(",", "")) if value else None


def _field(view, name):
    """Keep complete lines, even for an extra-wide label or a split price."""
    rgb = view.crop(name)
    if rgb is None:
        return []
    amount = view.box(_AMOUNT)
    if not amount:
        return []
    border = max(2, round(.065 * (amount[3] - amount[1])))
    rgb = rgb[border:-border, border:-border]
    if not rgb.size:
        return []
    ink = cv2.inRange(rgb, (0, 0, 0), (131, 131, 131)) == 0
    rows = np.flatnonzero(ink.any(axis=1))
    if not rows.size:
        return []
    lines = []
    for group in np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1):
        y, b = int(group[0]), int(group[-1]) + 1
        columns = np.flatnonzero(ink[y:b].any(axis=0))
        x, r = int(columns[0]), int(columns[-1]) + 1
        # A clipped price or a detached sign could change the budget.
        if y == 0 or x == 0 or b == len(rgb) or r == rgb.shape[1] or b-y < 4 or r-x < 2:
            return []
        pad = max(2, (b-y)//6)
        line = rgb[max(0, y-pad):b+pad, max(0, x-pad):r+pad]
        text = " ".join(ocr.read_word(line).casefold().split())
        if not text:
            return []
        lines.append(text)
    return lines


def shop_open(view=None, button=None):
    view = view or points.merchant_panel()
    if not view:
        return False
    if merchant_offer.stacked(view):
        merchant = merchant_offer.name(view)
        return bool(merchant and merchant_offer.max_label(view) and merchant_offer.cost(view, merchant))
    if button is None:
        button = _field(view, _PURCHASE)
    if not button or not button[0].startswith("purchase"):
        return False
    if button != ["purchase"] and not _PRICE.fullmatch(" ".join(button)):
        return False
    maximum = " ".join(_field(view, _MAX))
    return "".join(maximum.split()) in ("settomax", "max")


def merchant_name(view=None):
    """Only trust the shop header. Chat and arrival notifications may describe another NPC."""
    view = view or points.merchant_panel()
    if not view:
        return None
    if merchant_offer.stacked(view):
        return merchant_offer.name(view)
    row, close, detail = (view.box(key) for key in ("merchantShopProductListRoot", _CLOSE, _DETAIL))
    if not row or not close or not detail or row[0] >= close[0] or close[1] >= detail[1]:
        return None
    lines = _field(view, (row[0], close[1], close[0], detail[1]))
    match = _SHOP_TITLE.fullmatch(" ".join(lines))
    return match[1].capitalize() if match else None


def quote(item, merchant, view=None, *, quantity=1):
    if item not in MERCHANT_PRODUCTS.get(merchant, ()):
        return None
    view = view or points.merchant_panel()
    if not view:
        return None
    if merchant_offer.stacked(view):
        # Item descriptions contain bonuses, durations and a luck formula.
        # This layout puts its only payable total on the Purchase button.
        if (merchant_offer.name(view) != merchant or not merchant_offer.max_label(view)
                or merchant_offer.selected(view) != item.casefold()
                or merchant_offer.amount(view) != quantity):
            return None
        left = merchant_offer.stock(view)
        if not left or quantity < 1 or (quantity > 1 and left != quantity):
            return None
        return merchant_offer.cost(view, merchant)
    box = view.box(_DETAIL)
    if not box:
        return None
    title = (*box[:3], box[1] + round(.30 * (box[3] - box[1])))
    names = _field(view, title)
    if len(names) != 1 or not matches(names[0], item):
        return None
    # A cropped title may lose the trailing L or XL. Require the complete
    # panel to independently confirm it, with no second item or tier.
    panel = _field(view, box)
    if not panel or not matches(panel[0], item):
        return None
    for line in panel[1:]:
        if re.fullmatch(r"(?:x?l|i{1,3})(?:\s*\|.*)?", line, re.I) or any(matches(line, p) for p in PRODUCTS):
            return None
    # Validate exactly the button text used in the quote; don't mix reads
    # across an intervening confirmation dialog or a new selection.
    button = _field(view, _PURCHASE)
    if not shop_open(view, button) or _field(view, _AMOUNT) != [str(quantity)]:
        return None
    balance = merchant_offer.stock(view, panel=panel[1:])
    if quantity > 1 and balance != quantity:
        return None
    fields = [line for line in panel[1:] if not (balance and merchant_offer.STOCK_LINE.fullmatch(line))]
    cost = price(fields + [" ".join(button)], merchant)
    return cost if cost and merchant_name(view) == merchant else None


def _shop_click(view, key, halt, confirmed):
    """Discard the snapshot after moving. Re-identify the target before input."""
    box = view.box(key)
    if not box or halt():
        return False

    def unchanged():
        # Looking for a previous receipt may itself take several frames.
        # Resolve the current item, quantity and price *after* this check.
        if key == _PURCHASE:
            _require_clear_receipt()
            if halt():
                return False
        fresh = points.merchant_panel()
        if fresh is None and key == _CLOSE and merchant_offer.stacked(view):
            fresh = points.merchant_close_hover(view)
        return (fresh is not None and fresh.window == view.window and fresh.box(key) == box
                and confirmed(fresh) and not halt() and game.take_foreground() == view.window)

    # Keep even a large, captured pointer below the text and the X. Always
    # compare the entire original rectangle when the pointer has settled.
    l, t, r, b = box
    if b-t < 8 or r-l < 10:
        return False
    if merchant_offer.stacked(view):
        if key == _MAX:
            # Max is directly above the price, so leave a gap between
            # the cursor and the amount that must be checked again.
            return click((l, b-2*round(.23*(b-t)), l+2*(r-l)//5, b), halt, unchanged)
        if key == _CLOSE:
            return click((l, (t+b)//2, l+(r-l)//5, b), halt, unchanged)
    return click((l, b-6, l+2*(r-l)//5, b), halt, unchanged)


def _green_receipt(image):
    """Isolate a single complete green confirmation over the changing 3D scene."""
    if image is None or not image.size:
        return None
    r, g, b = cv2.split(image)
    ink = cv2.subtract(g, cv2.max(r, b))
    x, y, w, h = cv2.boundingRect((ink > 60).astype(np.uint8))
    height, width = ink.shape
    if (not .25 * height <= h <= .7 * height or w < 6*h
            or min(x, y, width-x-w, height-y-h) <= 0 or abs(2*x+w-width) > h):
        return None
    text = cv2.cvtColor(ink[y:y+h, x:x+w], cv2.COLOR_GRAY2RGB)

    def line(pad):
        strip = cv2.copyMakeBorder(text, pad, pad, 2*pad, 2*pad, cv2.BORDER_CONSTANT)
        value = ocr.read_word(cv2.resize(strip, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC))
        # Nightcap 1600x900: the shop font renders the "a" in purchased like
        # an "o". Never autocorrect the quantity, item, tier or currency.
        return re.sub(r"^you purchosed ", "you purchased ", " ".join(value.lower().split()))

    result = line(2)
    if result.startswith("you purchased ") and result == line(4):
        return result
    return None


def _shop_reply():
    image = game.grab(game.client_box((.275, .835, .725, .865)))
    receipt = _green_receipt(image)
    return [receipt] if receipt else read_pixels(image)


def _require_clear_receipt():
    if any(re.search(r"purch[ao]sed", line) for line in _shop_reply()):
        raise game.DialogError(message("Auto Buy · осталась предыдущая квитанция.",
                                       "Auto Buy · previous purchase receipt is still visible."))


def _max_quote(view, merchant, item, unit, budget, halt):
    """Verify a change from one unit to a priced batch in the same shop."""
    stacked = merchant_offer.stacked(view)
    def stock(fresh):
        if stacked:
            return merchant_offer.stock(fresh)
        box = fresh.box(_DETAIL)
        return merchant_offer.stock(fresh, panel=_field(fresh, box)[1:]) if box else None

    remaining = stock(view)
    if not remaining or remaining <= 1 or unit * remaining > budget:
        return None

    def unchanged(fresh):
        return (merchant_offer.stacked(fresh) == stacked and quote(item, merchant, fresh) == unit
                and stock(fresh) == remaining)

    if not _shop_click(view, _MAX, halt, unchanged):
        return None
    game.held(.45)
    if halt():
        return None
    batch = points.merchant_panel()
    if (not batch or batch.window != view.window or batch.box(_PURCHASE) != view.box(_PURCHASE)
            or merchant_offer.stacked(batch) != stacked):
        return None
    if stacked:
        count = merchant_offer.amount(batch)
    else:
        amount = _field(batch, _AMOUNT)
        if len(amount) != 1 or not re.fullmatch(r"[1-9][0-9]{0,8}", amount[0]):
            return None
        count = int(amount[0])
    if count != remaining:
        return None
    total = unit * count
    # An unchanged 1 could be a stale frame. Never assume a unit price is a
    # total, buy a partial batch, or fall back to another purchase on failure.
    if count <= 1 or total > budget or quote(item, merchant, batch, quantity=count) != total:
        return None
    return batch, count, total


def _buy_one(merchant, order, budget, halt, *, window=None):
    """Authorize one transaction, including one explicitly requested Max batch."""
    if halt():
        return 0
    view = points.merchant_panel()
    if not view or (window is not None and view.window != window):
        return 0
    cost = quote(order.item, merchant, view)
    if not cost or cost > min(budget, order.max_price) or halt():
        return 0
    _require_clear_receipt()
    count = 1
    if order.set_to_max:
        batch = _max_quote(view, merchant, order.item, cost, budget, halt)
        if not batch:
            return 0
        view, count, cost = batch

    def confirmed(fresh):
        return (merchant_offer.stacked(fresh) == merchant_offer.stacked(view)
                and quote(order.item, merchant, fresh, quantity=count) == cost)

    if not _shop_click(view, _PURCHASE, halt, confirmed):
        return 0

    units = rf"(?:{count} |{count}x |x{count} )" + ("?" if count == 1 else "")
    receipt = re.compile(rf"(?:you )?(?:successfully )?purchased {units}{re.escape(order.item.lower())}"
                         r"(?: for (.+?))?[.!]?")

    def bought():
        # A wrapped suffix, quantity or currency belongs to the receipt too.
        # Matching only the first line could authorize another unit of the wrong tier.
        match = receipt.fullmatch(" ".join(_shop_reply()))
        if not match:
            return False
        if not match[1] or price([match[1]], merchant) == cost:
            return True
        # Only the stacked Jester shop explicitly quotes "Points" on its
        # Purchase button. Never treat generic points as a currency elsewhere.
        if merchant == "Jester" and merchant_offer.stacked(view):
            points_paid = re.fullmatch(rf"({_VALUE}) points", match[1], re.ASCII)
            return bool(points_paid and int(points_paid[1].replace(",", "")) == cost)
        return False

    if not wait(bought, halt, seconds=6):
        raise game.DialogError(message("Auto Buy · покупка не подтверждена. Проверь магазин.",
                                       "Auto Buy · unconfirmed purchase. Check the shop."))
    return cost


def _card_matches(view, key, item):
    if merchant_offer.stacked(view):
        return merchant_offer.card(view, key) == item.casefold()
    lines = _field(view, key)
    extra = [line for line in lines if not matches(line, item)]
    if len(lines) - len(extra) != 1 or sum(bool(_PRICE.fullmatch(line)) for line in extra) > 1:
        return False
    return not any(re.fullmatch(r"x?l|i{1,3}", line, re.I)
                   or (_AMBIGUOUS_PRICE.search(line) and not _PRICE.fullmatch(line))
                   or any(matches(line, p) for p in PRODUCTS) for line in extra)


def purchase(shops, halt, report, *, window=None):
    """Run the same price, stock and receipt checks for manual and guided visits."""
    if halt():
        return
    initial = points.merchant_panel()
    if not initial or (window is not None and initial.window != window) or not shop_open(initial):
        raise game.DialogError(message("Auto Buy · открой магазин торговца перед запуском.",
                                       "Auto Buy · open a merchant shop before starting."))
    merchant = merchant_name(initial)
    if merchant not in shops:
        raise game.DialogError(message("Auto Buy · не удалось подтвердить магазин из списка. Проверь Mari или Jester.",
                                       "Auto Buy · cannot verify a configured shop. Check Mari or Jester."))
    currency = MERCHANT_CURRENCY[merchant]
    budget = shops[merchant].budget

    def same_shop(view):
        return (view is not None and view.window == initial.window
                and shop_open(view) and merchant_name(view) == merchant)

    for order in shops[merchant].orders:
        if halt() or not budget:
            break
        view = points.merchant_panel()
        if not same_shop(view):
            raise game.DialogError(message("Auto Buy · магазин изменился.", "Auto Buy · shop changed."))
        for slot in range(1, 6):
            key = f"merchantShopItem[{slot}]"
            if halt():
                return
            if not _card_matches(view, key, order.item):
                continue
            if not _shop_click(view, key, halt, lambda frame:
                               same_shop(frame) and _card_matches(frame, key, order.item)):
                raise game.DialogError(message("Auto Buy · выбор не подтверждён.", "Auto Buy · selection unconfirmed."))
            game.held(.45)
            for _ in range(1 if order.set_to_max else order.count):
                cost = _buy_one(merchant, order, budget, halt, window=initial.window)
                if not cost:
                    reason = message(
                        "Set to Max · проверь цену за штуку, сумму за всю партию и остаток бюджета",
                        "Set to Max · check unit price, batch total and remaining budget") if order.set_to_max else message(
                        f"проверь магазин, цену в {currency}, лимит и количество 1",
                        f"check the shop, {currency} price, budget and quantity 1")
                    report(f"Auto Buy · {merchant} · {order.item} · {reason}")
                    break
                budget -= cost
                report(f"Auto Buy · {merchant} · {order.item} · −{cost} {currency} · " +
                       message("остаток лимита ", "remaining budget ") + str(budget))
                if not budget or halt():
                    break
                # A repeated success message must disappear before another spend.
                if not wait(lambda: not _shop_reply(), halt, 5):
                    if halt():
                        return
                    raise game.DialogError(message("Auto Buy · осталась предыдущая квитанция.",
                                                   "Auto Buy · previous purchase receipt is still visible."))
            break
    if halt():
        return
    view = points.merchant_panel()
    if not same_shop(view) or not _shop_click(view, _CLOSE, halt, same_shop):
        raise game.DialogError(message("Auto Buy · закрой магазин.", "Auto Buy · close the shop."))
    # A hand covering the corner can hide an open shop after a dropped X.
    if halt():
        return
    if game.take_foreground() != initial.window or game.cutscene_blocked():
        raise game.DialogError(message("Auto Buy · проверь магазин.", "Auto Buy · check the shop."))
    game.park_pointer(initial.window)
    if not wait(lambda: not shop_open(), halt):
        raise game.DialogError(message("Auto Buy · закрой магазин.", "Auto Buy · close the shop."))
