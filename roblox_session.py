"""Track an admitted Roblox instance from the client log."""
from dataclasses import dataclass, field, replace
from datetime import datetime
import hashlib
import re

from private_server import PLACE_ID

_JOIN = re.compile(
    r"\[FLog::Output\] ! Joining game '([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})' place (\d+)\b",
    re.IGNORECASE,
)
_ACCEPT = "[DFLog::NetworkClient] Connection accepted from "
_PLAYER = re.compile(rf"\bplaceid:{PLACE_ID}, userid:([1-9][0-9]{{0,18}}), universeid:[0-9]+\b")
_TIMESTAMP = re.compile(
    r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z),[\d.]+,[\da-fA-F]+,[\da-fA-F]+(?:,Info)? "
)
_LOSS = (
    "[FLog::Network] AckTimeout: Last Packet received time:",
    "[FLog::Network] Connection lost",
    "[FLog::Network] Sending disconnect with reason: 277",
    "[FLog::Network] Client has been disconnected with reason: Lost connection to the game server",
    "[FLog::Network] Lost connection with reason : Lost connection to the game server",
)
_TRANSITION = (
    "[FLog::UgcExperienceController] UgcExperienceController: doTeleport: url",
    "[FLog::UgcExperienceController] UgcExperienceController: leaveUGCGameInternal",
)


def _logged_at(prefix):
    match = _TIMESTAMP.fullmatch(prefix)
    if match:
        try:
            return datetime.fromisoformat(match[1]).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return None


@dataclass(frozen=True)
class RobloxSession:
    # Changes once when a live instance ends, including Roblox auto-teleports
    # that have no preceding network error. The watcher may read a full rejoin
    # between two checks by the input thread.
    generation: int = 0
    job: str | None = None
    accepted: bool = False
    ready: bool = False
    menu: bool = False
    # Local state can follow an account across launches. Never retain the
    # Roblox user number or expose the tag in diagnostics.
    account_tag: str = field(default="", repr=False)

    # Only complete gaps between two admissions of the same player count.
    # Keep these independent of session equality and out of diagnostic text.
    pauses: tuple[tuple[float, float], ...] = field(default=(), repr=False, compare=False)
    _away: tuple[str, float] | None = field(default=None, repr=False, compare=False)

    def _leaving(self, prefix):
        if self.ready and self.account_tag:
            start = _logged_at(prefix)
            return (self.account_tag, start) if start is not None else None
        return self._away

    def disconnected(self, prefix=None):
        away = self._leaving(prefix) if prefix is not None else None
        return RobloxSession(generation=self.generation + 1, _away=away, pauses=self.pauses if away else ())

    def read(self, line, *, in_game=False, in_menu=False):
        # Nightcap's wrapper prepends the Android priority and tag. Strip
        # only that known prefix, never search arbitrary chat for join lines.
        line = line.removeprefix("[I/Roblox] ")
        at = line.find("[")
        if at < 0:
            return self
        prefix, line = line[:at], line[at:]
        join = _JOIN.match(line)
        if join:
            job, place = join.groups()
            away = self._leaving(prefix) if place == PLACE_ID else None
            return RobloxSession(
                generation=self.generation + int(self.accepted),
                job=job.lower() if place == PLACE_ID else None,
                _away=away, pauses=self.pauses if away else (),
            )
        if self.job and line.startswith(_LOSS + _TRANSITION):
            return self.disconnected(prefix)
        if (self.job and not self.accepted and not self.account_tag
                and line.startswith("[FLog::GameJoinLoadTime] ")):
            player = _PLAYER.search(line)
            if player:
                token = hashlib.sha256(("nlmacro-grail:" + player[1]).encode()).hexdigest()
                return replace(self, account_tag=token)
        if self.job and not self.accepted and line.startswith(_ACCEPT):
            return replace(self, accepted=True)
        if self.ready and in_menu and line.startswith("[FLog::CreatorOutput] [BloxstrapRPC]"):
            # Returning to the menu revokes the previous admission, including
            # when a later join is read in the same poll.
            return self.disconnected(prefix)
        if self.accepted and not self.ready and line.startswith("[FLog::CreatorOutput] [BloxstrapRPC]"):
            if in_game:
                pauses = ()
                if self._away and self._away[0] == self.account_tag:
                    start, end = self._away[1], _logged_at(prefix)
                    if end is not None and start < end:
                        pauses = (*self.pauses[-63:], (start, end))
                return replace(self, ready=True, menu=False, _away=None, pauses=pauses)
            if self.menu != in_menu:
                return replace(self, menu=in_menu)
        return self

    def confirms(self, job):
        return bool(job and self.ready and self.job == job)
