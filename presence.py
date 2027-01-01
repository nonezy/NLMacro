"""Decode a single local Roblox log event without importing the desktop."""

import json
import re

# Player log, Android wrapper or bare RPC record. Do not search arbitrary
# messages for a marker. A player can paste an RPC string into chat.
MARKER = "[BloxstrapRPC]"
LIMIT = 64 * 1024
_SOURCE = (
    r"(?:\[I/Roblox\] )?"
    r"(?:\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z,[\d.]+,[\da-fA-F]+,[\da-fA-F]+(?:,Info)? )?"
)
_HEADER = _SOURCE + r"(?P<creator>\[FLog::CreatorOutput\] )?"
_PREFIX = re.compile(_HEADER + r"\[BloxstrapRPC\][ \t]*")
_TORN = re.compile(_HEADER + r"(\[Blox[a-zA-Z]*)$")
_TRANSITION = re.compile(_SOURCE + r"(?:"
                         r"(?:\[FLog::Output\] )?! Joining game\b|"
                         r"(?:\[FLog::UgcExperienceController\] (?:UgcExperienceController: )?)?leaveUGCGameInternal\b)")


def transition(line):
    return bool(_TRANSITION.match(line))


def creator_record(line):
    """Aura changes require the CreatorOutput tag even in a wrapper log."""
    header = _PREFIX.match(line)
    return bool(header and header["creator"])


def started(partial):
    """Only pause on a partial event from the log source, never quoted chat."""
    line = partial[:256].decode("ascii", errors="replace")
    if _PREFIX.match(line):
        return True
    pending = _TORN.match(line)
    return bool(pending and MARKER.startswith(pending[2]))


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Ambiguous RPC field")
    return obj


def read(line):
    """None leaves the current event alone. An empty dict invalidates a stale reading."""
    if not isinstance(line, str) or MARKER not in line:
        return None
    header = _PREFIX.match(line)
    if not header:
        return None
    if len(line) > LIMIT:
        return {}
    body = line[header.end():].rstrip("\r\n")
    if "\n" in body or "\r" in body or "\ufffd" in body:
        return {}
    try:
        rpc = json.loads(body, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(rpc, dict):
        return {}
    match rpc:
        case {"command": "SetRichPresence", "data": dict() as fields}:
            return fields
        case {"command": "SetRichPresence"}:
            return {}
        case _:
            return None
