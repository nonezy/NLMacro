"""Run tests/verify_wm.sh tests/verify_wlroots_session.py with labwc and Xwayland."""
from contextlib import contextmanager
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile
from unittest.mock import patch

from wm_isolation import require_isolated_session
from verify_sway_session import check_pair, wait_for


@contextmanager
def compositor(wm):
    require_isolated_session()
    with tempfile.TemporaryDirectory(prefix="nlm-wlroots-") as home:
        root = Path(home)
        (root / ".Xauthority").touch(mode=0o600)
        if wm == "labwc":
            config = root / "rc.xml"
            config.write_text("<labwc_config/>")
        else:
            config = root / "config.conf"
            config.write_text("animations=0\nblur=0\nshadows=0\n")
        report = root / "report"
        report.write_text('#!/bin/sh\nprintenv DISPLAY WAYLAND_DISPLAY > "$HOME/session"\n')
        report.chmod(0o700)
        session = root / "session"
        env = dict(os.environ, HOME=home, XDG_RUNTIME_DIR=home, XDG_SESSION_TYPE="wayland",
                   XDG_CURRENT_DESKTOP=f"{wm}:wlroots", WLR_BACKENDS="headless",
                   WLR_LIBINPUT_NO_DEVICES="1")
        if wm == "labwc":
            env["WLR_RENDERER"] = "pixman"
        with subprocess.Popen([wm, "-c", str(config), "-s", str(report)], cwd=home, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
            try:
                wait_for(lambda: session.is_file() and len(session.read_text().splitlines()) == 2,
                         f"Headless {wm} did not report both displays")
                x11, wayland = session.read_text().splitlines()
                if (proc.poll() is not None or not re.fullmatch(r":[0-9]+", x11)
                        or not Path("/tmp/.X11-unix", "X" + x11[1:]).is_socket()
                        or not re.fullmatch(r"wayland-[0-9]+", wayland)
                        or not (root / wayland).is_socket()):
                    raise RuntimeError(f"Could not verify an isolated {wm} session")
                env.update(DISPLAY=x11, WAYLAND_DISPLAY=wayland)
                with patch.dict(os.environ, env, clear=True):
                    yield
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mango", action="store_true", help="use MangoWM with an isolated render node")
    wm = "mango" if parser.parse_args().mango else "labwc"
    with compositor(wm):
        from desktop_environment import backend_name, detect_desktop

        assert detect_desktop() == ("mangowm" if wm == "mango" else "labwc") and backend_name() == "XWayland"
        check_pair(wm)
        if wm == "labwc":
            with patch.dict(os.environ, XDG_CURRENT_DESKTOP="LXQt:labwc"):
                assert detect_desktop() == "lxqt"
                check_pair("LXQt profile on labwc")
