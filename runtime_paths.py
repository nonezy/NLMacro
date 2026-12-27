"""Resolve the launcher and external resources in source and AppImage builds."""
import os
from pathlib import Path

VERSION = "0.1.5-hotfix"
SOURCE_DIR = Path(__file__).parent
BUNDLE_DIR = os.environ.get("NLMACRO_BUNDLE_DIR")


def resource(name):
    root = Path(BUNDLE_DIR) / "usr/share/nlmacro" if BUNDLE_DIR else SOURCE_DIR
    return root / name


def install_dir():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nlmacro"


def launcher_path():
    if BUNDLE_DIR:
        image = os.environ.get("APPIMAGE")
        installed = install_dir() / "nlmacro"
        if image and Path(image) == installed.with_name("NLMacro-x86_64.AppImage") and installed.is_file():
            return installed
        return Path(image) if image else Path(BUNDLE_DIR) / "AppRun"
    return SOURCE_DIR / "mmacro"


def launcher_options():
    image = os.environ.get("APPIMAGE")
    return ("--appimage-extract-and-run",) if BUNDLE_DIR and image and launcher_path() == Path(image) else ()


def launcher_command(*args):
    if BUNDLE_DIR and args and args[0] in ("run", "diagnostics", "--fit-background"):
        # The GUI keeps this bundle alive until the session exits. AppRun execs
        # Python, so Stop signals the runner directly instead of a second runtime.
        return [str(Path(BUNDLE_DIR) / "AppRun"), *args]
    return [str(launcher_path()), *launcher_options(), *args]
