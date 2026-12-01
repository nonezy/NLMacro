"""Detect the compositor without depending on a desktop launcher's environment."""
import os
from runtime_paths import resource


DESKTOP_MODES = {
    "auto": "Авто",
    "hyprland": "Hyprland",
    "kde": "KDE Plasma",
    "labwc": "labwc",
}


def detect_desktop(env=None):
    env = os.environ if env is None else env
    names = {
        name.casefold()
        for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION")
        for name in env.get(key, "").replace(";", ":").split(":")
    }
    if "labwc" in names:
        return "labwc"
    if names.intersection({"kde", "plasma", "plasmawayland"}):
        return "kde"
    if names.intersection({"hyprland", "hyprland-gd"}) or env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if env.get("KDE_FULL_SESSION", "").casefold() == "true" or env.get("KDE_SESSION_VERSION"):
        return "kde"
    path = resource(".desktop-backend")
    try:
        fallback = path.read_text(encoding="utf-8").strip()
        if fallback in ("kde", "labwc"):
            return fallback
    except OSError:
        pass
    return "hyprland"


def uses_xwayland(env=None, *, mode="auto"):
    selected = detect_desktop(env) if mode == "auto" else mode
    return selected in ("kde", "labwc")
