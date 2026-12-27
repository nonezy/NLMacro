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
from Xlib import error as xerror

import biome
import desktop_config
import discord_notify
import local_stages
import crash_report
import fishing
import game
import live_session
import memory_match
from linux_desktop import NotFocused
from merchant_watch import MerchantWatch
import ocr
import player_list
import private_server
import questboard
import session_stats
from localization import tr
from runtime_paths import VERSION

COOLDOWN = {game.BR: 35 * 60 + 15, game.SC: 20 * 60 + 15}
RETRY = 5 * 60
BIOME_STARTUP_WAIT = 90
RECONNECT_GRACE = 12
RECONNECT_TIMEOUT = 120
RECONNECT_SETTLE = 3
RECONNECT_PROBE_INTERVAL = 0.75
AURA_RESTART_ENV = "NLMACRO_AURA_RESTARTS"
MAX_AURA_RESTARTS = 3
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "mmacro-linux"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or STATE_DIR) / "mmacro-linux"
_DESKTOP_PROGRESS = os.environ.get("NLMACRO_UI_EVENTS") == "1"
_OUTPUT_LOCK = threading.Lock()


def progress(kind, value):
    if _DESKTOP_PROGRESS and (line := live_session.event(kind, value)):
        with _OUTPUT_LOCK:
            print(line, flush=True)


def say(message):
    local_stages.emit(message)
    line = f"{datetime.now():%H:%M:%S} {message}"
    with _OUTPUT_LOCK:
        print(line, flush=True)
    try:
        STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (STATE_DIR / "mmacro.log").open("a", encoding="utf-8") as log:
            print(line, file=log)
    except OSError:
        # A read-only or full state directory should still allow live output.
        pass


def follow(log, stop, notifier=None, merchants=None, stats=None):
    previous = None
    first = True
    heartbeat = time.monotonic() + session_stats.PULSE
    while not stop.is_set():
        current = log.poll(merchants)
        if first or current != previous:
            say(tr("Биом: ") + (current or tr("ожидаю запись Sol’s RNG")))
            if stats and current and (not previous or biome.base_biome(current) != biome.base_biome(previous)):
                stats.record("biome", 1, biome.base_biome(current))
            if notifier and not first and current:
                if previous:
                    notifier.emit_biome(previous, ended=True)
                notifier.emit_biome(current)
            previous, first = current, False
        if stats and time.monotonic() >= heartbeat:
            stats.heartbeat()
            heartbeat = time.monotonic() + session_stats.PULSE
        if notifier:
            notifier.poll_summary()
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


def wait_for_initial_biome(stop, log, report):
    if log.current:
        return not stop.is_set()
    report(tr("Окно игры найдено. Жду первую запись о биоме в журнале клиента."))
    end = time.monotonic() + BIOME_STARTUP_WAIT
    while not log.current and not stop.is_set():
        remaining = end - time.monotonic()
        if remaining <= 0:
            break
        stop.wait(min(remaining, 0.25))
    return bool(log.current) and not stop.is_set()


def diagnose(args, stop, log):
    if not wait_for_game(stop, args.wait):
        say(tr("Открой Sol’s RNG в Sober или Nightcap и переключись на окно игры."))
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


def aura_restart_count():
    value = os.environ.get(AURA_RESTART_ENV, "0")
    return int(value) if value.isascii() and value.isdecimal() else 0


def enabled_controllers(args):
    return tuple(term for term, enabled in ((game.BR, args.biome_randomizer), (game.SC, args.strange_controller))
                 if enabled)


class AntiAfk:
    def __init__(self, seconds):
        self.interval = seconds * 1_000_000_000
        self.reset()

    def reset(self):
        self.deadline = time.monotonic_ns() + self.interval

    def jump_if_due(self, halt):
        now = time.monotonic_ns()
        if now >= self.deadline and not halt():
            game.tap(" ", hold=0.1)
            local_stages.emit("Anti-AFK · прыжок")
            self.deadline = now + self.interval

    def wait(self, stop):
        remaining = max(0, self.deadline - time.monotonic_ns())
        stop.wait(min(remaining, 500_000_000) / 1_000_000_000)


