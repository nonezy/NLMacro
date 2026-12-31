"""Read-only inventory of Roblox clients. Detection does not imply launch support."""
from dataclasses import dataclass
import os
from os.path import realpath
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Client:
    name: str
    package: str
    flatpak: str | None = None


# Exact identifiers only. Nightcap also provides the "mocktail" executable on Arch.
CLIENTS = (
    Client("Nightcap", "nightcap", "io.github.CoderDayton.nightcap"),
    Client("Mocktail", "mocktail"),
)


def _inventory(*command: str, env=None) -> dict[str, str] | None:
    """Return package -> version, distinguishing an empty list from a failed probe."""
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, errors="replace", timeout=3, check=True, env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    packages = {}
    for line in result.stdout.splitlines():
        fields = line.split(maxsplit=1)
        if fields:
            packages[fields[0]] = fields[1] if len(fields) > 1 else ""
    return packages


def _flatpaks():
    # Even "flatpak list" initializes a missing per-user repo and cache.
    # Keep these temporary, but query an existing installation in place.
    data = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    user = Path(os.getenv("FLATPAK_USER_DIR") or data / "flatpak")
    try:
        with TemporaryDirectory(prefix="nlsetup-") as work:
            env = dict(os.environ, XDG_CACHE_HOME=work)
            if not (user / "repo/config").is_file():
                env["FLATPAK_USER_DIR"] = str(Path(work) / "user")
            return _inventory("flatpak", "list", "--app", "--columns=application,version", env=env) or {}
    except OSError:
        return {}


def discover_clients() -> list[dict[str, str]]:
    """Keep distinct installations. Never start a client or contact a repository."""
    flatpaks = _flatpaks()
    # Query the installed database without targets. A targeted query can resolve
    # 'mocktail' to its provider 'nightcap' and report the same package twice.
    installed = _inventory("pacman", "-Q") or {}
    foreign = (_inventory("pacman", "-Qm") or {}) if installed else {}
    results = []
    packaged = set()
    for client in CLIENTS:
        if client.flatpak and client.flatpak in flatpaks:
            results.append(dict(name=client.name, source="flatpak",
                                package=client.flatpak, version=flatpaks[client.flatpak]))
        for suffix in ("", "-bin", "-git"):
            package = client.package + suffix
            if package in installed:
                # -Qm also includes locally built packages, not just AUR packages.
                packaged.add(client.package)
                source = "foreign" if package in foreign else "pacman"
                results.append(dict(name=client.name, source=source,
                                    package=package, version=installed[package]))

    # A user-local binary can coexist with pacman. Don't count Nightcap's
    # packaged mocktail executable or two aliases of one binary twice.
    if "nightcap" in packaged:
        packaged.add("mocktail")
    seen_paths = set()
    for client in CLIENTS:
        if client.package in packaged:
            continue
        path = shutil.which(client.package)
        if path and (target := realpath(path)) not in seen_paths:
            seen_paths.add(target)
            results.append(dict(name=client.name, source="native", package=path, version=""))
    return results


def launchable(clients):
    """Match Nightcap foreground launch, which prefers Flatpak over native."""
    return (any(c["source"] == "flatpak" and c["name"] == "Nightcap" for c in clients)
            or any(shutil.which(exe) for exe in ("nightcap", "mocktail")))
