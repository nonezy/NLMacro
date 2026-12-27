"""Entrypoint for the packaged NLMacro application."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

bundle = Path(os.environ["NLMACRO_BUNDLE_DIR"])
sys.path.insert(0, str(bundle / "usr/lib/nlmacro"))

import desktop_config
from desktop_environment import uses_xwayland
from install_desktop import register
from localization import language
from runtime_paths import install_dir, resource


def message(english, russian):
    return english if language() == "en" else russian


def doctor():
    import cv2
    import diagnostics
    import evdev
    import numpy
    import ocr
    import PIL
    import tkinter
    import Xlib

    tkinter.Tcl()
    ocr.reader()
    print(message("Bundled Python, Tk, OpenCV, input and OCR: OK",
                  "Встроенные Python, Tk, OpenCV, ввод и OCR: OK"))
    mode = desktop_config.load()["desktop_mode"]
    required = ("flatpak",) if uses_xwayland(mode=mode) else ("flatpak", "hyprctl", "grim")
    missing = [command for command in required if shutil.which(command) is None]
    writable = os.access("/dev/uinput", os.W_OK)
    print(message("Required host tools: ", "Системные утилиты: ") + (", ".join(missing) or "OK"))
    print("/dev/uinput: " + ("OK" if writable else message("write access unavailable", "нет прав на запись")))
    clients = []
    if "flatpak" not in missing:
        try:
            apps = subprocess.run(["flatpak", "list", "--app", "--columns=application"],
                                  capture_output=True, check=True, text=True, timeout=5).stdout.splitlines()
            clients = [name for app, name in (("org.vinegarhq.Sober", "Sober"),
                                            ("io.github.CoderDayton.nightcap", "Nightcap")) if app in apps]
        except (OSError, subprocess.SubprocessError):
            pass
    print(message("Roblox client: ", "Клиент Roblox: ")
          + (", ".join(clients) or message("install Nightcap or Sober", "установи Nightcap или Sober")))
    proxy_missing = [name for name in ("ip", "mount", "nsenter") if shutil.which(name) is None]
    if not os.access("/dev/net/tun", os.R_OK | os.W_OK):
        proxy_missing.append("/dev/net/tun")
    print(message("Optional SOCKS5 tools: ", "Дополнительно для SOCKS5: ") + (", ".join(proxy_missing) or "OK"))
    print(diagnostics.report())
    return int(bool(missing or not writable or not clients))


def copy_atomic(source, destination, mode):
    if source.resolve() == destination.resolve():
        return
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        shutil.copyfile(source, temporary)
        temporary.chmod(mode)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def install():
    image = os.environ.get("APPIMAGE")
    if not image or not Path(image).is_file():
        print(message("Run the original AppImage to install it.",
                      "Для установки запусти исходный файл AppImage."), file=sys.stderr)
        return 1
    destination = install_dir()
    destination.mkdir(parents=True, exist_ok=True)
    launcher = destination / "nlmacro"
    icon = destination / "nlmacro.png"
    copy_atomic(resource("mmacro.png"), icon, 0o644)
    copy_atomic(Path(image), destination / "NLMacro-x86_64.AppImage", 0o755)
    copy_atomic(resource("nlmacro"), launcher, 0o755)
    register(launcher, icon)
    return 0


def main():
    args = sys.argv[1:]
    if args == ["--ui-controller"]:
        from ui_controller import main as controller
        return controller()
    if args == ["--doctor"]:
        return doctor()
    if args == ["--install"]:
        return install()
    if not args or args == ["gui"]:
        from desktop_ui import main as gui
        return gui()
    if args[0] == "nightcap":
        from nightcap_launch import main as nightcap
        return nightcap(args[1:])
    if args[0] == "sober":
        from sober_launch import main as sober
        sys.argv.pop(1)
        return sober()
    from app import main as cli
    return cli()


raise SystemExit(main())
