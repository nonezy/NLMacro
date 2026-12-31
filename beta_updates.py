"""Public releases installed side by side, isolated by channel. Never replace or execute the running build."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import urlsplit

from localization import language
from runtime_paths import VERSION, install_dir


_NUM = r"(0|[1-9][0-9]{0,5})"
_STABLE = re.compile(rf"{_NUM}\.{_NUM}\.{_NUM}")
_BETA = re.compile(rf"{_STABLE.pattern}-beta[.-]{_NUM}(?:\.{_NUM})?")
_PAGE_LIMIT = 4 * 1024 * 1024
_IMAGE_LIMIT = 512 * 1024 * 1024
_CHECKSUM_LIMIT = 4096
_SHA = r"[0-9a-f]{64}"
_STORED = re.compile(rf"v(?P<version>[0-9a-z.\-]{{1,64}})-(?P<digest>{_SHA})\.AppImage")
_CDN = {"objects.githubusercontent.com", "release-assets.githubusercontent.com"}
_HEADERS = {"User-Agent": "NLMacro-Linux", "Accept": "application/vnd.github+json"}
_FAILURES = (OSError, ValueError, HTTPException, RecursionError)


def _text(ru, en):
    return en if language() == "en" else ru


def _stable():
    return _STABLE.fullmatch(VERSION) is not None


def version_key(version):
    # Only accept the running channel, including when reading local rollback links.
    pattern = _STABLE if _stable() else _BETA
    match = pattern.fullmatch(version) if isinstance(version, str) else None
    return tuple(int(v or 0) for v in match.groups()) if match else ()


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    size: int
    digest: str | None

    @classmethod
    def parse(cls, row):
        prerelease = not _stable()
        if (not isinstance(row, dict) or row.get("draft") is not False
                or row.get("prerelease") is not prerelease or not isinstance(row.get("assets"), list)):
            return None
        tag = row.get("tag_name")
        if not isinstance(tag, str) or not tag.startswith("v") or not version_key(tag[1:]):
            return None
        assets = {}
        for item in row["assets"]:
            if (isinstance(item, dict) and isinstance(item.get("name"), str)
                    and item.get("state") == "uploaded" and type(item.get("size")) is int
                    and item["size"] > 0):
                assets[item["name"]] = item
        names = [f"NLMacro-{tag[1:]}-x86_64.AppImage"]
        if not _stable():
            names.append("NLMacro-Beta-x86_64.AppImage")
        for name in names:
            image = assets.get(name)
            checksum = assets.get(name + ".sha256")
            if not image or not checksum or image["size"] > _IMAGE_LIMIT or checksum["size"] > _CHECKSUM_LIMIT:
                continue
            digest = image.get("digest")
            if digest is not None and (not isinstance(digest, str) or not re.fullmatch("sha256:" + _SHA, digest)):
                continue
            return cls(tag[1:], name, image["size"], digest)
        return None


def _latest():
    # Keep URLs, request headers and pagination independent of the local version.
    versions = []
    for page in range(1, 6):
        with closing(HTTPSConnection("api.github.com", timeout=6)) as connection:
            connection.request("GET", f"/repos/nonezy/NLMacro/releases?per_page=100&page={page}", headers=_HEADERS)
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError
            data = response.read(_PAGE_LIMIT + 1)
        if len(data) > _PAGE_LIMIT:
            raise ValueError
        releases = json.loads(data)
        if not isinstance(releases, list) or len(releases) > 100:
            raise ValueError
        versions.extend(item for row in releases if (item := Release.parse(row)))
        if len(releases) < 100:
            return max(versions, key=lambda item: version_key(item.version), default=None)
    raise ValueError


@contextmanager
def _asset(release, suffix=""):
    # Never use browser_download_url, a release body or an installer from a response.
    path = f"/nonezy/NLMacro/releases/download/v{release.version}/{release.name}{suffix}"
    with closing(HTTPSConnection("github.com", timeout=15)) as conn:
        conn.request("GET", path, headers={"User-Agent": _HEADERS["User-Agent"]})
        response = conn.getresponse()
        if response.status == 200:
            yield response
            return
        if response.status not in (301, 302, 307, 308):
            raise ValueError
        link = urlsplit(response.getheader("Location") or "")
    if link.scheme != "https" or link.netloc not in _CDN or not link.path.startswith("/"):
        raise ValueError
    with closing(HTTPSConnection(link.netloc, timeout=30)) as conn:
        conn.request("GET", link.path + ("?" + link.query if link.query else ""))
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError
        yield response


def _checksum(release):
    with _asset(release, ".sha256") as stream:
        raw = stream.read(_CHECKSUM_LIMIT + 1)
    if len(raw) > _CHECKSUM_LIMIT:
        raise ValueError
    match = re.fullmatch(rf"({_SHA}) [ *]{re.escape(release.name)}\r?\n?", raw.decode("ascii"))
    if not match or (release.digest and release.digest != "sha256:" + match[1]):
        raise ValueError
    return match[1]


def _directory():
    return install_dir() / ("public-updates-stable" if _stable() else "public-updates")


def _target(link):
    if not link.is_symlink():
        if link.exists():
            raise ValueError
        return None
    name = os.readlink(link)
    match = _STORED.fullmatch(name)
    if not match or not version_key(match["version"]):
        raise ValueError
    return match


def _verify(path, digest):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > _IMAGE_LIMIT:
        raise ValueError
    with path.open("rb") as stream:
        header = stream.read(20)
        if header[:5] != b"\x7fELF\x02" or header[8:11] != b"AI\x02" or header[18:20] != b"\x3e\x00":
            raise ValueError
        stream.seek(0)
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError


def _stage(folder, release):
    digest = _checksum(release)
    image = folder / f"v{release.version}-{digest}.AppImage"
    if not image.exists():
        with NamedTemporaryFile(dir=folder) as temp:
            with _asset(release) as stream:
                remaining = release.size
                while remaining:
                    data = stream.read(min(remaining, 512 * 1024))
                    if not data or len(data) > remaining:
                        raise ValueError
                    temp.write(data)
                    remaining -= len(data)
                if stream.read(1):
                    raise ValueError
            temp.flush()
            os.fsync(temp.fileno())
            _verify(Path(temp.name), digest)
            os.fchmod(temp.fileno(), 0o700)
            os.link(temp.name, image)
    else:
        _verify(image, digest)
    return image.name


@contextmanager
def _locked():
    folder = _directory()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(folder / ".lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield folder / "current.AppImage", folder / "previous.AppImage"


def _select(link, name):
    with TemporaryDirectory(dir=link.parent) as tmp:
        staged = Path(tmp) / "select"
        staged.symlink_to(name)
        staged.replace(link)


def _newer(release):
    current = _target(_directory() / "current.AppImage")
    return release and version_key(release.version) > max(
        version_key(VERSION), version_key(current["version"]) if current else ())


def check():
    """Return display text and the one version the UI may offer to install."""
    try:
        release = _latest()
        if _newer(release):
            return _text(f"Доступна версия v{release.version}.", f"Version v{release.version} is available."), release.version
        return _text("Новых версий в этом канале нет.", "No newer release in this channel."), None
    except _FAILURES:
        return _text("Не удалось проверить обновления GitHub.", "Could not check for GitHub updates."), None


def install(version):
    """Repeat the release check so a stale UI cannot authorize another version."""
    try:
        if not version_key(version):
            raise ValueError
        release = _latest()
        with _locked() as (current, previous):
            if not _newer(release) or release.version != version:
                raise ValueError
            old = _target(current)
            _target(previous)
            if old:
                _verify(current.parent / old[0], old["digest"])
            image = _stage(current.parent, release)
            if old:
                _select(previous, old[0])
            elif previous.is_symlink():
                previous.unlink()
            _select(current, image)
        return _text(f"Версия v{version} установлена отдельно. Запуск — {current}",
                     f"Installed v{version} separately. Launch {current}")
    except _FAILURES:
        return _text("Установка отменена. Проверь релиз, SHA-256 и место на диске.",
                     "Installation cancelled. Check the release, SHA-256 and free space.")


def rollback_available():
    try:
        return _target(_directory() / "current.AppImage") is not None
    except _FAILURES:
        return False


def rollback():
    """Activate the prior verified public release or return to the original local build."""
    try:
        with _locked() as (current, previous):
            active = _target(current)
            old = _target(previous)
            if not active:
                raise ValueError
            if old and old[0] != active[0]:
                _verify(previous.parent / old[0], old["digest"])
                _select(current, old[0])
                return _text(f"Возвращена версия v{old['version']}. Запуск — {current}",
                             f"Restored v{old['version']}. Launch {current}")
            current.unlink()
            return _text("Отдельная копия отключена. Продолжай пользоваться локальной сборкой.",
                         "Separate release disabled. Continue using the local build.")
    except _FAILURES:
        return _text("Не удалось выполнить откат.", "Could not roll back.")
