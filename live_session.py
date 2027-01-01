"""Short-lived desktop session data. No files, game input or external transport."""
from collections import Counter, deque
import math
import re
import time

from aura_data import AURAS
from aura_watch import UNKNOWN, details
from biome_names import KNOWN_BIOMES, OFFERINGS
from localization import tr


PREFIX = "NLMacro.ui/1 "
TIMERS = ("board", "memory", "br", "sc", "selector")
TOTALS = {"caught", "failed", "uncertain", "sold", "points", "spent", "unpriced", "board", "claimed", "accepted",
          "memory", "rejoin", "br", "sc", "merchant"}
STAGES = {
    "waiting": "Ожидаю игру",
    "monitor": "Наблюдение",
    "rejoining": "Жду возвращения в игру",
    "aura": "Возвращаю ауру",
    "board": "Проверяю доску квестов",
    "quests": "Выполняю задание или подношение",
    "controllers": "Использую предметы",
    "selector": "Biome Selector",
    "memory": "Проверяю Memory Match",
    "br": "Использую Biome Randomizer",
    "sc": "Использую Strange Controller",
    "fishing": "Рыбалка",
    "route": "Иду к воде",
    "flarg": "Иду к Flarg",
    "spawn": "Возвращаюсь на спавн",
    "idle": "Жду следующего действия",
}


def duration(seconds):
    hours, seconds = divmod(max(0, int(seconds)), 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def event(kind, value):
    """Only numeric counts, monotonic deadlines and fixed stage names go down the GUI pipe."""
    if kind == "stage" and value in STAGES:
        return f"{PREFIX}stage {value}"
    if kind == "slots" and type(value) is int and 0 <= value <= 3:
        return f"{PREFIX}slots {value}"
    if kind == "aura" and type(value) is int and value == UNKNOWN:
        return f"{PREFIX}aura unknown"
    if kind == "aura" and type(value) is int and 0 <= value <= len(AURAS):
        return f"{PREFIX}aura {value}"
    if kind == "grail" and isinstance(value, tuple) and len(value) == 2:
        names, until = value
        if (isinstance(names, (set, frozenset)) and names.issubset(OFFERINGS)
                and type(until) in (float, int) and 0 <= until < 10**12):
            mask = sum(1 << i for i, name in enumerate(OFFERINGS) if name in names)
            return f"{PREFIX}grail {mask} {until:.6f}"
    if kind in TOTALS and type(value) is int and 0 <= value <= 999_999_999_999:
        return f"{PREFIX}{kind} {value}"
    if kind.startswith("next-") and kind[5:] in TIMERS and type(value) in (float, int) and math.isfinite(value):
        return f"{PREFIX}{kind} {math.ceil(value)}"
    return None


class Run:
    def __init__(self):
        self.clear()

    def clear(self):
        self.started = self.finished = self.changed = None
        self.current = None
        self.aura = 0
        self.grail_names = ()
        self.grail_until = 0
        self.history = deque(maxlen=5)
        self.stage = "waiting"
        self.slots = None
        self.timers = {}
        self.counts = Counter()

    def start(self):
        self.clear()
        self.started = time.monotonic()

    def stop(self):
        if self.running:
            self.finished = time.monotonic()

    @property
    def running(self):
        return self.started is not None and self.finished is None

    def biome(self, label):
        name = label if label in KNOWN_BIOMES else None
        if not self.running or name == self.current:
            return
        self.current = name
        self.changed = time.monotonic() if name else None
        if name:
            self.history.appendleft(name)

    def read(self, line):
        if not self.running or not line.startswith(PREFIX):
            return
        key, _, value = line[len(PREFIX):].partition(" ")
        if key == "stage":
            if value in STAGES:
                self.stage = value
                if value == "board":
                    self.slots = None
        elif key == "aura" and value == "unknown":
            self.aura = UNKNOWN
        elif key == "grail":
            mask, _, until = value.partition(" ")
            if (re.fullmatch(r"[0-9]{1,3}", mask) and int(mask) < 1 << len(OFFERINGS)
                    and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", until)):
                self.grail_names = tuple(name for i, name in enumerate(OFFERINGS) if int(mask) & (1 << i))
                self.grail_until = float(until)
        elif value.isascii() and value.isdigit() and len(value) <= 12:
            if key == "slots" and int(value) <= 3:
                self.slots = int(value)
            elif key == "aura" and int(value) <= len(AURAS):
                self.aura = int(value)
            elif key in TOTALS:
                self.counts[key] += int(value)
                if key == "memory":
                    self.counts["rounds"] += 1
            elif key == "next-selector" and value == "0":
                self.timers.pop("selector", None)
            elif key.startswith("next-") and key[5:] in TIMERS:
                self.timers[key[5:]] = int(value)

    def grail_status(self):
        now = time.monotonic()
        if not self.running or not self.grail_names or self.grail_until <= now:
            return (), "—"
        return self.grail_names, duration(math.ceil(self.grail_until - now))

    def aura_name(self):
        if self.aura == UNKNOWN:
            return tr("Неизвестная аура")
        name, odds = details(self.aura, self.current)
        return f"{name} · ~1 / {odds:,}" if odds else name or "—"

    def status(self):
        if self.started is None:
            return tr("Готов к запуску")
        if self.finished is not None:
            return tr("Сеанс завершён")
        return tr(STAGES[self.stage])

    def clocks(self):
        now = self.finished if self.finished is not None else time.monotonic()
        elapsed = max(0, now - self.started) if self.started is not None else 0
        clocks = {
            "elapsed": duration(elapsed),
            "biome": duration(now - self.changed) if self.changed is not None else "—",
            "rate": f"{self.counts['caught'] * 3600 / elapsed:.1f}" if elapsed >= 60 else "—",
        }
        for key in TIMERS:
            if not self.running or key not in self.timers:
                clocks[key] = "—"
            elif self.stage == key:
                clocks[key] = tr("Сейчас")
            elif self.timers[key] <= now:
                clocks[key] = tr("В очереди")
            else:
                # The sender has already rounded the deadline up. Use the same
                # second boundary for the clock so an hour never shows 1:00:01.
                clocks[key] = duration(max(1, self.timers[key] - math.ceil(now)))
        return clocks
