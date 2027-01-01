"""One-shot Delivery and biome-aware Resonance and Chalice visits.

English task formats, dialogue layout, biome/item mapping and boost estimates
adapted from Manas' MMacro Linux 913d006f, questboard.py, grail.py and chalice.py
(GPL-3.0). Never dismiss quests or retry a spend on an unclear result.
"""
from dataclasses import dataclass
import re
import time

import cv2
import numpy as np

from biome_names import OFFERINGS, base_biome
from event_actions import message
from event_inventory import click, read, wait
import fishing
import game
from grail_state import GrailEffect
from grail_vision import (
    at_grail, beam_position, below_vip_ladder, cup_in_range, falling_at_bench,
    grail_ledge as _grail_ledge, grail_position,
    missed_left_ledge, missed_vip_corner, upper_ledge, upper_stairs,
    vip_bridge_right, vip_stair_shorter, vip_turn_extension,
)
import npc_walk
import ocr
import points
import proximity
import questboard
from quest_routes import (
    GRAIL_VIP_FACTOR, grail_backup_route, grail_route, npc_route,
    GRAIL_VIP_BRIDGE_REST, vip_climb_start,
)


# Only single-item handovers with a measured route. Delivery I needs two
# stacks and Delivery III goes to the travelling merchant Mari.
DELIVERIES = {
    "delivery ii": ("Eternal Flame", "Stella"),
    "delivery iv": ("Potion of Bound", "Lime"),
    "delivery v": ("Warp Potion", "Jake"),
}
DELIVERY_HEADERS = ("delivery",)
MANUAL = {
    "deliveryi": "give10luckypotionsand10speedpotionstolime",
    "deliveryiii": "givestrangepotionitomari",
}
RESONANCE_HEADERS = ("resonanceof", "resononceof")
QUEST_HEADERS = DELIVERY_HEADERS + RESONANCE_HEADERS
OPTIONS = ("auto_delivery", "auto_resonance", "auto_chalice")
NULL_DURATION = 99


def validate(settings):
    for key in (*OPTIONS, "grail_check_inventory", "grail_vip_checks"):
        if type(settings.get(key, False)) is not bool:
            raise ValueError(key)
    if settings.get("auto_chalice"):
        raw = settings.get("chalice_biomes")
        if not isinstance(raw, str) or len(raw) > 200 or any(
                base_biome(b.strip()) not in OFFERINGS for b in raw.split(",")):
            raise ValueError(message("Укажи биомы для Грааля через запятую.",
                                     "Enter comma-separated biomes for the Grail."))


@dataclass(frozen=True)
class Task:
    title: str
    item: str
    npc: str = ""
    biome: str = ""
    number: str = ""


def _offering_names(item):
    """Exact alternatives for the same offering in the game and quest list."""
    if item in ("NULL", "NULL?"):
        return ("NULL", "NULL?")
    if item in ("Curruptaine", "Corruptaine"):
        return ("Curruptaine", "Corruptaine")
    return (item,)


def _resonance_title(title, canonical):
    # RapidOCR reads lowercase a as o and sometimes the initial D as O.
    key = canonical.replace(" ", "")
    return title in (key, key.replace("a", "o")) or (
        key == "resonanceofdarkness" and title == "resononceofoorkness")


def _resonance_task(title, objective, number):
    """Recognize full sentences only. A card on the board has no progress bar."""
    for biome, (suffix, item, _, _) in OFFERINGS.items():
        if not suffix:
            continue
        canonical = "resonance of " + suffix.casefold()
        if not _resonance_title(title, canonical):
            continue
        for label in _offering_names(item):
            name = re.escape(label.casefold().replace(" ", ""))
            plain = rf'-?offer(?:x?1)?("?){name}\1to(?:the)?grailofresonance'
            # Only accept font substitutions in the matching quoted sentence.
            # The final Offer prompt still requires an exact item name.
            printed = rf'-?offer"{name.replace("a", "o")}"tothegroilofresononce'
            if re.fullmatch(plain, objective) or (title != canonical.replace(" ", "")
                                                 and re.fullmatch(printed, objective)):
                return Task(canonical, item, biome=biome, number=number)
        return None


def parse_tasks(lines, *, completed=False, headers=QUEST_HEADERS):
    """Require the title, exact task and its own explicit 0/1 or 1/1 bar."""
    lines = [" ".join(s.casefold().split()) for s in lines]
    tasks = set()
    for i, line in enumerate(lines):
        title, marker, number = line.partition("#")
        number = number.strip()
        if marker and not re.fullmatch(r"[0-9]+", number):
            continue
        # RapidOCR can join words on long lines.
        compact = title.replace(" ", "")
        if not compact.startswith(headers):
            continue
        # Delivery Il is an observed OCR spelling of II. Only accept it
        # with II's exact Eternal Flame objective and recipient.
        if compact == "deliveryil":
            compact = "deliveryii"
        delivery = re.fullmatch(r"delivery(i|ii|iii|iv|v)", compact)
        if delivery:
            title = "delivery " + delivery[1]
            if title not in DELIVERIES:
                continue

        for n in (1, 2):
            if i + n + 1 >= len(lines):
                break
            block = " ".join(lines[i+1:i+n+2])
            match = re.fullmatch(r"(.+?)\.?\s+([01])\s*/\s*1", block)
            if not match or (match[2] == "1") != completed:
                continue
            # A second adjacent counter leaves the progress ambiguous.
            after = i + n + 2
            if after < len(lines) and re.fullmatch(r"\d+\s*/\s*\d+", lines[after]):
                continue
            objective = match[1].replace(" ", "")
            if delivery:
                item, npc = DELIVERIES[title]
                name = re.escape(item.casefold().replace(" ", ""))
                if re.fullmatch(rf'-?give(?:x?1)?("?){name}\1to{npc.casefold()}', objective):
                    tasks.add(Task(title, item, npc=npc, number=number))
                continue
            task = _resonance_task(compact, objective, number)
            if task:
                tasks.add(task)
    return tasks


def _task_lines(image, *, separate_lines=False):
    """Recheck ambiguous words in their original row before parsing."""
    if image is None or not image.size:
        return []
    if image.shape[0] < 160:
        image = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    lines = []
    for polygon, text, confidence in ocr.read_regions(image, batch_size=1 if separate_lines else 2):
        compact = "".join(text.casefold().split())
        if confidence >= .85:
            if re.match(r'^-?dffer"', compact) and _isolated_word(image, polygon, 0) == "offer":
                text = compact.replace("dffer", "offer", 1)
            elif (re.match(r'^-?offer"lcicle"to', compact)
                  and _isolated_word(image, polygon, 1) == '"icicle"'):
                text = compact.replace('"lcicle"', '"icicle"', 1)
        frost = re.fullmatch(r"offer(x?1)?lcicleto(the)?grailofresonance\.?", compact)
        if frost and confidence >= .85:
            count = (frost[1] + " ") if frost[1] else ""
            article = "the " if frost[2] else ""
            label = f"offer {count}lcicle to {article}grail of resonance"
            if _icicle_word(image, polygon, label):
                text = label.replace("lcicle", "icicle")
        if text.strip():
            lines.append(text)
    return lines


