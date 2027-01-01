"""Finite Stella queue. Use the regular Craft button, never latch the game's Auto switch.

Route timings and the centres of the cauldron controls are adapted from Manas'
MMacro Linux 913d006f, craftpath.py and crafter.py, under GPL-3.0.
"""
import re
import time

import cv2
import numpy as np

import fishing
import game
import npc_walk
import ocr
import proximity
import shop_price
import stella_portal
from event_actions import message
from event_inventory import click, matches, read, wait


def route(vip):
    """Walk to Stella. Send F separately, only at the cauldron."""
    # Release Space before landing beyond the narrow bridge. Walk into
    # the step before the second jump, at 1.52 s VIP or 1.90 s regular.
    # VIP can run past the arch. Turn 90 ms earlier without moving the jumps.
    ledge = ("a", 4.43 if vip else 4.52, .05, ((" ", 0, .22), (" ", 1.52, .3)))
    # Direction, movement duration, fixed pause after the leg, overlapping
    # key holds measured from the beginning of that leg.
    legs = (
        ("s", 5.65, .05, (("a", 0, 3.),)), ("d", .8, .05, ()), ("a", .6, .05, ()),
        ("w", .07, .05, ()), ("s", 6.95, .05, ((" ", 0, .05),)), ("a", 1.6, .05, ()),
        ("s", 4.08, .05, (("a", 1.4, .08),)), ("a", .15, .15, ()), ("d", .1, .05, ()),
        ledge, ("s", 2., 1., ()), ("a", 1.6, 0, ()),
    )
    speed = 1 if vip else 1.25
    now, events = 0., []
    for direction, duration, pause, overlaps in legs:
        for key, offset, hold in ((direction, 0, duration), *overlaps):
            start = now + speed * offset
            end = start + hold * (1 if key == " " else speed)
            events.extend(((start, "down", key), (end, "up", key)))
        now += speed * duration + pause
    return sorted(events)


def walk_to_stella(events, vip, halt, report):
    """Keep the original approach and final steps. Observe the portal in between."""
    path = route(vip)
    if halt() or events[:len(path)] != path:
        return False
    window = game.take_foreground()
    if window is None:
        return False
    # The last A hold begins inside the sanctuary. Delivery adds two more
    # holds after this one, so keep its times relative to the same point.
    cut = len(path) - 2
    if not fishing.walk(events[:cut], halt) or halt():
        return False
    crossed = stella_portal.cross(window, vip, halt, report)
    if halt() or game.take_foreground() != window:
        return False
    if not crossed:
        return crossed  # None only when the entrance was never seen.
    tail = [(t - path[cut][0], op, key) for t, op, key in events[cut:]]
    return game.take_foreground() == window and not halt() and fishing.walk(tail, halt)


def layout():
    # The panels use different fixed aspect ratios. The middle dialog shares
    # the client's centre and the side panels are inset by 2.5% of its width.
    left, top, right, bottom = game.client_box((0, 0, 1, 1))
    w, h = right - left, bottom - top

    def panel(width, height, aspect, placement):
        width = min(width * w, height * h * aspect)
        height = width / aspect
        x = {"left": left + .025*w, "right": right - .025*w - width,
             "centre": left + (w - width)/2}[placement]
        y = top + (h - height)/2
        return lambda a, b, c, d: (round(x + a*width), round(y + b*height),
                                   round(x + c*width), round(y + d*height))

    selected = panel(.25, .6, .726, "left")
    recipes = panel(.25, .7, .635, "right")
    dialog = panel(.30, .30, 1.5, "centre")
    return {
        "search": recipes(.04, .117, .96, .157),
        "first": recipes(.055, .179, .945, .234),
        "first_body": recipes(.08, .242, .92, .296),
        "close": recipes(.92, .002, .99, .049),
        "name": selected(.035, .046, .965, .127),
        "counts": selected(.02, .524, .98, .917),
        "open": selected(.057, .899, .64, .968),
        "title": dialog(0, 0, 1, .085),
        "warning": dialog(.01, 0, .99, .9),
        "ingredients": dialog(.01, .10, .99, .89),
        "add": dialog(.01, .904, .49, .99),
        "craft": dialog(.51, .904, .99, .99),
        "back": dialog(.94, 0, .998, .076),
        "toast": game.client_box((.795, .40, .995, .90)),
        "answer": game.client_box((.275, .70, .725, .87)),
    }


