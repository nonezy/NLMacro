"""Launch Sober on the private server selected in NLMacro."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import desktop_config
from desktop_environment import uses_xwayland
import private_server
import sober_proxy
from localization import tr
from runtime_paths import launcher_options, launcher_path

SOBER = "org.vinegarhq.Sober"
SOBER_DESKTOP = f"{SOBER}.desktop"
HANDLER = "mmacro-sober-link.desktop"
SCHEMES = ("x-scheme-handler/roblox", "x-scheme-handler/roblox-player")
GRAPHICAL_KEYS = {
    "DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_TYPE", "XDG_SESSION_DESKTOP", "XDG_SESSION_ID", "DESKTOP_SESSION",
    "KDE_SESSION_VERSION", "KDE_FULL_SESSION", "HYPRLAND_INSTANCE_SIGNATURE",
}


def install_handler():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    applications = data / "applications"
    path = applications / SOBER_DESKTOP
    marker = "X-MMacro-Sober-Handler=true"
    if path.exists() and marker not in path.read_text(encoding="utf-8"):
        raise ValueError(tr("Найден пользовательский ярлык Sober. Сохрани его под другим именем перед настройкой."))
    launcher = str(launcher_path().resolve())
    # Escape the desktop entry's quoted Exec argument, then its value.
    launcher = "".join("\\" + char if char in '\\"$`' else char for char in launcher)
    launcher = launcher.replace("\\", "\\\\").replace("%", "%%")
    command = " ".join((f'"{launcher}"', *launcher_options(), "sober"))
    for scheme in SCHEMES:
        output = subprocess.run(
            ["gio", "mime", scheme], capture_output=True, text=True, check=True, timeout=4,
            env={**os.environ, "LC_ALL": "C"},
        ).stdout
        previous = output.partition("\n")[0].rpartition(": ")[2]
        if previous not in ("", SOBER_DESKTOP, HANDLER):
            raise ValueError(tr("В браузере настроен другой обработчик Roblox. Выбери NLMacro Sober Link Handler."))
    applications.mkdir(parents=True, exist_ok=True)
    entry = (f"Exec={command} --browser-uri %u\n"
             f'MimeType={";".join(SCHEMES)};\n')
    # Browsers can remember the original Sober desktop ID. Keep both IDs working.
    path.write_text(
        "[Desktop Entry]\nType=Application\nName=Sober\nGenericName=Roblox Player\n"
        f"Icon={SOBER}\nCategories=Game;\nTerminal=false\nActions=open-settings;\n{marker}\n"
        + entry + f"\n[Desktop Action open-settings]\nName=Settings\nExec={command} --settings\n",
        encoding="utf-8",
    )
    (applications / HANDLER).write_text(
        "[Desktop Entry]\nType=Application\nName=NLMacro Sober Link Handler\nNoDisplay=true\n" + entry,
        encoding="utf-8",
    )
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(applications)], check=True, timeout=4)
    for scheme in SCHEMES:
        subprocess.run(["gio", "mime", scheme, SOBER_DESKTOP], capture_output=True, check=True, timeout=4)
    if "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() and shutil.which("kbuildsycoca6"):
        subprocess.run(["kbuildsycoca6"], check=True, timeout=5)


def sober_running():
    result = subprocess.run(["flatpak", "ps", "--columns=application"], capture_output=True, text=True,
                            check=True, timeout=4)
    return SOBER in result.stdout.splitlines()


def graphical_environment():
    """Browser processes may survive a logout with the previous display and cookie."""
    env = os.environ.copy()
    try:
        result = subprocess.run([
            "busctl", "--user", "--json=short", "get-property", "org.freedesktop.systemd1",
            "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", "Environment",
        ], capture_output=True, text=True, check=True, timeout=2)
        manager = {key: value for key, _, value in
                   (entry.partition("=") for entry in json.loads(result.stdout)["data"])}
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return env
    if manager.get("DISPLAY") or manager.get("WAYLAND_DISPLAY"):
        for key in GRAPHICAL_KEYS:
            env.pop(key, None)
        env.update({key: manager[key] for key in GRAPHICAL_KEYS if key in manager})
    return env


def flatpak_command(env):
    mode = desktop_config.load()["desktop_mode"]
    options = ["--nosocket=wayland", "--socket=x11", "--env=SDL_VIDEODRIVER=x11"] if uses_xwayland(env, mode=mode) else []
    return ["flatpak", "run", *options, SOBER]


def launch(uri):
    env = graphical_environment()
    subprocess.Popen(
        [*flatpak_command(env), *([uri] if uri else [])],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        env=env,
    )


def from_browser(uri):
    if not uri.startswith(("roblox://", "roblox-player:")):
        return 1
    launch(uri)
    return 0


def main():
    try:
        if len(sys.argv) == 2 and sys.argv[1] in ("--browser-uri", "--settings"):
            launch("config" if sys.argv[1] == "--settings" else None)
            return 0
        if len(sys.argv) == 3 and sys.argv[1] == "--browser-uri":
            return from_browser(sys.argv[2])
        if len(sys.argv) == 3 and sys.argv[1] == "--proxy":
            port = sober_proxy.parse_port(sys.argv[2])
            if sober_running():
                raise ValueError(tr("Закрой уже запущенный Sober перед входом через прокси."))
            env = graphical_environment()
            command = flatpak_command(env)
            command.insert(-1, "--share=network")
            return sober_proxy.run(port, command, env)
        if len(sys.argv) != 1:
            raise ValueError(tr("Ссылка берётся из поля «Приватный сервер» в настройках NLMacro."))
        link = private_server.browser_url(desktop_config.load()["private_server"])
        if sober_running():
            raise ValueError(tr("Sober уже запущен. Закрой его, затем снова нажми «Открыть Sober»."))
        install_handler()
        subprocess.Popen(
            ["xdg-open", link],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )
    except ValueError as error:
        print(error)
        return 1
    except (OSError, subprocess.SubprocessError):
        if sys.argv[1:2] == ["--proxy"]:
            print(tr("Не удалось запустить Sober через SOCKS5."))
        else:
            print(tr("Не удалось открыть приватный сервер через браузер и Sober."))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
