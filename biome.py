"""Follow the Sol's RNG Rich Presence messages written by Roblox."""
import os
from pathlib import Path
import re

from game import _presence
from nightcap_launch import NIGHTCAP_APP_ID

_FLATPAK = Path.home() / ".var/app"
_SOBER = _FLATPAK / "org.vinegarhq.Sober/data/sober"
_NIGHTCAP = _FLATPAK / NIGHTCAP_APP_ID
LOG_SOURCES = (
    _SOBER / "sober_logs/latest.log",
    _SOBER / "appData/logs",
    _NIGHTCAP / ".local/state/mocktail/logs/latest.log",
    _NIGHTCAP / "data/mocktail/android/data/files/appData/logs",
)
PROTECTED = {
    "GLITCHED", "DREAMSPACE", "CYBERSPACE", "THE RADIANT FOREST", "SINGULARITY",
    "BLOOD RAIN", "GRAVEYARD", "PUMPKIN MOON", "THE RED FULL MOON", "LOST FOREST",
    "THE HYPERSPACE REALM", "THE NULL'S EXISTENCE", "赤い満月",
}

# The titles Parham's Linux macro recognizes, plus the event biomes MMacro knows.
KNOWN_BIOMES = PROTECTED | {
    "NORMAL", "WINDY", "RAINY", "SNOWY", "SAND STORM", "HELL", "STARFALL",
    "CORRUPTION", "NULL", "HEAVEN",
}


def base_biome(name):
    return re.sub(r"^\W*EVENT\W*", "", name.upper()).strip(" []")


def name_from_line(line):
    data = _presence(line)
    if not data:
        return None
    large = data.get("largeImage")
    if not isinstance(large, dict):
        return None
    label = large.get("hoverText")
    if not isinstance(label, str) or not label.strip():
        return None
    name = " ".join(label.upper().split())
    small = data.get("smallImage")
    title = small.get("hoverText") if isinstance(small, dict) else None
    if isinstance(title, str) and title.strip():
        return name if "sol's rng" in title.casefold() else None
    # Some Rich Presence updates omit smallImage. Require a recognized biome in that case.
    return name if base_biome(name) in KNOWN_BIOMES else None


def allows_items(name):
    return bool(name and base_biome(name) not in PROTECTED)


def candidate_logs(path):
    if path.is_dir():
        yield from (log for log in path.glob("*_Player_*.log") if "CrashHandler" not in log.name)
    elif path.is_symlink() and not path.exists():
        # Flatpak may leave an absolute link whose dated log is visible beside it on the host.
        yield path.with_name(Path(os.readlink(path)).name)
    else:
        yield path


class BiomeLog:
    def __init__(self, paths=None):
        self.paths = tuple(Path(path).expanduser() for path in (paths or LOG_SOURCES))
        self.path = None
        self.identity = None
        self.offset = 0
        self.current = None

    def poll(self, merchants=None):
        candidates = []
        for priority, source in enumerate(self.paths):
            try:
                for path in candidate_logs(source):
                    if path.is_file():
                        candidates.append((path.stat().st_mtime_ns, -priority, path))
            except OSError:
                continue
        if not candidates:
            self.current = None
            return self.current
        # The Sober wrapper wins ties when it mirrors the Roblox Player log.
        _, _, path = max(candidates)
        try:
            with path.open("rb") as source:
                st = os.fstat(source.fileno())
                identity = st.st_dev, st.st_ino
                new_source = path != self.path or identity != self.identity or st.st_size < self.offset
                if new_source:
                    self.path, self.identity = path, identity
                    self.current, self.offset = None, 0
                source.seek(self.offset)
                for line in source:
                    if not line.endswith(b"\n"):
                        break
                    self.offset += len(line)
                    text = line.decode("utf-8", errors="replace")
                    if "! Joining game" in text or "leaveUGCGameInternal" in text:
                        self.current = None
                    elif name := name_from_line(text):
                        self.current = name
                    if merchants and "[merchant]" in text.casefold():
                        merchants.read_log(text, allow_undated=not new_source)
        except OSError:
            self.current = None
        return self.current
