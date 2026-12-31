"""Low-overhead Linux telemetry and an optional per-launch Vulkan frame cap."""
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import time

from localization import language
import season

FPS = (0, 30, 45, 60)
MANGOHUD = "org.freedesktop.Platform.VulkanLayer.MangoHud"


def validate(settings):
    cap = settings.get("background_fps", 0)
    if type(cap) is not int or cap not in FPS:
        raise ValueError("FPS · 0 / 30 / 45 / 60")


def log_interval(log):
    """Only passive monitoring can tolerate less frequent polling."""
    if season.STAGE >= 6 and getattr(log, "economy", False) and not getattr(log, "track_session", True):
        return 1.5
    return .5


class Cadence:
    """Bound the cost of optional observation, never pace gameplay or input.

    Measure actual work and scheduler lateness without a sensor poll. Ignore one
    expensive frame. Two slow passes raise the delay one step, three light ones
    lower it. A new monitor always starts at its original polling interval.
    """

    def __init__(self, base, maximum, budget):
        self.base = self.interval = base
        self.maximum = maximum
        self.step = (maximum - base) / 2
        self.budget = budget
        self.slow = self.fast = 0
        self.next_at = 0

    def due(self):
        return time.perf_counter() >= self.next_at

    def begin(self):
        now = time.perf_counter()
        self.started = min(now, self.next_at) if self.next_at else now

    def finish(self, *, urgent=False):
        now = time.perf_counter()
        cost = now - self.started
        self.slow = self.slow + 1 if cost >= self.budget else 0
        self.fast = self.fast + 1 if cost <= self.budget / 2 else 0
        if self.slow >= 2:
            self.interval = min(self.maximum, self.interval + self.step)
            self.slow = 0
        if self.fast >= 3:
            self.interval = max(self.base, self.interval - self.step)
            self.fast = 0
        delay = self.base if urgent else self.interval
        self.next_at = now + delay
        return delay


def _ram(path):
    try:
        values = {key: int(kb) for key, kb in re.findall(
            r"^(MemTotal|MemAvailable):\s+(\d+) kB$", path.read_text(), re.MULTILINE)}
        total, available = values["MemTotal"], values["MemAvailable"]
        if 0 <= available <= total and total:
            return f"RAM {(total - available) / 1048576:.1f}/{total / 1048576:.1f} GiB"
    except (OSError, KeyError, ValueError):
        pass
    return "RAM —"


def _temperature(root):
    # Report only CPU sensors. An NVMe or Wi-Fi reading is not a CPU temperature.
    temps = []
    for chip in root.glob("hwmon*"):
        try:
            if (chip / "name").read_text().strip() not in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
                continue
        except (OSError, ValueError):
            continue
        for sensor in chip.glob("temp*_input"):
            try:
                raw = int(sensor.read_text())
                if 0 < raw < 150000:
                    temps.append(raw)
            except (OSError, ValueError):
                continue
    return f"CPU {max(temps) / 1000:.0f} °C" if temps else "CPU —"


@lru_cache(maxsize=1)
def _sample(bucket):
    return _ram(Path("/proc/meminfo")) + " · " + _temperature(Path("/sys/class/hwmon"))


def readout():
    return _sample(int(time.monotonic() // 5))


def _info(option, ref):
    return subprocess.run(["flatpak", "info", option, ref], timeout=4, check=True,
                          capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout


def _supported(app):
    """A host MangoHud executable does not prove availability inside Flatpak."""
    try:
        runtime = _info("--show-runtime", app).strip()
        match = re.fullmatch(r"[\w.-]+/([\w-]+)/[\w.-]+", runtime)
        if not match:
            return False
        extensions = _info("--show-extensions", "runtime/" + runtime)
        prefix = f"runtime/{MANGOHUD}/{match[1]}/"
        return any(line.strip().startswith("Extension:") and line.split(":", 1)[1].strip().startswith(prefix)
                   for line in extensions.splitlines())
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False


def flatpak_args(app, fps):
    """Set a hidden limiter in this one Flatpak launch, never in the user's environment."""
    if season.STAGE < 6:
        return []
    validate({"background_fps": fps})
    if not fps:
        return []
    if not _supported(app):
        raise RuntimeError(
            "FPS · MangoHud is unavailable for this Flatpak runtime. Select 0 to launch without a cap."
            if language() == "en" else
            "FPS · Для этого Flatpak недоступен MangoHud. Выбери 0 для запуска без ограничения.")
    return ["--env=MANGOHUD=1", f"--env=MANGOHUD_CONFIG=no_display,fps_limit={fps}"]
