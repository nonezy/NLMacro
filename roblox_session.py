"""Track an admitted Roblox instance from the client log."""
from dataclasses import dataclass, replace
import re

from private_server import PLACE_ID

_JOIN = re.compile(
    r"\[FLog::Output\] ! Joining game '([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})' place (\d+)\b",
    re.IGNORECASE,
)
_ACCEPT = "[DFLog::NetworkClient] Connection accepted from "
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


@dataclass(frozen=True)
class RobloxSession:
    # Changes once when a live instance ends, including Roblox auto-teleports
    # that have no preceding network error. The watcher may read a full rejoin
    # between two checks by the input thread.
    generation: int = 0
    job: str | None = None
    accepted: bool = False
    ready: bool = False

    def disconnected(self):
        return RobloxSession(generation=self.generation + 1)

    def read(self, line, *, in_game=False):
        # Nightcap's wrapper prepends the Android priority and tag. Strip
        # only that known prefix, never search arbitrary chat for join lines.
        line = line.removeprefix("[I/Roblox] ")
        at = line.find("[")
        if at < 0:
            return self
        line = line[at:]
        join = _JOIN.match(line)
        if join:
            job, place = join.groups()
            return RobloxSession(
                generation=self.generation + int(self.accepted),
                job=job.lower() if place == PLACE_ID else None,
            )
        if self.job and line.startswith(_LOSS + _TRANSITION):
            return self.disconnected()
        if self.job and not self.accepted and line.startswith(_ACCEPT):
            return replace(self, accepted=True)
        if self.accepted and in_game and not self.ready and line.startswith("[FLog::CreatorOutput] [BloxstrapRPC]"):
            return replace(self, ready=True)
        return self

    def confirms(self, job):
        return bool(job and self.ready and self.job == job)
