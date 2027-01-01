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

import aura_cutscene
import aura_features
from auto_play import PlayButton
import recovery
import biome
import desktop_config
import discord_notify
import local_stages
import crash_report
import fishing
import game
from grail_state import GrailEffect
import live_session
import memory_match
from linux_desktop import NotFocused
from merchant_watch import MerchantWatch
import ocr
import player_list
import private_server
import questboard
import season
import session_stats
from localization import tr
from runtime_paths import VERSION

CONTROLLER_MARGIN = 15
COOLDOWN = {term: seconds + CONTROLLER_MARGIN for term, seconds in game.CONTROLLER_SECONDS.items()}
RETRY = 5 * 60
MIXED_CATCH_LIMIT = 45
IDLE_REWARD_INTERVAL = 15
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
            path = STATE_DIR / "mmacro.log"
            if season.STAGE >= 6 and path.is_file() and path.stat().st_size >= 2 * 1024 * 1024:
                path.replace(path.with_suffix(".log.1"))
            with path.open("a", encoding="utf-8") as log:
                print(line, file=log)
        except OSError:
            # A read-only or full state directory should still allow live output.
            pass


def follow(log, stop, notifier=None, merchants=None, stats=None, *, scenario=None):
    previous = None
    last_aura = 0
    first = True
    heartbeat = time.monotonic() + session_stats.PULSE
    cadence = None
    if getattr(log, "economy", False) is True:
        import performance_mode
        interval = performance_mode.log_interval(log)
        if interval > .5:
            cadence = performance_mode.Cadence(interval, 3, .075)
    while not stop.is_set():
        if cadence:
            cadence.begin()
        current = log.poll(merchants)
        changes = getattr(log, "transitions", ())
        readings = changes if isinstance(changes, list) and changes else (current,)
        # The menu can report the same biome as the subsequent admission.
        # Defer the first observation so the live value still produces an event.
        if scenario is not None and not same_scenario_session(scenario, log):
            readings = (None,)
        if _DESKTOP_PROGRESS and getattr(log, "auras", None):
            index = log.auras.current or 0
            if last_aura != index:
                progress("aura", index)
                last_aura = index
        for current in readings:
            if not first and current == previous:
                continue
            say(tr("Биом: ") + (current or tr("ожидаю запись Sol’s RNG")))
            if stats and current and (not previous or biome.base_biome(current) != biome.base_biome(previous)):
                stats.record("biome", 1, biome.base_biome(current))
            elif stats and previous and not current:
                stats.record("biome_end")
            if notifier:
                notifier.observe_biome(current, first=first)
            previous, first = current, False
        if stats and time.monotonic() >= heartbeat:
            stats.heartbeat()
            heartbeat = time.monotonic() + session_stats.PULSE
        if notifier:
            notifier.poll_summary()
        stop.wait(cadence.finish() if cadence else .5)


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
        say(tr("Открой Sol’s RNG в Nightcap и переключись на окно игры."))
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
        if now >= self.deadline and not halt() and not game.cutscene_blocked() and not halt():
            if game.tap(" ", hold=0.1) is False:
                return
            local_stages.emit(tr("Anti-AFK · прыжок"))
            self.deadline = now + self.interval

    def wait(self, stop):
        remaining = max(0, self.deadline - time.monotonic_ns())
        stop.wait(min(remaining, 500_000_000) / 1_000_000_000)


def scenario_finished(args, status="done"):
    """Timestamp completion now. A stop during cleanup still cancels the transition."""
    import scenarios
    args.scenario_result = scenarios.result_line(status)
    return 0


def publish_scenario_result(args, manual_stop):
    if manual_stop or not hasattr(args, "scenario_action"):
        return
    import scenarios
    line = getattr(args, "scenario_result", None)
    if getattr(args, "scenario_sale_pending", False):
        line = scenarios.result_line("sale_pending")
    elif getattr(args, "scenario_daily_pending", False):
        line = scenarios.result_line("daily_pending")
    elif not line and getattr(args, "scenario_elapsed", False):
        line = scenarios.result_line("elapsed")
    if line:
        with _OUTPUT_LOCK:
            print(line, flush=True)


def same_scenario_session(args, log):
    """Pin events and completion to one admitted Nightcap session, even without input."""
    current = biome.live_game(log, "nightcap")
    return current is not None and vars(args).setdefault("scenario_session", current) == current


def monitor_scenario(args, stop, log, report):
    # A passive step must not arm the desktop or claim rewards. Its timer and
    # event branches still depend on being in the same live game.
    if not wait_for_session(stop, log, lambda _: same_scenario_session(args, log), BIOME_STARTUP_WAIT):
        if stop.is_set() and not getattr(args, "scenario_elapsed", False):
            return 0
        report(tr("Не удалось подтвердить загрузку Sol’s RNG. Проверь журнал клиента."))
        return 1
    progress("stage", "monitor")
    goal = getattr(args, "scenario_goal", None)
    while not stop.is_set():
        if not same_scenario_session(args, log):
            report(tr("Сеанс прерван. Запусти макрос вручную."))
            return 1
        if goal and goal.reached:
            return scenario_finished(args)
        stop.wait(.25)
    return 0


