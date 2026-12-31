"""Refuse to start a compositor on the user's actual display or X socket directory."""
import os
from pathlib import Path


def require_isolated_session():
    if (os.environ.get("NLMACRO_WM_TEST") != "1" or os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")
            or not os.path.ismount("/tmp") or Path("/dev/uinput").exists()
            or any(Path("/tmp/.X11-unix").iterdir())):
        raise SystemExit("Run via tests/verify_wm.sh in a private display namespace.")
