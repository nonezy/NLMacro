"""Verify offline installation and repair from a single Beta 6 or 0.2.2 AppImage.

Run with python tests/verify_setup_bundle.py /path/to/NLMacro.AppImage.
Optionally supply an earlier compatible AppImage to verify an in-place update.
Bubblewrap exposes only a temporary profile, system tools and the test image.
"""
from configparser import ConfigParser
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


SOURCE = Path("/media/NL Setup/NLMacro Beta 6.AppImage")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def fake_tools(directory):
    directory.mkdir()
    probe = directory / "probe"
    probe.write_text("""#!/bin/sh
case "${0##*/} $1" in
    "flatpak list") echo "io.github.CoderDayton.nightcap 0.7.2" ;;
    "pacman -Q"|"pacman -Qm") echo "nightcap 0.7.2-1" ;;
    *) echo "${0##*/} $*" >>"$HOME/unexpected-call"; exit 91 ;;
esac
""")
    probe.chmod(0o700)
    for program in ("pacman", "flatpak", "nightcap", "mocktail", "sober", "xdg-open", "curl", "wget"):
        (directory / program).symlink_to(probe)


def check(image, previous=None):
    VERSION = image.name.removeprefix("NLMacro-").removesuffix("-x86_64.AppImage")
    assert VERSION in ("0.1.6-beta-6", "0.2.2")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise SystemExit("Install bubblewrap to run the isolated setup test.")
    image = image.resolve(strict=True)
    expected = digest(image)
    with tempfile.TemporaryDirectory(prefix="nlm-setup-") as directory:
        root = Path(directory)
        home = root / "Home for tests"
        data = home / "Local data" / "Test profile"
        config = home / "Настройки"
        menu = data / "applications"
        base = data / "nlmacro-016-beta2"
        installed = base / "NLMacro-x86_64.AppImage"
        launcher = base / "nlmacro"
        entry = menu / "nlmacro-016-beta2.desktop"
        (root / "rt").mkdir(mode=0o700)
        fake_tools(root / "bin")
        # No inherited display, D-Bus address, client credentials or proxy settings.
        env = dict(PATH=f"{root}/bin:/usr/bin", LANG="C.UTF-8", HOME=str(home), TMPDIR=str(root),
                   XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(config), XDG_RUNTIME_DIR=str(root / "rt"),
                   XDG_STATE_HOME=str(home / "state"), XDG_CACHE_HOME=str(home / "cache"),
                   XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="GNOME")
        sandbox = [bwrap, "--unshare-all", "--die-with-parent", "--new-session",
                   "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc",
                   "--ro-bind", "/bin", "/bin", "--ro-bind", "/lib", "/lib", "--ro-bind", "/lib64", "/lib64",
                   "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run",
                   "--bind", root, root]
        preserved = {
            data / "nlmacro/NLMacro-x86_64.AppImage": b"stable",
            data / "nlmacro-016-beta1/NLMacro-x86_64.AppImage": b"beta one",
            menu / "mmacro-linux.desktop": b"Name=NLMacro Stable\n",
            menu / "nlmacro-016-beta1.desktop": b"Name=NLMacro Beta 1\n",
            config / "mmacro-linux/desktop-016-beta2.json": b'{"language":"en","desktop_mode":"gnome","vip":true,"launch_client":"Sober"}\n',
            config / "mmacro-linux/calibration-016-beta2.json": b'{"play":[["nightcap",1808,1018,605,325]]}\n',
            home / "state/mmacro-linux/stats-016-beta2.sqlite3": b"untouched database fixture",
            home / "state/mmacro-linux/grail-016-beta2-example.json": b"untouched effect fixture",
            config / "mmacro-linux/scenarios-016-beta2.json": b'{"version":2,"recipes":{}}\n',
            config / "mmacro-linux/profiles-016-beta2.json": b'{"quiet":{"fishing":false}}\n',
        }
        for path, contents in preserved.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)

        def run(program, *args, original=image, checksum=None, reject=None):
            command = [*sandbox, "--chdir", root]
            if program == SOURCE:
                # Let the real AppImage runtime provide APPIMAGE and APPDIR to AppRun.
                command.extend(["--ro-bind", original, SOURCE])
                if checksum is not None:
                    command.extend(["--ro-bind", checksum, str(SOURCE) + ".sha256"])
                # Direct opening of Beta 6 must work even without /dev/fuse.
                if original != image or checksum is not None:
                    args = ("--appimage-extract-and-run", *args)
            proc = subprocess.run([*command, "--", program, *args], cwd=root, env=env,
                                  text=True, capture_output=True, timeout=60)
            unexpected = home / "unexpected-call"
            assert not unexpected.exists(), unexpected.read_text()
            if reject is not None:
                assert proc.returncode == 1 and f"NL Setup: {reject}" in proc.stderr, proc
            else:
                assert proc.returncode == 0, (args, proc.returncode, proc.stderr[-1000:])
            for path, contents in preserved.items():
                assert path.read_bytes() == contents, path
            return proc.stdout

        def status(program, state):
            report = json.loads(run(program, "--setup", "--check"))
            assert report["version"] == VERSION and report["installation"] == state, report
            desktop = report["desktop"]
            assert desktop["backend"] == "X11" and "DISPLAY" in desktop["missing"], report
            assert not desktop["supported"] and not report["input"]["supported"], report
            assert report["input"]["name"] == "XTEST", report
            clients = {(c["name"], c["source"], c["version"]) for c in report["clients"]}
            assert ("Nightcap", "flatpak", "0.7.2") in clients, clients
            assert ("Nightcap", "foreign", "0.7.2-1") in clients, clients

        def verify_files():
            for path in (installed, launcher):
                assert path.is_file() and not path.is_symlink() and os.access(path, os.X_OK), path
            assert digest(installed) == expected
            receipt = json.loads((base / "installation.json").read_text())
            assert receipt["version"] == VERSION and receipt["sha256"] == expected.hex(), receipt
            shortcut = ConfigParser(interpolation=None)
            shortcut.read_string(entry.read_text(encoding="utf-8"))
            fields = shortcut["Desktop Entry"]
            assert fields["Name"] == f"NLMacro {VERSION}", fields
            assert shlex.split(fields["Exec"]) == [str(launcher), "gui"], fields
            assert Path(fields["Icon"]) == base / "nlmacro.png" and Path(fields["Icon"]).is_file()
            assert "Setup" in fields["Actions"].split(";")
            action = shortcut["Desktop Action Setup"]
            assert action["Name"] == "NL Setup"
            assert shlex.split(action["Exec"]) == [str(launcher), "--setup"]
            assert fields["StartupWMClass"] == ("io.nlmacro.NLMacro020" if VERSION == "0.2.2" else "io.nlmacro.Beta016v6")
            assert not list(data.glob("nlmacro-016-beta[345]"))
            assert not list(config.glob("mmacro-linux/*016-beta[345]*"))
            assert set(menu.glob("*.desktop")) == {entry, *(p for p in preserved if p.parent == menu)}
            if shutil.which("desktop-file-validate"):
                run("desktop-file-validate", entry)

        status(SOURCE, "absent")
        assert not installed.exists() and not entry.exists()
        bad = root / "bad.sha256"
        bad.write_text("0" * 64 + "  " + SOURCE.name + "\n")
        run(SOURCE, "--install", checksum=bad, reject="checksum")
        assert not installed.exists() and not entry.exists()
        entry.symlink_to(menu / "mmacro-linux.desktop")
        run(SOURCE, "--install", reject="conflict")
        assert entry.is_symlink() and not installed.exists()
        entry.unlink()
        base.mkdir(exist_ok=True, parents=True)
        installed.write_bytes(b"unmanaged application")
        run(SOURCE, "--install", reject="conflict")
        assert installed.read_bytes() == b"unmanaged application"
        installed.unlink()

        if previous is not None:
            previous = previous.resolve(strict=True)
            run(SOURCE, "--install", original=previous)
            assert digest(installed) == digest(previous) != expected
            old_version = json.loads((base / "installation.json").read_text())["version"]
            assert old_version in ("0.1.6-beta-2", "0.1.6-beta-3", "0.1.6-beta-4",
                                   "0.1.6-beta-5", "0.1.6-beta-6", "0.2.0", "0.2.1", VERSION)
            assert old_version in entry.read_text()
            assert old_version in run(launcher, "--version")
            status(SOURCE, "update")
            run(SOURCE, "--install", checksum=bad, reject="checksum")
            assert digest(installed) == digest(previous)
            assert old_version in entry.read_text()
            print(f"{old_version} preserved after rejected checksum, in-place update offered")

        run(SOURCE, "--install")
        verify_files()
        status(SOURCE, "installed")

        # The original AppImage is no longer mounted for the installed launcher.
        assert VERSION in run(launcher, "--version")
        status(launcher, "installed")
        entry.unlink()
        status(launcher, "repair")
        run(launcher, "--setup", "--install")
        status(launcher, "installed")
        verify_files()
        assert not list(base.glob(".run.*"))
        assert not list(base.glob(".setup-*")) and not list(menu.glob(".setup-*"))
        if previous and old_version in ("0.1.6-beta-5", "0.1.6-beta-6", "0.2.0", "0.2.1"):
            assert (base / "previous.zip").stat().st_mode & 0o777 == 0o600
            run(launcher, "--setup", "--rollback")
            assert digest(installed) == digest(previous)
            assert old_version in run(launcher, "--version")
            assert old_version in entry.read_text() and not (base / "previous.zip").exists()
            if old_version in ("0.2.0", "0.2.1"):
                assert "StartupWMClass=io.nlmacro.NLMacro020\n" in entry.read_text()
                assert json.loads(run(launcher, "--setup", "--check"))["installation"] == "installed"
            run(SOURCE, "--install")
            verify_files()
            print(f"{VERSION} → {old_version} → {VERSION} verified with preserved settings, library and history")
        elif not previous:
            run(launcher, "--setup", "--rollback", reject="no-rollback")
            verify_files()
        operation = "update" if previous else "install"
        print(f"{VERSION} · offline {operation}, integrity checks, menu, repair and preserved profiles OK")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("usage: python tests/verify_setup_bundle.py APPIMAGE [PREVIOUS_APPIMAGE]")
    check(*map(Path, sys.argv[1:]))