def run_macro(args, stop, log, report=say, notifier=None, record=session_stats.ignore):
    controllers = enabled_controllers(args)
    keep_aura = getattr(args, "keep_aura", 0)
    daily_rewards = getattr(args, "daily_rewards", False)
    visits = []
    if getattr(args, "event_settings", None):
        import event_actions
        visits.extend(event_actions.make_visits(args.event_settings, log.snapshot, args.vip, fishing=args.fishing,
                                                arrivals=getattr(args, "merchant_arrivals", None), record=record))
    if getattr(args, "auto_selector", False):
        import biome_selector
        visits.extend(biome_selector.make_visits(args.event_settings, log.snapshot, args.vip))
    if args.memory_match:
        visits.append(memory_match.MemoryMatch(args.vip, record=record, skip=getattr(args, "memory_skip", "")))
    settings = getattr(args, "event_settings", {}) or {}
    grail = None
    if "resonance" in (args.quest_board or ()) or settings.get("auto_resonance") or settings.get("auto_chalice"):
        grail = GrailEffect(notify=lambda names, until: progress("grail", (names, until)))
    quests = []
    if any(settings.get(key) for key in season.QUEST_ACTIONS):
        import quest_actions
        quests = quest_actions.make_visits(settings, lambda: log.current, args.vip, grail=grail)
    if args.quest_board or args.claim_quests:
        visits.append(questboard.QuestBoard(args.vip, args.quest_board, args.claim_quests,
                                            record=record, skip=args.skip_quest,
                                            skip_stars=args.skip_stars, on_slots=lambda n: progress("slots", n),
                                            grail=grail, on_resonance=quests[0].rescan if quests else None,
                                            on_delivery=quests[0].delivery_accepted if quests else None))
    visits.extend(quests)
    if not (args.fishing or controllers or args.anti_afk or visits or keep_aura or daily_rewards):
        if hasattr(args, "scenario_action"):
            return monitor_scenario(args, stop, log, report)
        if getattr(args, "auto_play", False):
            report(tr("Режим наблюдения не управляет игрой. Нажми Play вручную."))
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

    if args.fishing or visits or keep_aura or daily_rewards:
        ocr.reader()
    restarts = aura_restart_count()
    recovering = bool(restarts or getattr(args, "resume_ticket", None))
    unequip_on_spawn = args.unequip_once and not recovering and not keep_aura
    anti_afk = AntiAfk(args.anti_afk_interval) if args.anti_afk else None
    # Desktop counters and opted-in summaries also need the gross amount
    # when the user has disabled the local SQLite history.
    live_points = _DESKTOP_PROGRESS or (notifier is not None and "notify_summary" in notifier.events)
    fisher = (fishing.Fisher(vip=args.vip, sell_every=args.sell_every, say=report,
                             sell_on_start=args.sell_on_start and not recovering, sell_limit=args.sell_limit,
                             track_points=args.record_stats or live_points,
                             unequip_on_spawn=unequip_on_spawn, record=record)
              if args.fishing else None)
    if fisher and recovering:
        # A new worker has no receipt from the previous one. Require a
        # successful cast before a full bag can schedule another sale.
        fisher.after_sell = True
    due = dict.fromkeys(controllers, 0.0)
    return run_game_session(args, stop, log, report, notifier, fisher, due, restarts,
                            anti_afk=anti_afk, visits=visits, record=record, grail=grail)