def run_macro(args, stop, log, report=say, notifier=None, record=session_stats.ignore):
    controllers = enabled_controllers(args)
    visits = []
    if args.memory_match:
        visits.append(memory_match.MemoryMatch(args.vip, record=record))
    if args.quest_board or args.claim_quests:
        visits.append(questboard.QuestBoard(args.vip, args.quest_board, args.claim_quests,
                                            record=record, skip=args.skip_quest, on_slots=lambda n: progress("slots", n)))
    if not (args.fishing or controllers or args.anti_afk or visits):
        progress("stage", "monitor")
        stop.wait()
        return 0
    if getattr(game.desktop, "background", False):
        say(tr("Жду Sol’s RNG в фоновом окне."))
    elif args.wait:
        say(tr("Переключись на окно Sol’s RNG в течение {seconds} с. Для остановки Ctrl+C или ./mmacro stop.",
               seconds=args.wait))
    if not wait_for_game(stop, args.wait):
        if stop.is_set():
            return 0
        say(tr("Активное окно игры не найдено. Нужно окно {window}.", window=tr(game.desktop.game_window_label)))
        return 1
    if not wait_for_initial_biome(stop, log, report):
        if stop.is_set():
            return 0
        report(tr("Открой Sol’s RNG. В журнале клиента не появилось записи о биоме за {seconds} с.",
                  seconds=BIOME_STARTUP_WAIT))
        return 1
    if game.desktop.foreground() is None:
        report(tr("Биом подтверждён. Переключись обратно на окно Sol’s RNG в течение {seconds} с.",
                  seconds=args.wait))
        if not wait_for_game(stop, args.wait):
            if stop.is_set():
                return 0
            report(tr("Активное окно игры не найдено. Нужно окно {window}.",
                      window=tr(game.desktop.game_window_label)))
            return 1

    if args.fishing or visits:
        ocr.reader()
    restarts = aura_restart_count()
    unequip_on_spawn = args.unequip_once and not restarts
    anti_afk = AntiAfk(args.anti_afk_interval) if args.anti_afk else None
    fisher = (fishing.Fisher(vip=args.vip, sell_every=args.sell_every, say=report,
                             sell_on_start=args.sell_on_start, sell_limit=args.sell_limit,
                             track_points=args.record_stats,
                             unequip_on_spawn=unequip_on_spawn, record=record)
              if args.fishing else None)
    due = dict.fromkeys(controllers, 0.0)
    return run_game_session(args, stop, log, report, notifier, fisher, due, restarts,
                            anti_afk=anti_afk, visits=visits, record=record)


