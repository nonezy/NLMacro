"""Read-only checks for the same display and client paths as the NLMacro runner."""
import os
import platform
import shutil
import subprocess
import sys

import desktop_config
import desktop_environment as de

from . import release
from .clients import discover_clients, launchable


# GTK's Python need not have python-xlib. Isolate Xlib from GTK and bound the
# wait for a stale DISPLAY. Query the extension without injecting any events.
_X11_PROBE = """
import ctypes as c
x = c.CDLL("libX11.so.6")
x.XOpenDisplay.restype = c.c_void_p
display = c.c_void_p(x.XOpenDisplay(None))
if not display:
    raise SystemExit(2)
opcode, event, error = c.c_int(), c.c_int(), c.c_int()
xtest = x.XQueryExtension(display, b"XTEST", c.byref(opcode), c.byref(event), c.byref(error))
x.XCloseDisplay(display)
raise SystemExit(0 if xtest else 3)
"""


def _x11():
    """Return display accessibility and XTEST availability separately."""
    if not os.getenv("DISPLAY"):
        return False, False
    try:
        result = subprocess.run([sys.executable, "-I", "-S", "-c", _X11_PROBE],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False, False
    return result.returncode in (0, 3), result.returncode == 0


def desktop():
    detected = de.detect_desktop()
    backend = de.backend_name(mode=desktop_config.load()["desktop_mode"])
    tools = ("hyprctl", "grim") if backend == "Hyprland" else ()
    missing = [tool for tool in tools if not shutil.which(tool)]
    display, xtest = _x11()
    # The hidden Tk controller needs X11 even with native Hyprland input.
    if not display:
        missing.append("DISPLAY")
    elif backend != "Hyprland" and not xtest:
        missing.append("XTEST")
    return dict(name=de.DESKTOP_MODES[detected], session=de.session_type(),
                backend=backend, missing=missing, supported=not missing, xtest=xtest)


def check():
    system, arch = platform.system(), platform.machine()
    clients = discover_clients()
    info = desktop()
    backend = info["backend"]
    uinput = os.access("/dev/uinput", os.W_OK)
    use_device = de.uses_uinput(backend)
    # XWayland always uses XTEST for pointer positioning. If /dev/uinput is
    # unavailable, XTEST also handles keyboard and mouse button events.
    input_ok = (not use_device or uinput) and (backend == "Hyprland" or info["xtest"])
    return dict(
        system=system, arch=arch, supported=system == "Linux" and arch == "x86_64",
        root=os.geteuid() == 0, desktop=info, clients=clients, launchable=launchable(clients),
        uinput=uinput, input=dict(name="/dev/uinput" if use_device else "XTEST", supported=input_ok),
        installation=release.installation_state(), alongside=release.alongside(),
    )