def run_game_session(args, stop, log, report, notifier, fisher, due, restarts, *, anti_afk=None, visits=(),
                     record=session_stats.ignore, grail=None):
    slot = getattr(args, "keep_aura", 0)
    daily_rewards = getattr(args, "daily_rewards", False)
    verify_server = fisher is not None or bool(due) or bool(visits) or bool(slot) or daily_rewards
    target_window = game.desktop.foreground()
    if target_window is None:
        raise NotFocused(tr("Игровое окно потеряло фокус"))
    phone_target = getattr(args, "phone_target", None)
    if phone_target:
        import phone_game
        if (target_window.client != "nightcap" or target_window.address != phone_target.address
                or not phone_game.active(phone_target)):
            raise NotFocused(tr("Игровое окно потеряло фокус"))
    sources = None
    expected_job = None
    if args.log_file is None and args.log_dir is None:
        sources = biome.player_sources(target_window.client)
    resume = getattr(args, "resume_ticket", None)
    if resume:
        if resume.client != target_window.client or not sources:
            report(tr("Auto Rejoin не подтвердил клиент игры."))
            return 1
        sources = (biome.PLAYER_LOG_SOURCES[resume.client],)
    if sources:
        log.paths = sources
    play = PlayButton(sources, target_window, report) if sources and getattr(args, "auto_play", False) else None

    spending = bool(getattr(args, "event_settings", None))
    scenario = os.environ.get("NLMACRO_SCENARIO") == "1"

    def loaded(session):
        if sources is not None and (not log.path or log.path.parent not in sources):
            return False
        if resume and not resume.matches(target_window.client, log, session):
            return False
        if play:
            play.check(stop, log, session)
        if getattr(session, "menu", False) is True or getattr(log, "at_menu", False) is True:
            return False
        if scenario and sources:
            return same_scenario_session(args, log)
        if spending or phone_target:
            return biome.live_game(log, target_window.client) is not None
        if slot or play or resume or scenario:
            return session.ready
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
    try:
        keeper = aura_features.make_keeper(slot, log, target_window.client, report) if slot else None
    except RuntimeError as error:
        report(str(error))
        return 1
    if play:
        play.job = session.job
    if (verify_server or resume) and args.private_server:
        expected_job = session.job
    if _DESKTOP_PROGRESS and sources and getattr(args, "auto_rejoin", False) and not recovery.stop_on_disconnect():
        ticket = recovery.confirmed_ticket(target_window.client, args.private_server, log, session)
        if ticket is not None:
            with _OUTPUT_LOCK:
                print(recovery.READY + ticket.encode(), flush=True)
        else:
            report(recovery.unavailable_reason(target_window.client, args.private_server))
        if resume and ticket != resume:
            return 1
    if stop.is_set() or log.session != session or not loaded(session):
        return int(not stop.is_set())
    generation = session.generation
    log_identity = log.identity
    if grail is not None:
        grail.bind(session, log_identity, report)

    def interrupted():
        return (stop.is_set() or log.session.generation != generation or log.identity != log_identity
                or getattr(log, "at_menu", False) is True or getattr(log.session, "menu", False) is True)

    if scenario and fisher is not None:
        fisher.on_incomplete_sale = stop.set
    game.daily_claims = game.DailyClaims(daily_rewards, on_uncertain=stop.set if scenario else None)
    game.INTERRUPT = interrupted
    try:
        if phone_target and not phone_game.active(phone_target):
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        game.desktop.arm(target_window)
        game.cutscene = aura_cutscene.Guard(target_window, report)
        if resume and not restarts:
            record("rejoin")
            report(tr("Auto Rejoin подтвердил прежний сервер. Возобновляю работу."))
        if anti_afk:
            anti_afk.reset()
            report(tr("Anti-AFK включён. Интервал прыжков {seconds} с.", seconds=args.anti_afk_interval))
        one_shot = getattr(args, "scenario_action", "timed")
        if one_shot != "timed":
            result = run_single_action(one_shot, fisher, visits, interrupted, report)
            if stop.is_set():
                return 0
            if interrupted() or not result:
                report(tr("Не удалось подтвердить результат этапа. Сценарий остановлен."))
                return 1
            return scenario_finished(args, result)
        goal = getattr(args, "scenario_goal", None)
        if goal:
            progress("stage", "monitor")
        while not stop.is_set():
            error = failure = None
            try:
                failure = run_game_actions(
                    stop, log, report, notifier, fisher, due, restarts, interrupted, anti_afk=anti_afk, visits=visits,
                    held=args.hold_biome, record=record, finish_batch=getattr(args, "finish_batch", False),
                    keeper=keeper, daily_rewards=daily_rewards, scenario_goal=goal,
                )
            except (NotFocused, fishing.AuraStorageError) as exc:
                error = exc
            # Never keep keys down while waiting for a delayed disconnect log.
            game.desktop.close()
            if stop.is_set():
                return 0
            if goal and goal.reached and not interrupted() and not error and not failure:
                return scenario_finished(args)
            # The game can stop responding a few seconds before it logs error 277.
            if interrupted() or (not isinstance(error, NotFocused) and wait_for_session(
                stop, log, lambda _: interrupted(), RECONNECT_GRACE,
            )):
                if stop.is_set():
                    return 0
                if fisher is not None and fisher.sale_in_progress:
                    report(tr("Связь прервалась во время продажи у Flarg. Проверь сумку и баланс FP."))
                    return 1
                if scenario or spending or recovery.stop_on_disconnect():
                    report(tr("Сеанс прерван. Запусти макрос вручную."))
                    return 1
                if log.identity != log_identity:
                    if notifier:
                        notifier.emit_connection("changed")
                    report(tr("Журнал клиента сменился. Запусти макрос заново после входа в игру."))
                    return 1
                progress("stage", "rejoining")
                if notifier:
                    notifier.emit_connection("waiting")
                restored = False
                try:
                    resumed = wait_for_reconnect(
                        stop, log, report, generation, expected_job, target_window, log_identity,
                        verify_server=verify_server, play=play, strict=bool(resume),
                    )
                    if resumed is None:
                        return int(not stop.is_set())
                    generation = resumed.generation
                    if interrupted() or log.session != resumed:
                        return int(not stop.is_set())
                    game.desktop.arm(target_window)
                    game.cutscene = aura_cutscene.Guard(target_window, report)
                    if interrupted() or log.session != resumed:
                        return int(not stop.is_set())
                    if grail is not None:
                        grail.bind(resumed, log_identity, report)
                    restored = True
                finally:
                    if notifier and not restored and not stop.is_set():
                        notifier.emit_connection("failed")
                record("rejoin")
                if anti_afk:
                    anti_afk.reset()
                if fisher is not None:
                    fresh = fishing.Fisher(vip=args.vip, sell_every=args.sell_every, say=report,
                                           sell_on_start=fisher.sell_pending, sell_limit=fisher.sell_limit,
                                           track_points=fisher.track_points,
                                           unequip_on_spawn=fisher.unequip_on_spawn, record=record)
                    fresh.caught, fresh.since_sell = fisher.caught, fisher.since_sell
                    fresh.after_sell = fisher.after_sell
                    fresh.incomplete_sales = fisher.incomplete_sales
                    fresh.sale_retry_gap = fisher.sale_retry_gap
                    fresh.sale_retry_at = fisher.sale_retry_at
                    fresh.route_retries = fisher.route_retries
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
        if scenario and fisher is not None and (fisher.sale_in_progress or fisher.incomplete_sales):
            # Even a successful timed exit cannot authorize another transaction.
            args.scenario_sale_pending = True
        if scenario and game.daily_claims.pending:
            args.scenario_daily_pending = True
        game.daily_claims = game.DailyClaims()
        game.cutscene = None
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


