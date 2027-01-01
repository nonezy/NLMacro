"""Recognize Sol's RNG merchant announcements in client logs and visible chat."""
from datetime import datetime, timezone
import hashlib
import json
import re
import subprocess
from threading import Lock
import time

import cv2

from desktop_config import MERCHANT_NOTICES
from linux_desktop import create_desktop
import ocr
from localization import tr
from performance_mode import Cadence

DUPLICATE_SECONDS = 180
CHAT_CLEAR_SECONDS = 30
SHOPS = {"Mari", "Jester"}
NAMES = "|".join(MERCHANT_NOTICES)
# The game chat announcement format is also recognized by MultiFMacro.
LOG_ANNOUNCEMENT = re.compile(rf"\[Merchant\]\s*:\s*({NAMES})\s+has arrived\b", re.IGNORECASE)
# OCR can merge adjacent words or read the double "r" as a single letter.
CHAT_ANNOUNCEMENT = re.compile(rf"\b({NAMES})\s*has\s*ar{{1,2}}ived\s*on\s*the\s*island\b", re.IGNORECASE)
LOG_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z(?=,)")
# Accept shortened legacy announcements only for display. Spending requires
# the full Player header, optionally wrapped by Nightcap.
# Do not strip arbitrary tags here: a player name such as <John> is not markup.
ANNOUNCEMENT = (
    rf"\[Merchant\][ \t]*:[ \t]*(?:{NAMES}|<b>(?:{NAMES})</b>)[ \t]+has arrived on the island(?:[.!]|\.\.\.)?[ \t]*\r?\n?")
LEGACY_LINE = re.compile(r"(?:" + LOG_TIMESTAMP.pattern + r",[ \t]+)?" + ANNOUNCEMENT)
SYSTEM_LINE = re.compile(
    r"(?:\[I/Roblox\] )?" + LOG_TIMESTAMP.pattern
    + r",[0-9]+(?:\.[0-9]+)?,[0-9a-fA-F]+,[0-9a-fA-F]+(?:,Info)? \[FLog::Output\] "
    + ANNOUNCEMENT)
# CreatorOutput also carries ordinary player chat. Never accept a substring,
# a quoted announcement or arbitrary formatting for an opted-in trip.
EXPCHAT_LINE = re.compile(
    LOG_TIMESTAMP.pattern + r",[0-9]+\.[0-9]{6},[0-9a-fA-F]+,6,Info \[FLog::CreatorOutput\] "
    r"\[ExpChat/mountClientApp \(Debug\)\] - Incoming MessageReceived Status: Success Text: "
    rf"\[Merchant\]: (?:{NAMES}) has arrived on the island\.\.\.\r?\n?")


def arrival_from_log(text, started_at, *, allow_undated):
    if not any(pattern.fullmatch(text) for pattern in (SYSTEM_LINE, EXPCHAT_LINE, LEGACY_LINE)):
        return None
    match = LOG_ANNOUNCEMENT.search(text.replace("<b>", "").replace("</b>", ""))
    if not match:
        return None
    stamp = LOG_TIMESTAMP.search(text)
    if not stamp and not allow_undated:
        return None
    received_at = None
    if stamp:
        try:
            received_at = datetime.fromisoformat(stamp[0])
            if received_at < started_at:
                return None
        except ValueError:
            return None
    return match[1].capitalize(), received_at


