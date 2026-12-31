"""Read-only, version-independent run history and private CSV exports."""
from collections import Counter
from contextlib import closing
import csv
from dataclasses import dataclass, field
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import time

from aura_data import AURAS
import session_stats as stats


AURA_ODDS = {name: {base, *regions.values()} for name, base, regions in AURAS}


@dataclass
class Observation:
    at: datetime
    kind: str
    label: str
    value: int | float


@dataclass
class Session:
    started: datetime
    seconds: float
    counts: Counter = field(default_factory=Counter)
    merchants: Counter = field(default_factory=Counter)
    biomes: Counter = field(default_factory=Counter)
    profile: str = ""
    biome_seconds: Counter = field(default_factory=Counter)
    timeline: list[Observation] = field(default_factory=list)

    @property
    def spent(self):
        # Older builds had no FP debit tracking. Missing data is not a zero.
        return self.counts["spent"] if self.profile or self.counts["spent"] else None

    @property
    def net(self):
        return None if self.spent is None else self.counts["points"] - self.spent

    def hourly(self, key):
        value = self.net if key == "net" else self.counts[key]
        if self.seconds < 60 or value is None or (key == "points" and not value):
            return None
        return round(value * 3600 / self.seconds, 1)


@dataclass
class Comparison(Session):
    runs: int = 0


def compare(sessions):
    """Use total time as the rate denominator. Ignore older runs with no known profile."""
    groups = {}
    for row in sessions:
        if not stats.PROFILE.fullmatch(row.profile):
            continue
        if row.profile not in groups:
            groups[row.profile] = Comparison(row.started, 0, profile=row.profile)
        total = groups[row.profile]
        total.runs += 1
        total.seconds += row.seconds
        total.counts.update(row.counts)
    return list(groups.values())


def history(file=None, now=None):
    """Take a consistent snapshot. Never read credentials, logs, or chat messages."""
    file = stats.path() if file is None else Path(file)
    now = time.time() if now is None else now
    if not file.exists():
        return []
    sessions = {}
    bounds = {}
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
        db.execute("BEGIN")
        for run, start, end, finished in db.execute(
                "SELECT id,started,updated,finished FROM runs WHERE started<=? ORDER BY id DESC", (now,)):
            if not sessions and not finished and now - end <= 2 * stats.PULSE:
                end = now
            bounds[run] = start, min(now, end)
            sessions[run] = Session(datetime.fromtimestamp(start).astimezone(), max(0, min(now, end) - start))
        for run, kind, label, n in db.execute("""
                SELECT run, kind, label, sum(n) FROM events
                WHERE at<=? AND kind IN ('caught','points','spent','unpriced','merchant','biome')
                GROUP BY run, kind, label""", (now,)):
            if run not in sessions or type(n) is not int or n < 1:
                continue
            row = sessions[run]
            if kind == "merchant" and label in stats.MERCHANT_NOTICES:
                row.merchants[label] += n
            elif kind == "biome" and label in stats.HISTORICAL_BIOMES:
                row.biomes[label] += n
            elif kind in ("caught", "points", "spent", "unpriced"):
                row.counts[kind] += n

        # No schema migration. Older sessions already have biome timestamps.
        pending = {}
        for run, at, kind, name, n in db.execute("""
                SELECT run, at, kind, label, n FROM events
                WHERE at<=? AND kind IN ('biome','biome_end','profile','aura')
                ORDER BY run, at, rowid""", (now,)):
            row = sessions.get(run)
            if (not row or type(n) is not int or not isinstance(name, str)
                    or not bounds[run][0] <= at <= bounds[run][1]):
                continue
            if kind == "profile":
                if n == 1 and stats.PROFILE.fullmatch(name):
                    row.profile = name
                continue
            if kind == "aura":
                if n > 0 and n in AURA_ODDS.get(name, ()):
                    row.timeline.append(Observation(datetime.fromtimestamp(at).astimezone(), kind, name, n))
                    row.counts["aura"] += 1
                continue
            if run in pending:
                stamp, prior = pending.pop(run)
                prior.value = max(0, at - stamp)
                row.biome_seconds[prior.label] += prior.value
            if kind == "biome" and name in stats.HISTORICAL_BIOMES and n == 1:
                pending[run] = (at, Observation(datetime.fromtimestamp(at).astimezone(), kind, name, 0))
                row.timeline.append(pending[run][1])
        for run, (stamp, prior) in pending.items():
            row = sessions[run]
            prior.value = max(0, bounds[run][1] - stamp)
            row.biome_seconds[prior.label] += prior.value
    return list(sessions.values())


def private_csv(path):
    return open(path, "x", newline="", encoding="utf-8-sig",
                opener=lambda name, flags: os.open(name, flags, 0o600))


def export_csv(path, sessions):
    """Keep existing columns and add the confirmed balance and observed biome durations."""
    sessions = list(sessions)
    seen = {name for row in sessions for name in row.biomes}
    biomes = sorted(stats.KNOWN_BIOMES | (seen & stats.HISTORICAL_BIOMES))
    with private_csv(path) as file:
        writer = csv.writer(file)
        writer.writerow(["started", "seconds", "caught", "caught_per_hour", "confirmed_fp",
                         "confirmed_fp_per_hour", "unpriced_sales", *stats.MERCHANT_NOTICES, *biomes,
                         "profile", "confirmed_spent_fp", "confirmed_net_fp", "net_fp_per_hour", "rare_equips",
                         *("seconds_" + label for label in biomes)])
        for row in sessions:
            writer.writerow([row.started.isoformat(timespec="seconds"), int(row.seconds),
                             row.counts["caught"], row.hourly("caught"), row.counts["points"] or None,
                             row.hourly("points"), row.counts["unpriced"],
                             *(row.merchants[k] for k in stats.MERCHANT_NOTICES),
                             *(row.biomes[k] for k in biomes),
                             row.profile if stats.PROFILE.fullmatch(row.profile) else "", row.spent, row.net,
                             row.hourly("net"), row.counts["aura"] if row.profile else None,
                             *(round(row.biome_seconds[k], 3) if k in row.biome_seconds else None for k in biomes)])


def export_timeline(path, session):
    with private_csv(path) as file:
        writer = csv.writer(file)
        writer.writerow(["at", "event", "name", "observed_seconds", "odds_denominator"])
        for event in session.timeline:
            if event.kind == "biome" and event.label in stats.HISTORICAL_BIOMES:
                writer.writerow([event.at.isoformat(), event.kind, event.label, round(event.value, 3), ""])
            elif event.kind == "aura" and event.value in AURA_ODDS.get(event.label, ()):
                label = event.label
                if label.lstrip().startswith(("+", "-", "=", "@")):
                    label = "'" + label
                writer.writerow([event.at.isoformat(), event.kind, label, "", event.value])


def export_profiles(path, sessions):
    with private_csv(path) as file:
        writer = csv.writer(file)
        writer.writerow(["profile", "runs", "seconds", "caught", "caught_per_hour", "confirmed_fp",
                         "confirmed_spent_fp", "confirmed_net_fp", "net_fp_per_hour", "unpriced_sales", "rare_equips"])
        for row in compare(sessions):
            writer.writerow([row.profile, row.runs, int(row.seconds), row.counts["caught"], row.hourly("caught"),
                             row.counts["points"], row.spent, row.net, row.hourly("net"), row.counts["unpriced"],
                             row.counts["aura"]])