def _checkboxes(image):
    """Measure the row scale from the checkbox, whose size can stay fixed on resize."""
    if image is None or not image.size:
        return {}
    height, width = image.shape[:2]
    band = round(.893 * width)
    strip = image[:, band:round(.99 * width)].min(axis=2)
    _, _, stats, _ = cv2.connectedComponentsWithStats((strip > 94).astype(np.uint8))
    return {int(y): int(h) for x, y, w, h, area in stats[1:]
            if abs(x + band + w/2 - width * .944) < width * .008
            and .042 * width < min(w, h) <= max(w, h) < .061 * width
            and abs(w-h) <= max(2, .08*h)
            and .05 * w * h < area < .55 * w * h
            and -.321 * width <= y - height / 2 <= .33 * width}


def _quest_rows(image):
    """Top of each checkbox in the right-hand Quests list, in screen order."""
    return sorted(_checkboxes(image))


def _row_word(crop):
    """Leave a small margin around one line of white type."""
    cols = np.flatnonzero((crop.min(axis=2) > 132).any(axis=0))
    if not cols.size:
        return ""
    text = crop[:, max(0, cols[0] - 6):cols[-1] + 8]
    return ocr.read_word(cv2.resize(text, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)).strip()


def _quest_progress(row, invert):
    """A clipped bar, conflicting checkbox or missing counter cannot authorize input."""
    mark = row[5:27, 588:610].min(axis=2)
    ink = (mark >= 145).mean()
    digits = cv2.resize(row[60:75, 298:336].min(axis=2), (152, 60), interpolation=cv2.INTER_CUBIC)
    # Strip the progress bar behind the white numerals before recognition.
    digits = np.clip((digits.astype(np.int16) - 115) * 2, 0, 255).astype(np.uint8)
    text = ocr.read_word(cv2.cvtColor(255 - digits if invert else digits, cv2.COLOR_GRAY2RGB))
    counter = "".join(text.split())
    if (counter == "0/1" and ink < .025) or (counter == "1/1" and ink > .055):
        return counter
    return ""


def _manual_card(lines):
    """Identify only an entire manual delivery, including its own progress."""
    if len(lines) not in (3, 4):
        return None
    title, *body, counter = ("".join(line.casefold().split()) for line in lines)
    match = re.fullmatch(r"(deliveryi(?:ii)?)(?:#[0-9]+)?", title)
    if (match and counter in ("0/1", "1/1")
            and "".join(body).removeprefix("-").removesuffix(".") == MANUAL[match[1]]):
        return title, counter
    return None


def _card_tasks(image, rows, separate, *, headers=QUEST_HEADERS, manual=None):
    """Never borrow an objective or progress bar from the next card."""
    h, w = image.shape[:2]
    pending, done = set(), set()
    boxes = _checkboxes(image)
    for y in rows:
        stop = y + round(77 * boxes.get(y, 32*w/633) / 32)
        if stop > min(h, h / 2 + w * .384):
            continue
        row = cv2.resize(image[y:stop], (633, 77), interpolation=cv2.INTER_CUBIC)
        title = "".join(_row_word(row[2:32, 21:553]).casefold().split())
        if not title.startswith(headers):
            continue
        count = _quest_progress(row, separate)
        if not count:
            return None
        lines = _task_lines(row[:58, 15:613], separate_lines=separate) + [count]
        skipped = _manual_card(lines)
        if skipped and skipped[0] == title:
            if manual is not None:
                manual.append(skipped)
            continue
        tasks = parse_tasks(lines, completed=count == "1/1", headers=headers)
        # An unreadable or duplicate card cannot make a neighbouring quest unique.
        if len(tasks) != 1:
            return None
        task, = tasks
        base, marker, number = title.partition("#")
        if task in pending or task in done or bool(marker) != bool(task.number) or number != task.number:
            return None
        if task.npc:
            if base != task.title.replace(" ", "") and not (base == "deliveryil" and task.title == "delivery ii"):
                return None
        elif not _resonance_title(base, task.title):
            return None
        (pending if count == "0/1" else done).add(task)
    return pending, done


def _same_quest_page(area, halt, *, headers=QUEST_HEADERS):
    """Two reads must agree on every row, including completed tasks."""
    reads = []
    for separate in (False, True):
        if halt():
            return None
        image = game.grab(area)
        rows = _quest_rows(image)
        manual = []
        if rows:
            cards = _card_tasks(image, rows, separate, headers=headers, manual=manual)
            if cards is None:
                return None
            pending, done = cards
        else:
            lines = _task_lines(image, separate_lines=separate)
            pending = parse_tasks(lines, headers=headers)
            done = parse_tasks(lines, completed=True, headers=headers)
            titles = [i for i, line in enumerate(lines) if "".join(line.casefold().split()).startswith(headers)]
            for start, end in zip(titles, titles[1:] + [len(lines)]):
                skipped = _manual_card(lines[start:end])
                if skipped:
                    manual.append(skipped)
            if len(titles) != len(pending) + len(done) + len(manual):
                return None
        reads.append((rows, pending, done, manual))

    # The opening animation can shift the entire list by one pixel. Accept
    # only a uniform translation, with identical cards and completion states.
    before, after = reads
    if before[1:] != after[1:] or after[1] & after[2] or len(before[0]) != len(after[0]):
        return None
    offsets = {b - a for a, b in zip(before[0], after[0])}
    if len(offsets) > 1 or any(abs(dy) > 1 for dy in offsets):
        return None
    return after[:3]


