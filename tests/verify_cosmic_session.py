"""Run tests/verify_wm.sh tests/verify_cosmic_session.py with cosmic-comp and Sway.

Use a nested Wayland window on headless Sway and a temporary session bus.
The COSMIC process exits when its test client observes that the marker is gone.
"""
import os
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

from wm_isolation import require_isolated_session
from verify_sway_session import check_pair, sway, wait_for


def main():
    require_isolated_session()
    with sway():
        from desktop_environment import backend_name, detect_desktop

        home = Path.home()
        marker = home / "cosmic-session"
        env = dict(os.environ, XDG_CURRENT_DESKTOP="COSMIC", WINIT_UNIX_BACKEND="wayland",
                   LIBGL_ALWAYS_SOFTWARE="1")
        env.pop("SWAYSOCK", None)
        env.pop("DISPLAY", None)
        command = ["dbus-run-session", "--", "cosmic-comp", "sh", "-c",
                   'printenv DISPLAY WAYLAND_DISPLAY > "$HOME/cosmic-session"; '
                   'while test -f "$HOME/cosmic-session"; do sleep 0.1; done']
        with subprocess.Popen(command, cwd=home, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
            try:
                wait_for(lambda: proc.poll() is not None or marker.exists() and len(marker.read_text().splitlines()) == 2,
                         "COSMIC did not supply the display variables")
                if proc.poll() is not None:
                    raise RuntimeError("COSMIC exited before starting the nested session")
                display, wayland = marker.read_text().splitlines()
                if (not re.fullmatch(r":[0-9]+", display) or display == os.environ["DISPLAY"]
                        or not re.fullmatch(r"wayland-[0-9]+", wayland) or wayland == os.environ["WAYLAND_DISPLAY"]
                        or not (home / wayland).is_socket()):
                    raise RuntimeError("Could not verify the nested COSMIC display")
                env.update(DISPLAY=display, WAYLAND_DISPLAY=wayland)
                with patch.dict(os.environ, env, clear=True):
                    assert detect_desktop() == "cosmic" and backend_name() == "XWayland"
                    check_pair("COSMIC")
            finally:
                marker.unlink(missing_ok=True)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    main()
