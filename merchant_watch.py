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

DUPLICATE_SECONDS = 180
CHAT_CLEAR_SECONDS = 30
NAMES = "|".join(MERCHANT_NOTICES)
# The game chat announcement format is also recognized by MultiFMacro.
LOG_ANNOUNCEMENT = re.compile(rf"\[Merchant\]\s*:\s*({NAMES})\s+has arrived\b", re.IGNORECASE)
# OCR can merge adjacent words or read the double "r" as a single letter.
CHAT_ANNOUNCEMENT = re.compile(rf"\b({NAMES})\s*has\s*ar{{1,2}}ived\s*on\s*the\s*island\b", re.IGNORECASE)
LOG_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z(?=,)")


def arrival_from_log(text, started_at, *, allow_undated):
    match = LOG_ANNOUNCEMENT.search(re.sub(r"<[^>]+>", "", text))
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
    def __init__(self, names, announce, *, report=None, cache=None, job=lambda: None):
        self.started_at = datetime.now(timezone.utc)
        self.names = frozenset(names)
        self.announce = announce
        self.report = report or (lambda message: None)
        self.cache = cache
        self.job = job
        self.last_seen = {}
        self.last_logged = {}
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
        if event := arrival_from_log(text, self.started_at, allow_undated=allow_undated):
            self.arrived(*event, source="LOG")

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
            for name in sorted(names - self.visible.keys()):
                self.arrived(name, source="OCR")
        else:
            self.visible = {}
        self.last_frame = now
        for name in names:
            self.visible[name] = now
        for name in list(self.visible):
            if now - self.visible[name] >= CHAT_CLEAR_SECONDS:
                del self.visible[name]

    def follow_chat(self, stop, report):
        desktop = create_desktop()
        had_error = False
        try:
            while not stop.is_set():
                try:
                    window = desktop.window()
                    if window:
                        x, y = window.x, window.y
                        box = (x, y + min(48, window.height // 10),
                               x + min(window.width, max(470, min(700, window.width // 3))),
                               y + min(window.height, 400))
                        crop = desktop.grab(box)
                        image = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                        text = " ".join(ocr.read_lines(image))
                        names = {match[1].capitalize() for match in CHAT_ANNOUNCEMENT.finditer(text)}
                        self.observe_chat(names)
                    had_error = False
                except (OSError, RuntimeError, ImportError, ValueError, cv2.error, subprocess.TimeoutExpired) as error:
                    if not had_error:
                        report(tr("Торговцы: чтение чата недоступно ({error}).", error=error))
                        had_error = True
                stop.wait(3)
        finally:
            desktop.close()
