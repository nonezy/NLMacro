"""Install this running AppImage offline without executing any existing copy."""
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import tempfile
import zipfile

from install_desktop import desktop_entry, menu_entry
from runtime_paths import install_dir, resource
from season import APP_ID, BETA_VERSION, RELEASE, VERSION


_IMAGE = "NLMacro-x86_64.AppImage"
_RECEIPT = "installation.json"
_PREVIOUS = "previous.zip"
# A beta must never replace a stable installation.
_PREVIOUS_STABLE = ("0.2.0", "0.2.1") if RELEASE else ()
# Earlier builds cannot read the format-2 scenario library.
_RESTORABLE = ("0.1.6-beta-5", BETA_VERSION, *_PREVIOUS_STABLE, VERSION)
# Only releases that use the same install location and settings schema.
_COMPATIBLE = ("0.1.6-beta-2", "0.1.6-beta-3", "0.1.6-beta-4", *_RESTORABLE)
# Local Beta 2 builds that predate NL Setup's installation receipt.
_LEGACY = {
    "26976a0018b6f9275cceb3489b418285703fd0b74caa77d79a1b6ca3c504adae",
    "ee127d345a460f6f05aff8026035bb9b0728e0156d768bdd8e8e2be742fab6ba",
    "ba2af6fabca2dd28f441d69f8ee1dd01bdac939e89c8c59f5709fa6d83c50691",
}


class Cancelled(Exception):
    """The staged files were discarded before activation."""


class InstallError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def source_image():
    image = os.environ.get("APPIMAGE")
    if image and os.environ.get("NLMACRO_BUNDLE_DIR"):
        path = Path(image)
        if path.is_absolute() and path.is_file():
            return path.resolve()
    return None


def installed_image():
    return install_dir() / _IMAGE


def alongside():
    data = install_dir().parent
    return any((data / path).exists() for path in
               ("nlmacro", "nlmacro-016-beta1", "applications/mmacro-linux.desktop"))


def command():
    image = source_image()
    return shlex.join([str(image), "--appimage-extract-and-run", "--install"]) if image else ""


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _assets(version=VERSION):
    root = install_dir()
    launcher, icon = root / "nlmacro", root / "nlmacro.png"
    entry = desktop_entry(launcher, icon)
    if version != VERSION:
        # The compatible builds share a launcher and icon. Derive the old
        # shortcut locally, never trust executable paths from the archive.
        if version not in _RESTORABLE:
            raise InstallError("conflict")
        entry = entry.replace(f"\nName=NLMacro {VERSION}\n", f"\nName=NLMacro {version}\n")
        if "-beta-" in version:
            entry = entry.replace(f"\nStartupWMClass={APP_ID}\n",
                                  f"\nStartupWMClass=io.nlmacro.Beta016v{version.rsplit('-', 1)[1]}\n")
    return {
        launcher: (resource("nlmacro").read_bytes(), 0o755),
        icon: (resource("mmacro.png").read_bytes(), 0o644),
        menu_entry(): (entry.encode(), 0o644),
    }


def _safe_destination():
    root, entry = install_dir(), menu_entry()
    if not root.is_absolute() or ".." in root.parts or any(c in str(root) for c in "\r\n"):
        raise InstallError("storage")
    for folder in (root, entry.parent):
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise InstallError("conflict")
    for path in (installed_image(), root / _RECEIPT, root / _PREVIOUS, root / "nlmacro", root / "nlmacro.png", entry):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise InstallError("conflict")


def _record(raw):
    try:
        record = json.loads(raw)
        if record["version"] not in _COMPATIBLE or not re.fullmatch(r"[a-f0-9]{64}", record["sha256"]):
            raise ValueError
        if "previous_sha256" in record and not re.fullmatch(r"[a-f0-9]{64}", record["previous_sha256"]):
            raise ValueError
        return record
    except (ValueError, KeyError, TypeError) as exc:
        raise InstallError("conflict") from exc


def _state(source, digest, *, target_version=VERSION):
    _safe_destination()
    image = installed_image()
    receipt = image.parent / _RECEIPT
    managed = version = None
    if receipt.is_file():
        record = _record(receipt.read_bytes())
        version, managed = record["version"], record["sha256"]
    assets = _assets(target_version)
    if not image.exists():
        if managed:
            return "repair"
        if any(path.exists() for path in assets):
            raise InstallError("conflict")
        return "absent"
    existing = digest if source and source.samefile(image) else _digest(image)
    if existing != digest:
        if existing == managed or (managed is None and existing in _LEGACY):
            return "update"
        raise InstallError("conflict")
    if managed and managed != digest and source and source.samefile(image):
        raise InstallError("checksum")
    if version != target_version or managed != digest or not os.access(image, os.X_OK):
        return "repair"
    for path, (expected, mode) in assets.items():
        if (not path.is_file() or path.read_bytes() != expected
                or (mode & 0o111 and not os.access(path, os.X_OK))):
            return "repair"
    return "installed"


