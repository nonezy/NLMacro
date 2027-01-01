"""Memory Match in Sol's RNG. Routes and card recognition adapted from MMacro by Manas."""
from dataclasses import dataclass
from functools import cached_property
import re
import time

import cv2
import numpy as np

import fishing
import game
import memory_rewards
import ocr
import proximity
from localization import tr

CARDS = 20
CHANCES = 10
CHECK_INTERVAL = 60 * 60
UNREADABLE_TIMER = object()


def close_target(dialog):
    """Refine the predicted center using the two strokes of the X on a fresh frame."""
    x, y, right, bottom = dialog
    h = bottom - y
    cx, cy = round(right - .08 * h), round(y + .06 * h)
    radius = max(2, round(.02 * h))
    margin = 3 * radius
    crop = game.grab((cx - margin, cy - margin, cx + margin + 1, cy + margin + 1))
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    size = 2 * radius + 1
    mask = np.eye(size, dtype=np.uint8) * 255
    mask = np.maximum(mask, mask[:, ::-1])
    _, score, _, (dx, dy) = cv2.minMaxLoc(cv2.matchTemplate(gray, mask, cv2.TM_CCOEFF_NORMED))
    if score >= .6:
        return cx - margin + dx + radius, cy - margin + dy + radius
    return cx, cy


def route(vip):
    east = 12.0 if vip else 12.64
    return [(0., "down", "w"), (.8 if vip else 1.4, "down", "a"),
            (9., "up", "a"), (9., "up", "w"), (9.2, "down", "s"), (9.35, "up", "s"),
            (9.45, "down", "d"), (east, "up", "d"), (east + .1, "down", "w"), (east + .9, "up", "w")]


def middle(box):
    return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2


def layout(window):
    """Coordinates follow the two aspect-constrained panels in the game client."""
    cx, cy = window.x + window.width / 2, window.y + window.height / 2
    height = min(.5 * window.height, .5 * window.width / 1.4)
    width = 1.4 * height
    x, y = cx - width / 2, cy - height / 2
    dx, dy = .75 * .199 * width, .9 * .25 * height
    cards = []
    for col in range(5):
        for row in range(4):
            left = round(x + .245 * width + (col + .12) * dx)
            top = round(y + .09 * height + (row + .12) * dy)
            cards.append((left, top, left + round(.76 * dx), top + round(.76 * dy)))
    close = (round(cx - .15 * width), round(y + 1.02 * height), round(cx + .15 * width), round(y + 1.09 * height))
    half = min(.15 * window.height, .05 * window.width)
    dialog = tuple(round(v) for v in (cx - 3 * half, cy - half, cx + 3 * half, cy + half))
    return cards, close, dialog


def wait_left(text):
    """Read '05h 12m Left' without folding digits into letters."""
    seconds = 0
    for value, unit in re.findall(r"([0-9oil|]+)\s*([hms])", text.lower()):
        if len(value) > 2:
            return None
        n = int(value.translate(str.maketrans("oil|", "0111")))
        if n > (12 if unit == "h" else 59):
            return None
        seconds += n * {"h": 3600, "m": 60, "s": 1}[unit]
    return seconds if 0 < seconds <= 43200 else None


def colored(rgb, channel):
    c = rgb.astype(np.int16)
    return ((c[..., channel] > 150) & (c[..., channel] - c[..., (channel + 1) % 3] > 60)
            & (c[..., channel] - c[..., (channel + 2) % 3] > 60)).mean()


def stand_state():
    """The distant sign has the same title as the nearby interaction prompt."""
    box = game.client_box((.25, .17, .78, .76))
    rgb = game.grab(box)
    words = fishing.located_text(rgb, box)
    keys = list(proximity.keys(rgb, "e"))
    sign = False
    for label, x, y in words:
        if not game.fuzzy_same(label, "Memory Match", .9):
            continue
        # A cropped keycap remains readable even when the full-frame OCR
        # omits E. A distant sign or a countdown alone is not actionable.
        if len(keys) == 1:
            px, py, h = keys[0]
            if 2.4*h <= x - box[0] - px <= 3.8*h and .1*h <= y - box[1] - py <= .7*h:
                return "prompt"
        if abs(x - (box[0] + box[2]) / 2) <= (box[2] - box[0]) * .18 and y < (box[1] + box[3]) / 2:
            sign = True
    return "sign" if sign else None


