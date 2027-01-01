"""Follow the Sol's RNG Rich Presence messages written by Roblox."""
import os
import time
from pathlib import Path

from biome_names import KNOWN_BIOMES, PROTECTED, base_biome
from desktop_config import BIOME_HOLDS
import presence
from nightcap_launch import NIGHTCAP_APP_ID
from roblox_session import RobloxSession

_FLATPAK = Path.home() / ".var/app"
_NIGHTCAP = _FLATPAK / NIGHTCAP_APP_ID
PLAYER_LOG_SOURCES = {
    "nightcap": _NIGHTCAP / "data/mocktail/android/data/files/appData/logs",
}
WRAPPER_LOG_SOURCES = {
    "nightcap": _NIGHTCAP / ".local/state/mocktail/logs/latest.log",
}
_NATIVE_PLAYER = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "mocktail/android/data/files/appData/logs"
NATIVE_WRAPPER = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / "mocktail/logs/latest.log"


def player_sources(client):
    if client not in PLAYER_LOG_SOURCES:
        return ()
    return PLAYER_LOG_SOURCES[client], _NATIVE_PLAYER


LOG_SOURCES = (WRAPPER_LOG_SOURCES["nightcap"], PLAYER_LOG_SOURCES["nightcap"],
               NATIVE_WRAPPER, _NATIVE_PLAYER)


def live_game(log, client):
    """Check that the current log still belongs to the confirmed game."""
    session = log.session
    path = log.path
    if getattr(log, "at_menu", False) is True or getattr(session, "menu", False) is True:
        return None
    if not (session.ready and session.accepted and session.job and path
            and client in PLAYER_LOG_SOURCES and path.parent in player_sources(client) and not path.is_symlink()):
        return None
    try:
        info = path.stat()
    except OSError:
        return None
    identity = info.st_dev, info.st_ino
    if log.identity != identity or not 0 <= time.time() - info.st_mtime <= 60:
        return None
    return identity, session.generation, session.job


def name_from_line(line):
    return name_from_presence(presence.read(line))


def name_from_presence(data):
    if not isinstance(data, dict):
        return None
    large = data.get("largeImage")
    if not isinstance(large, dict):
        return None
    label = large.get("hoverText")
    if not isinstance(label, str) or not label.strip() or len(label) > 96 or not label.isprintable():
        return None
    name = " ".join(label.upper().split())
    small = data.get("smallImage")
    title = small.get("hoverText") if isinstance(small, dict) else None
    if "smallImage" in data:
        if not isinstance(title, str):
            return None
        return name if title.strip().casefold().replace("’", "'") == "sol's rng" else None
    # Some Rich Presence updates omit smallImage. Require a recognized biome in that case.
    return name if base_biome(name) in KNOWN_BIOMES else None


def allows_items(name, held=()):
    # Unknown event names may denote a new rare biome.
    name = base_biome(name) if name else None
    return name in BIOME_HOLDS and name not in held


def candidate_logs(path):
    if path.is_dir():
        yield from (log for log in path.glob("*_Player_*.log") if "CrashHandler" not in log.name)
    elif path.is_symlink() and not path.exists():
        # Flatpak may leave an absolute link whose dated log is visible beside it on the host.
        yield path.with_name(Path(os.readlink(path)).name)
    else:
        yield path


def newest_log(sources):
    """Return the configured source and newest matching file. Prefer earlier sources on ties."""
    candidates = []
    for priority, source in enumerate(sources):
        try:
            for path in candidate_logs(source):
                if path.is_file():
                    candidates.append((path.stat().st_mtime_ns, -priority, path, source))
        except OSError:
            continue
    if not candidates:
        return None, None
    _, _, path, source = max(candidates)
    return source, path