def _visible_tasks(window, area, halt, shown, *, headers=QUEST_HEADERS):
    first = _same_quest_page(area, halt, headers=headers)
    if first is None or halt():
        return None
    rows, pending, done = first
    if len(rows) < 3:
        return pending, done
    # Story quests can push all three board slots below the fold. Capture
    # the last cards too, without joining OCR lines across the two views.
    if not shown() or not game.unobstructed(window, halt):
        return None
    x, y, w, h = game.client_rect(window)
    game.move_to(x + round(.54 * w), y + round(.58 * h), device_motion=True)
    if not shown() or not game.unobstructed(window, halt):
        return None
    try:
        game.desktop.scroll(-5)
        if not fishing.wait_seconds(.36, halt) or not shown() or halt():
            return None
        last = _same_quest_page(area, halt, headers=headers)
        if last is None or not last[0]:
            return None
        # A clipped last row after scrolling leaves a possible second delivery unseen.
        if last[0][-1] > (area[3] - area[1]) / 2 + .26 * (area[2] - area[0]):
            return None
        pending, done = pending | last[1], done | last[2]
        if pending & done:
            return None
        return pending, done
    finally:
        if not halt() and game.desktop.foreground() == window and shown() and game.unobstructed(window, halt):
            game.desktop.scroll(5)
            fishing.wait_seconds(.2, halt)


def _tasks(halt, *, completed=False, headers=QUEST_HEADERS):
    button = questboard.quests_button()
    window = game.desktop.require_foreground()

    def shown():
        return questboard.quests_visible(window)

    if halt():
        return set()
    if not button or not (shown() or (click(button, halt) and wait(shown, halt))):
        if halt():
            return set()
        raise game.DialogError(message("Не удалось открыть Quests.", "Could not open Quests."))
    area = game.client_box((.40, .25, .75, .75))
    pair = _visible_tasks(window, area, halt, shown, headers=headers)
    if not halt() and not (click(button, halt, shown) and wait(lambda: not shown(), halt)):
        raise game.DialogError(message("Закрой окно Quests.", "Close the Quests window."))
    if not pair or halt():
        return set()
    return pair[1] if completed else pair[0]


def _has_item(item, halt, report):
    if halt():
        return False
    try:
        if not game.open_by_click("inventory", halt) or not game.select_items(halt):
            return False
        # The inventory search accepts letters and spaces. Omit the
        # question mark in NULL? and verify the full resulting slot twice.
        for term in dict.fromkeys(label.lower().rstrip("?") for label in _offering_names(item)):
            if halt():
                return False
            slot = game.search_item(term, report, halt, game.paced, tries=1)
            if slot is not None:
                return not halt() and game.find_item(term)[0] == slot
        return False
    finally:
        if not halt() and game.inventory_shown() and not game.close_inventory():
            raise game.DialogError(message("Закрой инвентарь.", "Close the inventory."))


