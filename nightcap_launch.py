"""Start Nightcap with merchant diagnostics and optional SOCKS5 routing."""
import argparse
import json
import os
import subprocess

import desktop_config
from desktop_environment import uses_xwayland
import sober_proxy
from localization import tr

NIGHTCAP_APP_ID = "io.github.CoderDayton.nightcap"
CHAT_TRACE = {
    "FStringDebugLuaLogLevel": "trace",
    "FStringDebugLuaLogPattern": "ExpChat/mountClientApp",
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=tr("Запуск Nightcap с диагностикой торговцев"))
    parser.add_argument("--proxy", metavar="PORT", help=tr("порт локального прокси SOCKS5 с UDP"))
    args = parser.parse_args(argv)
    try:
        port = sober_proxy.parse_port(args.proxy) if args.proxy is not None else None
        running = subprocess.run(["flatpak", "ps", "--columns=application"],
                                 capture_output=True, text=True, check=True, timeout=4)
        if NIGHTCAP_APP_ID in running.stdout.splitlines():
            if port is not None:
                print(tr("Закрой уже запущенный Nightcap перед запуском через SOCKS5."))
            else:
                print(tr("Nightcap уже открыт. Чтобы начать новый сеанс с диагностикой, закрой его и нажми кнопку снова."))
            return 1
        installed = subprocess.run(["flatpak", "info", NIGHTCAP_APP_ID], capture_output=True, timeout=4)
        if installed.returncode:
            print(tr("Не найдена Flatpak-версия Nightcap."))
            return 1
        options = [f"--env=MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON={json.dumps(CHAT_TRACE, separators=(',', ':'))}"]
        if uses_xwayland(mode=desktop_config.load()["desktop_mode"]):
            options.extend(("--nosocket=wayland", "--socket=x11", "--env=SDL_VIDEODRIVER=x11"))
        if port is not None:
            # The WebKit server browser can rediscover KDE's host proxy through
            # GIO's portal. Let its requests use the namespace route instead.
            options.append("--env=GIO_USE_PROXY_RESOLVER=dummy")
            return sober_proxy.run(port, ["flatpak", "run", "--share=network", *options, NIGHTCAP_APP_ID],
                                   os.environ.copy(), client="Nightcap")
        process = subprocess.Popen(["flatpak", "run", *options, NIGHTCAP_APP_ID], start_new_session=True,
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
    except FileNotFoundError:
        print(tr("Для запуска Nightcap нужен Flatpak."))
        return 1
    except (OSError, subprocess.SubprocessError):
        print(tr("Не удалось запустить Nightcap."))
        return 1
    print(tr("Nightcap запущен с диагностикой торговцев. Войди в Sol’s RNG и запусти NLMacro."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