class BiomeLog:
    def __init__(self, paths=None, *, track_session=False):
        self.track_session = track_session
        self.paths = tuple(Path(path).expanduser() for path in (paths or LOG_SOURCES))
        self.path = None
        self.identity = None
        self.offset = 0
        self._tail = b""
        self.continuous = False
        self._reading = (None, 0)
        self._replaying = False
        self.at_menu = False
        self.transitions = []
        self.session = RobloxSession()
        self.auras = None

    @property
    def current(self):
        return self.snapshot()[0]

    @current.setter
    def current(self, name):
        previous, revision = self._reading
        if not self._replaying and name != previous:
            self.transitions.append(name)
        if name != previous and base_biome(name or "") != base_biome(previous or ""):
            revision += 1
        # Publish one immutable pair to the action thread. A → B → A in a
        # single poll must invalidate A, even if nobody observed B in time.
        self._reading = (name, revision)

    def snapshot(self):
        # A long Nightcap log can contain many prior play sessions. A
        # historical biome must not enable an action while we scan to EOF.
        return (None, self._reading[1]) if self._replaying else self._reading

    def reset_session(self):
        self.at_menu = False
        if self.auras:
            self.auras.reset()
        if self.track_session and self.session.job:
            self.session = self.session.disconnected()

    def _continues(self, source, path, stat):
        if (path != self.path or self.identity != (stat.st_dev, stat.st_ino)
                or stat.st_size < self.offset):
            return False
        # A wrapper may truncate and rewrite latest.log between polls while
        # retaining the inode and even the size. Do not retain the old biome.
        source.seek(self.offset - len(self._tail))
        return source.read(len(self._tail)) == self._tail

    def _records(self, source):
        source.seek(self.offset)
        while raw := source.readline(presence.LIMIT + 1):
            if len(raw) > presence.LIMIT:
                # Never parse the tail of an oversized line as a new record.
                self.current = None
                self.continuous = False
                while raw and not raw.endswith(b"\n"):
                    raw = source.readline(presence.LIMIT + 1)
                if not raw:
                    break
            elif raw.endswith(b"\n"):
                yield raw.decode("utf-8", errors="replace")
            else:
                # The writer can split both a JSON record and a UTF-8 character.
                # Re-read from the previous complete line on the next poll.
                if presence.started(raw):
                    self.current = None
                    self.continuous = False
                break
            self.offset = source.tell()
            self._tail = raw[-128:]

    def poll(self, merchants=None):
        self.transitions = []
        self.continuous = False
        _, path = newest_log(self.paths)
        if path is None:
            self.current = None
            self.reset_session()
            self.path, self.identity, self.offset = None, None, 0
            self._tail = b""
            return self.current
        try:
            with path.open("rb") as source:
                st = os.fstat(source.fileno())
                identity = st.st_dev, st.st_ino
                new_source = not self._continues(source, path, st)
                self.continuous = not new_source
                if new_source:
                    self._replaying = True
                    self.reset_session()
                    self.path, self.identity = path, identity
                    self.current, self.offset, self._tail = None, 0, b""
                session = self.session
                for text in self._records(source):
                    data = presence.read(text)
                    name = name_from_presence(data)
                    state = data.get("state") if name else None
                    if data and data.get("state") == "In Main Menu":
                        self.at_menu = True
                    elif isinstance(state, str) and state.startswith("Equipped "):
                        self.at_menu = False
                    if data is not None and not name:
                        # An unreadable event cannot authorize item use. It
                        # also tells us nothing about the last equipped aura.
                        self.current = None
                        self.continuous = False
                    elif presence.transition(text):
                        self.continuous = False
                        self.current = None
                        if self.auras:
                            self.auras.reset()
                    elif name:
                        self.current = name
                        if self.auras:
                            self.auras.presence(text, state, name, fresh=not new_source)
                    if self.track_session:
                        previous = session
                        session = previous.read(
                            text, in_game=isinstance(state, str) and state.startswith("Equipped "),
                            in_menu=bool(data and data.get("state") == "In Main Menu"),
                        )
                        if session.generation != previous.generation:
                            self.continuous = False
                            self.current = None
                            if self.auras:
                                self.auras.reset()
                        if not new_source:
                            # A live disconnect must still interrupt input immediately.
                            self.session = session
                    if merchants and "[merchant]" in text.casefold():
                        merchants.read_log(text, allow_undated=not new_source)
                self.session = session
        except OSError:
            self.continuous = False
            self.current = None
            self.reset_session()
            self.path, self.identity, self.offset = None, None, 0
            self._tail = b""
        self._replaying = False
        return self.current
