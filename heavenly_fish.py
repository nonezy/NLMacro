"""One Lucky Potion order for Stella's in-game Heavenly auto-craft."""
import re

import cv2
import numpy as np

import fish_points
import fishing
import game
import ocr
import points
import purchase_panel
from event_actions import HEAVENLY_BATCH as COUNT, LUCKY_FP as UNIT_PRICE, message
from event_inventory import click, matches, read_pixels, wait
from heavenly_progress import watch_progress
from heavenly_stella import visit_stella_and_check_lucky

ITEM = "Lucky Potion"
COST = COUNT * UNIT_PRICE


def _price_text(rgb):
    """Isolate the FP emblem before OCR, preserving every price digit."""
    h, w = rgb.shape[:2]
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    cyan = (g > 90) & (b > 115) & (b - r > 45) & (g - r > 35)
    # Exclude only the decorative corners. The first large cyan component
    # must be a square FP icon, taller than the numbers beside it.
    cyan[:, :round(.06*w)] = False
    cyan[:, round(.94*w):] = False
    parts = cv2.connectedComponentsWithStats(cyan.astype(np.uint8))[2][1:]
    parts = sorted((x, y, width, height) for x, y, width, height, _ in parts if height >= .25*h)
    if len(parts) != 1 + len(str(COST)):
        return ""
    x, y, width, height = parts[0]
    if not (.80 <= width / height <= 1.2 and .4*h <= height <= .72*h
            and all(part[3] < height for part in parts[1:])
            and parts[1][0] > x + width):
        return ""
    digits = rgb[round(.12*h):round(.90*h), x + width:round(.94*w)]
    return ocr.read_word(digits).strip()


def _word(key, panel=None):
    rgb = panel.crop(key) if panel is not None else points.grab(key)
    if rgb is None or not rgb.size:
        return ""
    if key == fishing.PRICE:
        return _price_text(rgb)
    if key == fishing.AMOUNT_BOX:
        h, w = rgb.shape[:2]
        rgb = rgb[round(.1*h):round(.9*h), round(.08*w):round(.92*w)]
    return ocr.read_word(rgb).strip().lower()


def _modal(panel=None):
    header = "".join(_word(fishing.HEADER, panel).split())
    return header in ("confirmpurchase", "confirmpurchose")


def _ordinary(rgb):
    if rgb is None or not rgb.size:
        return False
    # In the dimmed panel behind Confirm, 720p can read "Potian".
    # Require an exact full-line reading and reject conflicting tiers.
    words = [ocr.read_word(cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC))
             for k in (1, 2, 3)]
    return (any(matches(word, ITEM) for word in words)
            and all(matches(word, ITEM) or matches(word, "Lucky Potian") for word in words))


