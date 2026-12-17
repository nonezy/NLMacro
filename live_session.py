"""Short-lived desktop session data. No files, game input or external transport."""
from collections import Counter, deque
import math
import time

from biome_names import KNOWN_BIOMES
from localization import tr


PREFIX = "NLMacro.ui/1 "
TIMERS = ("board", "memory", "br", "sc")
TOTALS = {"caught", "failed", "uncertain", "sold", "points", "unpriced", "board", "claimed", "accepted",
          "memory", "rejoin", "br", "sc", "merchant"}
STAGES = {
    "waiting": "Ожидаю игру",
    "monitor": "Наблюдение",
    "rejoining": "Жду возвращения в игру",
    "board": "Проверяю доску квестов",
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
        elif value.isascii() and value.isdigit() and len(value) <= 12:
            if key == "slots" and int(value) <= 3:
                self.slots = int(value)
            elif key in TOTALS:
                self.counts[key] += int(value)
                if key == "memory":
                    self.counts["rounds"] += 1
            elif key.startswith("next-") and key[5:] in TIMERS:
                self.timers[key[5:]] = int(value)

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