def wait_for_reconnect(stop, log, report, generation, expected_job, target_window, log_identity, *,
                       verify_server=True, play=None, strict=False):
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
        if strict and session.job != expected_job:
            matched = None
            return False
        if (play and play.job and session.job == play.job and session.generation > generation
                and log.identity == log_identity):
            play.check(stop, log, session)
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


def run_single_action(action, fisher, visits, halt, report):
    """Run a bounded scenario visit. A timeout or unreadable result never means success."""
    if halt() or not game.wait_for_cutscene(halt) or not game.handle_daily_rewards(halt, report) or halt():
        return None
    if action == "sell" and fisher is not None and fisher.sell_pending and not fisher.sell_limit:
        progress("stage", "flarg")
        with game.action_pace("sale"):
            return "done" if fisher.to_spot(halt, selling=True, sale_only=True) else None
    if action in ("board", "memory"):
        visit = next((v for v in visits if v.activity == action), None)
        if visit is not None:
            progress("stage", action)
            with game.action_pace(action):
                visit.visit(halt, report)
            return visit.outcome
    return None


def run_game_actions(stop, log, report, notifier, fisher, due, restarts, halt, *, anti_afk=None, visits=(), held=(),
                     record=session_stats.ignore, finish_batch=False, keeper=None, daily_rewards=False,
                     scenario_goal=None):
    failed_spot = 0
    next_daily_check = 0.0
    waiting_for = None
    displayed = {}

    def show(key, value):
        if _DESKTOP_PROGRESS and displayed.get(key) != value:
            if key == "stage":
                local_stages.emit(tr("Этап · {stage}", stage=value))
            displayed[key] = value
            progress(key, value)

    def controller_interrupted():
        return halt() or not biome.allows_items(log.current, held)

    def batch_active():
        # Leave timers due. A completed sale resets since_sell before the next cast.
        return (finish_batch and fisher is not None and fisher.since_sell > 0
                and not fisher.incomplete_sales)

    def before_cast():
        # A visit or controller can become due while reeling or walking.
        if scenario_goal and scenario_goal.reached:
            return False
        if halt() or (keeper and keeper.due(log)) or (not batch_active() and any(task.due() for task in visits)):
            return False
        if not batch_active() and due and time.monotonic() >= min(due.values()) and not controller_interrupted():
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
        if scenario_goal and scenario_goal.reached and (fisher is None or not fisher.line_out):
            return None
        if game.desktop.foreground() is None:
            raise NotFocused(tr("Игровое окно потеряло фокус"))
        if not game.wait_for_cutscene(halt):
            break
        destination = None if batch_active() else next((task for task in visits if task.due()), None)
        if _DESKTOP_PROGRESS:
            for task in visits:
                show("next-" + task.activity, task.next_visit)
            for item, ready in due.items():
                show("next-br" if item == game.BR else "next-sc", ready)
        modal = next((v for v in visits if v.activity == "selector" and v.dialog), None)
        if modal:
            show("stage", "idle")
            try:
                modal.check_dialog(halt)
            except game.DialogError as exc:
                return str(exc)
            stop.wait(1)
            continue
        returning = keeper and (fisher is None or not fisher.line_out) and keeper.due(log)
        idle_check = daily_rewards and time.monotonic() >= next_daily_check
        if fisher is not None or due or destination or returning or idle_check:
            if not game.handle_daily_rewards(halt, report):
                if halt():
                    break
                return tr("Не удалось обработать окно ежедневной награды.")
            if halt() or (scenario_goal and scenario_goal.reached and (fisher is None or not fisher.line_out)):
                break
            if daily_rewards:
                next_daily_check = time.monotonic() + IDLE_REWARD_INTERVAL
        if destination and (fisher is None or not fisher.line_out):
            if _DESKTOP_PROGRESS:
                show("stage", destination.activity)
            try:
                with game.action_pace(getattr(destination, "pace", destination.activity)):
                    moved = destination.visit(halt, report)
            except game.DialogError as exc:
                return str(exc)
            if fisher is not None:
                fisher.pause = False
                # Only an explicit False guarantees a menu-only visit.
                # Other visits can move the character even when they fail.
                if moved is not False:
                    fisher.at_spot = fisher.spawn_ready = False
            if anti_afk:
                anti_afk.reset()
            continue
        if returning:
            show("stage", "aura")
            with game.action_pace("aura"):
                keeper.restore(log, halt, report)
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
        term = None if batch_active() else next((term for term, when in due.items() if now >= when), None)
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
            game.INTERRUPT = controller_interrupted
            cooldowns = {}
            try:
                with game.action_pace("controllers"):
                    got = game.item_pass(log.snapshot, say=report, terms=(term,), cooldowns=cooldowns) or ()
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
            if term in got or term in cooldowns or not controller_interrupted():
                delay = COOLDOWN[term] if term in got else RETRY
                if term not in got and term in cooldowns:
                    delay = cooldowns[term] + CONTROLLER_MARGIN
                    report(tr("{term} · следующая проверка через {seconds} с.", term=term, seconds=delay))
                due[term] = time.monotonic() + delay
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
                return tr("Рыбалка остановлена: {reason}", reason=tr(
                    "Три попытки не дали результата. Проверь маршрут, кнопку Fish у берега и VIP-режим."))
            stop.wait(0.75)
    return None


