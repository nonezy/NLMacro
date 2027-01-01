"""Private per-run counters. Store event codes, timestamps and known game labels only."""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import hashlib
import os
import re
from pathlib import Path
import sqlite3
from threading import Lock
import time

from biome_names import HISTORICAL_BIOMES, KNOWN_BIOMES
from desktop_config import MERCHANT_NOTICES, PACE_ACTIONS, QUEST_NAMES
from localization import language, tr

from season import AURA_FLOORS, ITEM_ACTIONS, QUEST_ACTIONS, SUFFIX
FILENAME = f"stats-{SUFFIX}.sqlite3"
READ_ERRORS = (OSError, sqlite3.Error, TypeError, ValueError, OverflowError)
PERIODS = {"last": "Последний сеанс", "hour": "Последний час", "today": "Сегодня",
           "week": "За 7 дней", "month": "За 30 дней", "all": "За всё время", "custom": "Выбрать даты"}
BIOME_ORDERS = {"seen": "Сначала частые", "least": "Сначала редкие", "missing": "Не встречались"}
COUNTERS = {"caught", "failed", "sold", "board", "board_failed", "invalid_quest", "claim_failed", "accepted", "claimed", "memory", "br", "sc", "rejoin",
            "points", "spent", "unpriced", "uncertain"}
LIMITS = {"points": (1, 999_999_999_999), "spent": (1, 999_999_999_999), "memory": (0, 10)}
LABELS = {"biome": KNOWN_BIOMES, "merchant": MERCHANT_NOTICES}
PULSE = 30


def path():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "mmacro-linux" / FILENAME


def ignore(*_args):
    pass


PROFILE = re.compile(r"(?:Fishing|Quests|Memory|Anti-AFK|Monitor|Sell|Board|Mixed|Controllers|Rewards|Items)-[0-9a-f]{10}")


def _active_rules(args):
    """Use only validated game options. Omit disabled plans, account data and free text."""
    options = vars(args)
    if options.get("daily_rewards") is True:
        yield "daily_rewards"
    if options.get("memory_match") and options.get("memory_skip"):
        from memory_rewards import parse
        yield "memory", sorted(parse(options["memory_skip"]))
    if options.get("auto_selector") and options.get("selector_schedule"):
        from biome_selector import schedule
        yield "selector", schedule(options)
    if any(options.get(key) for key in ITEM_ACTIONS):
        from event_actions import _plan
        pop, craft, buy = _plan(options)
        yield "items", sorted(pop.items()), craft, sorted(buy.items()), bool(craft and options.get("craft_route"))
    if options.get("auto_chalice"):
        from biome_names import base_biome
        from quest_actions import validate
        validate(options)
        yield "chalice", sorted({base_biome(b.strip()) for b in options["chalice_biomes"].split(",")})
    if options.get("auto_chalice") or options.get("auto_resonance"):
        yield "grail", options.get("grail_check_inventory") is True, options.get("grail_vip_checks") is True


def profile_key(args):
    """Compare equivalent runs without recording profile names or configuration strings."""
    modes = [name for name, flags in (
        ("Fishing", ("fishing",)), ("Quests", ("quest_board", "claim_quests", *QUEST_ACTIONS)),
        ("Memory", ("memory_match",)), ("Items", ITEM_ACTIONS),
        ("Controllers", ("biome_randomizer", "strange_controller", "auto_selector")),
        ("Rewards", ("daily_rewards",)),
    ) if any(getattr(args, flag, False) for flag in flags)]
    mode = "Mixed" if len(modes) > 1 else modes[0] if modes else (
        "Anti-AFK" if getattr(args, "anti_afk", False) else "Monitor")
    action = getattr(args, "scenario_action", "timed")
    if action in ("sell", "board", "memory"):
        mode = action.title()
    # Fixed order, no user-entered names, private links, excludes or log paths.
    values = tuple(getattr(args, key, None) for key in (
        "fishing", "memory_match", "claim_quests", "biome_randomizer", "strange_controller",
        "anti_afk", "anti_afk_interval", "vip", "sell_every", "sell_limit", "sell_on_start",
        "unequip_once", "finish_batch", "auto_craft", "auto_heavenly_fp", "auto_selector",
        "auto_delivery", "auto_resonance", "auto_chalice", "merchant_buy", "auto_pop",
        "merchant_auto", "aura_floor"))
    inputs = [v if type(v) in (int, bool) else None for v in values]
    try:
        inputs.extend(_active_rules(args))
    except (ValueError, TypeError, KeyError):
        # A partial profile in diagnostics must never abort recording.
        inputs.append("invalid-plan")
    if getattr(args, "merchant_expchat", False) is True:
        inputs.append("merchant_expchat")
    if getattr(args, "auto_selector", False) and getattr(args, "selector_snowy", False) is True:
        inputs.append("selector_snowy")
    for key in ("quest_board", "hold_biome", "skip_stars"):
        entries = getattr(args, key, ())
        if isinstance(entries, (tuple, list, set)):
            inputs.append(sorted(str(v) for v in entries if type(v) in (str, int)))
    # Preserve older identifiers at default speed. Never hash arbitrary config fields.
    speed = getattr(args, "pc_speed", 1)
    speeds = getattr(args, "action_speeds", {}) or {}
    timing = tuple(round(float(v) * 10) for v in (speed, *(speeds.get(k, speed) or speed for k in PACE_ACTIONS)))
    fps = getattr(args, "background_fps", 0)
    economy = getattr(args, "performance_mode", False) is True
    if economy or fps or any(v != 10 for v in timing):
        inputs.append(("timing", timing, fps, economy))
    digest = hashlib.blake2s(repr(inputs).encode(), digest_size=5).hexdigest()
    return f"{mode}-{digest}"


