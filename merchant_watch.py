"""Recognize Sol's RNG merchant announcements in client logs and visible chat."""
from datetime import datetime, timezone
import re
import subprocess
from threading import Lock
import time

import cv2

from desktop_config import MERCHANT_NOTICES
from linux_desktop import create_desktop
import ocr
from localization import tr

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
    def __init__(self, names, announce):
        self.started_at = datetime.now(timezone.utc)
        self.names = frozenset(names)
        self.announce = announce
        self.last_seen = {}
        self.last_logged = {}
        self.lock = Lock()

    def read_log(self, text, *, allow_undated):
        if event := arrival_from_log(text, self.started_at, allow_undated=allow_undated):
            self.arrived(*event)

    def arrived(self, name, received_at=None):
        if name not in self.names:
            return
        now = time.monotonic()
        with self.lock:
            if received_at is not None:
                if received_at <= self.last_logged.get(name, self.started_at):
                    return
                self.last_logged[name] = received_at
            # A single arrival can be visible in chat and in both client log files.
            if now - self.last_seen.get(name, float("-inf")) < 90:
                return
            self.last_seen[name] = now
        self.announce(name)

    def follow_chat(self, stop, report):
        desktop = create_desktop()
        previous = None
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
                        if previous is not None:
                            for name in sorted(names - previous):
                                self.arrived(name)
                        previous = names
                    had_error = False
                except (OSError, RuntimeError, ImportError, ValueError, cv2.error, subprocess.TimeoutExpired) as error:
                    if not had_error:
                        report(tr("Торговцы: чтение чата недоступно ({error}).", error=error))
                        had_error = True
                stop.wait(3)
        finally:
            desktop.close()
