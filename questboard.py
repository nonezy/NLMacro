"""Filter new quest offers and collect completed rewards. Adapted from MMacro by Manas."""
from dataclasses import dataclass
from enum import Enum, auto
import time

import cv2
import numpy as np

import fishing
import game
import ocr
import points
import proximity
from desktop_config import QUEST_TITLES as TITLES
from event_actions import message
from grail_state import QUESTS as RESONANCE_BIOMES
from localization import tr


MAX_ACTIVE = 3
MAX_PAGES = 12
VISIT_INTERVAL = 60 * 60
RETRY_INTERVAL = 15 * 60
BADGE_INTERVAL = 30

KNOWN = {game.fold(name): (kind, name) for kind, names in TITLES.items() for name in names}


class BoardState(Enum):
    OPEN = auto()
    EMPTY = auto()  # The game responds with a toast and leaves the board closed.


@dataclass(frozen=True)
class Paper:
    title: str
    kind: str | None
    action: str  # accept, claim or active (unlit Claim Rewards)

    stars: int | None = None


def read_stars(rgb):
    """Count the centered row between the title and Objects, then verify its colour."""
    height, width = rgb.shape[:2]
    band = rgb[round(.157 * height):round(.206 * height), round(.35 * width):round(.65 * width)]
    if not band.size:
        return None
    band = cv2.resize(band, (116, 30))
    bright = (band.max(axis=2) > 160).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(bright)
    stars = sorted((x, y, w, h, area) for x, y, w, h, area in stats[1:] if area >= 10)
    count = len(stars)
    if not 1 <= count <= 5:
        return None
    for i, (x, y, w, h, area) in enumerate(stars):
        expected = 58 + 17 * (i - (count - 1) / 2)
        if (abs(x + w / 2 - expected) > 3 or abs(y + h / 2 - 15) > 3
                or not (11 <= w <= 19 and 11 <= h <= 19 and 55 <= area <= 135)):
            return None
    red, green, blue = np.median(band[bright > 0], axis=0)
    if count == 1:
        valid = max(red, green, blue) - min(red, green, blue) < 35
    elif count == 2:
        valid = green > max(red, blue) + 35
    elif count == 4:
        valid = red > max(green, blue) + 60
    else:
        valid = blue > max(red, green) + 25
    return count if valid else None


def identify(title):
    """Only take known board titles. Tasks and rewards can name a different category."""
    title = title.strip()
    base, _, number = title.partition("#")
    kind, name = KNOWN.get(game.fold(base), (None, base.strip()))
    return kind, name + (" #" + number.strip() if number else "")


def panel_box(window):
    width = min(0.20 * window.width, 0.623 * 0.60 * window.height)
    height = width / 0.623
    # Truncation after translation shifts the title crop on negative monitors.
    right = 0.98 * window.width
    middle = window.height / 2
    return (window.x + int(right - width), window.y + int(middle - height / 2),
            window.x + int(right), window.y + int(middle + height / 2))


def read_panel(rgb):
    """Read both buttons and the title from one frame of the right-hand panel."""
    height, width = rgb.shape[:2]
    if not width or not height:
        return None
    if width > 384:
        # A large decorative initial O can be mistaken for part of the frame at 4K.
        rgb = cv2.resize(rgb, (384, 617), interpolation=cv2.INTER_AREA)
    paper = _parse_panel(rgb)
    if paper is None and width < 384:
        return _parse_panel(cv2.resize(rgb, (384, 617), interpolation=cv2.INTER_CUBIC))
    return paper


def _white_text(rgb, threshold=180):
    """Keep the UI lettering when a translucent event banner crosses the board."""
    ink = (rgb.min(axis=2) > threshold).astype(np.uint8) * 255
    return ocr.read_word(np.repeat(ink[..., None], 3, axis=2)) if ink.any() else ""


def _dismiss_label(rgb):
    h, w = rgb.shape[:2]
    return rgb[int(.915 * h):int(.975 * h), int(.58 * w):int(.90 * w)]