def approach(window, halt):
    """Take a bounded step only while the board's centered sign is visible."""
    for attempt in range(4):
        if halt() or game.desktop.foreground() != window:
            return False
        state = stand_state()
        if state == "prompt":
            return True
        if state != "sign" or attempt == 3:
            break
        if (halt() or game.desktop.foreground() != window
                or not fishing.walk([(0., "down", "w"), (.22, "up", "w")], halt)
                or not fishing.nap(.45, halt)):
            return False
    if not halt() and fishing._until(lambda: stand_state() == "prompt", 2, halt):
        return True
    # A nearby pickup can obscure the stand prompt at ground level.
    if halt() or game.desktop.foreground() != window or not game.tilt_up(halt):
        return False
    if halt() or game.desktop.foreground() != window:
        return False
    game.park_pointer(window)
    return not halt() and fishing._until(lambda: stand_state() == "prompt", 2, halt)


def cooldown_text(rgb, full_text):
    """Read the fixed-width digits separately. OCR often merges a digit into the adjacent word."""
    h, w = rgb.shape[:2]
    clock = rgb[round(.832 * h):round(.93 * h), round(.515 * w):round(.648 * w)]
    digits = str.maketrans("oil|dsbz", "01110582")
    for raw in (ocr.read_word(clock), full_text):
        token = re.sub(r"[\s.\-]", "", raw.lower())
        # Zero minutes are omitted. A label like "09h 06s Left" still
        # needs an explicit unit, even if OCR mistakes that s for a 5.
        match = re.search(r"(?<![0-9])([0-9oil|dsbz]{2})h([0-9oil|dsbz]{2})(m|s(?=left|$))", token)
        if match:
            hours, value, unit = match.groups()
            duration = wait_left(f"{hours.translate(digits)}h{value.translate(digits)}{unit}")
            if duration:
                return duration
    # A missing unit must not turn a partial hour into a deadline.
    return None if "h" in full_text.lower() else wait_left(full_text)


def dialog_state(rgb):
    """Ready (0), seconds left, UNREADABLE_TIMER, or None for an unrecognized dialog."""
    h, w = rgb.shape[:2]
    title = rgb[round(.18 * h):round(.43 * h), round(.035 * w):round(.965 * w)]
    if not game.fuzzy_same(ocr.read_word(title), "Start Memory Match", .9):
        return None
    bar = rgb[round(.8 * h):round(.95 * h), round(.02 * w):round(.98 * w)]
    text = " ".join(ocr.read_lines(bar))
    if colored(bar, 1) > .005:
        # A terminal "!" is punctuation here. The generic OCR fold maps
        # it to i. Match the entire ready label so "not ready" cannot start.
        if (game.fuzzy_same(text, "Start Memory Match", .9)
                or game.fold(text.rstrip(" !.")) == game.fold("Available after Ready")):
            return 0
    if game.fuzzy_has(text, "Available after", .85) or game.fold(text).endswith(game.fold("Left")):
        return cooldown_text(rgb, text) or UNREADABLE_TIMER
    return None


