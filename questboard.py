"""Filter new quest offers and collect completed rewards. Adapted from MMacro by Manas."""
from dataclasses import dataclass
import time

import cv2
import numpy as np

import fishing
import game
import ocr
import points
from desktop_config import QUEST_TITLES as TITLES
from localization import tr


MAX_ACTIVE = 3
MAX_PAGES = 12
VISIT_INTERVAL = 60 * 60
RETRY_INTERVAL = 15 * 60
BADGE_INTERVAL = 30

KNOWN = {game.fold(name): (kind, name) for kind, names in TITLES.items() for name in names}


@dataclass(frozen=True)
class Paper:
    title: str
    kind: str | None
    action: str  # accept, claim or active (unlit Claim Rewards)


def identify(title):
    """Only take known board titles. Tasks and rewards can name a different category."""
    title = title.strip()
    base, _, number = title.partition("#")
    kind, name = KNOWN.get(game.fold(base), (None, base.strip()))
    return kind, name + (" #" + number.strip() if number else "")


def panel_box(window):
    width = min(0.20 * window.width, 0.623 * 0.60 * window.height)
    height = width / 0.623
    right = window.x + 0.98 * window.width
    middle = window.y + window.height / 2
    return int(right - width), int(middle - height / 2), int(right), int(middle + height / 2)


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
        return Paper(title, kind, "accept")
    if label == game.fold("Claim Rewards"):
        lit = ((r > 200) & (g > 145) & (g - b > 75) & (r - b > 100)).mean() > .02
        return Paper(title, kind, "claim" if lit else "active")
    return None


def read_paper(window):
    return read_panel(game.grab(panel_box(window)))


def board_prompt():
    words = ocr.read_lines(game.grab(game.client_box((.25, .31, .78, .70))))
    return (any(game.fuzzy_same(word, "Quest Board") for word in words)
            and any(game.fuzzy_same(word, "See Quests") for word in words))


def board_exit():
    # The translucent automatic rejoin notice can run through the word Exit.
    rgb = game.grab(game.client_box((.47, .853, .53, .887)))
    return game.fold(_white_text(rgb)) == "exit"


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