def _label(box, *labels):
    return any(matches(line, label) for line in read(box) for label in labels)


def _potion_rank(rgb, family):
    """Read the coloured title and count the separate strokes in its Roman numeral."""
    r, g, b = cv2.split(rgb)
    if family == "Forbidden Potion":
        contrast = rgb.min(axis=2)
        bright = contrast > 150
    elif family == "Haste Potion":
        contrast = cv2.subtract(b, r)
        bright = (b > 80) & (b > g)
    else:
        contrast = cv2.subtract(g, cv2.max(r, b))
        bright = g > 80
    peak = int(contrast.max())
    if peak < 40:
        return None
    # A green present behind the translucent panel reaches 72, while even
    # the darkest tier III title has strokes above 90 on this panel.
    ink = ((contrast > .45 * peak) & bright).astype(np.uint8)
    parts = cv2.connectedComponentsWithStats(ink)[2][1:]
    glyphs = sorted((x, y, w, h, area) for x, y, w, h, area in parts if h > .18 * len(ink))
    if not glyphs:
        return None
    # On a dark II/III card the OCR engine can report a single lowercase L.
    # Each I is a solid, narrow stroke with a shared baseline. Require a
    # wider gap between the last letter of the name and the first stroke.
    strokes = []
    while glyphs:
        x, y, w, h, area = glyphs[-1]
        if not (.12*h <= w <= .43*h and area >= .78*w*h):
            break
        if strokes and (abs(strokes[-1][1]-y) > 2 or abs(strokes[-1][3]-h) > 2
                        or not 0 < strokes[-1][0]-x-w < .55*h):
            return 0
        strokes.append(glyphs.pop())
    if not 1 <= len(strokes) <= 3 or not glyphs:
        return 0
    start, _, w, h, _ = strokes[-1]
    stop = glyphs[-1][0] + glyphs[-1][2]
    if (not .42*h < start-stop < 1.3*h or ink[:, :1].any() or ink[:, -1:].any()
            or ink[:, strokes[0][0]+strokes[0][2]:].any()):
        return 0
    label = ink[:, max(0, glyphs[0][0]-8):stop+min(5, start-stop)] * 255
    name = ocr.read_word(cv2.cvtColor(label, cv2.COLOR_GRAY2RGB))
    recognised = matches(name, family) or (family == "Haste Potion" and matches(name, "Hoste Potion"))
    return len(strokes) if recognised else 0


def _recipe_label(box, item):
    # Read the entire title in one pass so a detached Roman numeral is
    # never silently dropped. Suppress the scenery behind the panel.
    rgb = game.grab(box)
    if rgb is None or not rgb.size:
        return False
    if item.startswith(("Fortune Potion ", "Haste Potion ", "Forbidden Potion ")):
        family = item.rsplit(" ", 1)[0]
        rank = _potion_rank(rgb, family)
        if rank is not None:
            return rank > 0 and item == family + " " + "I" * rank
    # Heavenly has a pink title. Its red channel separates the lettering
    # from the turquoise highlight when game auto-craft is active.
    channel = rgb[:, :, 0] if item == "Heavenly Potion" else rgb.max(axis=2)
    ink = np.maximum(channel.astype(np.int16) - 90, 0).astype(np.uint8)
    cols = np.flatnonzero(ink.max(axis=0) > 20)
    if not cols.size or cols[0] == 0 or cols[-1] == ink.shape[1] - 1:
        return False
    row = cv2.cvtColor(ink[:, max(0, cols[0] - 8):cols[-1] + 9], cv2.COLOR_GRAY2RGB)
    label = ocr.read_word(row)
    # At 720p and 900p the lowercase "a" often reads as "o". Only allow
    # measured alternatives with the corresponding coloured title.
    if item == "Rage Potion" and matches(label, "Roge Potion"):
        r, g, b = cv2.split(rgb)
        return (cv2.subtract(r, cv2.max(g, b)) > 75).mean() > .025
    if item == "Void Heart" and matches(label, "Void Heort"):
        return (rgb.min(axis=2) > 150).mean() > .025
    return matches(label, item) or (item == "Heavenly Potion" and matches(label, "Heovenly Potion"))


