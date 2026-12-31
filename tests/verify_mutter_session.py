"""Optional GNOME compositor test. Run tests/verify_wm.sh tests/verify_mutter_session.py."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from verify_sway_session import check_pair
from wm_isolation import require_isolated_session


def check():
    from desktop_environment import backend_name, detect_desktop

    if (os.getenv("NLMACRO_WM_TEST") != "1" or not os.path.ismount("/tmp")
            or Path("/dev/uinput").exists() or not Path.home().name.startswith("nlm-mutter-")
            or Path(os.environ["XAUTHORITY"]).parent != Path.home()
            or not (Path.home() / os.environ["WAYLAND_DISPLAY"]).is_socket()):
        raise RuntimeError("Missing isolated Mutter session")
    assert detect_desktop() == "gnome" and backend_name() == "XWayland"
    check_pair("Mutter")


def main():
    require_isolated_session()
    with tempfile.TemporaryDirectory(prefix="nlm-mutter-") as home:
        prefix = Path(shutil.which("mutter")).resolve().parents[1]
        args = ["dbus-run-session", "--", "mutter", "--wayland", "--headless", "--virtual-monitor", "1600x900"]
        if prefix != Path("/usr"):
            plugin = next(prefix.glob("lib/mutter-*/plugins/libdefault.so"))
            args.append("--mutter-plugin=" + str(plugin))
            # The unpacked Mutter build searches its working tree when /usr/lib lacks the helper.
            frames = Path(home) / "src/frames/mutter-x11-frames"
            frames.parent.mkdir(parents=True)
            frames.symlink_to(prefix / "lib/mutter-x11-frames")
        env = dict(os.environ, XDG_RUNTIME_DIR=home, HOME=home, XDG_CURRENT_DESKTOP="GNOME",
                   XDG_SESSION_TYPE="wayland", GSETTINGS_BACKEND="memory", GIO_USE_VFS="local",
                   XDG_DATA_DIRS=f"{prefix}/share:/usr/share", LIBGL_ALWAYS_SOFTWARE="1")
        args += ["--", sys.executable, "-B", str(Path(__file__).resolve()), "--client"]
        result = subprocess.run(args, cwd=home, env=env, text=True, stderr=subprocess.PIPE, timeout=30)
        if result.returncode:
            print(result.stderr, file=sys.stderr)
            result.check_returncode()


if __name__ == "__main__":
    if sys.argv[1:] == ["--client"]:
        check()
    else:
        main()