def run_game_session(args, stop, log, report, notifier, fisher, due, restarts, *, anti_afk=None, visits=(),
                     record=session_stats.ignore):
    verify_server = fisher is not None or bool(due) or bool(visits)
    target_window = game.desktop.foreground()
    if target_window is None:
        raise NotFocused(tr("Игровое окно потеряло фокус"))
    sources = None
    expected_job = None
    if args.log_file is None and args.log_dir is None:
        sources = biome.player_sources(target_window.client)
        log.paths = sources

    def loaded(session):
        if sources is not None and (not log.path or log.path.parent not in sources):
            return False
        # A wrapper log may have rich presence but no native join records.
        # Once a join is known, the menu's NORMAL biome is not proof of play.
        return session.ready or (not session.job and not session.generation and bool(log.current))

    if not wait_for_session(stop, log, loaded, BIOME_STARTUP_WAIT):
        if stop.is_set():
            return 0
        report(tr("Не удалось подтвердить загрузку Sol’s RNG. Проверь журнал клиента."))
        return 1
    session = log.session
    if stop.is_set() or not loaded(session):
        return int(not stop.is_set())
    if verify_server and args.private_server:
        expected_job = session.job
    generation = session.generation
    log_identity = log.identity

    def interrupted():
        return stop.is_set() or log.session.generation != generation or log.identity != log_identity

    game.INTERRUPT = interrupted
    try:
        game.desktop.arm(target_window)
        if anti_afk:
            anti_afk.reset()
            report(tr("Anti-AFK включён. Интервал прыжков {seconds} с.", seconds=args.anti_afk_interval))
        while not stop.is_set():
            error = failure = None
            try:
                failure = run_game_actions(
                    stop, log, report, notifier, fisher, due, restarts, interrupted, anti_afk=anti_afk, visits=visits,
                    held=args.hold_biome, record=record,
                )
            except (NotFocused, fishing.AuraStorageError) as exc:
                error = exc
            if stop.is_set():
                return 0
            # The game can stop responding a few seconds before it logs error 277.
            if interrupted() or (not isinstance(error, NotFocused) and wait_for_session(
                stop, log, lambda _: interrupted(), RECONNECT_GRACE,
            )):
                game.desktop.close()
                if log.identity != log_identity:
                    report(tr("Журнал клиента сменился. Запусти макрос заново после входа в игру."))
                    return 1
                progress("stage", "rejoining")
                resumed = wait_for_reconnect(
                    stop, log, report, generation, expected_job, target_window, log_identity,
                    verify_server=verify_server,
                )
                if resumed is None:
                    return int(not stop.is_set())
                generation = resumed.generation
                if interrupted() or log.session != resumed:
                    return int(not stop.is_set())
                game.desktop.arm(target_window)
                record("rejoin")
                if anti_afk:
                    anti_afk.reset()
                if fisher is not None:
                    fresh = fishing.Fisher(vip=args.vip, sell_every=args.sell_every, say=report,
                                           sell_on_start=fisher.sell_pending, sell_limit=fisher.sell_limit,
                                           track_points=fisher.track_points,
                                           unequip_on_spawn=fisher.unequip_on_spawn, record=record)
                    fresh.caught, fresh.since_sell = fisher.caught, fisher.since_sell
                    fisher = fresh
                restarts = 0
                continue
            if stop.is_set():
                return 0
            if error:
                raise error
            if failure:
                report(failure)
                return 1
            break
    finally:
        game.INTERRUPT = None
        game.desktop.close()
    return 0


def wait_for_session(stop, log, check, seconds):
    end = time.monotonic() + seconds
    while not stop.is_set():
        if check(log.session):
            return True
        remaining = end - time.monotonic()
        if remaining <= 0:
            break
        stop.wait(min(0.25, remaining))
    return False


def wait_for_reconnect(stop, log, report, generation, expected_job, target_window, log_identity, *, verify_server=True):
    if verify_server:
        report(tr("Roblox переподключается. Жду загрузки игры и проверяю сервер."))
    else:
        report(tr("Roblox переподключается. Жду загрузки игры."))
    matched = None
    match_since = 0.0
    last_probe = float("-inf")
    expanded = None
    occupied = set()

    def still_current(session):
        return not stop.is_set() and log.identity == log_identity and log.session == session

    def ready(session):
        nonlocal matched, match_since, last_probe, expanded
        if session.generation <= generation or log.identity != log_identity or not session.ready:
            matched = None
            return False
        window = game.desktop.foreground()
        if window is None or (window.address, window.client) != (target_window.address, target_window.client):
            matched = None
            return False
        now = time.monotonic()
        if verify_server and not session.confirms(expected_job):
            if session.job in occupied or now - last_probe < RECONNECT_PROBE_INTERVAL:
                return False
            last_probe = now
            try:
                count, toggle = player_list.inspect(window)
                if toggle and expanded != session and still_current(session):
                    expanded = session
                    try:
                        game.desktop.arm(target_window)
                        game.desktop.move_for_click(*toggle)
                        if still_current(session):
                            game.desktop.click_at(*toggle)
                    finally:
                        game.desktop.close()
            except NotFocused:
                matched = None
                return False
            if count == 2:
                occupied.add(session.job)
                report(tr("В новом экземпляре есть другие игроки. Жду подходящего переподключения."))
            if count != 1 or not still_current(session):
                matched = None
                return False
        if session != matched:
            matched, match_since = session, now
        return now - match_since >= RECONNECT_SETTLE

    if wait_for_session(stop, log, ready, RECONNECT_TIMEOUT) and still_current(matched):
        if not verify_server:
            report(tr("Roblox снова в игре. Возобновляю Anti-AFK."))
            return matched
        report(tr("Прежний экземпляр сервера подтверждён. Возобновляю работу.") if matched.confirms(expected_job)
               else tr("В списке игроков виден только текущий игрок. Возобновляю работу."))
        return matched
    if not stop.is_set():
        report(tr("Не удалось подтвердить прежний сервер или игру в одиночку. Макрос остановлен.") if verify_server
               else tr("Roblox не закончил загрузку. Anti-AFK остановлен."))
    return None


