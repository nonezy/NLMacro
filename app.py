"""Focused Linux launcher for the fishing and biome workflows."""
import argparse
from datetime import datetime
import fcntl
import os
from pathlib import Path
import shutil
import signal
import socket
import sys
import threading
import time

import biome
import desktop_config
import discord_notify
import fishing
import game
from linux_desktop import NotFocused
from merchant_watch import MerchantWatch
import ocr
from localization import tr

COOLDOWN = {game.BR: 35 * 60 + 15, game.SC: 20 * 60 + 15}
RETRY = 5 * 60
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "mmacro-linux"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or STATE_DIR) / "mmacro-linux"


def say(message):
    line = f"{datetime.now():%H:%M:%S} {message}"
    print(line, flush=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with (STATE_DIR / "mmacro.log").open("a", encoding="utf-8") as log:
        print(line, file=log)


def follow(log, stop, notifier=None, merchants=None):
    previous = None
    first = True
    while not stop.is_set():
        current = log.poll(merchants)
        if first or current != previous:
            say(tr("Биом: ") + (current or tr("ожидаю запись Sol’s RNG")))
            if notifier and not first and current:
                if previous:
                    notifier.emit_biome(previous, ended=True)
                notifier.emit_biome(current)
            previous, first = current, False
        stop.wait(0.5)


def wait_for_game(stop, seconds):
    end = time.monotonic() + seconds
    while not stop.is_set():
        if game.desktop.foreground() is not None:
            return True
        if time.monotonic() >= end:
            break
        stop.wait(0.25)
    return False


def diagnose(args, stop, log):
    if not wait_for_game(stop, args.wait):
        say(tr("Открой Sol’s RNG в Sober и переключись на окно игры."))
        return 1
    rgb = game.grab(game.client_box((0, 0, 1, 1)))
    height, width = rgb.shape[:2]
    say(tr("Захват окна: {width}×{height}, диапазон яркости {low}–{high}.",
           width=width, height=height, low=rgb.min(), high=rgb.max()))
    say(tr("Интерфейс рыбалки: {state}.", state=fishing.window_state() or tr("не виден")))
    game.desktop.arm()
    ocr.reader()
    say(tr("Устройство ввода и OCR доступны. Биом: {biome}.", biome=log.poll() or tr("нет записи Sol’s RNG")))
    game.desktop.close()
    return 0


def run_macro(args, stop, log, report=say, notifier=None):
    if not (args.fishing or args.items):
        stop.wait()
        return 0
    if args.wait:
        say(tr("Переключись на окно Sol’s RNG в течение {seconds} с. Для остановки Ctrl+C или ./mmacro stop.",
               seconds=args.wait))
    if not wait_for_game(stop, args.wait):
        say(tr("Активное окно игры не найдено. Нужно окно {window}.", window=tr(game.desktop.game_window_label)))
        return 1
    if not log.current:
        say(tr("Жду подтверждения Sol’s RNG в логе Sober."))
        until = time.monotonic() + 20
        while not log.current and not stop.is_set() and time.monotonic() < until:
            stop.wait(0.25)
        if not log.current:
            say(tr("Открой Sol’s RNG и дождись появления биома в игре."))
            return 1

    game.desktop.arm()
    if args.fishing:
        ocr.reader()
    fisher = fishing.Fisher(vip=args.vip, sell_every=args.sell_every, say=report) if args.fishing else None
    due = {term: 0.0 for term in COOLDOWN}
    failed_spot = 0
    halt = stop.is_set
    game.INTERRUPT = halt
    try:
        while not halt():
            if game.desktop.foreground() is None:
                raise NotFocused(tr("Фокус окна Sober потерян"))
            if fisher is not None and not fisher.at_spot and not fisher.prepare_spawn(halt):
                if halt():
                    break
                report(tr("Рыбалка остановлена: {reason}", reason=fisher.failure) if fisher.failure
                       else tr("Рыбалка остановлена: не удалось вернуться на спавн."))
                return 1
            now = time.monotonic()
            term = next((term for term, when in due.items() if now >= when), None)
            term = term if args.items and biome.allows_items(log.current) else None
            if term and fisher is not None and fisher.at_spot and not fisher.line_out:
                # Schedule the next controller turn before walking from spawn.
                fisher.at_spot = False
                continue
            if term and (fisher is None or fisher.spawn_ready):
                if halt():
                    break
                # Re-read after the previous item or a sale may have changed the biome.
                if not biome.allows_items(log.current):
                    continue
                game.INTERRUPT = lambda: halt() or not biome.allows_items(log.current)
                try:
                    got = game.item_pass(lambda: log.current, say=report, terms=(term,)) or ()
                    if notifier and term in got:
                        notifier.emit_controller(term)
                except NotFocused:
                    if halt() or game.desktop.foreground() is None:
                        raise
                    got = ()
                finally:
                    game.INTERRUPT = halt
                    if not halt() and game.desktop.foreground() is not None:
                        game.close_inventory()
                due[term] = time.monotonic() + (COOLDOWN[term] if term in got else RETRY)
                # Let the next biome update arrive before attempting the other controller.
                stop.wait(1.5)
                if fisher:
                    fisher.pause = False
                continue
            if fisher is None:
                stop.wait(0.5)
                continue
            fisher.pause = bool(term)
            progressed = fisher.step(halt, wait=2)
            if fisher.failure:
                report(tr("Рыбалка остановлена: {reason}", reason=fisher.failure))
                return 1
            if progressed:
                failed_spot = 0
            elif not halt():
                failed_spot += 1
                if failed_spot >= 3:
                    report(tr("Рыбалка остановлена: три попытки не дали результата. Проверь маршрут, удочку и VIP-режим."))
                    return 1
                stop.wait(0.75)
    finally:
        game.INTERRUPT = None
        game.desktop.close()
    return 0


def control(listener, stop):
    while not stop.is_set():
        try:
            if listener.recv(32) == b"stop":
                stop.set()
                return
        except socket.timeout:
            continue
        except OSError:
            return


def run_instance(args, stop, log, webhook=None, events=(), *, watch_chat=False):
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    sock_path = RUNTIME / "control.sock"
    with (RUNTIME / "instance.lock").open("a") as lock, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as listener:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            say(tr("Макрос уже запущен."))
            return 1
        sock_path.unlink(missing_ok=True)
        listener.bind(str(sock_path))
        listener.settimeout(0.5)
        thread = threading.Thread(target=control, args=(listener, stop), daemon=True)
        thread.start()
        notifier = watcher = chat_watcher = merchants = None
        try:
            def announce_merchant(name):
                say(tr("Торговец прибыл: {name}", name=name))
                if notifier:
                    notifier.emit_merchant(name)

            if webhook:
                notifier = discord_notify.Notifier(*webhook, say, events=events)
                notifier.emit_status(starting=True)
            merchant_names = {name for name, event in desktop_config.MERCHANT_NOTICES.items() if event in events}
            if merchant_names:
                merchants = MerchantWatch(merchant_names, announce_merchant)
                if notifier and watch_chat:
                    chat_watcher = threading.Thread(target=merchants.follow_chat, args=(stop, say), daemon=True)
                    chat_watcher.start()
            watcher = threading.Thread(
                target=follow, args=(log, stop, notifier, merchants), daemon=True,
            )
            watcher.start()
            return run_macro(args, stop, log, notifier=notifier)
        except (NotFocused, OSError, RuntimeError) as error:
            if stop.is_set():
                return 0
            say(tr("Ошибка NLMacro: {error}", error=error))
            return 1
        finally:
            stop.set()
            if watcher:
                watcher.join()
            if chat_watcher:
                chat_watcher.join()
            thread.join()
            sock_path.unlink(missing_ok=True)
            if notifier:
                notifier.emit_status(starting=False)
                notifier.close()


def main():
    parser = argparse.ArgumentParser(description=tr("NLMacro для Sober и Nightcap в Hyprland, KDE Plasma и labwc"))
    parser.add_argument("mode", choices=("run", "stop", "monitor", "check"))
    parser.add_argument("--vip", action="store_true", help=tr("VIP-маршрут рыбалки"))
    parser.add_argument("--sell-every", type=int, default=25, metavar="N",
                        help=tr("продавать после N уловов или при полной сумке; 0 = только при полной сумке"))
    parser.add_argument("--wait", type=int, default=30, metavar="SEC", help=tr("время на переключение на Sober"))
    log_source = parser.add_mutually_exclusive_group()
    log_source.add_argument("--log-dir", type=Path, action="append", help=tr("каталог Roblox Player logs"))
    log_source.add_argument("--log-file", type=Path, help=tr("журнал Sober, Nightcap или Roblox Player"))
    parser.add_argument("--no-items", action="store_false", dest="items", help=tr("отключить оба контроллера"))
    parser.add_argument("--no-fishing", action="store_false", dest="fishing", help=tr("отключить рыбалку и продажу"))
    parser.add_argument("--desktop-config", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    webhook = None
    events = set(desktop_config.MERCHANT_NOTICES.values())
    watch_chat = False
    if args.desktop_config:
        config = desktop_config.load()
        args.fishing, args.items = config["fishing"], config["items"]
        args.vip, args.sell_every = config["vip"], config["sell_every"]
        events = {key for key in desktop_config.NOTIFICATION_LABELS if config[key]}
        watch_chat = config["merchant_chat_ocr"]
        if config["discord"]:
            try:
                webhook = discord_notify.webhook_settings(config["webhook_url"], config["private_server"])
            except ValueError as error:
                parser.error(str(error))
    if args.sell_every < 0 or args.wait < 0:
        parser.error(tr("--sell-every и --wait должны быть неотрицательными"))
    if args.mode == "stop":
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            try:
                client.sendto(b"stop", str(RUNTIME / "control.sock"))
            except (FileNotFoundError, ConnectionRefusedError):
                print(tr("Макрос не запущен."))
                return 1
        return 0
    stop = threading.Event()

    def request_stop(*_):
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    log = biome.BiomeLog([args.log_file] if args.log_file else args.log_dir)
    if args.mode == "monitor":
        merchants = MerchantWatch(
            (name for name, event in desktop_config.MERCHANT_NOTICES.items() if event in events),
            lambda name: say(tr("Торговец прибыл: {name}", name=name)),
        )
        follow(log, stop, merchants=merchants)
        return 0
    missing = [tool for tool in game.desktop.commands if shutil.which(tool) is None]
    if missing:
        say(tr("Не найдены команды: ") + ", ".join(missing))
        return 1
    try:
        if args.mode == "check":
            return diagnose(args, stop, log)
        result = run_instance(args, stop, log, webhook, events, watch_chat=watch_chat)
        say(tr("Макрос остановлен."))
        return result
    except (NotFocused, OSError, RuntimeError) as exc:
        if not stop.is_set():
            say(str(exc))
            return 1
        say(tr("Макрос остановлен."))
        return 0
    finally:
        stop.set()
        game.ABORT = True
        game.desktop.close()


if __name__ == "__main__":
    sys.exit(main())
