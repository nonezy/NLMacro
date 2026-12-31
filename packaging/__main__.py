"""Entrypoint for the packaged NLMacro application."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

bundle = Path(os.environ["NLMACRO_BUNDLE_DIR"])
sys.path.insert(0, str(bundle / "usr/lib/nlmacro"))

import desktop_config
from desktop_environment import backend_name, uses_uinput
from localization import language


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
    import Xlib.display

    tkinter.Tcl()
    ocr.reader()
    print(message("Bundled Python, Tk, OpenCV, input and OCR: OK",
                  "Встроенные Python, Tk, OpenCV, ввод и OCR: OK"))
    mode = desktop_config.load()["desktop_mode"]
    backend = backend_name(mode=mode)
    required = ("hyprctl", "grim") if backend == "Hyprland" else ()
    missing = [command for command in required if shutil.which(command) is None]
    print(message("Required host tools: ", "Системные утилиты: ") + (", ".join(missing) or "OK"))
    valid = not missing
    if uses_uinput(backend):
        writable = os.access("/dev/uinput", os.W_OK)
        print("/dev/uinput: " + ("OK" if writable else message("write access unavailable", "нет прав на запись")))
        valid = valid and writable
    if backend != "Hyprland":
        try:
            from contextlib import closing
            with closing(Xlib.display.Display()) as connection:
                xtest = connection.has_extension("XTEST")
        except Exception:
            xtest = False
        print(backend + " · XTEST: " + ("OK" if xtest else message("unavailable", "недоступно")))
        valid = valid and xtest
    import biome

    clients = []
    if shutil.which("flatpak"):
        try:
            apps = subprocess.run(["flatpak", "list", "--app", "--columns=application"],
                                  capture_output=True, check=True, text=True, timeout=5).stdout.splitlines()
            if "io.github.CoderDayton.nightcap" in apps:
                clients.append("Nightcap")
        except (OSError, subprocess.SubprocessError):
            pass
    if shutil.which("nightcap") or shutil.which("mocktail"):
        clients.append("Nightcap (native)")
    elif biome.NATIVE_WRAPPER.is_file() or any(
        path.is_dir() for path in biome.player_sources("nightcap")
        if path != biome.PLAYER_LOG_SOURCES["nightcap"]
    ):
        clients.append(message("Nightcap (native log path)", "Nightcap (путь к нативным логам)"))
    print(message("Roblox client: ", "Клиент Roblox: ")
          + (", ".join(clients) or message("not detected automatically", "не обнаружен автоматически")))
    proxy_missing = [name for name in ("ip", "mount", "nsenter") if shutil.which(name) is None]
    if not os.access("/dev/net/tun", os.R_OK | os.W_OK):
        proxy_missing.append("/dev/net/tun")
    print(message("Optional SOCKS5 tools: ", "Дополнительно для SOCKS5: ") + (", ".join(proxy_missing) or "OK"))
    print(diagnostics.report())
    return int(not valid)


def main():
    args = sys.argv[1:]
    if args == ["--ui-controller"]:
        from ui_controller import main as controller
        return controller()
    if args == ["--doctor"]:
        return doctor()
    if args == ["--install"] or args[:1] == ["--setup"]:
        from installer.__main__ import main as setup
        return setup(args if args == ["--install"] else args[1:])
    if not args or args == ["gui"]:
        from desktop_ui import main as gui
        return gui()
    if args[0] == "nightcap":
        from nightcap_launch import main as nightcap
        return nightcap(args[1:])
    from app import main as cli
    return cli()


raise SystemExit(main())