def _screen(boxes):
    return _label(boxes["open"], "Open Recipe", "Recipe")


def _modal(boxes):
    return _label(boxes["title"], "Add Ingredients", "Ingredients")


def _ready(boxes, item):
    return (_modal(boxes) and _recipe_label(boxes["name"], item)
            and _label(boxes["craft"], "Craft", "Croft")
            and not any(re.search(r"\b(warning|confirm|consumed|insufficient)\b", line)
                        for line in read(boxes["warning"])))


def _open(boxes, walk, vip, halt, report):
    if _screen(boxes):
        return True
    if not walk or halt() or _modal(boxes):
        return False
    window = game.take_foreground()
    if window is None:
        return False
    area = game.client_box((.20, .20, .80, .80))

    def arrived():
        if _screen(boxes):
            return "open"
        if proximity.prompt(game.grab(area), "f", "Cauldron", "Craft Potion"):
            return "prompt"

    report(message("Auto Craft · иду к котлу Стеллы.", "Auto Craft · walking to Stella’s cauldron."))
    # Missing the portal and missing the cauldron share a single retry.
    for attempt in range(2):
        if attempt:
            if _screen(boxes) or _modal(boxes) or not npc_walk.can_retry(window, halt):
                return False
            report(message("Стелла · повторяю подход от спавна один раз.",
                           "Stella · retrying the walk from spawn once."))
        if halt() or game.take_foreground() != window:
            return False
        if not (fishing.respawn(halt) and game.handle_daily_rewards(halt, report)
                and game.align_camera(halt) and fishing.nap(.5, halt)):
            return False
        walked = walk_to_stella(route(vip), vip, halt, report)
        if walked is None:
            continue
        if not walked or not fishing.nap(.5, halt):
            return False
        state = wait(arrived, halt, 6)
        if halt() or game.take_foreground() != window:
            return False
        if not state:
            report(message("Стелла · не вижу F у котла (Cauldron, Craft Potion). Проверь путь и доступ к порталу.",
                           "Stella · no F prompt at the cauldron (Cauldron, Craft Potion). Check the route and portal access."))
            continue
        if state == "prompt":
            state = arrived()
        if state == "open":
            return True
        if (state != "prompt" or halt() or area != game.client_box((.20, .20, .80, .80))
                or game.take_foreground() != window or halt()):
            return False
        if game.tap("f", hold=.17) is False:
            return False
        return wait(lambda: _screen(boxes), halt, 6)
    return False


def _choose_recipe(boxes, item, halt):
    """Select a recipe without opening or filling the ingredients dialog."""
    if halt() or not _screen(boxes) or _modal(boxes):
        return False
    if not _recipe_label(boxes["name"], item):
        if not click(boxes["search"], halt, lambda: _screen(boxes)) or halt():
            return False
        # Item names are drawn from the ASCII recipe allowlist only.
        if not game.type_term(item.lower()) or halt() or game.tap("enter") is False:
            return False
        if not wait(lambda: _recipe_label(boxes["first"], item), halt, 6):
            return False
        if not click(boxes["first_body"], halt, lambda: _recipe_label(boxes["first"], item)):
            return False
        return wait(lambda: _recipe_label(boxes["name"], item), halt, 6)
    return True


def _select(boxes, item, halt):
    if _modal(boxes):
        return _ready(boxes, item)
    if not _choose_recipe(boxes, item, halt):
        return False
    if not click(boxes["open"], halt, lambda: _screen(boxes) and _recipe_label(boxes["name"], item)):
        return False
    return wait(lambda: _ready(boxes, item), halt, 8)