def installation_state():
    try:
        source = source_image()
        if not source:
            return "source"
        return _state(source, _digest(source))
    except (OSError, InstallError):
        return "conflict"


def _checkpoint(cancel):
    if cancel.is_set():
        raise Cancelled()


def _verify_source(source):
    with source.open("rb") as stream:
        header = stream.read(11)
    if header[:5] != b"\x7fELF\x02" or header[8:] != b"AI\x02":
        raise InstallError("source")
    digest = _digest(source)
    companion = source.with_name(source.name + ".sha256")
    if companion.exists():
        fields = companion.read_bytes().split()
        if not fields or fields[0].lower() != digest.encode():
            raise InstallError("checksum")
    return digest


def _stage_image(source, target, digest, progress, cancel):
    with source.open("rb") as src:
        _stage_stream(src, source.stat().st_size, target, digest, progress, cancel)


def _stage_stream(src, size, target, digest, progress, cancel):
    with target.open("xb") as dst:
        while block := src.read(1024 * 1024):
            _checkpoint(cancel)
            dst.write(block)
            progress("copy", 10 + min(75, dst.tell() * 75 // max(1, size)))
    progress("verify", 88)
    _checkpoint(cancel)
    if target.stat().st_size != size or _digest(target) != digest:
        raise InstallError("checksum")
    target.chmod(0o755)


def _publish(files, source, digest, *, target_version=VERSION):
    """Atomically replace each file, retaining links to roll back a partial update."""
    with ExitStack() as rollback:
        for path, staged in files.items():
            if staged is None:
                # Consume a rollback archive only if every restored file passes.
                old = files[installed_image()].with_name(path.name + ".previous")
                path.replace(old)
                rollback.callback(old.replace, path)
                continue
            if path.exists():
                old = staged.with_name(staged.name + ".previous")
                os.link(path, old, follow_symlinks=False)
                rollback.callback(old.replace, path)
            else:
                rollback.callback(path.unlink, missing_ok=True)
            staged.replace(path)
        if _state(source, digest, target_version=target_version) != "installed":
            raise InstallError("install")
        rollback.pop_all()


def _stage_assets(files, work, menu, record):
    assets = _assets(record["version"])
    assets[install_dir() / _RECEIPT] = (json.dumps(record) + "\n").encode(), 0o600
    for path, (data, mode) in assets.items():
        staged = Path(menu if path == menu_entry() else work) / path.name
        staged.write_bytes(data)
        staged.chmod(mode)
        files[path] = staged


def _backup(path, old, cancel):
    """Only known application files. Never walk the install or profile directories."""
    image = installed_image()
    if _verify_source(image) != old["sha256"]:
        raise InstallError("checksum")
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED) as archive:
        path.chmod(0o600)
        with image.open("rb") as src, archive.open(_IMAGE, "w") as dst:
            checksum = hashlib.sha256()
            while block := src.read(1024 * 1024):
                _checkpoint(cancel)
                checksum.update(block)
                dst.write(block)
            if checksum.hexdigest() != old["sha256"]:
                raise InstallError("checksum")
        for asset, (data, _) in _assets(old["version"]).items():
            archive.writestr(asset.name, data)
        archive.writestr(_RECEIPT, json.dumps(dict(version=old["version"], sha256=old["sha256"])) + "\n")
    return _digest(path)


def _check_backup(path, expected):
    if (path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o777 != 0o600
            or path.stat().st_uid != os.getuid() or path.stat().st_nlink != 1):
        raise InstallError("conflict")
    if _digest(path) != expected:
        raise InstallError("checksum")


def _unpack(path, staged, progress, cancel):
    # Never extract by member name. Reject unexpected, duplicate or compressed
    # members, and compare the launcher and shortcut to the running bundle.
    with zipfile.ZipFile(path) as archive:
        names = {_IMAGE, _RECEIPT, *(p.name for p in _assets())}
        if (len(archive.infolist()) != len(names) or set(archive.namelist()) != names
                or any(i.compress_type != zipfile.ZIP_STORED or i.flag_bits & 1 for i in archive.infolist())
                or archive.getinfo(_RECEIPT).file_size > 4096):
            raise InstallError("conflict")
        old = _record(archive.read(_RECEIPT))
        if old["version"] not in _RESTORABLE or set(old) != {"version", "sha256"}:
            raise InstallError("conflict")
        for asset, (data, _) in _assets(old["version"]).items():
            if archive.getinfo(asset.name).file_size != len(data) or archive.read(asset.name) != data:
                raise InstallError("checksum")
        with archive.open(_IMAGE) as src:
            _stage_stream(src, archive.getinfo(_IMAGE).file_size, staged, old["sha256"], progress, cancel)
        if _verify_source(staged) != old["sha256"]:
            raise InstallError("checksum")
        return old


def _check_launchers():
    bundle = Path(os.environ["NLMACRO_BUNDLE_DIR"]).resolve()
    if any(bundle != (run / "squashfs-root").resolve() for run in install_dir().glob(".run.*")):
        raise InstallError("busy")


@contextmanager
def _idle_session():
    # Use the runner's exact lock (including the non-systemd fallback).
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "mmacro-linux"
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or state) / "mmacro-linux"
    if not runtime.is_absolute() or ".." in runtime.parts or runtime.is_symlink():
        raise InstallError("conflict")
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(runtime / "instance.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise InstallError("busy") from exc
        _check_launchers()
        yield
    finally:
        os.close(fd)


def _restore(source, progress, cancel):
    progress("verify", 1)
    digest = _verify_source(source)
    root, entry = install_dir(), menu_entry()
    receipt, archive = root / _RECEIPT, root / _PREVIOUS
    if _state(source, digest) != "installed":
        raise InstallError("conflict")
    current = _record(receipt.read_bytes())
    if "previous_sha256" not in current:
        raise InstallError("no-rollback")
    _check_backup(archive, current["previous_sha256"])
    with (_idle_session(), tempfile.TemporaryDirectory(dir=root, prefix=".setup-") as work,
          tempfile.TemporaryDirectory(dir=entry.parent, prefix=".setup-") as menu):
        staged = Path(work) / _IMAGE
        try:
            old = _unpack(archive, staged, progress, cancel)
        except (zipfile.BadZipFile, NotImplementedError, EOFError) as exc:
            raise InstallError("checksum") from exc
        files = {installed_image(): staged}
        _stage_assets(files, work, menu, old)
        files[archive] = None
        _checkpoint(cancel)
        progress("install", 95)
        _safe_destination()
        _check_backup(archive, current["previous_sha256"])
        if _record(receipt.read_bytes()) != current or _state(None, digest) != "installed":
            raise InstallError("conflict")
        _check_launchers()
        _checkpoint(cancel)
        _publish(files, None, old["sha256"], target_version=old["version"])
        return old["version"]


def _install(source, progress, cancel):
    progress("verify", 1)
    digest = _verify_source(source)
    _checkpoint(cancel)
    state = _state(source, digest)
    if state == "installed":
        return
    root, entry = install_dir(), menu_entry()
    receipt, archive = root / _RECEIPT, root / _PREVIOUS
    old = _record(receipt.read_bytes()) if receipt.is_file() else {}
    if archive.exists() and "previous_sha256" not in old:
        raise InstallError("conflict")
    entry.parent.mkdir(parents=True, exist_ok=True)
    with (ExitStack() as locks, tempfile.TemporaryDirectory(dir=root, prefix=".setup-") as work,
          tempfile.TemporaryDirectory(dir=entry.parent, prefix=".setup-") as menu):
        files = {}
        image = installed_image()
        record = dict(version=VERSION, sha256=digest)
        if state == "update" and old.get("version") in _RESTORABLE:
            locks.enter_context(_idle_session())
            files[archive] = Path(work) / _PREVIOUS
            record["previous_sha256"] = _backup(files[archive], old, cancel)
        elif old.get("previous_sha256") and old["sha256"] == digest:
            record["previous_sha256"] = old["previous_sha256"]
        if state != "repair" or not image.exists() or not os.access(image, os.X_OK):
            staged = Path(work) / _IMAGE
            _stage_image(source, staged, digest, progress, cancel)
            files[image] = staged
        _stage_assets(files, work, menu, record)
        _checkpoint(cancel)
        if _state(source, digest) != state:
            raise InstallError("conflict")
        _checkpoint(cancel)
        progress("install", 95)
        if archive in files:
            _check_launchers()
            _check_backup(files[archive], record["previous_sha256"])
        _publish(files, source, digest)


def install(progress, cancel, *, rollback=False):
    """Shared by the GTK window, --install and --setup --install."""
    _checkpoint(cancel)
    if os.geteuid() == 0:
        raise InstallError("root")
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise InstallError("platform")
    try:
        source = source_image()
        if not source:
            raise InstallError("source")
        _safe_destination()
        root = install_dir()
        if rollback and not root.is_dir():
            raise InstallError("no-rollback")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise InstallError("busy") from exc
            if rollback:
                version = _restore(source, progress, cancel)
            else:
                _install(source, progress, cancel)
                version = VERSION
        finally:
            os.close(fd)
    except OSError as exc:
        raise InstallError("storage") from exc
    progress("install", 100)
    return version
