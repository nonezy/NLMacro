"""Opt-in local replay of the game inside NLMacro's private Xwayland display."""
from collections import deque
from datetime import datetime
import os
from pathlib import Path
import queue
import re
import shutil
import tempfile
import threading
import time

import cv2

from aura_data import AURAS
from biome import live_game
from linux_desktop import NotFocused
from localization import tr
from nested_desktop import NestedDesktop

FPS, BEFORE, AFTER = 6, 45, 5
RAM_LIMIT = 32 * 1024**2
DISK_LIMIT = 1024**3
MIN_FREE = 512 * 1024**2
NAMES = {name for name, _, _ in AURAS}


def folder():
    data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(data) / "mmacro-linux" / "clips"


def prepare():
    directory = folder()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError
    return directory


def encode(rgb):
    h, w = rgb.shape[:2]
    scale = min(1280 / w, 720 / h, 1)
    size = int(w * scale) & ~1, int(h * scale) & ~1
    if size != (w, h):
        rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    ok, image = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 75])
    if not ok:
        raise OSError
    return image


class Buffer:
    def __init__(self):
        self.frames = deque()
        self.size = 0

    def append(self, now, frame):
        self.frames.append((now, frame))
        self.size += frame.nbytes
        while self.frames and (self.size > RAM_LIMIT or self.frames[0][0] < now - BEFORE - AFTER
                               or len(self.frames) > FPS * (BEFORE + AFTER)):
            _, old = self.frames.popleft()
            self.size -= old.nbytes


def save(name, frames, stop):
    """Write a private MP4 to a temporary directory, then expose only the finished file."""
    if name not in NAMES or len(frames) < 2:
        return None
    directory = prepare()
    used = sum(p.stat().st_size for p in directory.glob("*.mp4") if p.is_file() and not p.is_symlink())
    if used >= DISK_LIMIT or shutil.disk_usage(directory).free < MIN_FREE:
        raise OverflowError
    label = re.sub("[^a-zA-Z0-9_-]+", "_", name).strip("_") or "Aura"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = directory / f"{stamp}-{label}.mp4"
    elapsed = frames[-1][0] - frames[0][0]
    fps = (len(frames) - 1) / max(elapsed, .001)
    if not 1 <= fps <= FPS * 1.1:
        return None
    with tempfile.TemporaryDirectory(dir=directory, prefix=".clip-") as work:
        path = Path(work) / "partial.mp4"
        writer = None
        try:
            for _, data in frames:
                if stop.is_set():
                    return None
                image = cv2.imdecode(data, cv2.IMREAD_COLOR)
                if image is None:
                    raise OSError
                if writer is None:
                    size = image.shape[1], image.shape[0]
                    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
                    if not writer.isOpened():
                        raise OSError
                if size != (image.shape[1], image.shape[0]):
                    raise OSError
                writer.write(image)
        finally:
            if writer is not None:
                writer.release()
        if path.stat().st_size + used > DISK_LIMIT or shutil.disk_usage(directory).free < MIN_FREE:
            raise OverflowError
        reader = cv2.VideoCapture(str(path))
        try:
            if int(reader.get(cv2.CAP_PROP_FRAME_COUNT)) != len(frames) or not reader.read()[0]:
                raise OSError
        finally:
            reader.release()
        if stop.is_set():
            return None
        path.chmod(0o600)
        os.link(path, output)
    return output.name


class Recorder(threading.Thread):
    """Only this worker owns its read-only X connection. It never arms input."""
    def __init__(self, stop, log, report):
        super().__init__(name="NLMacro clips", daemon=True)
        self.stop = stop
        self.log = log
        self.report = report
        self.requests = queue.Queue(maxsize=1)
        self.eden_requests = queue.Queue(maxsize=1)
        self.reset()

    def reset(self):
        self.target = None
        self.buffer = Buffer()
        self.pending = None
        self.eden_pending = None
        for requests in (self.requests, self.eden_requests):
            try:
                requests.get_nowait()
            except queue.Empty:
                pass

    def request(self, name):
        target = self.target
        if name in NAMES and target and not self.stop.is_set():
            requests = self.eden_requests if name == "Eden" else self.requests
            try:
                requests.put_nowait((time.monotonic(), name, target))
            except queue.Full:
                pass

    def tick(self, desktop, now):
        match = live_game(self.log, desktop.client)
        window = desktop.foreground() if match else None
        target = (match, window) if window and window.client == desktop.client else None
        if target != self.target:
            self.reset()
            self.target = target
            return
        if not target:
            return
        box = window.x, window.y, window.x + window.width, window.y + window.height
        try:
            frame = desktop.grab(box)
        except NotFocused:
            self.reset()
            return
        if (self.stop.is_set() or live_game(self.log, desktop.client) != match
                or desktop.foreground() != window):
            self.reset()
            return
        self.buffer.append(now, encode(frame))
        # Coalesce bursts per category. Both clips share one bounded buffer
        # but have independent post-roll times, even when requested together.
        finished = False
        for requests, attr in ((self.requests, "pending"), (self.eden_requests, "eden_pending")):
            pending = getattr(self, attr)
            try:
                when, name, previous = requests.get_nowait()
                if previous == target and pending is None:
                    pending = when, name
                    setattr(self, attr, pending)
            except queue.Empty:
                pass
            if pending is None or now < pending[0] + AFTER:
                continue
            _, name = pending
            setattr(self, attr, None)
            saved = save(name, self.buffer.frames, self.stop)
            finished = True
            if saved:
                self.report(tr("Клип ауры сохранён — {file}", file=saved))
        if (finished and self.pending is None and self.eden_pending is None
                and self.requests.empty() and self.eden_requests.empty()):
            self.buffer = Buffer()

    def run(self):
        desktop = NestedDesktop()
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                self.tick(desktop, now)
                self.stop.wait(max(.01, 1 / FPS - (time.monotonic() - now)))
        except OverflowError:
            self.report(tr("Запись клипов остановлена. Проверь свободное место и лимит 1 ГиБ."))
        except Exception:
            if not self.stop.is_set():
                self.report(tr("Запись клипов остановлена. Проверь фоновое окно и папку клипов."))
        finally:
            self.reset()
            desktop.close()