_NUMBER = r"(?:[0-9]{1,8}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2})"
_PAIR = re.compile(rf"(?<![\d,.+−-])({_NUMBER})\s*/\s*({_NUMBER})(?![\d,.])")


def amounts(lines):
    """Return all readable deposited/required pairs, rejecting broken rows."""
    values = []
    for line in lines:
        if "/" not in line:
            continue
        # Stella's small zero can read as "o". Only a complete parenthesized
        # counter may use it, and only on the deposited side.
        line = re.sub(rf"\(\s*[oO]\s*/\s*({_NUMBER})\s*\)", r"(0/\1)", line)
        found = _PAIR.search(line)
        if not found or line.count("/") != 1:
            return ()
        # Do not accept the numeric fragment of a misread count such as O1/5 or 1/5O.
        start, end = found.span()
        if (start and line[start - 1].isalpha()) or (end < len(line) and line[end].isalpha()):
            return ()
        have, need = (int(s.replace(",", "")) for s in found.groups())
        if not need or have > need:
            return ()
        values.append((have, need))
    return tuple(values)


def _ingredient_matches(image, index, have, need):
    """Cross-check a visible counter and the green completion mark at 900p."""
    h, w = image.shape[:2]
    y, x = round((.158 + index * .207) * h), w // 2
    mark = image[y-round(.088*h):y, x-15:x+15].astype(np.int16)
    r, g, b = mark.transpose(2, 0, 1)
    green = (g > 120) & (g-r > 55) & (g-b > 40)
    if have == need:
        # A tick descends on the left and rises farther on the right.
        if not (55 <= green.sum() <= 100 and green[9:15, 4:10].any()
                and green[15:19, 9:15].any() and green[:6, 21:27].any()
                and not green[:7, :15].any()):
            return False
    elif green.sum() >= 25:
        return False
    radius = 25 if have == need else round((6*len(str(need)) + 7) * h / 213)
    half = round(.025*h)
    row = image[y-half:y+half+1, x-radius:x+radius].min(axis=2)
    gray = cv2.cvtColor(row, cv2.COLOR_GRAY2RGB)
    raw = "".join(ocr.read_word(gray).split())
    expected = f"{have}/{need}"
    if re.fullmatch(r"[0-9]+/[0-9]+", raw):
        return raw == expected
    if have == need:
        # The game dims a completed counter under the green check mark.
        if need == 1:
            # At 900p "1/1" can become "171". Require two identical
            # narrow strokes with a dark outline, one on either side.
            strokes = [row[4:8, pos:pos+3].astype(int) for pos in (radius-7, radius+6)]
            return (all((s[:, 0] > 35).all() and (s[:, 1] > 60).all() and (s[:, 2] < 16).all()
                        for s in strokes) and np.max(np.abs(strokes[0]-strokes[1])) <= 5)
        enlarged = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return ocr.read_word(enlarged).strip() == expected
    if need > 999:
        return False
    # The thin horizontal rule crosses the counter. Remove only short
    # components. A square OCR symbol is a zero only with a closed hole.
    _, labels, stats, _ = cv2.connectedComponentsWithStats((row > 150).astype(np.uint8))
    parts = sorted((x, y, w, h, i) for i, (x, y, w, h, _) in enumerate(stats) if i and h >= 5)
    if len(parts) != len(expected):
        return False
    l, t, width, height, _ = parts[0]
    if not have and not shop_price.square_zero(gray[t:t+height, l:l+width]):
        return False
    if not have and need >= 10:
        # The bar can turn a 6 into an 8 if it is binarized. Read the
        # original denominator on its own, following a diagonal slash.
        sx, sy, sw, sh, label = parts[1]
        ys, xs = np.nonzero(labels == label)
        if sw < 3 or sh < height or xs[ys == ys.min()].mean() <= xs[ys == ys.max()].mean():
            return False
        start, stop = parts[2][0]-1, parts[-1][0]+parts[-1][2]+1
        if start < sx+sw or stop > gray.shape[1]:
            return False
        digits = gray[:, start:stop]
        # Extra padding around the narrow "10" can merge the two digits.
        large = cv2.resize(digits, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return ocr.read_word(digits).strip() == ocr.read_word(large).strip() == str(need)
    bits = np.isin(labels, [i for *_, i in parts])
    x, y, w, h = cv2.boundingRect(bits.astype(np.uint8))
    ink = np.where(bits, row, 0)[y:y+h, x:x+w]
    word = cv2.resize(np.pad(ink, 3), None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    clear = ocr.read_word(cv2.cvtColor(word, cv2.COLOR_GRAY2RGB)).strip()
    return clear == expected or (not have and clear == f"□/{need}")


def _compact_counts(panel, modal):
    """900p shows up to seven recipe rows but only four whole modal counters."""
    # Count the green or white counter lines independently of OCR. A missing
    # row, shifted scroll position or clipped value must not mean "complete".
    rows = (panel[:, 240:353, 1] > 142).sum(axis=1) > 5
    present = [rows[y-5:y+6].sum() >= 6 for y in (54, 75, 96, 117, 138, 158, 179)]
    count = sum(present)
    if not count or not all(present[:count]):
        return ()
    result = ()
    # Read the complete recipe, then just the numeric column at another scale.
    numeric = cv2.cvtColor(panel[36:186, 230:354, 1], cv2.COLOR_GRAY2RGB)
    for area, scale in ((panel, 1.5), (numeric, 2)):
        image = cv2.resize(area, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        values = amounts(ocr.read_lines(image))
        if len(values) != count or (result and result != values):
            return ()
        result = values
    if all(_ingredient_matches(modal, i, *pair) for i, pair in enumerate(result[:4])):
        return result
    return ()


def _counts(boxes):
    if "name" in boxes:
        l, t, r, b = boxes["counts"]
        x, y, end, bottom = boxes["ingredients"]
        if (b-t, r-l, bottom-y, end-x) == (212, 376, 213, 396):
            # Read both panels in one capture to avoid mixing two states.
            frame = game.grab((l, y, end, b))
            if frame is None or frame.shape != (b-y, end-l, 3):
                return ()
            return _compact_counts(frame[t-y:, :r-l], frame[:bottom-y, x-l:])
    # The recipe pane remains visible behind Add Ingredients. Either area
    # may lack counters, but a broken or contradictory reading is unsafe.
    result = ()
    for key in ("counts", "ingredients"):
        lines = read(boxes[key])
        if not any("/" in line for line in lines):
            continue
        values = amounts(lines)
        if not values or (result and result != values):
            return ()
        result = values
    return result


def _action_area(box):
    """Keep the pointer between the warning icon and the lettering on hover."""
    l, t, r, b = box
    return l, t, l + round((r-l)*.36), b


_AUTO_CRAFTED = object()


def _fill(boxes, item, halt, *, receipt_halt=None):
    required = _counts(boxes)
    if not required or halt():
        return False
    full = tuple((n, n) for _, n in required)

    def verify():
        return (_ready(boxes, item) and _label(boxes["add"], "Add Everything", "Add All")
                and _counts(boxes) == required and not _crafted(boxes, item))

    if required != full:
        if not click(_action_area(boxes["add"]), halt, verify):
            return False

    def outcome():
        # The game can consume the ingredients and reset to 0/10 before
        # the first poll. Only a fresh, item-specific receipt is success.
        if required != full and _crafted(boxes, item):
            return _AUTO_CRAFTED
        if _ready(boxes, item) and _counts(boxes) == full:
            return full

    # A warning may require manual acceptance. Never accept or suppress one.
    return wait(outcome, receipt_halt or halt, 5)


def _crafted(boxes, item):
    # A separate toast for another item must not validate the current selection.
    title = re.escape(item.casefold())
    receipt = re.compile(rf"(?:(?:successfully |potion )?crafted[ !:.−-]+{title}|"
                         rf"{title}[ !:.−-]+(?:successfully )?crafted)[ !.]*")
    auto = game.fold(f"Your {item} was automatically crafted")
    for area in ("answer", "toast"):
        lines = read(boxes[area])
        # A detached Roman numeral can turn the wrong tier into a match.
        if any(re.fullmatch(r"[i1l|]{1,3}[.!]?", line) for line in lines):
            continue
        for i, line in enumerate(lines):
            if (area == "answer" and re.fullmatch(r"[a-zA-Z\s]+[.!]?", line)
                    and game.fold(line.rstrip("!.")) == auto):
                return True
            if receipt.fullmatch(line):
                return True
            if (i + 1 < len(lines) and line.strip(" !:.−-") in
                    ("potion crafted", "successfully crafted", "crafted") and
                    matches(lines[i+1].strip(" !:.−-"), item)):
                return True
    return False


def _craft_one(boxes, item, halt, *, deadline=None):
    # Expiry forbids *input*. A previous click may already have consumed
    # ingredients, so allow its normal, bounded read-only confirmation.
    def blocked():
        return halt() or (deadline is not None and time.monotonic() >= deadline)

    if not _select(boxes, item, blocked):
        return False
    # Add Everything itself consumes inventory. Don't refill while the
    # preceding result is still visible or the recipe might be resetting.
    if not wait(lambda: not _crafted(boxes, item), blocked, 6):
        return False
    full = _fill(boxes, item, blocked, receipt_halt=halt)
    if full is _AUTO_CRAFTED:
        return True
    if not full:
        return False

    def confirmed():
        # A late receipt from the preceding unit must not validate the next
        # click. Check once more after moving the pointer over Craft.
        return _ready(boxes, item) and _counts(boxes) == full and not _crafted(boxes, item)

    if not click(_action_area(boxes["craft"]), blocked, confirmed):
        return False
    return wait(lambda: _crafted(boxes, item), halt, 5)


def craft(orders, walk, vip, halt, report):
    boxes = layout()
    if not _open(boxes, walk, vip, halt, report):
        if halt():
            return
        if walk:
            raise game.DialogError(message("Auto Craft · не удалось открыть котёл Стеллы. Проверь маршрут и доступ к порталу.",
                                           "Auto Craft · could not open Stella’s cauldron. Check the route and portal access."))
        raise game.DialogError(message("Auto Craft · открой котёл Стеллы перед запуском.",
                                       "Auto Craft · open Stella’s cauldron before starting."))
    for order in orders:
        deadline = time.monotonic() + 60 * order.minutes if order.minutes else None
        for i in range(order.count):
            if halt():
                return
            if deadline is not None and time.monotonic() >= deadline:
                report(f"Auto Craft · {order.item} · {i}/{order.count} · " + message(
                    "время вышло, остаток строки пропущен.", "time limit reached, rest of row skipped."))
                break
            if not _craft_one(boxes, order.item, halt, deadline=deadline):
                if halt():
                    return
                if deadline is not None and time.monotonic() >= deadline:
                    raise game.DialogError(f"Auto Craft · {order.item} · " + message(
                        "время вышло до подтверждения. Проверь ингредиенты.",
                        "time limit reached before confirmation. Check the ingredients."))
                raise game.DialogError(f"Auto Craft · {order.item} · " + message(
                    "крафт не подтверждён. Проверь ингредиенты и предупреждения игры.",
                    "craft unconfirmed. Check ingredients and in-game warnings."))
            report(f"Auto Craft · {order.item} · {i + 1}/{order.count}")
        if halt():
            return
        if _modal(boxes) and (not click(boxes["back"], halt, lambda: _modal(boxes))
                              or not wait(lambda: not _modal(boxes), halt)):
            raise game.DialogError(message("Закрой окно ингредиентов.", "Close the ingredients dialog."))
    if not halt() and (not click(boxes["close"], halt, lambda: _screen(boxes))
                       or not wait(lambda: not _screen(boxes), halt)):
        raise game.DialogError(message("Закрой окно крафта.", "Close the crafting window."))