def small(raw):
    image = cv2.resize(raw, (64, 64), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(image, (5, 5), 0)


def moved(a, b):
    return (cv2.absdiff(a, b).max(axis=2) > 40).mean()


def distance(a, b):
    """Permit one pixel of variation when two cards land on fractional positions."""
    h, w = a.shape[:2]
    return min(moved(a[max(0, y):h + min(0, y), max(0, x):w + min(0, x)],
                     b[max(0, -y):h + min(0, -y), max(0, -x):w + min(0, -x)])
               for y in (-1, 0, 1) for x in (-1, 0, 1))


def matched(look):
    corners = np.concatenate([look[:6, :6], look[:6, -6:]])
    r, g, b = corners.mean(axis=(0, 1))
    return g - max(r, b) > 50


def blank(look):
    # A flash or an unloaded item with only the amount visible cannot form a pair.
    pic = look[6:50].astype(np.int16)
    bg = np.median(pic.reshape(-1, 3), axis=0)
    return (look.min(axis=2) > 230).mean() > .5 or (np.abs(pic - bg).max(axis=2) > 40).mean() < .01


def quantity(raw):
    label = raw[round(.75 * len(raw)):]
    label = cv2.resize(label, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    text = ocr.read_word(cv2.copyMakeBorder(label, 6, 6, 6, 6, cv2.BORDER_CONSTANT))
    number = re.fullmatch(r"[x×]?([0-9]+)", text.strip().lower().replace(",", "").replace(" ", ""))
    return int(number[1]) if number else None


def _white_level(raw):
    """Use the quantity's white lettering before it is downsampled."""
    label = raw[round(.75 * len(raw)):]
    neutral = label.min(axis=2)
    bright = neutral[(np.ptp(label, axis=2) <= 3) & (neutral >= 235)]
    if bright.size < 6:
        return 255
    peak = int(bright.max())
    return peak if np.count_nonzero(bright >= peak - 1) >= 6 else 255


@dataclass(eq=False)
class Face:
    look: np.ndarray
    tint: np.ndarray
    amount: int | None
    white: int = 255

    @cached_property
    def reward(self):
        return memory_rewards.identify(self.look, white=self.white)

    @classmethod
    def read(cls, raw):
        look = small(raw)
        if blank(look) or matched(look):
            return None
        center = cv2.resize(raw, (50, 50), interpolation=cv2.INTER_AREA)[21:31, 19:31].reshape(-1, 3)
        # A coin has a hard edge through the middle. One shifted pixel changes
        # the median considerably. Flat potion interiors need the median instead.
        tint = np.median(center, axis=0)
        if (np.abs(center - tint).max(axis=1) > 30).mean() > .1:
            bright = center.sum(axis=1)
            tint = center[bright >= np.percentile(bright, 75)].mean(axis=0)
        amount = quantity(raw)
        return cls(look, tint, amount, _white_level(raw) if amount else 255)

    def same(self, other):
        # Potions can have the same silhouette and differ only by tint.
        if np.max(np.abs(self.tint - other.tint)) > 10:
            return False
        if self.amount and other.amount:
            if self.amount != other.amount:
                return False
        elif distance(self.look[50:], other.look[50:]) >= .015:
            return False
        return distance(self.look[6:50], other.look[6:50]) < .055


class Memory:
    """Prefer known pairs. After a mismatch never try that combination again."""

    def __init__(self, skip=()):
        self.faces = {}
        self.done = set()
        self.misses = set()
        self.skip = memory_rewards.parse(skip)

    def wanted(self, i):
        return not self.skip or self.faces[i].reward not in self.skip

    def twin(self, first):
        if not self.wanted(first):
            return None
        return next((i for i in self.faces if i != first and i not in self.done and self.wanted(i)
                     and frozenset((i, first)) not in self.misses
                     and self.faces[first].same(self.faces[i])), None)

    def choose(self, first=None):
        if first is not None and first in self.faces:
            twin = self.twin(first)
            if twin is not None:
                return twin
        if first is None:
            pairs = (i for i in self.faces if i not in self.done and self.twin(i) is not None)
            known = max(pairs, key=lambda i: self.faces[i].amount or 0, default=None)
            if known is not None:
                return known
        return next((i for i in range(CARDS) if i != first and i not in self.faces and i not in self.done), None)

    def record(self, a, b, success):
        if success:
            self.done.update((a, b))
        else:
            self.misses.add(frozenset((a, b)))


class Board:
    def __init__(self, window, halt, say, skip=()):
        self.window, self.halt, self.say = window, halt, say
        self.cards, self.close, self.dialog = layout(window)
        self.back = None
        self.memory = Memory(skip)

    def click(self, at, check):
        if self.halt() or game.desktop.foreground() != self.window:
            return False
        game.move_to(*at, settle=.24, device_motion=True)
        return (not self.halt() and check() and not game.cutscene_blocked()
                and not self.halt() and game.desktop.foreground() == self.window
                and game.desktop.click_at(*at))

    def park_pointer(self):
        if self.halt() or game.desktop.foreground() != self.window:
            return False
        game.park_pointer(self.window)
        return not self.halt() and game.desktop.foreground() == self.window

    def state(self):
        return dialog_state(game.grab(self.dialog))

    def wait_closed(self, visible):
        """A slow client can still show the old window after a successful click."""
        def gone():
            return (not self.halt() and not visible() and fishing.nap(.16, self.halt)
                    and not visible())

        return fishing.nap(.8, self.halt) and bool(fishing._until(gone, 2.5, self.halt))

    def grid(self):
        # All 20 cards must refer to the same frame, including on slow Wayland desktops.
        x, y = self.cards[0][:2]
        frame = game.grab((x, y, *self.cards[-1][2:]))
        return [small(frame[t - y:b - y, l - x:r - x]) for l, t, r, b in self.cards]

    def title_visible(self):
        cx, cy = self.window.x + self.window.width / 2, self.window.y + self.window.height / 2
        height = min(.5 * self.window.height, .5 * self.window.width / 1.4)
        box = (round(cx - .30 * height), round(cy - .49 * height),
               round(cx + .30 * height), round(cy - .43 * height))
        title = game.grab(box)
        if game.fuzzy_same(ocr.read_word(title), "Memory Match", .9):
            return True
        if not title.size:
            return False
        # The stand's lettering can show through the translucent title bar.
        white = cv2.inRange(title, (156, 156, 156), (255, 255, 255))
        return game.fuzzy_same(ocr.read_word(cv2.cvtColor(white, cv2.COLOR_GRAY2RGB)), "Memory Match", .9)

    def down(self, look):
        delta = moved(look, self.back)
        return delta < .03 or (delta < .15 and distance(look, self.back) < .03)

    def ready(self):
        if self.halt() or game.desktop.foreground() != self.window:
            return False
        # Start is replaced by the card grid at the same pointer position.
        # Park outside the cards before learning their shared closed back.
        game.move_to(self.dialog[0], self.dialog[1], settle=.05, device_motion=True)
        deadline = time.monotonic() + 14
        since = None
        while not self.halt() and time.monotonic() < deadline and fishing.nap(.35, self.halt):
            looks = self.grid()
            back = np.median(np.stack(looks), axis=0).astype(np.uint8)
            stable = self.back is not None and moved(back, self.back) < .01
            self.back = back
            if stable and not blank(back) and not matched(back) and all(self.down(x) for x in looks):
                since = since or time.monotonic()
                if time.monotonic() - since >= .8 and self.title_visible():
                    return True
            else:
                since = None
        return False

    def flip(self, i):
        box = self.cards[i]
        for _ in range(2):
            def still_down():
                return self.down(small(game.grab(box)))

            # The game's glowing hand hides the star at the centre, especially
            # at 720p. Stay inside the inset crop but clear of the star.
            x, y, right, bottom = box
            at = right - max(1, round(.04 * (right - x))), bottom - max(1, round(.04 * (bottom - y)))
            if not self.click(at, lambda: self.title_visible() and still_down()):
                return False
            # Sol's RNG draws its own glowing pointer over the reward and amount.
            if self.halt():
                return False
            game.move_to(self.dialog[0], self.dialog[1], settle=.05, device_motion=True)
            if fishing._until(lambda: not still_down(), 2.5, self.halt):
                break
        else:
            return False
        # The white flash lasts about 0.7 seconds. A second card may turn back quickly.
        if not fishing.wait_seconds(.47, self.halt):
            return False
        end = time.monotonic() + 3
        last = None
        while not self.halt() and time.monotonic() < end:
            raw = game.grab(box)
            now = small(raw)
            if self.down(now) or matched(now):
                return True
            if last is not None and moved(last, now) < .01 and not blank(now):
                face = Face.read(raw)
                if face:
                    self.memory.faces[i] = face
                    if not self.memory.wanted(i):
                        self.say(tr("Memory Match · пропускаю награду {name}.", name=face.reward))
                    return True
            last = now
            if not fishing.wait_seconds(.09, self.halt):
                break
        return False

    def verdict(self, a, b):
        end = time.monotonic() + 6
        while not self.halt() and time.monotonic() < end:
            left, right = (small(game.grab(self.cards[i])) for i in (a, b))
            if matched(left) and matched(right):
                return True
            if self.down(left) and self.down(right):
                return False
            if not fishing.nap(.15, self.halt):
                break
        return None

    def finished(self):
        bar = game.grab(self.close)
        if not bar.size or colored(bar, 0) <= .02:
            return False
        # A white hand over the red "o" can turn Close into Clnse. Read the
        # red channel inside the border before trying the full button.
        h, w = bar.shape[:2]
        label = bar[round(.2 * h):round(.8 * h), round(.3 * w):round(.7 * w), 0]
        word = ocr.read_word(cv2.cvtColor(label, cv2.COLOR_GRAY2RGB))
        return (game.fuzzy_same(word, "Close", .9) or word.strip().lower() == "clnse"
                or game.fuzzy_same(ocr.read_word(bar), "Close", .9)
                or any(game.fuzzy_same(word, "Close", .9) for word in ocr.read_lines(bar)))

    def close_result(self):
        # Keep the pointer inside the button but clear of the word during the recheck.
        left, top, right, bottom = self.close
        at = round(left + .8 * (right - left)), (top + bottom) // 2

        def result():
            return self.title_visible() and self.finished()

        for attempt in range(2):
            if attempt and (not self.park_pointer() or not result()):
                return False
            if self.click(at, result):
                # A single failed OCR read must not count as a closed board.
                return self.park_pointer() and self.wait_closed(lambda: self.title_visible() or self.finished())
        return False

    def play(self):
        if not self.ready():
            return False
        for turn in range(1, CHANCES + 1):
            if self.halt() or self.finished():
                break
            a = self.memory.choose()
            if a is None or not self.flip(a):
                break
            b = self.memory.choose(a)
            if b is None or not self.flip(b):
                break
            success = self.verdict(a, b)
            if success is None:
                break
            self.memory.record(a, b, success)
            self.say(tr("Memory Match · ход {turn} из 10, найдено пар — {pairs}.",
                        turn=turn, pairs=len(self.memory.done) // 2))
        if not self.park_pointer() or not fishing._until(self.finished, 10, self.halt):
            return False
        return self.close_result()


class MemoryMatch:
    activity = "memory"

    def __init__(self, vip, *, record=None, skip=()):
        self.vip = vip
        self.record = record
        self.skip = memory_rewards.parse(skip)
        self.next_visit = 0.

    def due(self):
        return time.monotonic() >= self.next_visit

    def open(self, board, halt, say):
        if board.state() is not None:
            return True
        if board.title_visible():
            if not board.park_pointer():
                return False
            if not board.finished():
                raise RuntimeError(tr("На экране уже есть партия Memory Match. Заверши её перед запуском."))
            # Recover a result left by a previous run without counting it again.
            # Read the actual cooldown from the stand as usual.
            if not board.close_result():
                if halt():
                    return False
                raise game.DialogError(tr("Не удалось закрыть окно Memory Match."))
            if board.state() is not None:
                return True
        if not fishing.dismiss_catch_result(halt) or not fishing.close_aura_storage(halt):
            return False
        for attempt in (1, 2):
            if halt() or game.desktop.foreground() != board.window:
                return False
            say(tr("Иду к Memory Match. Попытка {attempt} из 2.", attempt=attempt))
            if not (fishing.respawn(halt) and game.handle_daily_rewards(halt, say)
                    and game.align_camera(halt) and fishing.nap(.5, halt)
                    and fishing.walk(route(self.vip), halt) and fishing.nap(.6, halt)
                    and fishing.dismiss_catch_result(halt) and approach(board.window, halt)):
                continue
            if halt() or game.desktop.foreground() != board.window:
                return False
            if stand_state() != "prompt":
                continue
            if halt() or game.desktop.foreground() != board.window:
                return False
            if game.tap("e", hold=.17) is False:
                return False
            if fishing._until(lambda: board.state() is not None, 5, halt):
                return True
            if not halt():
                raise game.DialogError(tr("Не удалось распознать окно Memory Match. Проверь игру."))
        return False

    def visit(self, halt, say):
        self.outcome = None
        board = Board(game.desktop.require_foreground(), halt, say, self.skip)
        self.next_visit = time.monotonic() + CHECK_INTERVAL
        if not self.open(board, halt, say):
            if not halt():
                say(tr("Не удалось дойти до Memory Match. Повторю через час."))
            return
        if not fishing.nap(1.6, halt):
            return
        state = board.state()
        for _ in range(3):
            if state is not None:
                break
            if not fishing.nap(.25, halt):
                return
            state = board.state()
        x, y, right, bottom = board.dialog
        if state is None:
            raise game.DialogError(tr("Не удалось распознать окно Memory Match. Проверь игру."))
        if state != 0:
            at = round(right - .08 * (bottom - y)), round(y + .06 * (bottom - y))
            for attempt in range(3):
                if halt():
                    return
                if attempt:
                    if not fishing.nap(.3, halt):
                        return
                    if not board.state():
                        continue
                    at = close_target(board.dialog)
                if board.click(at, lambda: bool(board.state())) and board.wait_closed(lambda: board.state() is not None):
                    break
            else:
                if halt():
                    return
                raise game.DialogError(tr("Не удалось закрыть окно Memory Match."))
            # Only a timer read from the game overrides the hourly check.
            # Add one minute for the display's whole-minute rounding.
            delay = CHECK_INTERVAL if state is UNREADABLE_TIMER else state + 60
            self.next_visit = time.monotonic() + delay
            self.outcome = "skip"
            say(tr("Memory Match пока недоступна. Проверю через {minutes} мин.", minutes=delay // 60))
            return
        at = (x + right) // 2, round(y + .875 * (bottom - y))
        if not board.click(at, lambda: board.state() == 0) or not board.play():
            if not halt():
                raise RuntimeError(tr("Не удалось подтвердить конец Memory Match. Проверь поле и заверши партию вручную."))
            return
        self.next_visit = time.monotonic() + CHECK_INTERVAL
        self.outcome = "done"
        if self.record:
            self.record("memory", len(board.memory.done) // 2)
        say(tr("Memory Match завершена. Найдено пар — {pairs} из 10.", pairs=len(board.memory.done) // 2))
