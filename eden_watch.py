"""Read-only Eden detector on the private game display. Never signs a contract.

The reference in Manas' MMacro Linux build 913d006f (GPL-3.0, eden.py)
is a white double arc on black. Compare regional brightness counts across
the two components. Do not retain or transmit the screenshot.
"""
import threading
import time

import cv2
import numpy as np

from biome import live_game
from linux_desktop import NotFocused
from localization import language
from nested_desktop import NestedDesktop
from performance_mode import Cadence


# Percentage of bright pixels per region measured on the reference.
DENSITY = np.array([
    [29, 47, 65, 54, 13, 10],
    [59, 54, 32, 40, 73, 56],
    [15,  4,  0,  0, 19,  7],
    [38, 57,  7,  4, 44, 23],
    [ 1, 42, 61, 69, 41,  0],
], dtype=np.float32) / 100


def matches(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    scale = min(1., 960 / gray.shape[1], 640 / gray.shape[0])
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    bright = (gray >= 195).astype(np.uint8)
    for size in (5, 11, 19):
        joined = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
        contours = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        boxes = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= 850]
        for x, y, w, h in boxes:
            if w < 60 or not 1.8 <= w / h <= 2.8:
                continue
            for u, v, a, b in boxes:
                if not (.73 <= a / w <= 1.04 and .77 <= b / h <= 1.3
                        and abs(2*u + a - 2*x - w) < .22 * w
                        and .72 <= (v - y) / h <= 1.17):
                    continue
                region = gray[y:v+b, x:x+w]
                if not .48 <= np.mean(region < 55) <= .74:
                    continue
                cells = cv2.resize(bright[y:v+b, x:x+w].astype(np.float32), (6, 5),
                                   interpolation=cv2.INTER_AREA)
                if cells[2, 2:4].max() < .05 and np.mean(abs(cells - DENSITY)) <= .09:
                    return True
    return False


def text(ru, en):
    return en if language() == "en" else ru


class Watcher(threading.Thread):
    """Own a read-only X connection. Share the existing replay worker if requested."""
    def __init__(self, stop, log, report, notifier, recorder):
        super().__init__(name="NLMacro Eden", daemon=True)
        self.stop, self.log, self.report = stop, log, report
        self.notifier, self.recorder = notifier, recorder
        self.target = None
        self.hits = self.misses = 0
        self.next_alert = 0
        self.visible = False

    def tick(self, desktop, now):
        identity = live_game(self.log, desktop.client)
        window = desktop.foreground() if identity else None
        if not window or window.client != desktop.client or self.stop.is_set():
            self.hits = 0
            return
        if self.target != (identity, window):
            self.target = identity, window
            self.hits = self.misses = 0
            self.visible = False
        frame = desktop.grab((window.x, window.y, window.x + window.width, window.y + window.height))
        present = matches(frame)
        if (self.stop.is_set() or live_game(self.log, desktop.client) != identity
                or desktop.foreground() != window):
            self.hits = 0
            return
        if not present:
            self.hits = 0
            self.misses += 1
            if self.misses >= 2:
                self.visible = False
            return
        self.misses = 0
        self.hits += 1
        if self.hits < 2 or self.visible or now < self.next_alert:
            return
        self.visible = True
        self.next_alert = now + 60
        self.report(text("Eden · обнаружен визуальный признак.", "Eden · visual cue detected."))
        if self.recorder:
            self.recorder.request("Eden")
        if self.notifier:
            from discord_notify import embed_message, GREEN
            self.notifier._emit("notify_eden", lambda _: embed_message("Eden detected", GREEN))

    def run(self):
        desktop = NestedDesktop()
        cadence = Cadence(3, 4.5, .075) if getattr(self.log, "economy", False) is True else None
        try:
            while not self.stop.is_set():
                if cadence:
                    cadence.begin()
                try:
                    self.tick(desktop, time.monotonic())
                except NotFocused:
                    self.hits = 0
                # Preserve the second sample for both appearance and disappearance.
                confirming = self.hits == 1 or (self.visible and self.misses == 1)
                self.stop.wait(cadence.finish(urgent=confirming) if cadence else 3)
        except Exception:
            if not self.stop.is_set():
                self.report(text("Eden · детектор остановлен. Проверь фоновое окно.",
                                 "Eden · detector stopped. Check the background window."))
        finally:
            desktop.close()


class Workers:
    def __init__(self, watcher, recorder):
        self.watcher = watcher
        self.recorder = recorder

    def join(self):
        self.watcher.join()
        if self.recorder:
            self.recorder.join()
