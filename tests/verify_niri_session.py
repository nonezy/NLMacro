"""Run tests/verify_wm.sh tests/verify_niri_session.py with niri and xwayland-satellite.

The nested niri session runs in a window inside headless Sway. Its on-demand
X11 server and the launcher's private Xwayland display must have separate focus.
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
        config = home / "config.kdl"
        config.write_text('hotkey-overlay { skip-at-startup; }\nanimations { off; }\n')
        output = home / "niri-session"
        env = dict(os.environ, XDG_CURRENT_DESKTOP="niri", WINIT_UNIX_BACKEND="wayland")
        env.pop("SWAYSOCK", None)
        env.pop("DISPLAY", None)
        args = ["niri", "-c", str(config), "--", "sh", "-c",
                'printenv DISPLAY WAYLAND_DISPLAY NIRI_SOCKET > "$HOME/niri-session"']
        with subprocess.Popen(args, cwd=home, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
            try:
                wait_for(lambda: proc.poll() is not None or output.exists() and len(output.read_text().splitlines()) == 3,
                         "niri did not supply display variables. Check xwayland-satellite.")
                if proc.poll() is not None:
                    raise RuntimeError("niri exited before starting the nested session")
                display, wayland, socket = output.read_text().splitlines()
                if (not re.fullmatch(r":[0-9]+", display) or display == os.environ["DISPLAY"]
                        or not re.fullmatch(r"wayland-[0-9]+", wayland) or wayland == os.environ["WAYLAND_DISPLAY"]
                        or not (home / wayland).is_socket() or Path(socket).parent != home or not Path(socket).is_socket()):
                    raise RuntimeError("Could not verify niri's nested display")
                env.update(DISPLAY=display, WAYLAND_DISPLAY=wayland, NIRI_SOCKET=socket)
                with patch.dict(os.environ, env, clear=True):
                    assert detect_desktop() == "niri" and backend_name() == "XWayland"
                    check_pair("niri")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()


if __name__ == "__main__":
    main()