def _red_ink(label):
    r, g, b = label.astype(np.int16).transpose(2, 0, 1)
    return (r > 175) & (r - g > 60) & (r - b > 60)


def read_offer(rgb):
    """Recheck both buttons in one frame. Active quests also have a red Dismiss."""
    label = _dismiss_label(rgb)
    if not label.size or _red_ink(label).mean() < .03:
        return None
    paper = read_panel(rgb)
    return paper if paper and paper.action == "accept" and paper.kind in TITLES else None


def _parse_panel(rgb):
    height, width = rgb.shape[:2]

    def crop(x0, y0, x1, y1):
        return rgb[int(y0 * height):int(y1 * height), int(x0 * width):int(x1 * width)]

    heading = crop(.05, .20, .95, .33)
    if (game.fold(ocr.read_word(heading)) != game.fold("Objects")
            and game.fold(_white_text(crop(.24, .22, .76, .316), 150)) != game.fold("Objects")):
        return None
    right = _dismiss_label(rgb)
    if game.fold(ocr.read_word(right)) != game.fold("Dismiss"):
        # Isolate the red lettering when a hover effect obscures the label.
        ink = _red_ink(right)
        if not ink.size or ink.mean() < .03:
            return None
        mask = np.repeat((ink.astype(np.uint8) * 255)[..., None], 3, axis=2)
        if game.fold(ocr.read_word(mask)) != game.fold("Dismiss"):
            return None
    name = crop(.02, .04, .98, .15)
    title = ocr.read_word(name)
    if not game.fold(title):
        return None
    kind, title = identify(title)
    if kind is None and identify(_white_text(name))[0]:
        # A known title is still obscured during the transition. Wait for a
        # clear frame instead of treating a fragment as a separate quest.
        return None
    if kind is None and game.fold(title) in (game.fold("Meditation"), game.fold("Delivery")):
        # A thin Roman numeral can disappear at laptop resolutions. Require
        # an exact full title on reread rather than guessing the level.
        enlarged = cv2.resize(name, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
        retry_kind, retry_title = identify(ocr.read_word(enlarged))
        if retry_kind and game.fold(retry_title.split()[0]) == game.fold(title):
            kind, title = retry_kind, retry_title
    left = crop(.055, .91, .48, .98)
    r, g, b = left.astype(np.int16).transpose(2, 0, 1)
    green = ((g > 190) & (g - r > 90) & (g - b > 85)).mean() > .02
    # Keep the longer Claim Rewards label intact. On green offers the
    # narrower crop excludes neighbouring text from the rejoin banner.
    label = game.fold(ocr.read_word(crop(.095, .915, .435, .975) if green else left))
    if label == game.fold("Accept") and green:
        return Paper(title, kind, "accept", read_stars(rgb))
    if label == game.fold("Claim Rewards"):
        lit = ((r > 200) & (g > 145) & (g - b > 75) & (r - b > 100)).mean() > .02
        return Paper(title, kind, "claim" if lit else "active")
    return None


def read_paper(window):
    return read_panel(game.grab(panel_box(window)))


def board_prompt():
    rgb = game.grab(game.client_box((.25, .31, .78, .70)))
    return proximity.prompt(rgb, "e", "Quest Board", "See Quests")


def board_exit():
    # The translucent automatic rejoin notice can run through the word Exit.
    rgb = game.grab(game.client_box((.47, .853, .53, .887)))
    return game.fold(_white_text(rgb)) == "exit"


def no_quests():
    """The No Quests notification can sit above a coin notification."""
    for y in (.772, .667, .562):
        label = game.grab(game.client_box((.85, y - .013, .94, y + .013)))
        if game.fold(_white_text(label)) == game.fold("No Quests"):
            return True
    return False


def quests_button():
    """Quests sits one row below Inventory, at the same spacing as Collection."""
    inventory = points.box("mainInterfaceInventory")
    collection = points.box("mainInterfaceCollection")
    if not inventory or not collection:
        return None
    step = inventory[1] - collection[1]
    return inventory[0], inventory[1] + step, inventory[2], inventory[3] + step


def badge():
    box = quests_button()
    if not box:
        return False
    side, x, y = box[2] - box[0], box[2], box[1]
    rgb = game.grab((x - side * 3 // 10, y - side // 8, x + side // 8, y + side * 3 // 10))
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    red = (r > 200) & (g < 140) & (b < 150) & (r - g > 90)
    # A red biome behind the HUD is not a notification.
    return .07 < red.mean() < .46 and red[:2].mean() < .15 and red[-2:].mean() < .15


def quests_visible(window):
    """Exclude the glowing aura name behind the translucent Quests banner."""
    x = window.x + window.width // 2
    y = window.y + window.height // 2 - round(.126 * window.width)
    dx, dy = round(.032 * window.width), round(.008 * window.width)
    rgb = game.grab((x - dx, y - dy, x + dx, y + dy))
    return _white_text(rgb, 170).strip().casefold() == "quests"


def clear_badge(window, halt):
    """An acceptance sets the same dot as a completion. Open Quests once to clear it."""
    box = quests_button()
    if not box or not badge() or halt():
        return
    at = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2

    def shown():
        return quests_visible(window)

    if game.desktop.foreground() != window or not fishing.click_with_hover(at, halt, device_motion=True):
        return
    if not fishing.nap(.8, halt) or not fishing._until(shown, 2, halt):
        if not halt():
            raise RuntimeError(tr("Не удалось распознать окно Quests."))
        return
    if (game.desktop.foreground() != window or not fishing.click_with_hover(at, halt, device_motion=True)
            or not fishing.nap(.8, halt) or not fishing._until(lambda: not shown(), 2, halt)) and not halt():
        raise RuntimeError(tr("Не удалось закрыть окно Quests."))


def wait_paper(window, halt, *, previous=None, turned_from=None, timeout=4):
    end = time.monotonic() + timeout * game.LIMIT
    last = None
    while not halt() and time.monotonic() < end:
        paper = read_paper(window)
        # A page turn can briefly show the old title with the next button.
        if paper is not None and paper != previous and paper.title != turned_from and paper == last:
            return paper
        last = paper
        if not fishing.nap(.2, halt):
            break
    return None


def _click_action(window, paper, halt, *, dismiss_offer=False):
    x0, y0, x1, y1 = panel_box(window)
    # Claim Rewards fills the button width. Park just below the text so
    # the hand does not hide a letter during the required second read.
    row = .973 if paper.action == "claim" and not dismiss_offer else .945
    at = round(x0 + (.90 if dismiss_offer else .265) * (x1 - x0)), round(y0 + row * (y1 - y0))
    game.move_to(*at, settle=.24, device_motion=True)
    if halt() or game.desktop.foreground() != window:
        return False
    current = read_offer(game.grab((x0, y0, x1, y1))) if dismiss_offer else read_paper(window)
    if (current != paper or game.cutscene_blocked() or halt()
            or game.desktop.foreground() != window or not game.desktop.click_at(*at)):
        return False
    return fishing.wait_seconds(1.5 * game.LIMIT, halt)


def dismiss(window, paper, halt, say):
    """None means a click was sent but no replacement appeared."""
    if paper.action != "accept" or paper.kind not in TITLES or halt():
        return False
    say(tr("Отклоняю квест · {title}", title=paper.title))
    if not _click_action(window, paper, halt, dismiss_offer=True):
        if not halt():
            say(tr("Доска не подтвердила действие с заданием «{title}».", title=paper.title))
        return False
    result = wait_paper(window, halt, turned_from=paper.title)
    if result and result.title != paper.title:
        say(tr("Задание отклонено — {title}.", title=paper.title))
        return True
    if result is None and not halt():
        return None
    if not halt():
        say(tr("Доска не подтвердила действие с заданием «{title}».", title=paper.title))
    return False


def press(window, paper, halt, say):
    """Accept or claim via the left button and verify the resulting state."""
    if paper.action not in ("accept", "claim") or halt():
        return False
    say(tr("Принимаю квест · {title}" if paper.action == "accept" else "Забираю награду · {title}", title=paper.title))
    if not _click_action(window, paper, halt):
        return False
    result = wait_paper(window, halt, previous=paper)
    if paper.action == "accept":
        ok = bool(result and result.title == paper.title and result.action in ("active", "claim"))
        message = "Задание принято — {title}."
    else:
        if result is None and not halt():
            return None  # The last claim may leave the same paper on screen.
        ok = bool(result and result.title != paper.title)
        message = "Награда получена — {title}."
    if ok:
        say(tr(message, title=paper.title))
    elif not halt():
        say(tr("Доска не подтвердила действие с заданием «{title}».", title=paper.title))
    return ok


def invalid_quest(window):
    # Red error body below Claim Rewards, separate from the toast title.
    x, y = window.x + .805 * window.width, window.y + .802 * window.height
    left, _, right, _ = panel_box(window)
    scale = (right - left) / 362
    box = (round(x - 10 * scale), round(y - 11 * scale),
           round(x + 90 * scale), round(y + 11 * scale))
    label = game.grab(box)
    return (label.size and _red_ink(label).any()
            and game.fuzzy_same(ocr.read_word(label), "Invalid quest", .93))


def board_route(vip):
    """From a squared camera, line up against the step, back up and jump over it."""
    events = []
    start = 0.0
    for key, duration in (("d", 1.1), ("s", 4.4), ("w", 0.15), ("s", 2.4)):
        events.append((start, "down", key))
        end = start + duration * (1 if vip else 1.25)
        events.append((end, "up", key))
        start = end + 0.1
    jump = events[-2][0]
    return events[:-1] + [(jump, "down", " "), (jump + 0.15, "up", " "), events[-1]]


def turn_to_board(halt):
    """The character approaches backwards. Retry a dropped arrow press at most twice."""
    def view():
        return game.grab(game.client_box((0.1, 0.15, 0.9, 0.85)))[::16, ::16].mean(axis=2)

    before = view()
    for _ in range(3):
        if halt() or not fishing.walk([(0, "down", "left"), (1.5, "up", "left")], halt):
            return False
        if not fishing.nap(0.5, halt):
            return False
        after = view()
        if after.shape != before.shape:
            return False
        if np.abs(after - before).mean() > 5:
            return True
    return False


def walk_to_board(vip, halt):
    window = game.desktop.foreground()
    if not window or halt() or not (game.align_camera(halt) and fishing.nap(.5, halt)
            and fishing.walk(board_route(vip), halt) and fishing.nap(.5, halt)
            and turn_to_board(halt)):
        return False
    # The camera turn can leave the pointer directly over the E glyph.
    if halt() or game.desktop.foreground() != window:
        return False
    game.park_pointer(window)
    return not halt() and game.desktop.foreground() == window


def next_page(window, halt, *, reverse=False):
    at = window.x + round((.291 if reverse else .709) * window.width), window.y + window.height // 2
    # The paper turn is animated even on a fast PC. An old title can look
    # like the start of the next lap through the board.
    return (not halt() and game.desktop.foreground() == window and board_exit()
            and fishing.click_with_hover(at, halt, device_motion=True) and fishing.wait_seconds(game.LIMIT, halt))


def after_turn(window, halt, title):
    """A single card stays in place on both arrows. Verify it again after both turns."""
    paper = wait_paper(window, halt, turned_from=title)
    if paper or not title or halt() or game.desktop.foreground() != window:
        return paper
    current = read_paper(window)
    if not current or current.title != title or not next_page(window, halt):
        return None
    paper = wait_paper(window, halt, turned_from=title, timeout=2.5)
    if paper or halt() or game.desktop.foreground() != window:
        return paper
    # Never interpret a return via the left arrow as completing a forward lap.
    if wait_paper(window, halt, timeout=1.5) != current or not next_page(window, halt, reverse=True):
        return None
    return current if wait_paper(window, halt, timeout=2) == current else None


def review(window, halt, say, picked, claim, record=None, *, skip=(), skip_stars=(), on_slots=None,
           defer=None, on_resonance=None, on_delivery=None):
    """Count active papers on the board itself. The Quests menu can hide rows below the fold."""
    seen = {}
    invalid_first = None
    previous = None
    for _ in range(MAX_PAGES):
        paper = after_turn(window, halt, previous)
        if paper is None:
            return False
        if paper.title in seen:
            if paper != seen[paper.title]:
                return False
            first = next(iter(seen.values()))
            if paper != first:
                # The initial panel can still show the last removed offer. Only
                # forget it when the second card stayed put on BOTH arrows.
                if (len(seen) != 2 or previous != paper.title
                        or (first.action != "accept" and first != invalid_first)):
                    return False
                del seen[first.title]
            break
        rating = ""
        if paper.action == "accept" and skip_stars:
            rating = " · " + ("★" * paper.stars if paper.stars else tr("сложность не распознана"))
        state = {"accept": "предложение", "active": "в работе", "claim": "доступна награда"}
        say(tr("Квест · {title} · {state}{rating}", title=paper.title, state=tr(state[paper.action]), rating=rating))
        if claim and paper.action == "claim":
            claimed = press(window, paper, halt, say)
            if claimed:
                if record:
                    record("claimed", 1, paper.title.partition(" #")[0] if paper.kind else "")
                # Successful claims remove the paper and show the next one.
                previous = None
                continue
            if halt() or game.desktop.foreground() != window:
                return False
            # A coin notification can cover the error. Never retry a claim or
            # turn the page until the same unclaimed card is stable again.
            invalid = invalid_quest(window)
            if claimed is None and not seen and not invalid and recheck_empty(window, halt):
                say(tr("Награда получена — {title}.", title=paper.title))
                if record:
                    record("claimed", 1, paper.title.partition(" #")[0] if paper.kind else "")
                return BoardState.EMPTY
            if wait_paper(window, halt, timeout=2) != paper:
                return False
            if invalid:
                say(tr("Invalid quest · пропускаю {title} до следующего обхода.", title=paper.title))
                if not seen:
                    invalid_first = paper
            if record:
                record("invalid_quest" if invalid else "claim_failed")
            # Keep the refused card in the lap and in the occupied slot count.
        seen[paper.title] = paper
        if not next_page(window, halt):
            return False
        previous = paper.title
    else:
        return False

    active = sum(p.action != "accept" for p in seen.values())
    # Freeze the decisions after a complete lap. Never dismiss a replacement,
    # an unknown title, or a selected offer just because all slots are full.
    offers = {p for p in seen.values() if p.action == "accept" and p.kind in TITLES
              and (not skip_stars or p.stars is not None)}
    wanted = {p for p in offers if p.stars not in skip_stars and p.kind in picked
              and p.title.partition(" #")[0] not in skip}
    unwanted = offers - wanted if picked else set()
    # A temporarily blocked quest must stay on the board. In particular it
    # must not join the permanent exclusions passed to dismiss().
    if defer:
        wanted = {p for p in wanted if p.kind != "resonance" or not defer(p)}
    if on_resonance and any(p.kind == "resonance" and p.action == "active" for p in seen.values()):
        on_resonance()
    say(tr("Занято мест на доске — {count} из {limit}.", count=active, limit=MAX_ACTIVE))

    def pending():
        return bool(unwanted) or (active < MAX_ACTIVE and bool(wanted))

    previous = None
    for _ in range(MAX_PAGES):
        if not pending():
            break
        paper = after_turn(window, halt, previous)
        if paper is None or paper.title == previous:
            return False
        if paper in unwanted:
            dismissed = dismiss(window, paper, halt, say)
            if dismissed is None:
                if len(seen) == 1 and recheck_empty(window, halt):
                    say(tr("Задание отклонено — {title}.", title=paper.title))
                    return BoardState.EMPTY
                if not halt():
                    say(tr("Доска не подтвердила действие с заданием «{title}».", title=paper.title))
                return False
            if not dismissed:
                return False
            unwanted.remove(paper)
            del seen[paper.title]
            # The next card is already on screen after a removal.
            previous = None
            continue
        if paper in wanted and active < MAX_ACTIVE:
            if not press(window, paper, halt, say):
                return False
            if paper.kind == "resonance" and on_resonance:
                on_resonance()
            if paper.kind == "delivery" and on_delivery:
                on_delivery()
            if record:
                record("accepted", 1, paper.title.partition(" #")[0])
            wanted.remove(paper)
            active += 1
            if not pending():
                break
        if not next_page(window, halt):
            return False
        previous = paper.title
    complete = not pending()
    if complete and on_slots:
        on_slots(active)
    return complete


def interact(window, halt):
    """False if no input was sent, None if E was sent with an unknown result."""
    if (halt() or not fishing._until(board_prompt, 3, halt) or halt()
            or not board_prompt() or halt() or game.desktop.foreground() != window):
        return False
    if game.tap("e", hold=.17) is False:
        return False
    for timeout in (1.5, 2.5):
        paper = wait_paper(window, halt, timeout=timeout)
        if halt() or game.desktop.foreground() != window:
            return None
        if paper or board_exit():
            return BoardState.OPEN
        if no_quests() and board_prompt() and not board_exit():
            return BoardState.EMPTY
    return None


def recheck_empty(window, halt):
    """Reopen once in place to verify a removal, never click Dismiss/Claim twice."""
    return close_board(window, halt) and interact(window, halt) is BoardState.EMPTY


def open_board(window, halt, vip, say):
    if not fishing.dismiss_catch_result(halt):
        if halt():
            return False
        raise RuntimeError(tr("Не удалось закрыть окно результата рыбалки."))
    if read_paper(window) and board_exit():
        return BoardState.OPEN
    if not fishing.close_aura_storage(halt):
        if halt():
            return False
        raise RuntimeError(tr("Не удалось закрыть окно перед походом к доске."))
    for attempt in (1, 2):
        if halt() or game.desktop.foreground() != window:
            return False
        say(tr("Иду к доске квестов. Попытка {attempt} из 2.", attempt=attempt))
        if (not fishing.respawn(halt) or not game.handle_daily_rewards(halt, say)
                or not walk_to_board(vip, halt)):
            continue
        if not game.handle_daily_rewards(halt, say):
            return False
        # A cast left by the previous session may fail during the walk, after respawn.
        if not fishing.dismiss_catch_result(halt):
            if halt():
                return False
            raise RuntimeError(tr("Не удалось закрыть окно результата рыбалки."))
        state = interact(window, halt)
        if state:
            return state
        if halt() or game.desktop.foreground() != window:
            return False
        if state is None:
            raise game.DialogError(message("Доска · после E не удалось подтвердить открытие. Проверь игру.",
                                           "Quest Board · could not verify the result of pressing E. Check the game."))
        say(message("Доска · после прыжка не вижу подсказку E (Quest Board, See Quests).",
                    "Quest Board · no E prompt after the jump (Quest Board, See Quests)."))
    return False


def close_board(window, halt):
    def focused():
        return not halt() and game.desktop.foreground() == window

    def closed():
        try:
            return focused() and not board_exit() and read_paper(window) is None
        except game.NotFocused:
            return False

    def exit_visible():
        # None means the state is still ambiguous during a focus change or animation.
        try:
            if focused():
                if board_exit():
                    return True
                if read_paper(window) is None and board_prompt():
                    return False
        except game.NotFocused:
            pass
        return None

    at = window.x + window.width // 2, window.y + round(.87 * window.height)
    for attempt in range(2):
        visible = exit_visible()
        if visible is None:
            if halt() or not fishing._until(lambda: exit_visible() is not None, 3, halt):
                return False
            visible = exit_visible()
        if visible is not True:
            return visible is False
        if not focused() or (attempt and read_paper(window) is None):
            return False
        if not fishing.click_with_hover(at, halt, device_motion=True):
            # A rejected cursor position sent no click. Revalidate before retrying.
            continue
        if not fishing.wait_seconds(game.LIMIT, halt):
            return False
        if fishing._until(closed, 2, halt):
            return True
    return False


class QuestBoard:
    activity = "board"

    def __init__(self, vip, picked, claim, *, record=None, skip=(), skip_stars=(), on_slots=None,
                 grail=None, on_resonance=None, on_delivery=None):
        self.vip = vip
        self.record = record
        self.on_slots = on_slots
        self.picked = frozenset(picked)
        self.skip = frozenset(skip)
        self.skip_stars = frozenset(skip_stars)
        self.claim = claim
        self.grail = grail
        self.on_resonance = on_resonance
        self.on_delivery = on_delivery
        self.deferred = set()
        self._next_visit = 0.0
        self.check_badge_at = 0.0
        self.had_badge = False

    @property
    def next_visit(self):
        # A later offering may extend the whole effect. Never cache the old
        # expiry, and still permit normal visits to claim other rewards.
        if self.deferred:
            if not self.deferred <= self.grail.active:
                return 0.
            return min(self._next_visit, self.grail.until)
        return self._next_visit

    @next_visit.setter
    def next_visit(self, value):
        self._next_visit = value

    def _defer(self, paper):
        biome = RESONANCE_BIOMES.get(paper.title.partition(" #")[0])
        if self.grail is None or biome not in self.grail.active:
            return False
        self.deferred.add(biome)
        return True

    def due(self):
        now = time.monotonic()
        if self.claim and now >= self.check_badge_at and now < self.next_visit:
            self.check_badge_at = now + BADGE_INTERVAL
            current = badge()
            if current and not self.had_badge:
                self.next_visit = now
            self.had_badge = current
        return now >= self.next_visit

    def visit(self, halt, say):
        self.outcome = None
        window = game.desktop.require_foreground()
        self.deferred.clear()
        complete = False
        state = open_board(window, halt, self.vip, say)
        if state and state is not BoardState.EMPTY:
            say(tr("Доска квестов открыта"))
            result = review(window, halt, say, self.picked, self.claim, self.record, skip=self.skip,
                            skip_stars=self.skip_stars, on_slots=self.on_slots, defer=self._defer,
                            on_resonance=self.on_resonance, on_delivery=self.on_delivery)
            if result is BoardState.EMPTY:
                state = BoardState.EMPTY
            complete = bool(result)
        if state is BoardState.EMPTY:
            say(tr("На доске нет заданий."))
            complete = True
            if self.on_slots:
                self.on_slots(0)
        elif state:
            if not halt() and not close_board(window, halt) and not halt():
                if self.record:
                    self.record("board_failed")
                raise game.DialogError(tr("Не удалось подтвердить закрытие доски квестов."))
            if self.claim and complete and not halt():
                clear_badge(window, halt)
        if not halt():
            self.outcome = "done" if complete else None
            if self.record:
                self.record("board" if complete else "board_failed")
            if not complete:
                self.deferred.clear()
            self.next_visit = time.monotonic() + (VISIT_INTERVAL if complete else RETRY_INTERVAL)
            self.check_badge_at = time.monotonic() + BADGE_INTERVAL if complete else self.next_visit
            self.had_badge = self.claim and badge()
            if self.deferred:
                say(message("Resonance · оставляю на доске до окончания эффекта",
                            "Resonance · leaving on the board until the buff expires")
                    + " · " + ", ".join(sorted(self.deferred)))
            else:
                say(tr("Доска проверена. Следующий визит через час.") if complete else
                    tr("Не удалось проверить всю доску. Повторю через 15 минут."))