def run_game_actions(stop, log, report, notifier, fisher, due, restarts, halt, *, anti_afk=None, visits=(), held=(),
                     record=session_stats.ignore):
    failed_spot = 0
    waiting_for = None
    displayed = {}

    def show(key, value):
        if _DESKTOP_PROGRESS and displayed.get(key) != value:
            if key == "stage":
                local_stages.emit("Этап · " + str(value))
            displayed[key] = value
            progress(key, value)

    def controller_interrupted():
        return halt() or not biome.allows_items(log.current, held)

    def before_cast():
        # A visit or controller can become due while reeling or walking.
        if halt() or any(task.due() for task in visits):
            return False
        if due and time.monotonic() >= min(due.values()) and not controller_interrupted():
            return False
        if anti_afk:
            anti_afk.jump_if_due(halt)
        return not halt()

    if fisher is not None:
        fisher.before_cast = before_cast
    if restarts and not fishing.close_aura_storage(halt):
        if halt():
            return None
        raise fishing.AuraStorageError(tr("Не удалось безопасно закрыть Aura Storage после перезапуска."))
    if restarts and fisher is not None and not fisher.unequip_on_spawn:
        report(tr("Aura Storage закрыто. Продолжаю рыбалку с текущей аурой до конца сеанса."))
    while not halt():
        if game.desktop.foreground() is None:
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        destination = next((task for task in visits if task.due()), None)
        if _DESKTOP_PROGRESS:
            for task in visits:
                show("next-" + task.activity, task.next_visit)
            for item, ready in due.items():
                show("next-br" if item == game.BR else "next-sc", ready)
        if (fisher is not None or due or destination) and not game.handle_daily_rewards(halt, report):
            if halt():
                break
            return tr("Не удалось обработать окно ежедневной награды.")
        if destination and (fisher is None or not fisher.line_out):
            if _DESKTOP_PROGRESS:
                show("stage", destination.activity)
            try:
                with game.action_pace(destination.activity):
                    destination.visit(halt, report)
            except game.DialogError as exc:
                return str(exc)
            if fisher is not None:
                # The visit moves the character. Keep the existing catch and sale counters.
                fisher.at_spot = fisher.spawn_ready = fisher.pause = False
            if anti_afk:
                anti_afk.reset()
            continue
        if fisher is not None and not fisher.at_spot:
            show("stage", "spawn")
            if not fisher.prepare_spawn(halt):
                if halt():
                    break
                return (tr("Рыбалка остановлена: {reason}", reason=fisher.failure) if fisher.failure
                        else tr("Рыбалка остановлена: не удалось вернуться на спавн."))
            os.environ.pop(AURA_RESTART_ENV, None)
        if anti_afk and (fisher is None or fisher.spawn_ready):
            anti_afk.jump_if_due(halt)
        now = time.monotonic()
        term = next((term for term, when in due.items() if now >= when), None)
        current = log.current if term else None
        if term and not biome.allows_items(current, held):
            name = biome.base_biome(current) if current else None
            if name and name != waiting_for:
                report(tr("Контроллеры на паузе до смены биома {name}.",
                          name=name if name in biome.KNOWN_BIOMES else tr("(неизвестный)")))
            waiting_for = name
            term = None
        else:
            waiting_for = None
        if term and fisher is not None and fisher.at_spot and not fisher.line_out:
            # Schedule the next controller turn before walking from spawn.
            fisher.at_spot = False
            continue
        if term and (fisher is None or fisher.spawn_ready):
            if halt():
                break
            # Re-read after the previous item or a sale may have changed the biome.
            if controller_interrupted():
                continue
            show("stage", "br" if term == game.BR else "sc")
            if fisher is not None and not fishing.dismiss_catch_result(halt):
                if halt():
                    break
                due[term] = time.monotonic() + RETRY
                report(tr("Пропускаю контроллер: окно результата рыбалки ещё открыто."))
                continue
            with game.action_pace("controllers"):
                game.INTERRUPT = controller_interrupted
                try:
                    got = game.item_pass(lambda: log.current, say=report, terms=(term,)) or ()
                    if term in got:
                        record("br" if term == game.BR else "sc")
                        if notifier and not halt():
                            notifier.emit_controller(term)
                except NotFocused:
                    if halt() or game.desktop.foreground() is None:
                        raise
                    got = ()
                finally:
                    game.INTERRUPT = halt
                    if not halt() and game.desktop.foreground() is not None:
                        game.close_inventory()
            # A hold before Use leaves the item due. A confirmed roll may itself start a hold.
            if term in got or not controller_interrupted():
                due[term] = time.monotonic() + (COOLDOWN[term] if term in got else RETRY)
            # Let the next biome update arrive before attempting the other controller.
            stop.wait(1.5)
            if fisher:
                fisher.pause = False
            continue
        if fisher is None:
            show("stage", "idle")
            if anti_afk:
                anti_afk.wait(stop)
            else:
                stop.wait(0.5)
            continue
        fisher.pause = bool(term or destination)
        if _DESKTOP_PROGRESS:
            show("stage", "fishing" if fisher.at_spot else "flarg" if fisher.sell_pending else "route")
        with game.action_pace("sale" if not fisher.at_spot and fisher.sell_pending else "fishing"):
            progressed = fisher.step(halt, wait=2)
        if fisher.failure:
            return tr("Рыбалка остановлена: {reason}", reason=fisher.failure)
        if progressed:
            failed_spot = 0
        elif not halt():
            failed_spot += 1
            if failed_spot >= 3:
                return tr("Рыбалка остановлена: три попытки не дали результата. Проверь маршрут, удочку и VIP-режим.")
            stop.wait(0.75)
    return None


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
        game.set_pace(1 / args.pc_speed)
        game.ACTION_SPEEDS = getattr(args, "action_speeds", {})
        if args.pc_speed != 1:
            say(tr("Темп ПК · {speed}×", speed=f"{args.pc_speed:.1f}"))
        sock_path.unlink(missing_ok=True)
        listener.bind(str(sock_path))
        listener.settimeout(0.5)
        thread = threading.Thread(target=control, args=(listener, stop), daemon=True)
        thread.start()
        notifier = watcher = chat_watcher = merchants = None
        stats = session_stats.Recorder(STATE_DIR / session_stats.FILENAME if args.record_stats else None, say)
        try:
            def announce_merchant(name):
                stats.record("merchant", 1, name)
                if desktop_config.MERCHANT_NOTICES[name] not in events:
                    return
                say(tr("Торговец прибыл: {name}", name=name))
                if notifier:
                    notifier.emit_merchant(name)

            if webhook:
                notifier = discord_notify.Notifier(webhook, say, events=events, summary_minutes=args.summary_minutes)
                notifier.emit_status(starting=True)

            if "capture_stages" in events or (notifier and "notify_stages" in events):
                local_stages.current = local_stages.Monitor(
                    STATE_DIR, notifier, game.desktop, "capture_stages" in events)
                local_stages.emit("Session started")

            def on_event(kind, n, label):
                progress(kind, n)
                if notifier:
                    notifier.record_activity(kind, n, label)

            stats.on_event = on_event
            merchant_names = {name for name, event in desktop_config.MERCHANT_NOTICES.items() if event in events}
            count_all = args.record_stats or (notifier and "notify_summary" in events)
            if merchant_names or count_all:
                merchants = MerchantWatch(desktop_config.MERCHANT_NOTICES if count_all else merchant_names,
                                          announce_merchant, report=say,
                                          cache=STATE_DIR / "merchant-recent.json",
                                          job=lambda: log.session.job)
                if merchant_names and notifier and watch_chat:
                    chat_watcher = threading.Thread(target=merchants.follow_chat, args=(stop, say), daemon=True)
                    chat_watcher.start()
            watcher = threading.Thread(
                target=follow, args=(log, stop, notifier, merchants, stats), daemon=True,
            )
            watcher.start()
            return run_macro(args, stop, log, notifier=notifier, record=stats.record)
        except fishing.AuraStorageError as error:
            if stop.wait(2):
                return 0
            if notifier and aura_restart_count() >= MAX_AURA_RESTARTS:
                notifier.emit_crash(error)
            raise
        except Exception as error:
            if not stop.is_set() and notifier and not isinstance(error, NotFocused):
                notifier.emit_crash(error)
            if not isinstance(error, (NotFocused, OSError, RuntimeError)):
                raise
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
            if local_stages.current:
                monitor, local_stages.current = local_stages.current, None
                monitor.event("Session stopped")
                monitor.close()
            stats.close()
            sock_path.unlink(missing_ok=True)
            if notifier:
                notifier.emit_status(starting=False)
                notifier.close()