def control(listener, done, deadline=None, request_stop=None, on_deadline=None):
    request_stop = request_stop or done.set
    while True:
        if done.is_set():
            # The socket path is gone. Drain stop commands accepted just before unlink.
            listener.setblocking(False)
        elif deadline is not None:
            remaining = deadline - time.monotonic_ns()
            if remaining <= 0:
                (on_deadline or request_stop)()
                say(tr("Таймер истёк. Останавливаю макрос."))
                if not on_deadline:
                    return
                # A CLI stop received during cleanup overrides timer completion.
                deadline = None
                listener.settimeout(.05)
                continue
            listener.settimeout(min(.5, remaining / 1e9))
        try:
            if listener.recv(32) == b"stop":
                request_stop()
                return
        except socket.timeout:
            continue
        except OSError:
            if deadline is not None and not done.wait(max(0, deadline - time.monotonic_ns()) / 1e9):
                (on_deadline or request_stop)()
                say(tr("Таймер истёк. Останавливаю макрос."))
            return


def run_instance(args, stop, log, webhook=None, events=(), *, watch_chat=False, request_stop=None):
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
        control_done = threading.Event()

        def elapsed():
            args.scenario_elapsed = True
            stop.set()

        timer = elapsed if hasattr(args, "scenario_action") else None
        thread = threading.Thread(target=control, daemon=True,
                                  args=(listener, control_done, getattr(args, "stop_at", None),
                                        request_stop or stop.set, timer))
        thread.start()
        notifier = watcher = chat_watcher = merchants = clips = None
        stats = session_stats.Recorder(STATE_DIR / session_stats.FILENAME if args.record_stats else None, say)
        try:
            stats.profile(args)
            def announce_merchant(name):
                if desktop_config.MERCHANT_NOTICES[name] not in events:
                    return
                say(tr("Торговец прибыл: {name}", name=name))
                if notifier:
                    notifier.emit_merchant(name)

            if webhook:
                notifier = discord_notify.Notifier(webhook, say, events=events, summary_minutes=args.summary_minutes)
                notifier.emit_status(starting=True)

            clips = aura_features.start(args, stop, log, say, notifier, events, desktop=_DESKTOP_PROGRESS,
                                        on_equip=stats.aura if args.record_stats else None)
            if "capture_stages" in events or (notifier and "notify_stages" in events):
                local_stages.current = local_stages.Monitor(
                    STATE_DIR, notifier, game.desktop, "capture_stages" in events)
                local_stages.emit("Session started")

            def on_event(kind, n, label):
                progress(kind, n)
                if kind == "points" and args.record_stats:
                    say(tr("Выручка у Flarg — {gain} FP.", gain=n))
                if goal and (kind != "merchant" or same_scenario_session(args, log)):
                    goal.record(kind, n, label)
                if notifier:
                    notifier.record_activity(kind, n, label)

            goal = getattr(args, "scenario_goal", None)
            stats.on_event = on_event
            merchant_names = {name for name, event in desktop_config.MERCHANT_NOTICES.items() if event in events}
            settings = getattr(args, "event_settings", None) or {}
            auto_shop = settings.get("merchant_auto") and settings.get("merchant_buy")
            if auto_shop:
                from event_actions import automatic_shops
                from merchant_trip import Arrivals

                def active_shop_server():
                    session = log.session
                    return session.job if session.ready and session.accepted else None

                shops = automatic_shops(settings)
                args.merchant_arrivals = Arrivals(active_shop_server, shops=shops)
                merchant_names.update(shops)
            count_all = (args.record_stats or (notifier and "notify_summary" in events)
                         or getattr(args, "scenario_condition", None) == "merchant")
            if merchant_names or count_all:
                merchants = MerchantWatch(desktop_config.MERCHANT_NOTICES if count_all else merchant_names,
                                          announce_merchant, report=say, record=stats.record,
                                          cache=STATE_DIR / "merchant-recent.json",
                                          job=lambda: log.session.job,
                                          arrivals=getattr(args, "merchant_arrivals", None),
                                          expchat_trips=bool(auto_shop and settings.get("merchant_expchat") is True))
                if merchant_names and notifier and watch_chat and not auto_shop:
                    chat_watcher = threading.Thread(target=merchants.follow_chat, daemon=True,
                                                    args=(stop, say, getattr(log, "economy", False)))
                    chat_watcher.start()
            watcher = threading.Thread(
                target=follow, args=(log, stop, notifier, merchants, stats), daemon=True,
                kwargs={"scenario": args} if hasattr(args, "scenario_action") else {},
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
            try:
                if watcher:
                    watcher.join()
                if chat_watcher:
                    chat_watcher.join()
                if clips:
                    clips.join()
                if local_stages.current:
                    monitor, local_stages.current = local_stages.current, None
                    monitor.event("Session stopped")
                    monitor.close()
                stats.close()
                if notifier:
                    notifier.emit_status(starting=False)
                    notifier.close()
            finally:
                sock_path.unlink(missing_ok=True)
                control_done.set()
                thread.join()


def main():
    if season.STAGE >= 6 and sys.argv[1:] == ["--game-preview"]:
        import remote_control
        return remote_control.preview()
    if season.STAGE >= 6 and sys.argv[1:2] == ["calibrate"]:
        import calibration
        return calibration.main(sys.argv[2:])
    if sys.argv[1:] == ["--fit-background"]:
        from nested_desktop import NestedDesktop
        if not isinstance(game.desktop, NestedDesktop):
            return 1
        try:
            return 0 if game.desktop.fit_on_launch() else 1
        finally:
            game.desktop.close()

    setup_help = None
    if os.environ.get("NLMACRO_BUNDLE_DIR"):
        setup_help = ("gui · NLMacro   |   --setup · NL Setup   |   --setup --check · JSON   |   "
                      "--install · " + tr("Установка"))
    parser = argparse.ArgumentParser(description=tr("NLMacro для Nightcap в Linux · X11, XWayland и Hyprland"),
                                     epilog=setup_help)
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
    parser.add_argument("--memory-match", action="store_true", help=tr("проверять Memory Match раз в час и играть, если доступна"))
    parser.add_argument("--finish-batch", action="store_true", help="Defer scheduled visits and controllers until sale")
    parser.add_argument("--sell-every", type=int, metavar="N",
                        help=tr("продавать после N уловов или при полной сумке; 0 = только при полной сумке"))
    parser.add_argument("--keyboard-layout", type=str.upper, choices=desktop_config.KEYBOARD_LAYOUTS,
                        help=tr("раскладка клавиатуры для поиска предметов"))
    aura = parser.add_mutually_exclusive_group()
    aura.add_argument("--keep-aura", action="store_false", dest="unequip_once",
                      help=tr("не снимать ауру перед рыбалкой"))
    aura.add_argument("--restore-aura-slot", type=int, choices=range(1, 17), metavar="N",
                      help=tr("возвращать стартовую ауру из ячейки 1–16 на вкладке Regular"))
    parser.add_argument("--clip-aura", type=int, choices=aura_features.FLOORS, dest="clip_aura_cli", metavar="N",
                        help=tr("в фоновом окне сохранять клипы при смене ауры редкостью от 1 к N"))
    parser.add_argument("--aura-floor", type=int, choices=aura_features.FLOORS, dest="aura_floor_cli", metavar="N",
                        help=tr("уведомлять о смене ауры редкостью от 1 к N"))
    parser.add_argument("--no-initial-sale", action="store_false", dest="sell_on_start",
                        help=tr("пропустить продажу рыбы при запуске"))
    parser.add_argument("--sell-limit", type=int, default=None, metavar="N",
                        help=tr("видов рыбы за один визит к Фларгу, 0 — все"))
    parser.add_argument("--wait", type=int, metavar="SEC", help=tr("время на переключение на окно игры"))
    if season.STAGE >= 6:
        parser.add_argument("--daily-rewards", action="store_true", dest="cli_daily_rewards",
                            help=tr("забирать доступные ежедневные награды в паузах"))
    else:
        parser.set_defaults(cli_daily_rewards=False)
    if season.STAGE >= 3:
        parser.add_argument("--auto-play", action="store_true", dest="cli_auto_play",
                            help=tr("нажать Play в меню Sol’s RNG при входе"))
        parser.add_argument("--stop-after", type=int, metavar="MIN",
                            help=tr("остановить макрос через указанное число минут, от 1 до 1440"))
    else:
        parser.set_defaults(cli_auto_play=False, stop_after=None)
    parser.add_argument("--pc-speed", type=float, choices=desktop_config.PC_SPEEDS, metavar="X",
                        help=tr("темп работы с меню от 0.5 до 2.0 с шагом 0.1"))
    log_source = parser.add_mutually_exclusive_group()
    log_source.add_argument("--log-dir", type=Path, action="append", help=tr("каталог Roblox Player logs"))
    log_source.add_argument("--log-file", type=Path, help=tr("журнал Nightcap или Roblox Player"))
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
    if args.stop_after is not None and (args.mode != "run" or not 1 <= args.stop_after <= 1440):
        parser.error(tr("Для таймера используй run --stop-after и укажи от 1 до 1440 минут."))
    if args.cli_auto_play and (args.mode != "run" or args.log_file or args.log_dir):
        parser.error(tr("Auto Play требует run с журналом активного клиента."))
    if args.mode != "run" and (args.restore_aura_slot or args.clip_aura_cli or args.aura_floor_cli):
        parser.error(tr("Для настройки ауры выбери run."))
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
    if args.mode == "run" and os.environ.get("NLMACRO_SCENARIO") == "1":
        import scenarios
        device = scenarios.worker_config()
        if "NLMACRO_PHONE_TARGET" in os.environ:
            import phone_game
            args.phone_target = phone_game.parse(os.environ.pop("NLMACRO_PHONE_TARGET"))
            if args.background_window or not phone_game.active(args.phone_target):
                parser.error(tr("Игровое окно потеряло фокус"))
            args.wait = 0
        args.scenario_action = device.get("scenario_action", "timed")
        args.scenario_condition = device.get("scenario_condition", "timer")
        args.scenario_target = device.get("scenario_target", 0)
        if args.scenario_condition != "timer":
            args.scenario_goal = scenarios.Goal(args.scenario_condition, args.scenario_target)
    if args.mode == "run":
        if isinstance(device, desktop_config.NeedsReview) and args.desktop_config:
            parser.error(tr(desktop_config.REVIEW))
        game.desktop.keyboard_layout = args.keyboard_layout or device["keyboard_layout"]
    args.record_stats = args.mode == "run" and not args.no_stats and device["record_stats"]
    if args.pc_speed is None:
        args.pc_speed = device["pc_speed"]
    args.action_speeds = {action: device[f"pace_{action}"] or args.pc_speed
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
    args.skip_stars = ()
    season.runner_options(args, {})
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
                args.skip_stars = tuple(level for level, key in desktop_config.STAR_FILTERS.items() if config[key])
                args.skip_quest.extend(desktop_config.skipped_quests(config["quest_skip"]))
            except ValueError:
                parser.error(tr("Проверь исключения на вкладке «Квесты»."))
        args.memory_match = args.memory_match or config["memory_match"]
        args.fishing = args.fishing and config["fishing"]
        args.biome_randomizer = args.biome_randomizer and config["biome_randomizer"]
        args.strange_controller = args.strange_controller and config["strange_controller"]
        args.hold_biome.extend(desktop_config.held_biomes(config))
        args.vip = args.vip or config["vip"]
        args.finish_batch = args.finish_batch or config["finish_batch"]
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
        if args.desktop_config and args.profile is None:
            try:
                season.validate(config)
            except ValueError as exc:
                parser.error(str(exc))
            season.runner_options(args, config)
            if args.event_settings and aura_restart_count():
                # An automatic retry must never pick up newly enabled spending rules.
                say(tr("Сеанс прерван. Запусти макрос вручную."))
                return 1
            if args.event_settings and (args.log_file or args.log_dir):
                parser.error("Live client logs required for item automation.")
        if config["discord"]:
            try:
                webhook = discord_notify.webhook_settings(config)
            except ValueError as error:
                parser.error(str(error))
    if args.restore_aura_slot is not None:
        args.keep_aura = args.restore_aura_slot
    if args.clip_aura_cli is not None:
        args.clip_aura = args.clip_aura_cli
    if args.aura_floor_cli is not None:
        args.aura_floor = args.aura_floor_cli
        events.add("notify_aura")
    if args.auto_selector:
        import biome_selector
        try:
            args.event_settings.update(hold_normal="NORMAL" in args.hold_biome,
                                       hold_snowy="SNOWY" in args.hold_biome,
                                       stop_minutes=args.stop_after or getattr(args, "stop_minutes", 0))
            plan = biome_selector.schedule(args.event_settings)
        except ValueError as exc:
            parser.error(str(exc))
        args.hold_biome.extend(name for _, name in plan if name not in args.hold_biome)
    # A scenario only accepts the step's explicit grant, never a CLI override.
    if not hasattr(args, "scenario_action"):
        args.daily_rewards = args.cli_daily_rewards or getattr(args, "daily_rewards", False)
    if args.daily_rewards and (args.mode != "run" or args.log_file or args.log_dir):
        parser.error("--daily-rewards requires run and a live game log")
    args.auto_play = args.cli_auto_play or getattr(args, "auto_play", False)
    args.resume_ticket = None
    if args.mode == "run":
        try:
            if recovery.RESUME in os.environ:
                if not (_DESKTOP_PROGRESS and args.desktop_config and getattr(args, "auto_rejoin", False)
                        and not args.log_file and not args.log_dir and not args.profile):
                    raise ValueError(tr("Auto Rejoin не подтвердил данные сервера."))
                recovery.validate(device)
                args.resume_ticket = recovery.Ticket.parse(os.environ[recovery.RESUME])
            args.stop_at = recovery.stop_at(args.stop_after or getattr(args, "stop_minutes", 0), os.environ)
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
    if (args.fishing and args.sell_every > MIXED_CATCH_LIMIT and not args.finish_batch
            and (enabled_controllers(args) or args.quest_board or args.claim_quests or args.memory_match)):
        say(tr("При проверках во время рыбалки серия ограничена {limit} уловами.", limit=MIXED_CATCH_LIMIT))
        args.sell_every = MIXED_CATCH_LIMIT
    if args.mode == "stop":
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            try:
                client.sendto(b"stop", str(RUNTIME / "control.sock"))
            except (FileNotFoundError, ConnectionRefusedError):
                print(tr("Макрос не запущен."))
                return 1
        return 0
    try:
        aura_features.validate(args)
    except ValueError as error:
        parser.error(str(error))
    stop = threading.Event()
    stop_requested = False

    def request_stop(*_):
        nonlocal stop_requested
        stop_requested = True
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    track_session = args.mode == "run" and bool(
        hasattr(args, "scenario_action") or args.fishing or args.anti_afk or args.quest_board or args.claim_quests
        or args.memory_match or getattr(args, "keep_aura", 0) or getattr(args, "clip_aura", 0) or args.eden_watch
        or args.event_settings or args.daily_rewards or enabled_controllers(args))
    log_paths = [args.log_file] if args.log_file else args.log_dir
    if args.resume_ticket:
        log_paths = (biome.PLAYER_LOG_SOURCES[args.resume_ticket.client],)
    elif getattr(args, "clip_aura", 0) or args.eden_watch:
        log_paths = biome.player_sources(game.desktop.client)
    elif track_session and not log_paths:
        # Use the same player log as run_game_session from the first poll.
        # Switching from the launcher log replays all historical joins.
        log_paths = biome.player_sources("nightcap")
    log = biome.BiomeLog(log_paths, track_session=track_session)
    log.economy = args.performance_mode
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
    game.desktop.cancelled = stop.is_set
    try:
        if args.mode == "check":
            return diagnose(args, stop, log)
        if args.stop_at is not None and time.monotonic_ns() >= args.stop_at:
            say(tr("Таймер истёк. Останавливаю макрос."))
            args.scenario_elapsed = True
            publish_scenario_result(args, stop_requested)
            return 0
        result = run_instance(args, stop, log, webhook, events, watch_chat=watch_chat, request_stop=request_stop)
        say(tr("Макрос остановлен."))
        if result == 0:
            # The watcher has joined. Drain a disconnect written after the last
            # poll before publishing either a success or a timeout transition.
            if (not stop_requested and hasattr(args, "scenario_session")
                    and not getattr(args, "scenario_sale_pending", False)
                    and not getattr(args, "scenario_daily_pending", False)):
                log.poll()
                if not same_scenario_session(args, log):
                    say(tr("Сеанс прерван. Запусти макрос вручную."))
                    return 1
            publish_scenario_result(args, stop_requested)
        return result
    except fishing.AuraStorageError as exc:
        if stop_requested:
            return 0
        if args.stop_at is not None and time.monotonic_ns() >= args.stop_at:
            say(tr("Таймер истёк. Останавливаю макрос."))
            return 0
        restarts = aura_restart_count()
        if (args.event_settings or os.environ.get("NLMACRO_SCENARIO") == "1" or recovery.stop_on_disconnect()
                or restarts >= MAX_AURA_RESTARTS):
            say(tr("Рыбалка остановлена: {reason}", reason=exc))
            return 1
        say(tr("Сбой Aura Storage: {reason} Перезапускаю NLMacro ({attempt}/{limit}).",
               reason=exc, attempt=restarts + 1, limit=MAX_AURA_RESTARTS))
        try:
            env = {**os.environ, AURA_RESTART_ENV: str(restarts + 1)}
            if args.stop_at is not None:
                env[recovery.TIMER] = str(args.stop_at)
            if stop_requested or (args.stop_at is not None and time.monotonic_ns() >= args.stop_at):
                return 0
            os.execve(sys.executable, [sys.executable, *sys.argv], env)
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
        game.desktop.cancelled = None
        game.desktop.close()


if __name__ == "__main__":
    sys.exit(main())
