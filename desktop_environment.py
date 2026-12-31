"""Desktop identity is a label. Pick the input path from the display protocol."""
import os
import re

from runtime_paths import resource


DESKTOP_MODES = {
    "auto": "Авто",
    "x11": "X11",
    "xwayland": "XWayland",
    "gnome": "GNOME",
    "kde": "KDE Plasma",
    "xfce": "Xfce",
    "lxqt": "LXQt",
    "cinnamon": "Cinnamon",
    "cosmic": "COSMIC",
    "hyprland": "Hyprland",
    "mangowm": "MangoWM",
    "niri": "niri",
    "sway": "Sway",
    "labwc": "labwc",
    "mate": "MATE",
    "lxde": "LXDE",
    "budgie": "Budgie",
    "deepin": "Deepin",
    "pantheon": "Pantheon",
    "enlightenment": "Enlightenment",
    "unity": "Unity",
    "ukui": "UKUI",
    "trinity": "Trinity",
    "swayfx": "SwayFX",
    "wayfire": "Wayfire",
    "river": "river",
    "dwl": "dwl",
    "hikari": "hikari",
    "miracle": "Miracle-WM",
    "weston": "Weston",
    "gamescope": "Gamescope",
    "i3": "i3",
    "bspwm": "bspwm",
    "awesome": "awesome",
    "qtile": "Qtile",
    "xmonad": "XMonad",
    "dwm": "dwm",
    "openbox": "Openbox",
    "fluxbox": "Fluxbox",
    "icewm": "IceWM",
    "herbstluftwm": "herbstluftwm",
    "spectrwm": "spectrwm",
    "fvwm": "FVWM",
    "wmaker": "Window Maker",
    "jwm": "JWM",
    "pekwm": "pekwm",
}

_ALIASES = {
    "gnome": ("gnome-shell", "gnome-classic", "gnome-flashback", "ubuntu", "pop", "mutter", "zorin"),
    "kde": ("plasma", "plasmax11", "plasmawayland", "kde-plasma", "plasma6", "kwin"),
    "xfce": ("xfce4", "xfce4-session", "xfwm4", "xubuntu"),
    "lxqt": ("lubuntu", "startlxqt"),
    "cinnamon": ("x-cinnamon", "cinnamon2d", "cinnamon-session", "muffin"),
    "cosmic": ("cosmic-comp", "cosmic-session", "pop-cosmic"),
    "hyprland": ("hyprland-gd",),
    "mangowm": ("mango", "mango-wm"),
    "niri": ("niri-session",),
    "sway": ("sway-session",),
    "mate": ("mate-session", "marco"),
    "lxde": ("lxde-pi", "lxde-pi-labwc"),
    "budgie": ("budgie-desktop", "ubuntu-budgie"),
    "deepin": ("dde", "deepin-desktop"),
    "pantheon": ("elementary", "gala"),
    "trinity": ("tde",),
    "miracle": ("miracle-wm",),
    "i3": ("i3wm", "i3-with-shmlog", "i3-gaps"),
    "awesome": ("awesomewm",),
    "openbox": ("openbox-session",),
    "fvwm": ("fvwm3",),
    "wmaker": ("windowmaker",),
}
_NAMES = {re.sub(r"[-_ ]", "", name.casefold()): key
          for key, label in DESKTOP_MODES.items() if key != "auto"
          for name in (key, label, *_ALIASES.get(key, ()))}


def session_type(env=None):
    env = os.environ if env is None else env
    if env.get("NLMACRO_WINDOW_PID") or env.get("NLMACRO_WINDOW_CLIENT"):
        return "x11"
    declared = env.get("XDG_SESSION_TYPE", "").strip().casefold()
    if declared in ("wayland", "x11"):
        return declared
    if env.get("WAYLAND_DISPLAY") or env.get("WAYLAND_SOCKET"):
        return "wayland"
    return "x11" if env.get("DISPLAY") else "unknown"


def _identity(value):
    name = value.strip().casefold().rsplit("/", 1)[-1].removesuffix(".desktop")
    name = re.sub(r"[-_ ]", "", name)
    # Session launchers may combine a protocol with a wrapper, e.g. sway-uwsm.
    while name:
        if name in _NAMES:
            return _NAMES[name]
        stripped = re.sub(r"(wayland|x11|xorg|uwsm)$", "", name)
        if name == stripped:
            return None
        name = stripped


def detect_desktop(env=None):
    env = os.environ if env is None else env
    # Prefer the session's named desktop to inherited sockets from another login.
    for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION", "GDMSESSION"):
        for name in re.split("[:;]", env.get(key, "")):
            identity = _identity(name)
            if identity:
                return identity
    if session_type(env) != "x11":
        for key, identity in (("NIRI_SOCKET", "niri"), ("SWAYSOCK", "sway"),
                              ("HYPRLAND_INSTANCE_SIGNATURE", "hyprland"), ("WAYFIRE_SOCKET", "wayfire")):
            if env.get(key):
                return identity
    for key, identity in (("KDE_SESSION_VERSION", "kde"), ("GNOME_DESKTOP_SESSION_ID", "gnome"),
                          ("MATE_DESKTOP_SESSION_ID", "mate"), ("I3SOCK", "i3"), ("BSPWM_SOCKET", "bspwm")):
        if env.get(key):
            return identity
    if env.get("KDE_FULL_SESSION", "").casefold() == "true":
        return "kde"
    try:
        fallback = resource(".desktop-backend").read_text(encoding="utf-8").strip()
        if fallback in DESKTOP_MODES and fallback != "auto":
            return fallback
    except (OSError, UnicodeError):
        pass
    return "x11" if session_type(env) == "x11" else "xwayland"


def backend_name(env=None, *, mode="auto"):
    selected = detect_desktop(env) if mode == "auto" else mode
    if selected in ("x11", "xwayland"):
        return DESKTOP_MODES[selected]
    if session_type(env) == "x11":
        return "X11"
    return "Hyprland" if selected == "hyprland" else "XWayland"


def uses_xwayland(env=None, *, mode="auto"):
    """Legacy name for the shared Xlib backend, including native X11 sessions."""
    return backend_name(env, mode=mode) != "Hyprland"


def uses_uinput(backend):
    """Keep the original Wayland input when enabled. X clients can also use XTEST alone."""
    return backend == "Hyprland" or (backend == "XWayland" and os.access("/dev/uinput", os.W_OK))


def background_server(env=None):
    return "Xephyr" if session_type(env) == "x11" else "Xwayland"