def main():
    if sys.argv[1:] == ["--fit-background"]:
        from nested_desktop import NestedDesktop
        if not isinstance(game.desktop, NestedDesktop):
            return 1
        try:
            return 0 if game.desktop.fit_on_launch() else 1
        finally:
            game.desktop.close()

    parser = argparse.ArgumentParser(description=tr("NLMacro для Sober и Nightcap в Hyprland, KDE Plasma и labwc"))
    parser.add_argument("--version", action="version", version=f"NLMacro {VERSION}")
    parser.add_argument("mode", choices=("run", "stop", "monitor", "check", "diagnostics", "stats"))
    parser.add_argument("--period", choices=tuple(session_stats.PERIODS),
                        help=tr("период статистики"))
    parser.add_argument("--from", dest="since", metavar="YYYY-MM-DD", help=tr("первый день статистики"))
    parser.add_argument("--to", dest="until", metavar="YYYY-MM-DD", help=tr("последний день статистики"))
    parser.add_argument("--biomes", choices=tuple(session_stats.BIOME_ORDERS), help=tr("список биомов в статистике"))
    parser.add_argument("--no-stats", action="store_true", help=tr("не записывать статистику этого сеанса"))
    parser.add_argument("--vip", action="store_true", help=tr("VIP-маршрут"))
    parser.add_argument("--quest-board", nargs="*", choices=(*desktop_config.QUEST_KINDS, "other"), metavar="KIND",
                        help=tr("принимать задания выбранных типов. Доступны {kinds}",
                                kinds=", ".join(desktop_config.QUEST_KINDS)))
    parser.add_argument("--claim-quests", action="store_true", help=tr("забирать награды на доске квестов"))
    parser.add_argument("--skip-quest", action="append", default=[], choices=desktop_config.QUEST_NAMES,
                        metavar="TITLE", help=tr("отклонять новое задание по названию при автоподборе. Можно повторять"))
    parser.add_argument("--memory-match", action="store_true", help=tr("играть в Memory Match каждые 12 часов"))
    parser.add_argument("--sell-every", type=int, metavar="N",
                        help=tr("продавать после N уловов или при полной сумке; 0 = только при полной сумке"))
    parser.add_argument("--keyboard-layout", type=str.upper, choices=desktop_config.KEYBOARD_LAYOUTS,
                        help=tr("раскладка клавиатуры для поиска предметов"))
    parser.add_argument("--keep-aura", action="store_false", dest="unequip_once",
                        help=tr("не снимать ауру перед рыбалкой"))
    parser.add_argument("--no-initial-sale", action="store_false", dest="sell_on_start",
                        help=tr("пропустить продажу рыбы при запуске"))
    parser.add_argument("--sell-limit", type=int, default=None, metavar="N",
                        help=tr("видов рыбы за один визит к Фларгу, 0 — все"))
    parser.add_argument("--wait", type=int, metavar="SEC", help=tr("время на переключение на окно игры"))
    parser.add_argument("--pc-speed", type=float, choices=desktop_config.PC_SPEEDS, metavar="X",
                        help=tr("темп работы с меню от 0.5 до 2.0 с шагом 0.1"))
    log_source = parser.add_mutually_exclusive_group()
    log_source.add_argument("--log-dir", type=Path, action="append", help=tr("каталог Roblox Player logs"))
    log_source.add_argument("--log-file", type=Path, help=tr("журнал Sober, Nightcap или Roblox Player"))
    parser.add_argument("--no-items", action="store_true", help=tr("отключить оба контроллера"))
    parser.add_argument("--hold-biome", action="append", type=biome.base_biome, default=[],
                        choices=tuple(desktop_config.BIOME_HOLDS), metavar="BIOME",
                        help=tr("приостановить оба контроллера в выбранном биоме. Можно повторять для {names}",
                                names=", ".join(desktop_config.BIOME_HOLDS)))
    parser.add_argument("--no-biome-randomizer", action="store_false", dest="biome_randomizer",
                        help=tr("отключить Biome Randomizer"))
    parser.add_argument("--no-strange-controller", action="store_false", dest="strange_controller",
                        help=tr("отключить Strange Controller"))
    parser.add_argument("--no-fishing", action="store_false", dest="fishing", help=tr("отключить рыбалку и продажу"))
    parser.add_argument("--desktop-config", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--background-window", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--profile", metavar="NAME", help=tr("запустить с сохранённым игровым профилем"))
    args = parser.parse_args()
    if args.mode == "run" and args.background_window != bool(getattr(game.desktop, "background", False)):
        say(tr("Не удалось подтвердить отдельный дисплей. Ввод отключён."))
        return 1
    if args.profile is not None and args.mode != "run":
        parser.error(tr("Профиль можно указать только для run."))
    dated = args.since is not None or args.until is not None
    if args.mode != "stats" and (dated or args.biomes is not None or args.period is not None):
        parser.error(tr("Даты и список биомов доступны в команде stats."))
    if args.mode == "stats":
        try:
            period = args.period or ("custom" if dated else "last")
            result = session_stats.summary(period, since=args.since, until=args.until)
            print(session_stats.display(result, args.biomes or "seen"))
        except session_stats.DateRangeError as exc:
            print(exc, file=sys.stderr)
            return 2
        except session_stats.READ_ERRORS:
            print(tr("Не удалось прочитать статистику."), file=sys.stderr)
            return 1
        return 0
    device = desktop_config.load() if args.mode == "run" else desktop_config.DEFAULTS
    if args.mode == "run":
        game.desktop.keyboard_layout = args.keyboard_layout or device["keyboard_layout"]
    args.record_stats = args.mode == "run" and not args.no_stats and device["record_stats"]
    if args.pc_speed is None:
        args.pc_speed = device["pc_speed"]
    args.action_speeds = {action: device.get(f"pace_{action}") or args.pc_speed
                          for action in desktop_config.PACE_ACTIONS}
    if args.wait is None:
        args.wait = 0 if args.mode == "diagnostics" else 30
    if args.mode == "diagnostics":
        from diagnostics import report
        if args.wait < 0:
            parser.error(tr("--sell-every и --wait должны быть неотрицательными"))
        print(report(args.wait, paths=[args.log_file] if args.log_file else args.log_dir))
        return 0
    args.private_server = ""
    args.anti_afk = False
    args.anti_afk_interval = desktop_config.DEFAULTS["anti_afk_interval"]
    args.summary_minutes = 0
    webhook = None
    events = set(desktop_config.MERCHANT_NOTICES.values())
    watch_chat = False
    if args.desktop_config or args.profile is not None:
        config = device.copy() if args.desktop_config else desktop_config.DEFAULTS.copy()
        if args.profile is not None:
            import profiles
            try:
                config.update(profiles.read()[profiles.name_for(args.profile)])
            except (OSError, KeyError, ValueError):
                parser.error(tr("Не удалось прочитать профили."))
        if args.quest_board is None and config["quest_board"]:
            args.quest_board = desktop_config.quest_kinds(config)
            if not args.quest_board:
                parser.error(tr("Выбери хотя бы один тип задания на вкладке «Квесты»."))
        args.claim_quests = args.claim_quests or config["quest_claim"]
        if args.quest_board is not None:
            try:
                args.skip_quest.extend(desktop_config.skipped_quests(config["quest_skip"]))
            except ValueError:
                parser.error(tr("Проверь исключения на вкладке «Квесты»."))
        args.memory_match = args.memory_match or config["memory_match"]
        args.fishing = args.fishing and config["fishing"]
        args.biome_randomizer = args.biome_randomizer and config["biome_randomizer"]
        args.strange_controller = args.strange_controller and config["strange_controller"]
        args.hold_biome.extend(desktop_config.held_biomes(config))
        args.vip = args.vip or config["vip"]
        if args.sell_every is None:
            args.sell_every = config["sell_every"]
        args.unequip_once = args.unequip_once and config["unequip_once"]
        args.sell_on_start = args.sell_on_start and config["sell_on_start"]
        if args.sell_limit is None:
            args.sell_limit = config["sell_limit"]
        args.anti_afk, args.anti_afk_interval = config["anti_afk"], config["anti_afk_interval"]
        if args.mode == "run" and config["private_server"].strip():
            try:
                args.private_server = private_server.server_link(config["private_server"])
            except ValueError:
                args.private_server = ""
        events = {key for key in desktop_config.NOTIFICATION_LABELS if config[key]}
        watch_chat = config["merchant_chat_ocr"]
        args.summary_minutes = config["summary_minutes"]
        if config["discord"]:
            try:
                webhook = discord_notify.webhook_settings(config)
            except ValueError as error:
                parser.error(str(error))
    if args.sell_every is None:
        args.sell_every = desktop_config.DEFAULTS["sell_every"]
    if args.sell_limit is None:
        args.sell_limit = 0
    if not 0 <= args.sell_limit <= fishing.SELL_MAX:
        parser.error(tr("Укажи от 0 до 100 видов рыбы за продажу."))
    if args.quest_board is None:
        args.quest_board = ()
    elif not args.quest_board:
        args.quest_board = desktop_config.DEFAULT_QUESTS
    elif "other" in args.quest_board:
        # Older command lines used "other" to select both quests.
        args.quest_board = tuple(kind for kind in desktop_config.QUEST_KINDS
                                 if kind in args.quest_board or kind in desktop_config.LEGACY_OTHER_QUESTS)
    if args.no_items:
        args.biome_randomizer = args.strange_controller = False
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
    track_session = args.mode == "run" and bool(
        args.fishing or args.anti_afk or args.quest_board or args.claim_quests or args.memory_match
        or enabled_controllers(args))
    log_paths = [args.log_file] if args.log_file else args.log_dir
    log = biome.BiomeLog(log_paths, track_session=track_session)
    if args.mode == "monitor":
        merchants = MerchantWatch(
            (name for name, event in desktop_config.MERCHANT_NOTICES.items() if event in events),
            lambda name: say(tr("Торговец прибыл: {name}", name=name)), report=say,
        )
        follow(log, stop, merchants=merchants)
        return 0
    missing = ([tool for tool in game.desktop.commands if shutil.which(tool) is None]
               if args.mode == "check" or track_session else [])
    if missing:
        say(tr("Не найдены команды: ") + ", ".join(missing))
        return 1
    try:
        if args.mode == "check":
            return diagnose(args, stop, log)
        result = run_instance(args, stop, log, webhook, events, watch_chat=watch_chat)
        say(tr("Макрос остановлен."))
        return result
    except fishing.AuraStorageError as exc:
        restarts = aura_restart_count()
        if restarts >= MAX_AURA_RESTARTS:
            say(tr("Рыбалка остановлена: {reason}", reason=exc))
            return 1
        say(tr("Сбой Aura Storage: {reason} Перезапускаю NLMacro ({attempt}/{limit}).",
               reason=exc, attempt=restarts + 1, limit=MAX_AURA_RESTARTS))
        try:
            os.execve(sys.executable, [sys.executable, *sys.argv],
                      {**os.environ, AURA_RESTART_ENV: str(restarts + 1)})
        except OSError as error:
            say(tr("Ошибка NLMacro: {error}", error=error))
            return 1
    except (xerror.ConnectionClosedError, xerror.DisplayError):
        if stop.is_set():
            return 0
        say(tr("Потеряно соединение с игровым окном."))
        return 1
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
