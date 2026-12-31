"""Read-only Hyprland checks for a locally authorized foreground Nightcap."""
from dataclasses import dataclass
import json
import re
import subprocess

from desktop_environment import backend_name
from nightcap_launch import NIGHTCAP_APP_ID


@dataclass(frozen=True)
class Target:
    pid: int
    address: str


def _supported(w):
    config = getattr(w, "config", None)
    if not isinstance(config, dict) or w.closing or w.background.busy or w.background.host is not None:
        return False
    return (config.get("launch_client") == "Nightcap" and
            backend_name(w.launch_env, mode=config.get("desktop_mode", "auto")) == "Hyprland")


def _query(name):
    try:
        result = subprocess.run(["hyprctl", "-j", name], check=True, timeout=.6,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return json.loads(result.stdout)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        return None


def _target(row):
    if not isinstance(row, dict) or row.get("mapped") is not True or row.get("hidden", False):
        return None
    if row.get("class") != NIGHTCAP_APP_ID:
        return None
    pid, address = row.get("pid"), row.get("address")
    if type(pid) is not int or pid <= 0 or not isinstance(address, str):
        return None
    if not re.fullmatch(r"0x[0-9a-fA-F]+", address) or not address[2:].strip("0"):
        return None
    return Target(pid, address)


def candidate(w):
    """The control dialog itself may obscure the game or be on another workspace."""
    if not _supported(w):
        return None
    rows = _query("clients")
    if not isinstance(rows, list):
        return None
    targets = [target for row in rows if (target := _target(row))]
    return targets[0] if len(targets) == 1 else None


def parse(value):
    """Validate the two fields passed from the parent to the isolated runner."""
    try:
        data = json.loads(value)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != {"pid", "address"}:
        return None
    return _target(dict(data, mapped=True, **{"class": NIGHTCAP_APP_ID}))


def active(target):
    """Recheck the original window, without moving focus or trusting the title."""
    return isinstance(target, Target) and _target(_query("activewindow")) == target


def foreground(w, target):
    return _supported(w) and active(target)