class MerchantWatch:
    def __init__(self, names, announce, *, report=None, cache=None, job=lambda: None, arrivals=None,
                 expchat_trips=False, record=None):
        self.started_at = datetime.now(timezone.utc)
        self.names = frozenset(names)
        self.announce = announce
        self.record = record
        self.last_recorded = {}
        self.report = report or (lambda message: None)
        self.cache = cache
        self.job = job
        self.arrivals = arrivals
        self.expchat_trips = expchat_trips is True
        self.last_expchat = {}
        self.trips = {}
        self.last_seen = {}
        self.last_logged = {}
        self.last_trip = self.started_at
        self.visible = None
        self.last_frame = None
        self.lock = Lock()
        if cache:
            try:
                saved = json.loads(cache.read_text(encoding="utf-8"))
                now = time.time()
                if isinstance(saved, dict):
                    for key, stamp in saved.items():
                        if (re.fullmatch(r"[a-f0-9]{64}", key) and type(stamp) in (float, int)
                                and now - DUPLICATE_SECONDS < stamp <= now):
                            self.last_seen[key] = stamp
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                self.report("WARN merchant_cache_read_failed")

    def read_log(self, text, *, allow_undated):
        event = arrival_from_log(text, self.started_at, allow_undated=allow_undated)
        if not event:
            return
        name, stamp = event
        if name not in self.names:
            return
        count = False
        if stamp and (self.record or self.arrivals):
            scope = self.job()
            with self.lock:
                source = None
                if SYSTEM_LINE.fullmatch(text):
                    source = "Output"
                elif (EXPCHAT_LINE.fullmatch(text) and self.last_expchat.get(name, self.started_at) < stamp
                      and stamp.timestamp() <= time.time() + 2):
                    # BiomeLog only sets allow_undated on live appends. Mark
                    # replays seen so a repeated line cannot become live later.
                    self.last_expchat[name] = stamp
                    if allow_undated is True:
                        source = "ExpChat"
                if source:
                    if self.arrivals and name in SHOPS and (source == "Output" or self.expchat_trips):
                        self._offer(name, scope, stamp, source)
                    if self.record:
                        count = self._new_record(name, scope, stamp)
        # A quote or a partial OCR match can notify, but must neither finish
        # a scenario step nor suppress the next exact log event for that step.
        if count:
            self.record("merchant", 1, name)
        self.arrived(*event, source="LOG")

    def _new_record(self, name, scope, stamp):
        """Deduplicate complete log records independently of the notification cache."""
        now = time.time()
        if stamp <= self.started_at or not -2 <= now - stamp.timestamp() < DUPLICATE_SECONDS:
            return False
        self.last_recorded = {key: t for key, t in self.last_recorded.items() if now - t < DUPLICATE_SECONDS}
        key = (scope, name)
        if scope and (None, name) in self.last_recorded:
            self.last_recorded[key] = self.last_recorded.pop((None, name))
        if key in self.last_recorded:
            return False
        self.last_recorded[key] = now
        return True

    def _offer(self, name, scope, stamp, source):
        """Under lock. A second source cannot refresh a ticket or replace a newer NPC."""
        now = time.time()
        if not scope or stamp <= self.last_trip or stamp.timestamp() > now + 2 or scope != self.job():
            return
        self.trips = {key: t for key, t in self.trips.items() if now - t < DUPLICATE_SECONDS}
        if (scope, name) in self.trips or not self.arrivals.offer(name, scope, stamp):
            return
        self.trips[scope, name] = now
        self.last_trip = stamp
        self.report(f"merchant_queued name={name} source={source}")

    def arrived(self, name, received_at=None, *, source="OCR"):
        if name not in self.names:
            return
        scope = self.job() or "unknown"
        key = hashlib.sha256(f"{scope}:{name}".encode()).hexdigest()
        pending = hashlib.sha256(f"unknown:{name}".encode()).hexdigest()
        with self.lock:
            now = time.time()
            reason = None
            if received_at is not None:
                if received_at <= self.last_logged.get(key, self.started_at):
                    reason = "replayed_log"
                else:
                    self.last_logged[key] = received_at
            self.last_seen = {k: t for k, t in self.last_seen.items() if 0 <= now - t < DUPLICATE_SECONDS}
            # OCR can see a merchant just before the log supplies the server ID.
            if key != pending and pending in self.last_seen:
                self.last_seen[key] = self.last_seen.pop(pending)
            if reason or key in self.last_seen:
                self.report(f"merchant_duplicate name={name} source={source} reason={reason or 'cooldown'}")
                return
            self.last_seen[key] = now
            if self.cache:
                try:
                    self.cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    tmp = self.cache.with_suffix(".tmp")
                    tmp.write_text(json.dumps(self.last_seen), encoding="utf-8")
                    tmp.replace(self.cache)
                except OSError:
                    self.report("WARN merchant_cache_write_failed")
        self.report(f"merchant_detected name={name} source={source}")
        self.announce(name)

    def observe_chat(self, names):
        # Keep visible names through brief OCR misses; ignore existing chat on startup.
        now = time.monotonic()
        if self.visible is not None:
            if now - self.last_frame > 6:
                self.visible = dict.fromkeys(self.visible, now)
            fresh = names - self.visible.keys()
            for name in sorted(fresh):
                self.arrived(name, source="OCR")
        else:
            self.visible = {}
        self.last_frame = now
        for name in names:
            self.visible[name] = now
        for name in list(self.visible):
            if now - self.visible[name] >= CHAT_CLEAR_SECONDS:
                del self.visible[name]

    def follow_chat(self, stop, report, economy=False):
        desktop = create_desktop()
        had_error = False
        # Preserve the normal notification cadence when a shopping list is active.
        cadence = Cadence(3, 4.5, .3) if economy is True and self.arrivals is None else None
        try:
            while not stop.is_set():
                if cadence:
                    cadence.begin()
                try:
                    window = desktop.window()
                    if window:
                        x, y = window.x, window.y
                        box = (x, y + min(48, window.height // 10),
                               x + min(window.width, max(470, min(700, window.width // 3))),
                               y + min(window.height, 400))
                        crop = desktop.grab(box)
                        image = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                        lines = ocr.read_lines(image)
                        text = " ".join(lines)
                        names = {match[1].capitalize() for match in CHAT_ANNOUNCEMENT.finditer(text)}
                        self.observe_chat(names)
                    had_error = False
                except (OSError, RuntimeError, ImportError, ValueError, cv2.error, subprocess.TimeoutExpired) as error:
                    if not had_error:
                        report(tr("Торговцы: чтение чата недоступно ({error}).", error=error))
                        had_error = True
                stop.wait(cadence.finish() if cadence else 3)
        finally:
            desktop.close()
