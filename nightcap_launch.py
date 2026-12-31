"""Start Nightcap with merchant diagnostics and optional SOCKS5 routing."""
import argparse
import json
import os
import shutil
import subprocess

import desktop_config
from desktop_environment import uses_xwayland
import nightcap_proxy
from localization import tr

NIGHTCAP_APP_ID = "io.github.CoderDayton.nightcap"
CHAT_TRACE = {
    "FStringDebugLuaLogLevel": "trace",
    "FStringDebugLuaLogPattern": "ExpChat/mountClientApp",
}


# fallback-x11 takes precedence over x11 in a Wayland session. Pin both SDL
# driver names for SDL2 and SDL3, and keep GTK helpers on the same display.
X11_ENV = {"SDL_VIDEODRIVER": "x11", "SDL_VIDEO_DRIVER": "x11", "GDK_BACKEND": "x11"}
X11_FLAGS = ("--nosocket=wayland", "--nosocket=fallback-x11", "--socket=x11",
             *(f"--env={key}={value}" for key, value in X11_ENV.items()))


def requires_x11(env, mode):
    if not uses_xwayland(env, mode=mode):
        return False
    if not env.get("DISPLAY"):
        raise ValueError(tr("Нет DISPLAY для X11. Проверь XWayland или запусти игру в фоновом окне NLMacro."))
    return True


def launch_command(env, proxy=False):
    """Prefer Flatpak. Only a direct foreground launch can use native Nightcap."""
    installed = False
    if shutil.which("flatpak"):
        running = subprocess.run(["flatpak", "ps", "--columns=application"],
                                 capture_output=True, text=True, check=True, timeout=4)
        if NIGHTCAP_APP_ID in running.stdout.splitlines():
            if proxy:
                raise ValueError(tr("Закрой уже запущенный Nightcap перед запуском через SOCKS5."))
            raise ValueError(tr("Nightcap уже открыт. Чтобы начать новый сеанс с диагностикой, закрой его и нажми кнопку снова."))
        installed = subprocess.run(["flatpak", "info", NIGHTCAP_APP_ID], capture_output=True, timeout=4).returncode == 0
    trace = json.dumps(CHAT_TRACE, separators=(",", ":"))
    if not installed:
        if proxy or "NLMACRO_WINDOW_PID" in env or "NLMACRO_WINDOW_CLIENT" in env:
            raise ValueError(tr("Не найдена Flatpak-версия Nightcap."))
        native = shutil.which("nightcap") or shutil.which("mocktail")
        if not native:
            raise ValueError(tr("Не найден Nightcap. Установи Nightcap или его Flatpak-версию."))
        if requires_x11(env, desktop_config.load()["desktop_mode"]):
            env.update(X11_ENV)
        env["MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON"] = trace
        return [native]
    options = [f"--env=MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON={trace}"]
    if requires_x11(env, desktop_config.load()["desktop_mode"]):
        options.extend(X11_FLAGS)
    if proxy:
        # Keep WebKit on the proxy namespace route.
        options.extend(("--share=network", "--env=GIO_USE_PROXY_RESOLVER=dummy"))
    return ["flatpak", "run", *options, NIGHTCAP_APP_ID]


def main(argv=None):
    parser = argparse.ArgumentParser(description=tr("Запуск Nightcap с диагностикой торговцев"))
    parser.add_argument("--proxy", metavar="PORT", help=tr("порт локального прокси SOCKS5 с UDP"))
    args = parser.parse_args(argv)
    try:
        port = nightcap_proxy.parse_port(args.proxy) if args.proxy is not None else None
        env = os.environ.copy()
        command = launch_command(env, proxy=port is not None)
        if port is not None:
            return nightcap_proxy.run(port, command, env, client="Nightcap")
        process = subprocess.Popen(command, start_new_session=True, env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        else:
            print(tr("Nightcap завершился сразу после запуска."))
            return 1
    except ValueError as error:
        print(error)
        return 1
    except (OSError, subprocess.SubprocessError):
        print(tr("Не удалось запустить Nightcap."))
        return 1
    print(tr("Nightcap запущен с диагностикой торговцев. Войди в Sol’s RNG и запусти NLMacro."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