def _grail_view(halt, *, steps=game.TILT_STEPS):
    """Look down from a repeatable distance after Collection and full zoom out."""
    if halt() or not game.tilt_up(halt, steps=steps) or halt():
        return False
    window = game.desktop.require_foreground()
    x, y, width, height = game.client_rect(window)
    game.move_to(x + width // 2, y + height // 2)
    for _ in range(4):
        if halt() or game.desktop.require_foreground() != window:
            return False
        game.desktop.scroll(1)
        if not fishing.wait_seconds(.075, halt):
            return False
    if not fishing.wait_seconds(.4, halt):
        return False
    game.park_pointer(window)
    return not halt()


def _beam_pair(halt):
    """Only steer from two stationary views of the same landing."""
    # A hand or weather effect may cover one edge of the landing for a
    # frame. Discard that pair. Never retry two conflicting measurements.
    for attempt in range(2):
        if halt() or (attempt and not fishing.wait_seconds(.12, halt)):
            return None
        first = beam_position(game.grab(game.client_box((0, 0, 1, 1))))
        if first is None:
            continue
        if halt() or not fishing.wait_seconds(.12, halt) or halt():
            return None
        second = beam_position(game.grab(game.client_box((0, 0, 1, 1))))
        if second is None:
            continue
        if halt() or abs(first[0]-second[0]) > 3 or abs(first[1]-second[1]) > 6:
            return None
        return first, second
    return None


def _beam_landing(halt, factor=1.):
    """Take a single short forward step only on a centred beam with a visible exit."""
    for attempt in range(2):
        pair = _beam_pair(halt)
        if not pair:
            return False
        _, second = pair
        if not second[1]:
            return True
        if attempt:
            return False
        # A recorded 0.4 s movement covered about 88 px. Aim for 20 px of overlap.
        step = min(.405, (second[1]-20)/220) * factor
        if (not fishing.walk([(0., "down", "s"), (step, "up", "s")], halt)
                or not fishing.wait_seconds(.4, halt)):
            return False
    return False


def _landing_visible(check, halt, *, report=None, **options):
    """Retry a transient obstruction at rest. None means visibility timed out."""
    def observe():
        return check(game.grab(game.client_box((0, 0, 1, 1))), **options)

    obscured = True
    for attempt in range(3):
        if halt() or (attempt and not fishing.wait_seconds(.15, halt)):
            return False
        seen = observe()
        if seen:
            return not halt()
        obscured = obscured and seen is None

    if not obscured or report is None or halt():
        return False
    report(message("Грааль · слишком темно. Жду видимую площадку до двух минут.",
                   "Grail · too dark. Waiting up to two minutes for the landing to appear."))
    for _ in range(40):
        if not fishing.wait_seconds(3., halt) or halt():
            return False
        seen = observe()
        if seen is not None:
            return seen and not halt()
    return None


def _finish_grail(halt, factor=1.):
    """Stop at a Grail prompt. Without it, steer only from two still views."""
    vip = factor == GRAIL_VIP_FACTOR
    for attempt in range(3):
        pair = []
        # Allow one missing outline at the first landing. Only two
        # empty views before any step can justify a new walk from spawn.
        for view in range(3 if not attempt else 2):
            if (view and not fishing.wait_seconds(.12, halt)) or halt():
                return False
            frame = game.grab(game.client_box((0, 0, 1, 1)))
            offer = _offer_prompt(frame, vip=vip)
            if offer is not None:
                return offer and not halt()
            if halt():
                return False
            point = grail_position(frame, vip=vip)
            if halt():
                return False
            if point is None:
                if attempt or pair:
                    return False
                if view:
                    return None
                continue
            pair.append(point)
            if len(pair) == 2:
                break
        if any(abs(a-b) > .035 for a, b in zip(*pair)):
            return False
        if all(map(at_grail, pair)):
            return True
        if attempt == 2 or any(at_grail(p) or p[0] > -.26
                               or not cup_in_range(*p, vip=vip) for p in pair):
            return False
        dx, dy = pair[1]
        # At a low landing on the VIP ladder, line up before jumping left.
        # Both views must call for this step. Reacquire the cup afterwards.
        align = [vip and x < -.65 and y < -.05 for x, y in pair]
        if any(align) and (attempt or not all(align)):
            return False
        if all(align):
            keys, duration = "w", .13
        elif dy < -.115:
            # Clear the lip diagonally if the ladder ended below the cup.
            keys, duration = "wa", min(.43, max(.32, (-dy-.01)/.41))
        else:
            keys, duration = "a", min(.66, max(.125, (-dx-.185)/.65))
        step = [(0., "down", key) for key in keys] + [(duration * factor, "up", key) for key in keys]
        if duration > .32 or keys == "wa":
            step.extend([(0., "down", " "), (.18, "up", " ")])
        if halt() or not fishing.walk(sorted(step), halt) or not fishing.wait_seconds(.6, halt):
            return False
    return False


def _walk_section(events, start, end, halt):
    part = [(t-start, op, k) for t, op, k in events if start <= t < end]
    return (bool(part) and part[-1][1] == "up" and not halt() and fishing.walk(part, halt)
            and fishing.wait_seconds(end - start - part[-1][0], halt) and not halt())


def _clear_left_ledge(events, halt):
    """False means still below after a full retry. None forbids any more input."""
    def below():
        return missed_left_ledge(game.grab(game.client_box((0, 0, 1, 1))))

    if halt():
        return None
    if not below():
        return None if halt() else True
    if halt() or not fishing.wait_seconds(.12, halt) or not below():
        return None
    if not _walk_section(events, 69.64, 72.56, halt):
        return None
    missed = below()
    return None if halt() else not missed


def _prepare_walk(halt, ui_halt, report=None):
    # Menu cleanup follows the session stop signal, including F2.
    stop = ui_halt if ui_halt is not None else halt
    if halt() or not fishing.respawn(stop) or halt():
        return False
    if report is not None and (not game.handle_daily_rewards(stop, report) or halt()):
        return False
    return (game.align_camera(stop) and not halt()
            and fishing.wait_seconds(.5 * game.LIMIT, halt))


def _grail_retry_hud(halt, *, vip):
    """The pending auto-roll choice replaces Roll but leaves movement enabled."""
    hud = game.grab(game.client_box((.447, .86, .55, .957)))
    if "Roll" in ocr.read_lines(hud):
        return True
    if not vip or halt():
        return False
    # Read all three labels from the same frame. Never select an aura here.
    game.desktop.require_foreground()
    panel = game.grab(game.client_box((.30, .805, .70, .961)))
    labels = {"".join(line.split()).casefold() for line in ocr.read_lines(panel)}
    return ({"equip", "delete", "autoroll:on"} <= labels and not halt()
            and game.daily_state() is None)


def _restart_grail(halt, report, ui_halt=None, *, vip=False):
    """Re-establish a known starting point, only in a live, unobstructed game."""
    if halt():
        return False
    game.desktop.require_foreground()
    if game.collection_open() is not False or game.inventory_shown() or halt():
        return False
    if not _grail_retry_hud(halt, vip=vip) or halt():
        return False
    game.desktop.require_foreground()
    report(message("Грааль · повторяю подход от спавна один раз.",
                   "Grail · retrying the walk from spawn once."))
    return _prepare_walk(halt, ui_halt)


def _walk_grail_backup(halt, report):
    """Retry the old regular path with its own landing times, once."""
    events = grail_backup_route()
    bench = message("Грааль · перед скамьёй не видно металлической площадки.",
                    "Grail · metal landing not visible before the bench.")
    checks = (
        (55.1, lambda: _landing_visible(_grail_ledge, halt, report=report), bench),
        (57.1, lambda: _landing_visible(_grail_ledge, halt, report=report, second=True), bench),
        (62., lambda: _beam_landing(halt),
         message("Грааль · выход с балки не подтверждён.",
                 "Grail · could not verify the landing after the beam.")),
        (72.56, lambda: _clear_left_ledge(events, halt),
         message("Грааль · не удалось подняться у стены.", "Grail · could not clear the wall.")),
        (76.61, lambda: _landing_visible(upper_ledge, halt),
         message("Грааль · не видно верхнего уступа.", "Grail · upper ledge not visible.")),
        (77.8, lambda: _landing_visible(upper_stairs, halt),
         message("Грааль · не видно верхних ступеней.", "Grail · upper stairs not visible.")),
    )
    start = 0.
    for end, check, reason in checks:
        if not _walk_section(events, start, end, halt):
            return False
        if not check():
            if not halt():
                report(reason)
            return False
        start = end
    tail = [(t-start, op, k) for t, op, k in events if t >= start]
    return bool(tail) and not halt() and fishing.walk(tail, halt)


def _checked_vip_walk(events, halt, report):
    """True for a full walk, None for a confirmed miss, False for a hard stop."""
    # The recording already rests at the bridge exit. A turn correction
    # must only affect this attempt, never the source used on a retry.
    stop = GRAIL_VIP_BRIDGE_REST
    plan = list(events)
    bench = vip_climb_start()
    notices = []

    def align_bridge(a, b, deadline):
        if not vip_bridge_right(a, b):
            return True
        if halt():
            return False
        if time.perf_counter() + .15 >= deadline:
            return True
        game.desktop.require_foreground()
        if not fishing.walk(((0., "down", "a"), (.067, "up", "a")), halt):
            return False
        notices.append(message("Грааль · поправка у моста, A 67 мс.",
                               "Grail · bridge correction, A 67 ms."))
        return True

    def align_stair(a, b, deadline):
        # A close edge leaves less room for W before the jump to the left.
        # Only trim the release in this attempt. All jump times stay fixed.
        if vip_stair_shorter(a, b) and time.perf_counter() + .06 < deadline:
            for idx, event in enumerate(plan):
                if event == (43.896, "up", "w"):
                    plan[idx] = (43.858, "up", "w")
                    notices.append(message("Грааль · на лестнице сократил W на 38 мс.",
                                           "Grail · shortened W by 38 ms on the stairs."))
                    break
        return True

    def align_turn(a, b, deadline):
        extra = vip_turn_extension(a, b)
        if extra and time.perf_counter() + .06 < deadline:
            # Only change the future S release in this attempt. Keep the
            # rest before A, all jump times and the retry's source intact.
            for idx, (t, op, key) in enumerate(plan):
                if op == "up" and key == "s" and bench + 4.35 < t < bench + 4.60:
                    plan[idx] = (t + extra, op, key)
                    ms = round(1000 * extra)
                    notices.append(message(f"Грааль · поворот после лавочки, S +{ms} мс.",
                                           f"Grail · turn past the bench, S +{ms} ms."))
                    break
        return True

    def wrong_level(a, b):
        # A long wall can hide a missed bridge exit until the ledge check.
        return (missed_vip_corner(a, b)
                or (below_vip_ladder(a) and below_vip_ladder(b)))

    def samples(times, deadline, window):
        """None aborts the walk. An empty list means no timely observation."""
        frames = []
        for at in times:
            if not fishing.wait_seconds(at - time.perf_counter(), halt):
                return None
            if halt() or game.desktop.require_foreground() != window:
                return None
            if time.perf_counter() - at > .06:
                return []
            frames.append(game.grab(game.client_box((0, 0, 1, 1))))
            if halt() or game.desktop.require_foreground() != window or time.perf_counter() >= deadline:
                return None
            if time.perf_counter() - at > .15:
                return []
        return frames

    checks = (
        ((stop + .18, stop + .32), align_bridge, None),
        ((43.125, 43.325), align_stair, None),
        ((bench - 11.22, bench - 11.10), lambda a, b: below_vip_ladder(a) and below_vip_ladder(b),
         message("Грааль · персонаж остался внизу у первой лестницы.",
                 "Grail · still at ground level by the first ladder.")),
        ((bench - .63, bench - .46, bench - .29), falling_at_bench,
         message("Грааль · падение у лавочки.", "Grail · fell near the bench.")),
        ((bench + 3.97, bench + 4.11), align_turn, None),
        # The lower wall is the correct position on the new detour.
        # Check for a fall in the rest after A, before stepping down with S.
        ((bench + 13.20, bench + 13.45), wrong_level,
         message("Грааль · сбился с пути на повороте после лавочки.",
                 "Grail · off course at the turn past the bench.")),
    )
    missed = None

    def observe(start, released, next_press):
        nonlocal missed
        deadline = start + next_press
        for offsets, detect, reason in checks:
            if released > offsets[0] or offsets[-1] + .15 > next_press:
                continue
            window = game.desktop.require_foreground()
            frames = samples((start + offset for offset in offsets), deadline, window)
            if frames is None:
                return False
            if not frames:
                return True
            if reason is None:
                if not detect(*frames, deadline) or halt() or time.perf_counter() >= deadline:
                    return False
                return game.desktop.require_foreground() == window
            if detect(*frames) and not halt():
                missed = reason
                return False
        return True

    walked = fishing.walk(plan, halt, on_rest=observe)
    if not halt():
        for notice in notices:
            report(notice)
    if missed is not None and not halt():
        report(missed)
        return None
    return walked


def _walk_grail(events, halt, report, ui_halt=None, *, vip=False, vip_checks=False, arrival_biome=None):
    """True for arrival, False for a failed walk, None for an unavailable offering at the end."""
    factor = GRAIL_VIP_FACTOR if vip else 1.
    for attempt in range(2):
        # The VIP and backup checks use the original overhead camera.
        steps = game.TILT_STEPS if vip or attempt else game.TILT_STEPS - 1
        if halt() or not _grail_view(halt, steps=steps) or halt():
            return False
        if not events:
            return False
        if attempt and not vip:
            walked = _walk_grail_backup(halt, report)
        elif vip and vip_checks:
            walked = _checked_vip_walk(events, halt, report)
        else:
            walked = fishing.walk(events, halt)
        if walked is False or halt():
            return False
        if walked:
            if not fishing.wait_seconds(.8, halt) or halt():
                return False
            # Daily Rewards can open during the climb and cover Offer.
            # Reacquire the bowl only after the panel has actually closed.
            if not game.handle_daily_rewards(halt, report) or halt():
                return False
            # Finish the recording even in an event biome. A missing Offer
            # there is no reason to nudge the player or respawn for a retry.
            if arrival_biome and not arrival_biome(report):
                return None
            arrived = _finish_grail(halt, factor)
            if halt():
                return False
            if arrived:
                return True
            if arrival_biome and not arrival_biome(report):
                return None
            report(message("Грааль · положение у чаши не подтверждено.",
                           "Grail · could not verify arrival at the bowl."))
            if arrived is not None:
                return False
        # A confirmed early miss and two empty views at the bowl share one retry.
        if attempt or not _restart_grail(halt, report, ui_halt, vip=vip):
            return False
    return False


def _approach(events, halt, report, *, grail_vip=None, grail_vip_checks=False,
              stella_vip=None, ui_halt=None, arrival_biome=None):
    # Allow the camera and the final jump to settle even with fast menus.
    if not _prepare_walk(halt, ui_halt, report):
        return False
    if grail_vip is not None:
        return _walk_grail(events, halt, report, ui_halt, vip=grail_vip, vip_checks=grail_vip_checks,
                           arrival_biome=arrival_biome)
    if stella_vip is not None:
        from event_crafting import walk_to_stella
        return walk_to_stella(events, stella_vip, halt, report) and fishing.wait_seconds(.8, halt)
    return fishing.walk(events, halt) and fishing.wait_seconds(.8 * game.LIMIT, halt)


def _isolated_word(image, polygon, index, *, word_count=None):
    """Read one separate ink group, preserving any surrounding quotes."""
    corners = np.asarray(polygon)
    if corners.shape != (4, 2) or not np.isfinite(corners).all():
        return ""
    x, y = np.floor(corners.min(axis=0)).astype(int)
    r, b = np.ceil(corners.max(axis=0)).astype(int)
    if not (0 <= x < r <= image.shape[1] and 0 <= y < b <= image.shape[0]):
        return ""
    region = image[y:b, x:r]
    ink = region.max(axis=2) >= 100 if word_count is not None else region.min(axis=2) >= 140
    columns = np.flatnonzero(ink.any(axis=0))
    height = np.count_nonzero(ink.any(axis=1))
    if not columns.size or height < 7:
        return ""
    pieces = np.split(columns, np.flatnonzero(np.diff(columns) > .4 * height) + 1)
    if word_count is None and len(pieces) > 2 and np.ptp(pieces[0]) < height:
        pieces = pieces[1:]  # Leading dash on a quoted quest objective.
    if index >= len(pieces) or (word_count is not None and len(pieces) != word_count):
        return ""
    part = pieces[index]
    pad = round(height / 4)
    crop = image[max(0, y-pad):b+pad, max(0, x+part[0]-pad):x+part[-1]+pad+1]
    return ocr.read_word(crop).strip().casefold()


def _icicle_word(image, polygon, label):
    """Re-read just the item when the first capital I looks like a lowercase L."""
    words = label.split()
    return (words.count("lcicle") == 1
            and _isolated_word(image, polygon, words.index("lcicle"), word_count=len(words)) == "icicle")


def _choice(task):
    """Return one explicit hand-over choice, rejecting shop, exit and ambiguous options."""
    box = points.box("dialogueChoicesFrame")
    if not box:
        return None
    h = (box[2] - box[0]) / 3.031
    spoken = read((box[0], int(box[1] - .83*h), box[2], int(box[1] - .08*h)))
    if not any("skip" in line for line in spoken):
        return None
    image = game.grab(box)
    if not image.size:
        return None
    rows, _ = ocr.reader()(np.ascontiguousarray(image[..., ::-1]), use_cls=False)
    matches = []
    for polygon, text, confidence in rows or []:
        label = " ".join(text.lower().split()).strip(" .!?")
        if confidence < .85 or not re.fullmatch(
                rf"(?:give|deliver|hand over) (?:the |1 |x1 )?{re.escape(task.item.lower())}"
                rf"(?: to {task.npc.lower()})?", label):
            continue
        x, y = np.mean(polygon, axis=0)
        x, y = int(x) + box[0], int(y) + box[1]
        if box[0] < x < box[2] and box[1] < y < box[3]:
            matches.append((x, y))
    return matches[0] if len(matches) == 1 else None


def _deliver(task, halt, window):
    """None means no prompt was ever seen. After E no outcome permits a retry."""
    if DELIVERIES.get(task.title) != (task.item, task.npc):
        return False

    def at_npc():
        rgb = game.grab(game.client_box((.20, .20, .80, .80)))
        return proximity.prompt(rgb, "e", task.npc, "Talk")

    if not wait(at_npc, halt):
        return False if halt() else None
    if halt() or not at_npc() or halt() or game.take_foreground() != window or halt():
        return False
    if game.tap("e") is False:
        return False
    choice = wait(lambda: _choice(task), halt, 10)
    if not choice:
        if not halt():
            raise game.DialogError(message("Проверь диалог NPC. Предмет не передан.",
                                           "Check NPC dialogue. Item not handed over."))
        return False
    x, y = choice

    def confirmed():
        again = _choice(task)
        return again and abs(again[0]-x) <= 4 and abs(again[1]-y) <= 4

    if not click((x-2, y-2, x+2, y+2), halt, confirmed):
        if not halt():
            raise game.DialogError(message("Выбор в диалоге изменился.", "Dialogue selection changed."))
        return False
    return True


def _visit_delivery(task, vip, halt, report):
    window = game.take_foreground()
    route = npc_route(task.npc, vip)
    for attempt in range(2):
        if attempt:
            if not npc_walk.can_retry(window, halt):
                return
            report(f"{task.npc} · " + message("повторяю подход от спавна один раз.",
                                               "retrying the walk from spawn once."))
        if window is None or halt() or game.take_foreground() != window:
            return
        arrived = _approach(route, halt, report, stella_vip=vip if task.npc == "Stella" else None,
                            ui_halt=halt)
        if halt() or game.take_foreground() != window:
            return
        if arrived is None:  # no sign of Stella’s portal
            continue
        if not arrived:
            report(message("Маршрут прерван до проверки подсказки. Повтора не будет.",
                           "Route interrupted before prompt verification. No retry."))
            return
        tasks = _tasks(halt, headers=DELIVERY_HEADERS)
        if task not in tasks or sum(bool(q.npc) for q in tasks) != 1:
            report(message("Задание изменилось. Пропускаю.", "Quest changed. Skipping."))
            return
        if halt() or game.take_foreground() != window:
            return
        delivered = _deliver(task, halt, window)
        if delivered is None:
            report(message("Не вижу подсказку у NPC.", "No prompt at the NPC."))
            continue
        if not delivered:
            if not halt():
                report(message("Нет подтверждённой подсказки. Пропускаю.", "No verified prompt. Skipping."))
            return
        if not _confirmed(task, halt):
            if not halt():
                raise game.DialogError(message("Результат не подтверждён. Повтор отключён.",
                                               "Unconfirmed result. No retry."))
            return
        report(f"{task.npc} · " + message("подтверждено", "confirmed"))
        return


def prompt_matches(lines, item):
    text = "".join("".join(lines).casefold().split()).replace("×", "x")
    return any(text == "x1" + "".join(label.casefold().split()) + "requiredoffer"
               for label in _offering_names(item))


def _covered_arrival(rgb, keycap):
    """A nameplate can hide the end of 'required', never the item or Offer."""
    if not at_grail(grail_position(rgb, vip=True)):
        return False
    labels = proximity.labels_at(rgb, keycap, scale=1, right=5.7)
    if len(labels) != 2 or labels[1].strip().casefold() != "offer":
        return False
    top = "".join(labels[0].casefold().split()).replace("×", "x")
    for _, name, _, _ in OFFERINGS.values():
        for label in _offering_names(name):
            prefix = "x1" + "".join(label.casefold().split())
            if top.startswith(prefix + "req") and (prefix + "required").startswith(top):
                return True
    return False


# The avatar's name can extend past the right edge of short panels.
# Distances are in keycap heights from the centre of E.
_OFFER_RIGHT = {"Icicle": 4.9, "Wind Essence": 6.5, "Rainy Bottle": 6.2, "Eternal Flame": 6.5}


def _offer_prompt(rgb, item=None, *, vip=False):
    """Without an item this tests arrival only. None means no relevant E."""
    found = list(proximity.keys(rgb, "e"))
    if not found:
        return None if item is None else False
    if len(found) != 1:
        return False

    width = _OFFER_RIGHT.get(item, 7.83)
    lines = proximity.labels_at(rgb, found[0], scale=1, right=width)
    # Only the actual interaction must match the reserved item. While
    # walking, any known Grail offer is enough to stop moving.
    if item is None:
        text = "".join("".join(lines).casefold().split()).replace("×", "x")
        if text == "pickup":
            return None
        if any(prompt_matches(lines, name) for _, name, _, _ in OFFERINGS.values()):
            return True
        if len(lines) > 2 and "required" in text and "offer" in text:
            for name, edge in _OFFER_RIGHT.items():
                if name != "Icicle" and text.startswith("x1" + name.split()[0].casefold()):
                    panel = proximity.labels_at(rgb, found[0], scale=1, right=edge)
                    return prompt_matches(panel, name)
        # Arrival only. _offer always supplies an item and must verify the
        # complete caption before it may send an interaction.
        if vip and text.startswith("x1") and "offer" in text and _covered_arrival(rgb, found[0]):
            return True
        if not text.startswith(("x1icicle", "x1lcicle")):
            return False
        item = "Icicle"
        width = _OFFER_RIGHT[item]
        # Reread only if the wider crop included unrelated text.
        if not prompt_matches(lines, "lcicle"):
            lines = proximity.labels_at(rgb, found[0], scale=1, right=width)

    if prompt_matches(lines, item):
        return True
    # In SNOWY a full-line read often joins the capital I to the quantity
    # and reports a lower-case L. Require an exact second read of all three
    # fields on this same frame. The misread alone never authorizes input.
    if item != "Icicle" or not prompt_matches(lines, "lcicle"):
        return False
    cx, cy, h = found[0]
    top, bottom = cy - round(.63*h), cy + round(.77*h)
    left, boundary, right = (cx + round(f*h) for f in (.97, 1.60, width))
    if top < 0 or bottom > rgb.shape[0] or right > rgb.shape[1]:
        return False
    count = ocr.read_word(rgb[top:cy, left:boundary])
    # The rim behind the right margin can look like punctuation on the
    # short Icicle line. Keep the full width for the action below it.
    title = ocr.read_word(rgb[top:cy, boundary:cx + round(4.75*h)])
    action = ocr.read_word(rgb[cy+1:bottom, left:right])
    return (count.strip().casefold() in ("x1", "×1")
            and "".join(title.casefold().split()) == "iciclerequired"
            and action.strip().casefold() == "offer")


def _offer_receipt(item):
    """Distinguish named receipts from the game's generic Grail toast."""
    lines = read(game.client_box((.77, .35, 1, .9)))
    name = "(?:" + "|".join(re.escape(label.lower()) for label in _offering_names(item)) + ")"
    named = re.compile(rf"(?:you )?(?:successfully )?offered (?:x1 |1 )?{name}"
                       r"(?: to the grail of resonance)?[.!]?")
    item_offered = any(named.fullmatch(line) for line in lines)
    # 720p/1440p OCR can read 'Resononce', 'hos' and 'enhonced'. Compare the
    # whole sentence using the game's existing a/o normalization.
    folded = [game.fold(line) for line in lines]
    title = game.fold("Item Offered")
    body = game.fold("Your Resonance of Elements buff has been enhanced")
    # On a 1018 px window the sentence wraps before "been enhanced".
    # Require one complete body immediately under one title. Do not join
    # fragments from different frames or across another notification.
    bodies = [i for i, line in enumerate(folded) if line == body or
              (line and i + 1 < len(folded) and line + folded[i+1] == body)]
    required = game.fold("Item Required")
    missing = {game.fold(f"You don't have {label}") for label in _offering_names(item)}
    missing_at = [i for i, line in enumerate(folded) if line in missing]
    if required in folded or missing_at:
        if (not item_offered and title not in folded and not bodies
                and folded.count(required) == 1 and missing_at == [folded.index(required) + 1]):
            return "missing"
        return "unclear"
    if item_offered:
        return "item"
    if title in folded or bodies:
        if folded.count(title) == 1 and bodies == [folded.index(title) + 1]:
            return "buff"
        return "unclear"
    return None


class _MissingOffering(Exception):
    """The game explicitly rejected this item after E."""


def _post_offer_receipt(item):
    result = _offer_receipt(item)
    if result == "missing" and _offer_receipt(item) == "missing":
        raise _MissingOffering
    return result


def _offered(item):
    # The buff toast does not name the item. Accept it only after the
    # exact x1 prompt was verified and a previous receipt was excluded.
    result = _post_offer_receipt(item)
    return result == "item" or (result == "buff" and _offer_receipt(item) == "buff")


def _offer(item, halt, *, overhead=False):
    def prompt():
        rgb = game.grab(game.client_box((.15, .15, .85, .85)))
        return _offer_prompt(rgb, item)

    if halt():
        return False
    if not overhead and not prompt():
        if halt():
            return False
        left, top, right, bottom = game.client_box((0, 0, 1, 1))
        game.move_to((left + right) // 2, (top + bottom) // 2)
        if halt():
            return False
        try:
            game.button("right", True)
            for _ in range(30):
                if halt():
                    return False
                game.desktop.relative(0, 50)
                time.sleep(.02)
        finally:
            game.button("right", False)
    if not wait(prompt, halt) or halt() or _offer_receipt(item) or halt() or not prompt() or halt():
        return False
    return game.tap("e") is not False


def _confirmed(task, halt, *, on_offered=None):
    if task.title:
        if not fishing.nap(1.5, halt):
            return False
        if task.npc:
            box = points.box("dialogueChoicesFrame")
            if not box:
                return False
            h = (box[2] - box[0]) / 3.031
            speech = (box[0], int(box[1] - .83*h), box[2], int(box[1] - .08*h))
            if not wait(lambda: not any("skip" in line for line in read(speech)), halt, 8):
                return False
        else:
            # A receipt is enough for the buff, but only 1/1 confirms a quest.
            if _offered(task.item) and on_offered is not None:
                on_offered()
        return task in _tasks(halt, completed=True, headers=DELIVERY_HEADERS if task.npc else RESONANCE_HEADERS)
    return wait(lambda: _offered(task.item), halt)


def _unique_resonances(tasks):
    """Never let one numbered quest silently replace a second for the same biome."""
    matches = {}
    for task in tasks:
        if task.biome:
            matches[task.biome] = None if task.biome in matches else task
    return {name: task for name, task in matches.items() if task is not None}


class QuestActions:
    activity = "quests"
    next_visit = 0

    def __init__(self, settings, biome_now, vip, *, grail=None):
        validate(settings)
        self.delivery = settings.get("auto_delivery", False)
        self.resonance = settings.get("auto_resonance", False)
        self.grail_check_inventory = settings.get("grail_check_inventory", False)
        self.grail_vip_checks = settings.get("grail_vip_checks", False)
        self.chalice = ({base_biome(s.strip()) for s in settings["chalice_biomes"].split(",")}
                        if settings.get("auto_chalice") else set())
        self.biome_now, self.vip = biome_now, vip
        self.pending = {}
        self.scan = self.delivery or self.resonance
        self.grail = grail if grail is not None else GrailEffect()
        self.skipped = None
        self.uncertain = set()

    @property
    def boosts(self):
        return self.grail.active

    def rescan(self):
        """A board acceptance is a reason to read Quests again, never proof of 0/1."""
        if self.resonance:
            self.scan = True

    def delivery_accepted(self):
        if self.delivery:
            self.scan = True

    def biome(self):
        name = base_biome(self.biome_now() or "")
        if name and name != self.skipped:
            self.skipped = None
        return name

    def _eligible(self, name):
        return name in OFFERINGS and name not in self.boosts and name not in self.uncertain

    def _target(self, name):
        if not self._eligible(name):
            return None
        if name in self.pending:
            return self.pending[name]
        if name in self.chalice:
            return Task("", OFFERINGS[name][1], biome=name)
        return None

    def due(self):
        if self.scan:
            return True
        name = self.biome()
        return name != self.skipped and self._target(name) is not None

    def _scan(self, halt, report):
        self.scan = False
        headers = (DELIVERY_HEADERS if self.delivery else ()) + (RESONANCE_HEADERS if self.resonance else ())
        tasks = _tasks(halt, headers=headers)
        if self.resonance:
            self.pending = _unique_resonances(tasks)
        if self.delivery:
            candidates = [q for q in tasks if q.npc]
            if len(candidates) == 1:
                return candidates[0]
        if self.pending:
            report("Resonance · " + ", ".join(sorted(self.pending)))
        else:
            report(message("Нет подтверждённых заданий на доставку или резонанс.",
                           "No confirmed Delivery or Resonance tasks."))

    def _arrival_biome(self, report):
        name = self.biome()
        if self._eligible(name):
            return name
        # A used biome may become available again before the weather changes.
        self.skipped = None
        reason = (message("биом уже учтён", "biome already used") if name in self.boosts else
                  message("подношение недоступно", "offering unavailable"))
        report(message("Грааль", "Grail") + f" · {name or '—'} · {reason}")
        return None

    def _at_grail(self, departure, halt, report):
        """Re-select at the bowl. A changed biome cancels an unsubmitted E, not a walk."""
        # One more local selection if the weather changes during a menu or OCR.
        for _ in range(2):
            if halt():
                return None
            name = self._arrival_biome(report)
            if not name:
                return None

            # Never discard the departure quest on a weather change. The new
            # biome needs its own 0/1 task or an explicit Auto Chalice selection.
            if self.resonance and (name in self.pending or name != departure.biome):
                active = _unique_resonances(_tasks(halt, headers=RESONANCE_HEADERS))
                if halt():
                    return None
                if self.biome() != name:
                    continue
                if name in self.pending and self.pending[name] != active.get(name):
                    self.pending.pop(name)
                    self.skipped = name
                    report(message("Задание изменилось. Пропускаю.", "Quest changed. Skipping."))
                    return None
                for biome, quest in active.items():
                    self.pending.setdefault(biome, quest)
            task = self._target(name)
            if task is None:
                report(f"{name} · " + message("нет активного задания или разрешения Auto Chalice.",
                                              "no active quest or Auto Chalice selection."))
                return None
            self.skipped = name
            if name != departure.biome:
                report(f"{departure.biome} → {name} · {task.item}")
                if self.grail_check_inventory and not _has_item(task.item, halt, report):
                    report(f"{task.item} · " + message("нет предмета или подтверждения", "missing or unverified item"))
                    return None

            def changed():
                return halt() or self.biome() != name or not self._eligible(name)

            if not changed() and _offer(task.item, changed, overhead=True):
                return task
            if halt() or self.biome() == name:
                break
        if not halt():
            report(message("Нет подтверждённой подсказки. Пропускаю.", "No verified prompt. Skipping."))
        return None

    def _confirm_grail(self, task, halt, report):
        # Attribute the payment to the verified prompt at E, even if the
        # weather changes again while reading the receipt or the quest list.
        at = time.monotonic()
        paid = complete = False
        self.uncertain.add(task.biome)

        def received():
            nonlocal paid
            paid = True

        try:
            complete = _confirmed(task, halt, on_offered=received)
        except _MissingOffering:
            self.uncertain.discard(task.biome)
            if not halt():
                report(message(f"Грааль · Item Required · нет {task.item}. Пропускаю подношение.",
                               f"Grail · Item Required · no {task.item}. Skipping this offering."))
            return
        finally:
            if paid or complete:
                self.uncertain.discard(task.biome)
                self.skipped = None
                self.grail.confirm(task.biome, report, quest=bool(task.title and complete), at=at)

        if complete:
            self.pending.pop(task.biome, None)
            source = "Resonance" if task.title else "Auto Chalice"
            report(f"{source} · {task.biome} · " + message("подтверждено", "confirmed"))
        elif paid:
            report(message("Грааль · предмет принят. Прогресс задания 1/1 не подтверждён.",
                           "Grail · item accepted. Quest progress 1/1 not confirmed."))
        elif not halt():
            raise game.DialogError(message("Результат не подтверждён. Повтор отключён.",
                                           "Unconfirmed result. No retry."))

    def visit(self, halt, report):
        """Return False only when we know we never left the fishing spot."""
        if halt():
            return False
        task = self._scan(halt, report) if self.scan else None
        if task is None:
            current = self.biome()
            task = self._target(current)
            if task is None or current == self.skipped:
                return False
            # Block a tight retry loop for this occurrence only. A successful
            # offering replaces this guard with the shared effect expiry.
            self.skipped = current

        if halt():
            return False
        route = None if task.npc else grail_route(self.vip)
        # Every current Grail route starts with a respawn. Even excluding
        # menu, camera and OCR time it cannot finish within a fresh NULL.
        # Keep the quest pending for a NULL that begins during another trip.
        if task.biome == "NULL" and route and route[-1][0] + fishing.RESPAWNED_S >= NULL_DURATION:
            report(message("Грааль · NULL закончится раньше прибытия. Пропускаю выход со спавна.",
                           "Grail · NULL will end before arrival. Skipping the trip from spawn."))
            return False
        if task.npc or self.grail_check_inventory:
            if not _has_item(task.item, halt, report):
                report(f"{task.item} · " + message("нет предмета или подтверждения", "missing or unverified item"))
                return False
            if halt():
                return False
        report(f"{task.npc or task.biome} · {task.item}")
        if task.npc:
            # An empty scan doesn't spend the one visit. Claim it before walking
            # so no later board acceptance can replay an uncertain hand-over.
            self.delivery = False
            _visit_delivery(task, self.vip, halt, report)
            return
        report(message("Маршрут к Граалю экспериментальный и может работать некорректно.",
                       "The route to the Grail is experimental and may not work correctly."))
        arrived = _approach(route, halt, report, grail_vip=self.vip,
                            grail_vip_checks=self.grail_vip_checks, stella_vip=None, ui_halt=halt,
                            arrival_biome=self._arrival_biome)
        if arrived is None or halt():
            return
        if not arrived:
            report(message("Маршрут прерван до проверки подсказки. Повтора не будет.",
                           "Route interrupted before prompt verification. No retry."))
            return
        chosen = self._at_grail(task, halt, report)
        if chosen:
            self._confirm_grail(chosen, halt, report)


def make_visits(settings, biome_now, vip, *, grail=None):
    validate(settings)
    if not any(settings.get(key) for key in OPTIONS):
        return []
    return [QuestActions(settings, biome_now, vip, grail=grail)]