class Recorder:
    """One writer shared by the action and log threads. Recording errors never stop gameplay."""
    def __init__(self, file, report):
        self.lock = Lock()
        self.report = report
        self.on_event = ignore
        self.db = None
        if file is None:
            return
        try:
            file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            file.touch(mode=0o600, exist_ok=True)
            self.db = sqlite3.connect(file, timeout=.1, check_same_thread=False)
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY, started REAL, updated REAL, finished INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS events (
                    run INTEGER, at REAL, kind TEXT, n INTEGER, label TEXT
                );
                CREATE INDEX IF NOT EXISTS by_run ON events(run);
                CREATE INDEX IF NOT EXISTS by_time ON events(at);
            """)
            now = time.time()
            with self.db:
                self.run = self.db.execute("INSERT INTO runs (started, updated) VALUES (?, ?)", (now, now)).lastrowid
        except (OSError, sqlite3.Error):
            self._disable()

    def _disable(self):
        if self.db:
            self.db.close()
            self.db = None
        self.report(tr("Статистика недоступна. Макрос продолжит работу без записи."))

    def profile(self, args):
        if self.db is not None:
            self._write(("profile", 1, profile_key(args)))

    def aura(self, index, biome, floor):
        """Store only dictionary matches, using the odds at the instant of the change."""
        if self.db is None or type(floor) is not int or floor not in AURA_FLOORS:
            return
        from aura_watch import details
        name, odds = details(index, biome)
        if name and odds >= floor:
            self._write(("aura", odds, name))

    def record(self, kind, n=1, label=""):
        # A gap or an unrecognised biome ends the previous observed interval.
        if kind == "biome_end" or (kind == "biome" and label not in KNOWN_BIOMES):
            if type(n) is int and n == 1:
                self._write(("biome_end", 1, ""))
            return
        if kind not in COUNTERS and kind not in LABELS:
            return
        low, high = LIMITS.get(kind, (1, 100))
        if type(n) is not int or not low <= n <= high:
            return
        if kind in LABELS:
            if label not in LABELS[kind]:
                return
        elif kind not in ("claimed", "accepted") or label not in QUEST_NAMES:
            label = ""
        # Only known game labels can reach the optional, live event consumer.
        self.on_event(kind, n, label)
        self._write((kind, n, label if kind in LABELS else ""))

    def heartbeat(self):
        self._write()

    def close(self):
        self._write(final=True)

    def _write(self, event=None, *, final=False):
        with self.lock:
            if self.db is None:
                return
            try:
                now = time.time()
                with self.db:
                    if event:
                        self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)", (self.run, now, *event))
                    self.db.execute("UPDATE runs SET updated=?, finished=? WHERE id=?", (now, int(final), self.run))
                if final:
                    self.db.close()
                    self.db = None
            except sqlite3.Error:
                self._disable()


@dataclass
class Summary:
    runs: int = 0
    seconds: float = 0
    counts: Counter = field(default_factory=Counter)
    biomes: Counter = field(default_factory=Counter)
    merchants: Counter = field(default_factory=Counter)
    recent: list = field(default_factory=list)

    def biome_rows(self, order="seen"):
        if order not in BIOME_ORDERS:
            raise ValueError(order)
        if order == "missing":
            return [(name, 0) for name in sorted(KNOWN_BIOMES - self.biomes.keys())] if self.runs else []
        sign = 1 if order == "least" else -1
        return sorted(self.biomes.items(), key=lambda row: (sign * row[1], row[0]))

    def metrics(self):
        n = self.counts
        hours, remainder = divmod(int(self.seconds), 3600)
        minutes, seconds = divmod(remainder, 60)
        rate = f'{n["caught"] * 3600 / self.seconds:.1f}' if self.seconds >= 60 else "—"
        return (
            (tr("Время работы"), f"{hours:02}:{minutes:02}:{seconds:02}"),
            (tr("Уловы"), str(n["caught"])),
            (tr("Уловов в час"), rate),
        )

    def details(self):
        n = self.counts
        balance = ()
        if n["spent"]:
            en = language() == "en"
            balance = (("Confirmed spending, FP" if en else "Подтверждённые расходы, FP", str(n["spent"])),
                       ("Net confirmed FP" if en else "Итог по подтверждённым FP", str(n["points"] - n["spent"])))
        return (
            (tr("Сеансы"), str(self.runs)),
            (tr("Срывы"), str(n["failed"])),
            (tr("Уловы без подтверждения"), str(n["uncertain"])),
            (tr("Продано групп"), str(n["sold"])),
            (tr("Выручка у Flarg, FP"), str(n["points"]) if n["points"] else "—"),
            *balance,
            (tr("Продаж без данных FP"), str(n["unpriced"])),
            (tr("Проверки доски"), str(n["board"])),
            (tr("Принято заданий"), str(n["accepted"])),
            (tr("Собрано наград"), str(n["claimed"])),
            (tr("Партий Memory Match"), str(n["rounds"])),
            (tr("Найдено пар"), str(n["memory"])),
            ("Biome Randomizer", str(n["br"])),
            ("Strange Controller", str(n["sc"])),
            (tr("Возвраты в игру"), str(n["rejoin"])),
            *[(name, str(self.merchants[name])) for name in MERCHANT_NOTICES],
        )


class DateRangeError(ValueError):
    pass


def date_bounds(since, until):
    """Include both local dates. The next local midnight can be 23 or 25 hours away."""
    try:
        days = []
        for value in (since, until):
            if not isinstance(value, str):
                raise ValueError
            day = date.fromisoformat(value.strip())
            if day.isoformat() != value.strip():
                raise ValueError
            days.append(day)
        first, last = days
        start = datetime.combine(first, datetime.min.time()).timestamp()
        stop = (datetime.combine(last + timedelta(days=1), datetime.min.time()).timestamp()
                if last < date.max else float("inf"))
    except (ValueError, OverflowError, OSError):
        raise DateRangeError(tr("Укажи обе даты в формате ГГГГ-ММ-ДД.")) from None
    if first > last:
        raise DateRangeError(tr("Дата начала позже даты окончания."))
    return start, stop


def summary(period="last", *, file=None, now=None, since=None, until=None):
    if period not in PERIODS:
        raise ValueError(period)
    if period == "custom":
        start, stop = date_bounds(since, until)
    elif since is not None or until is not None:
        raise DateRangeError(tr("Выбери дни или готовый период."))
    result = Summary()
    file = path() if file is None else file
    if not file.exists():
        return result
    now = time.time() if now is None else now
    bounds = {"hour": now - 3600, "week": now - 7 * 86400, "month": now - 30 * 86400,
              "today": datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()}
    if period != "custom":
        start, stop = bounds.get(period, 0), float("inf")
    if start > now:
        return result
    upper = min(now, stop)
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
        db.execute("BEGIN")
        last = db.execute("SELECT max(id) FROM runs").fetchone()[0]
        if last is None:
            return result
        if period == "last":
            where, values = "run=? AND at<=?", (last, now)
        elif period == "custom":
            where, values = "at>=? AND at<? AND at<=?", (start, stop, now)
        else:
            where, values = "at BETWEEN ? AND ?", (start, now)
        for run, began, end, finished in db.execute(
                "SELECT id,started,updated,finished FROM runs WHERE started<=? AND updated>=?",
                (upper, start - 2 * PULSE)):
            if began >= stop or (period == "last" and run != last):
                continue
            if run == last and not finished and now - end <= 2 * PULSE:
                end = now
            if end >= start:
                result.runs += 1
                result.seconds += max(0, min(upper, end) - max(start, began))
        for kind, label, n, events in db.execute(
                f"SELECT kind,label,sum(n),count(*) FROM events WHERE {where} GROUP BY kind,label", values):
            if kind in COUNTERS:
                result.counts[kind] += n
                if kind == "memory":
                    result.counts["rounds"] += events
            elif kind == "biome" and label in HISTORICAL_BIOMES:
                result.biomes[label] += n
            elif kind == "merchant" and label in MERCHANT_NOTICES:
                result.merchants[label] += n
        result.recent = [label for (label,) in db.execute(
            f"SELECT label FROM events WHERE {where} AND kind='biome' ORDER BY rowid DESC LIMIT 5", values)
            if label in HISTORICAL_BIOMES]
    return result


def display(result, order="seen"):
    lines = [f"{name}  {value}" for name, value in (*result.metrics(), *result.details())]
    rows = result.biome_rows(order)
    if rows:
        title = tr("Биомы") if order == "seen" else tr(BIOME_ORDERS[order])
        lines.append(title + " · " + ", ".join(f"{k} ×{v}" if v else k for k, v in rows))
    if result.biomes:
        lines.append(tr("Последние биомы") + " · " + " ← ".join(result.recent))
    return "\n".join(lines)