def clear_badge(window, halt):
    """An acceptance sets the same dot as a completion. Open Quests once to clear it."""
    box = quests_button()
    if not box or not badge() or halt():
        return
    at = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    area = (window.x + round(.45 * window.width), window.y + window.height // 2 - round(.137 * window.width),
            window.x + round(.55 * window.width), window.y + window.height // 2 - round(.115 * window.width))

    def shown():
        return game.fold(ocr.read_word(game.grab(area))) == game.fold("Quests")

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
    # Hover inside the right edge of Dismiss, clear of the letters read by OCR.
    at = round(x0 + (.90 if dismiss_offer else .265) * (x1 - x0)), round(y0 + .945 * (y1 - y0))
    game.move_to(*at, settle=.24, device_motion=True)
    if halt() or game.desktop.foreground() != window:
        return False
    current = read_offer(game.grab((x0, y0, x1, y1))) if dismiss_offer else read_paper(window)
    if (current != paper or halt()
            or game.desktop.foreground() != window or not game.desktop.click_at(*at)):
        return False
    return fishing.wait_seconds(1.5 * game.LIMIT, halt)


def dismiss(window, paper, halt, say):
    """Dismiss only an identified new offer. Never retry an unconfirmed click."""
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
    if not halt():
        say(tr("Доска не подтвердила действие с заданием «{title}».", title=paper.title))
    return False


def press(window, paper, halt, say):
    """Accept or claim via the left button and verify the resulting state."""
    if paper.action not in ("accept", "claim") or halt():
        return False
    say(("Принимаю квест · " if paper.action == "accept" else "Забираю награду · ") + paper.title)
    if not _click_action(window, paper, halt):
        return False
    result = wait_paper(window, halt, previous=paper)
    if paper.action == "accept":
        ok = bool(result and result.title == paper.title and result.action in ("active", "claim"))
        message = "Задание принято — {title}."
    else:
        ok = bool(result and result.title != paper.title)
        message = "Награда получена — {title}."
    if ok:
        say(tr(message, title=paper.title))
    elif not halt():
        say(tr("Доска не подтвердила действие с заданием «{title}».", title=paper.title))
    return ok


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
    return (game.align_camera(halt) and fishing.nap(0.5, halt)
            and fishing.walk(board_route(vip), halt) and fishing.nap(0.5, halt)
            and turn_to_board(halt))


def next_page(window, halt):
    at = window.x + round(.709 * window.width), window.y + window.height // 2
    # The paper turn is animated even on a fast PC. An old title can look
    # like the start of the next lap through the board.
    return (not halt() and game.desktop.foreground() == window and board_exit()
            and fishing.click_with_hover(at, halt, device_motion=True) and fishing.wait_seconds(game.LIMIT, halt))


def after_turn(window, halt, title):
    """A dropped or late arrow click cannot count as a full lap."""
    paper = wait_paper(window, halt, turned_from=title)
    if paper is None and title and not halt() and game.desktop.foreground() == window:
        current = read_paper(window)
        if current and current.title == title and next_page(window, halt):
            paper = wait_paper(window, halt, turned_from=title)
    return paper


def review(window, halt, say, picked, claim, record=None, *, skip=(), on_slots=None):
    """Count active papers on the board itself. The Quests menu can hide rows below the fold."""
    seen = {}
    previous = None
    for _ in range(MAX_PAGES):
        paper = after_turn(window, halt, previous)
        if paper is None:
            return False
        if paper.title in seen:
            if paper.title != next(iter(seen)) or paper != seen[paper.title]:
                return False
            break
        say(f"Квест · {paper.title} · {paper.action}")
        if claim and paper.action == "claim":
            if not press(window, paper, halt, say):
                return False
            if record:
                record("claimed", 1, paper.title.partition(" #")[0] if paper.kind else "")
            # Claim removes the paper and shows its neighbour without an arrow press.
            previous = None
            continue
        seen[paper.title] = paper
        if not next_page(window, halt):
            return False
        previous = paper.title
    else:
        return False

    active = sum(p.action != "accept" for p in seen.values())
    # Freeze the decisions after a complete lap. Never dismiss a replacement,
    # an unknown title, or a selected offer just because all slots are full.
    offers = {p for p in seen.values() if p.action == "accept" and p.kind in TITLES}
    wanted = {p for p in offers if p.kind in picked and p.title.partition(" #")[0] not in skip}
    unwanted = offers - wanted if picked else set()
    say(tr("Занято мест на доске — {count} из {limit}.", count=active, limit=MAX_ACTIVE))

    def pending():
        return bool(unwanted) or (active < MAX_ACTIVE and bool(wanted))

    previous = None
    for _ in range(MAX_PAGES):
        if not pending():
            break
        paper = after_turn(window, halt, previous)
        if paper is None:
            return False
        if paper in unwanted:
            if not dismiss(window, paper, halt, say):
                return False
            unwanted.remove(paper)
            # The next card is already on screen after a removal.
            previous = None
            continue
        if paper in wanted and active < MAX_ACTIVE:
            if not press(window, paper, halt, say):
                return False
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


def open_board(window, halt, vip, say):
    if not fishing.dismiss_catch_result(halt):
        if halt():
            return False
        raise RuntimeError(tr("Не удалось закрыть окно результата рыбалки."))
    if read_paper(window) and board_exit():
        return True
    if not fishing.close_aura_storage(halt):
        if halt():
            return False
        raise RuntimeError(tr("Не удалось закрыть окно перед походом к доске."))
    for attempt in (1, 2):
        if halt():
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
        for _ in range(2):
            if not fishing._until(board_prompt, 3, halt) or halt():
                break
            game.tap("e", hold=.17)
            if wait_paper(window, halt) is not None or (not halt() and board_exit()):
                return True
    return False


def close_board(window, halt):
    if halt() or game.desktop.foreground() != window:
        return False
    if not board_exit():
        return read_paper(window) is None and board_prompt()
    at = window.x + window.width // 2, window.y + round(.87 * window.height)
    for attempt in range(2):
        if attempt and (halt() or game.desktop.foreground() != window or read_paper(window) is None or not board_exit()):
            return False
        if not fishing.click_with_hover(at, halt, device_motion=True):
            # A rejected cursor position sent no click. Revalidate before retrying.
            continue
        if not fishing.wait_seconds(game.LIMIT, halt):
            return False
        if fishing._until(lambda: not board_exit() and read_paper(window) is None, 2, halt):
            return True
    return False


class QuestBoard:
    activity = "board"

    def __init__(self, vip, picked, claim, *, record=None, skip=(), on_slots=None):
        self.vip = vip
        self.record = record
        self.on_slots = on_slots
        self.picked = frozenset(picked)
        self.skip = frozenset(skip)
        self.claim = claim
        self.next_visit = 0.0
        self.check_badge_at = 0.0
        self.had_badge = False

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
        window = game.desktop.require_foreground()
        complete = False
        if open_board(window, halt, self.vip, say):
            say("Доска квестов открыта")
            complete = review(window, halt, say, self.picked, self.claim, self.record, skip=self.skip,
                              on_slots=self.on_slots)
            if not halt() and not close_board(window, halt):
                raise game.DialogError(tr("Не удалось подтвердить закрытие доски квестов."))
            if self.claim and complete and not halt():
                clear_badge(window, halt)
        if not halt():
            if complete and self.record:
                self.record("board")
            self.next_visit = time.monotonic() + (VISIT_INTERVAL if complete else RETRY_INTERVAL)
            self.check_badge_at = time.monotonic() + BADGE_INTERVAL if complete else self.next_visit
            self.had_badge = self.claim and badge()
            say(tr("Доска проверена. Следующий визит через час.") if complete else
                tr("Не удалось проверить всю доску. Повторю через 15 минут."))