def _unit_price(row):
    """Keep both ends of a price, ignoring only the cyan FP emblem to its left."""
    if not row.size:
        return False
    # At 1808 × 1018 the thin divider above the price can fall inside the
    # first two scanlines. Remove only a full-width rule above a blank gap,
    # never crop the left or right edge of a possible three-digit price.
    bright = np.max(row, axis=2) >= 135
    top = max(1, len(row) // 5)
    rules = np.flatnonzero(bright[:top].mean(axis=1) > .85)
    if rules.size:
        start = int(rules[-1]) + 1
        if (start - rules[0] > 2 or bright[:rules[0]].any()
                or bright[start:start+2].any()):
            return False
        row = row[start:]
        bright = bright[start:]
    r, g, b = cv2.split(row)
    aqua = (b >= 130) & (g >= 100) & (cv2.subtract(b, r) > 45) & (cv2.subtract(g, r) > 30)
    ink = bright & ~aqua
    x, y, w, h = cv2.boundingRect(ink.astype(np.uint8))
    if (h < 4 or w < 4 or x == 0 or y == 0 or x+w == row.shape[1] or y+h == len(row)
            or aqua[:, x:].any()):
        return False
    # A model can omit a narrow leading 1 or a trailing 0. Require the
    # expected number of separate glyphs as well as a matching transcript.
    runs = np.diff(np.pad(ink.any(axis=0).astype(np.int8), 1))
    if np.count_nonzero(runs == 1) != len(str(UNIT_PRICE)):
        return False
    pad = max(2, h//3)
    digits = row[:, max(0, x-pad):x+w+pad]
    return ocr.read_word(digits).strip() == str(UNIT_PRICE)


def _offer(view=None):
    view = view or points.buy_page()
    if (not view or not fishing.fishing_shop_open(view) or fishing.sell_page(view)
            or purchase_panel.locate(view.image) is not None):
        return False
    card = view.crop(fishing.SLOT)
    if card is None or not card.size:
        return False
    h, w = card.shape[:2]
    title = card[round(.54*h):round(.73*h), 1:-1]
    # Read the full row. An offset price of 125 or 250 must not turn into 25
    # just because the first or the last digit is outside a central crop.
    edge = max(3, round(.02*w))
    price = card[round(.85*h):round(.97*h), edge:-edge]
    return _ordinary(title) and _unit_price(price)


def _selected(view=None):
    return _ordinary(view.crop(fishing.PRODUCT_NAME) if view else points.grab(fishing.PRODUCT_NAME))


def _open_shop(vip, halt, report):
    route = fishing.TO_SHOP if vip else fishing.TO_SHOP_FREE
    if not (fishing.respawn(halt) and game.handle_daily_rewards(halt, report)
            and game.align_camera(halt) and fishing.walk(route, halt)
            and fishing.nap(.5, halt) and fishing.talked(halt, report)
            and fishing.open_sell_dialogue(halt, report)):
        return False
    # Click in the left half so the hand cannot hide "Buy" from _offer.
    tab = points.box(fishing.BUY_TAB)
    if not tab:
        return False
    l, t, r, b = tab
    if not click((l, t, (l+r)//2, b), halt,
                 lambda: fishing.fishing_shop_open() and points.box(fishing.BUY_TAB) == tab):
        return False
    return wait(_offer, halt, 7)


def _quote(panel=None):
    if panel is None:
        panel = points.order_form()
    return panel is not None and _ordinary(panel.product) and _order_matches(panel)


def _order_matches(panel):
    # Verify both renderings of the amount and the recalculated FP total in
    # the same frame. Sold Out, a stale total, and conflicting digits all fail.
    if not _modal(panel):
        return False
    stock = _word(fishing.AMOUNT_TEXT, panel)
    available = re.fullmatch(rf"{COUNT}\s*/\s*([1-9][0-9]{{0,5}}|[1-9][0-9]{{0,2}},[0-9]{{3}})", stock)
    return (available is not None and int(available[1].replace(",", "")) >= COUNT
            and _word(fishing.AMOUNT_BOX, panel) == str(COUNT)
            and read_pixels(panel.crop(fishing.AMOUNT_BOX)) == [str(COUNT)]
            and _word(fishing.PRICE, panel) in (str(COST), f"{COST:,}"))


def _purchase_hover(before, after):
    """Purchase grows about 2% around its centre on hover. Never follow a move."""
    if not before or not after:
        return False
    for axis in (0, 1):
        size = before[axis+2] - before[axis]
        left = before[axis] - after[axis]
        right = after[axis+2] - before[axis+2]
        if size <= 0 or min(left, right) < 0 or abs(left-right) > 1 or left+right > round(.03*size):
            return False
    return True


def _prepare(halt):
    shop = game.take_foreground()
    if shop is None or halt():
        return False
    page = points.buy_page()
    slot = page.box(fishing.SLOT) if page and page.window == shop else None
    if not slot or not _offer(page):
        return False
    l, t, r, b = slot

    def same_card(button=None):
        fresh = points.buy_page()
        return (fresh is not None and fresh.window == shop and fresh.box(fishing.SLOT) == slot
                and _offer(fresh) and (button is None or (
                    _purchase_hover(button, fresh.box(fishing.PURCHASE)) and _selected(fresh)))
                and game.take_foreground() == shop)

    # Hover over the bottle, not the name or unit price.
    if not click((l, t, r, t + (b-t)//2), halt, same_card):
        return False
    if not wait(_selected, halt, 6):
        return False
    page = points.buy_page()
    button = page.box(fishing.PURCHASE) if page and page.window == shop else None
    if not button:
        return False
    l, t, r, b = button
    # Leave the word Purchase unobstructed for the second OCR pass.
    if not click((l, t, l + (r-l)//3, b), halt, lambda: same_card(button)):
        return False
    def selected_form():
        panel = points.order_form()
        if panel and _modal(panel) and _ordinary(panel.product):
            return panel

    form = wait(selected_form, halt, 6)
    if not form or halt():
        return False
    window = game.take_foreground()
    if window != shop:
        return False
    amount = form.box(fishing.AMOUNT_BOX)
    header = form.box(fishing.HEADER)

    def unchanged():
        panel = selected_form()
        return (game.take_foreground() == window and panel is not None and panel.box(fishing.AMOUNT_BOX) == amount
                and panel.box(fishing.HEADER) == header)

    if not header or not amount or not click(amount, halt, unchanged):
        return False
    if not fishing.nap(.65, halt) or not unchanged() or not game.unobstructed(window, halt):
        return False
    if not game.type_term(str(COUNT)):
        return False
    # Blur the field inside the dialog. Enter could submit the purchase.
    if not click((header[0], amount[1], header[2], amount[3]), halt, unchanged):
        return False
    return wait(_quote, halt, 7)


def _same_quote(a, b):
    """Keep all label and amount pixels, ignoring only near-black background drift."""
    if (not isinstance(a.product, np.ndarray) or not isinstance(b.product, np.ndarray)
            or a.product.ndim != 3 or not a.product.size or a.product.shape != b.product.shape):
        return False
    changed = np.any(a.product != b.product, axis=2)
    if changed.any() and (a.product[changed].max() > 32 or b.product[changed].max() > 32):
        return False
    fields = (fishing.HEADER, fishing.AMOUNT_TEXT, fishing.AMOUNT_BOX, fishing.PRICE)
    for key in fields:
        first, second = a.crop(key), b.crop(key)
        if first is None or not first.size or not np.array_equal(first, second):
            return False
    return True


def _confirm(before, halt, report, check_progress):
    """Return whether the debit was confirmed, or None if no receipt check started."""
    if before < COST or halt():
        return None
    window = game.desktop.require_foreground()
    box = points.box(fishing.CONFIRM)
    if not box:
        return None
    pending = False
    latest = None

    def verified():
        nonlocal latest
        if fish_points.steady(halt, fishing.nap) != before or halt():
            return False
        # Keep the observer running during the final, potentially slow, price
        # and amount reads. Ask for its last frame immediately before payment.
        form = points.order_form()
        if not form or form.box(fishing.CONFIRM) != box or not _quote(form) or halt():
            return False
        # A new item or amount can keep the same Confirm rectangle. The
        # background can also move behind the translucent shop. Re-read a
        # changed quote in full instead of trusting or rejecting it by position.
        latest = points.order_form()
        if not latest or latest.box(fishing.CONFIRM) != box or halt():
            return False
        return (_same_quote(form, latest) or _quote(latest)) and not halt()

    def before_press():
        nonlocal pending
        # Joining the observer ends its coverage. Do no more slow OCR after
        # this point. If the final frame changed, abandon the order.
        check_progress()
        if halt():
            return False
        last = points.order_form()
        if not last or last.box(fishing.CONFIRM) != box or not _same_quote(latest, last):
            return False
        pending = not halt() and game.desktop.require_foreground() == window
        return pending

    def same_window():
        if game.desktop.require_foreground() != window:
            raise game.NotFocused(message("Окно игры изменилось.", "Game window changed."))
        return window

    # Avoid covering the price during the last read.
    l, t, r, b = box
    try:
        if not click((l, t, l + (r-l)//4, b), halt, verified, before_press=before_press):
            pending = False
            return None
        if halt():
            return None
        check_progress.after_click()
        expected = before - COST
        confirmed = (wait(lambda: fish_points.read_both(same_window()) == expected, halt, 9)
                     and not halt() and fish_points.steady(halt, fishing.nap) == expected)
        if confirmed:
            same_window()
        pending = not confirmed
        return confirmed
    finally:
        # Stop and lost focus bypass the normal dialog error in the session loop.
        if pending:
            report(message(f"Flarg · списание не подтверждено. До покупки было {before} FP. Проверь баланс перед запуском.",
                           f"Flarg · debit unconfirmed. You had {before} FP. Check the balance before restarting."))


def _close_shop(halt, report):
    # Confirm Purchase can stay open after the debit.
    if _modal():
        close = points.box(fishing.POPUP_X)
        if (not click(close, halt, lambda: _modal() and points.box(fishing.POPUP_X) == close)
                or not wait(lambda: not _modal(), halt, 6)):
            return False
    return (not halt() and fishing.close_fishing_shop(halt, report)
            and fishing.close_flarg_dialogue(halt, report))


def buy_for_heavenly(vip, halt, report, *, record=None):
    """Called once per run, after the visit has consumed its authorization."""
    if halt():
        return
    missing = visit_stella_and_check_lucky(vip, halt, report)
    if not missing or halt():
        return
    ru_cost = f"{COST:,}".replace(",", " ")
    report(message(f"Auto Heavenly · иду к Flarg за {COUNT} Lucky Potion.",
                   f"Auto Heavenly · walking to Flarg for {COUNT} Lucky Potions."))
    with watch_progress(missing) as check_progress:
        def interrupted():
            if halt():
                return True
            check_progress.check_route()
            return False

        if not _open_shop(vip, interrupted, report):
            if halt():
                return
            raise game.DialogError(message(f"Flarg · не вижу Lucky Potion по {UNIT_PRICE} FP.",
                                           f"Flarg · could not verify Lucky Potion at {UNIT_PRICE} FP."))
        before = fish_points.steady(interrupted, fishing.nap)
        if interrupted():
            return
        if before is None or before < COST:
            raise game.DialogError(message(f"Flarg · проверь баланс. Нужно {ru_cost} FP.",
                                           f"Flarg · check the balance. Requires {COST:,} FP."))
        if not _prepare(interrupted):
            if halt():
                return
            raise game.DialogError(message(f"Flarg · не удалось проверить {COUNT} Lucky Potion за {ru_cost} FP.",
                                           f"Flarg · cannot verify {COUNT} Lucky Potions for {COST:,} FP."))
        debited = _confirm(before, interrupted, report, check_progress)
        if debited is None:
            if halt():
                return
            raise game.DialogError(message("Flarg · проверка перед оплатой не прошла. Покупка отменена.",
                                           "Flarg · final checks failed. Purchase cancelled."))
        if debited:
            if record:
                record("spent", COST)
            report(message(f"Flarg · списано {ru_cost} FP за {COUNT} Lucky Potion.",
                           f"Flarg · charged {COST:,} FP for {COUNT} Lucky Potions."))
        # A fresh receipt and an exact FP debit are independent observations.
        # Even if the HUD is unreadable, preserve the result of the observer.
        if check_progress.crafted(halt):
            report(message("Стелла · игра подтвердила Auto Crafted для Heavenly Potion.",
                           "Stella · the game confirmed Auto Crafted for Heavenly Potion."))
        elif not halt():
            report(message("Стелла · крафт Heavenly Potion не подтверждён. Повторной покупки не будет.",
                           "Stella · Heavenly Potion craft unconfirmed. No repeat purchase."))
        if not debited and not halt():
            raise game.DialogError(message("Flarg · списание FP не подтверждено. Повтор отключён.",
                                           "Flarg · FP debit unconfirmed. No retry."))
    if not halt() and not _close_shop(halt, report) and not halt():
        raise game.DialogError(message("Flarg · закрой магазин.", "Flarg · close the fishing shop."))
