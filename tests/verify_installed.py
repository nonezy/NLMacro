"""Verify an installed AppImage with two simultaneous processes, no game input and no Discord."""
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def verify(image):
    with TemporaryDirectory(prefix="nlm-pkg-") as work:
        root = Path(work)
        data, tmp = root / "Data folder", root / "temp"
        tmp.mkdir()
        env = dict(os.environ, HOME=work, XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(root / "config"),
                   XDG_STATE_HOME=str(root / "state"), XDG_CACHE_HOME=str(root / "cache"),
                   XDG_RUNTIME_DIR=str(root / "rt"), TMPDIR=str(tmp), NLMACRO_LANG="en")
        for key in ("APPIMAGE", "APPDIR", "NLMACRO_BUNDLE_DIR", "APPIMAGE_EXTRACT_AND_RUN"):
            env.pop(key, None)
        control = root / "rt/mmacro-linux/control.sock"
        control.parent.mkdir(mode=0o700, parents=True)

        def call(*args, expected=0):
            result = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, timeout=40)
            assert result.returncode == expected, (result.returncode, result.stderr[-500:])
            return result.stdout

        call(image, "--appimage-extract-and-run", "--install")
        # NL Setup uses a dedicated launcher and menu entry for each beta.
        # Keep the older packaging check usable for the original beta as well.
        entry_path = data / "applications/nlmacro-016-beta2.desktop"
        if entry_path.is_file():
            folder = data / "nlmacro-016-beta2"
            launcher = folder / "nlmacro"
        else:
            entry_path = data / "applications/nlmacro-beta.desktop"
            folder = data / "nlmacro-beta"
            launcher = folder / "nlmacro-beta"
        entry = entry_path.read_text()
        assert f'Exec="{launcher}" gui\n' in entry
        assert os.access(launcher, os.X_OK)
        # The AppImage runtime owns its extraction directory and lock after
        # --install. Check the installed launcher against its own empty TMPDIR.
        launcher_tmp = root / "launcher-temp"
        launcher_tmp.mkdir()
        env["TMPDIR"] = str(launcher_tmp)
        assert call(launcher, "--version").startswith("NLMacro ")
        call(launcher, "invalid", expected=2)
        assert not list(folder.glob(".run.*"))
        untouched = folder / ".run.not-ours"
        untouched.mkdir()
        log = root / "sample.log"
        log.write_text('[BloxstrapRPC] {"command":"SetRichPresence","data":{"largeImage":{"hoverText":"Windy"}}}\n')
        session = subprocess.Popen([launcher, "run", "--no-items", "--no-fishing", "--log-file", log], cwd=root,
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            limit = time.monotonic() + 30
            while not control.exists() and session.poll() is None and time.monotonic() < limit:
                time.sleep(0.05)
            assert control.exists(), session.poll()
            active = set(folder.glob(".run.*")) - {untouched}
            assert len(active) == 1
            assert "Biome RPC 1" in call(launcher, "diagnostics", "--log-file", log)
            assert session.poll() is None and set(folder.glob(".run.*")) == active | {untouched}
            call(launcher, "stop")
            output, error = session.communicate(timeout=20)
            assert session.returncode == 0 and b"WINDY" in output, (output, error)
            assert not control.exists()
            assert set(folder.glob(".run.*")) == {untouched}
            assert not list(launcher_tmp.iterdir()), list(launcher_tmp.iterdir())
        finally:
            if session.poll() is None:
                os.killpg(session.pid, signal.SIGTERM)
                session.wait(timeout=10)
        print("Installed launcher passed version, failure cleanup, concurrent report, Stop and private cleanup.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(strict=True))
