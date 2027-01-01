"""One desktop session across runner restarts, with bounded Flatpak recovery."""
from dataclasses import dataclass
import hashlib
import json
import os
import re
import subprocess
from threading import Event
import time

import desktop_config
from desktop_environment import uses_xwayland
from localization import tr
from nested_display import CLIENTS
from nightcap_launch import CHAT_TRACE, X11_FLAGS
import private_server
from performance_mode import flatpak_args
from season import RESOURCE_ACTIONS


READY = "NLMacro.recovery/1 "
RESUME = "NLMACRO_RECOVERY"
TIMER = "NLMACRO_STOP_AT_NS"
MAX_RELAUNCHES = 2


def stop_on_disconnect():
    """An opt-in session limit for a client already joined to a known instance."""
    return os.environ.get("NLMACRO_STOP_ON_DISCONNECT") == "1"


def minutes(value):
    """Tk supplies strings, the desktop controller and CLI supply integers."""
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,4}", value.strip()):
        value = int(value)
    if type(value) is not int or not 0 <= value <= 1440:
        raise ValueError(tr("Таймер остановки — от 0 до 1440 минут."))
    return value


def stop_at(limit, env):
    """A runner exec or a new worker may shorten, but never extend, the original deadline."""
    prior = env.get(TIMER, "")
    deadline = int(prior) if re.fullmatch(r"[0-9]{1,21}", prior) else None
    if limit:
        requested = time.monotonic_ns() + minutes(limit) * 60_000_000_000
        return min(requested, deadline) if deadline is not None else requested
    return deadline


def active_clients():
    result = subprocess.run(["flatpak", "ps", "--columns=application"], capture_output=True,
                            text=True, timeout=4, check=True)
    return [app for app in result.stdout.splitlines() if app in CLIENTS.values()]


def job_tag(job):
    return hashlib.sha256(job.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Ticket:
    """Only the runner sees the job ID. No server links or player names go to the GUI."""
    client: str
    server: str
    identity: tuple[int, int]

    @classmethod
    def parse(cls, line):
        match = re.fullmatch(r"(nightcap) ([0-9a-f]{64}) ([0-9]{1,21}) ([0-9]{1,21})", line)
        if not match:
            raise ValueError(tr("Auto Rejoin не подтвердил данные сервера."))
        client, server, dev, ino = match.groups()
        return cls(client, server, (int(dev), int(ino)))

    def encode(self):
        return f"{self.client} {self.server} {self.identity[0]} {self.identity[1]}"

    def matches(self, client, log, session):
        from biome import PLAYER_LOG_SOURCES
        return bool(client in CLIENTS and self.client == client and self.identity == log.identity
                    and log.path and log.path.parent == PLAYER_LOG_SOURCES[client]
                    and session.accepted and session.job and job_tag(session.job) == self.server)


def confirmed_ticket(client, link, log, session):
    """Arm only when a single, matching Flatpak and its native Player log are both present."""
    from biome import live_game
    if live_game(log, client) != (log.identity, session.generation, session.job):
        return None
    ticket = Ticket(client, job_tag(session.job), log.identity)
    try:
        private_server.game_uri(link, client)
        if ticket.matches(client, log, session) and active_clients() == [CLIENTS[client]]:
            return ticket
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return None


def unavailable_reason(client, link):
    """Explain a valid Share link that this client cannot launch. Never echo it."""
    try:
        private_server.game_uri(link, client)
    except private_server.UnsupportedShareLink:
        return tr("Auto Rejoin выключен. Для Nightcap нужна прямая ссылка с "
                  "privateServerLinkCode.")
    except ValueError:
        pass
    return tr("Auto Rejoin недоступен. Проверь Flatpak, журнал и ссылку на сервер.")


def launch_command(client, config, background, env=None):
    uri = private_server.game_uri(config["private_server"], client)
    command = ["flatpak", "run"]
    if background or uses_xwayland(env, mode=config["desktop_mode"]):
        command.extend(X11_FLAGS)
    command.append("--env=MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON=" + json.dumps(CHAT_TRACE, separators=(",", ":")))
    if background:
        command.extend(flatpak_args(CLIENTS[client], config.get("background_fps", 0)))
    return [*command, CLIENTS[client], uri]


def initial_form(config):
    """Old versions could save Auto Rejoin without a usable Nightcap link."""
    if isinstance(config, desktop_config.NeedsReview):
        return config, tr(desktop_config.REVIEW)
    if config.get("auto_rejoin"):
        try:
            private_server.game_uri(config.get("private_server", ""), "nightcap")
        except ValueError:
            return {**config, "auto_rejoin": False}, tr(
                "Auto Rejoin выключен. Для возврата на приватный сервер укажи прямую ссылку с privateServerLinkCode.")
    return config, ""


def validate(config):
    if config.get("auto_rejoin"):
        private_server.game_uri(config.get("private_server", ""), "nightcap")
        if any(config.get(key) for key in RESOURCE_ACTIONS):
            raise ValueError(tr("Выключи Auto Rejoin при автоматических покупках, крафте или использовании зелий."))


class Recovery:
    """Owned by the controller. A manual Stop cancels any in-flight restart."""
    def __init__(self, config):
        validate(config)
        self.config = config.copy()
        self.stop_ns = stop_at(minutes(config.get("stop_minutes", 0)), {})
        self.deadline = self.stop_ns / 1e9 if self.stop_ns is not None else None
        self.cancel = Event()
        self.attempts = 0
        self.ticket = None
        self.pending = False
        self.lost_player = False

    def expired(self):
        return self.stop_ns is not None and time.monotonic_ns() >= self.stop_ns

    def halted(self):
        return self.cancel.is_set() or self.expired()

    def may_retry(self):
        return (not stop_on_disconnect() and self.config.get("auto_rejoin")
                and self.ticket is not None and not self.halted()
                and self.attempts < MAX_RELAUNCHES and not self.pending)

    def environment(self, env, ticket=None):
        result = dict(env)
        for key in (TIMER, RESUME):
            result.pop(key, None)
        if self.stop_ns is not None:
            result[TIMER] = str(self.stop_ns)
        if ticket is not None:
            result[RESUME] = ticket.encode()
        return result

    def check_config(self):
        current = desktop_config.load()
        validate(current)
        # Both views persist appearance changes while the worker is running.
        # All other keys (including future settings) remain part of the guard.
        def gameplay(settings):
            return {k: v for k, v in settings.items() if k not in ("language", "theme")}

        if gameplay(current) != gameplay(self.config):
            raise RuntimeError(tr("Настройки изменились. Запусти макрос вручную."))

    def relaunch(self, env, background):
        """Called off the GUI thread. Never launch while Nightcap is still open."""
        from biome import PLAYER_LOG_SOURCES, newest_log

        original = self.ticket
        # The launcher can outlive the window by a few seconds. Never kill it.
        for _ in range(5):
            if self.halted():
                return None, None
            if not active_clients():
                break
            self.cancel.wait(1)
        else:
            raise RuntimeError(tr("Клиент ещё открыт. Auto Rejoin отменён."))
        self.check_config()
        client = original.client
        command = launch_command(client, self.config, background, env)
        directory = PLAYER_LOG_SOURCES[client]
        # An updated timestamp on an old log is insufficient. A new Player file is required.
        previous = {path.name for path in directory.glob("*_Player_*.log")}
        if self.halted():
            return None, None
        player = subprocess.Popen(command, env=env, start_new_session=True,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 60
        while not self.halted() and time.monotonic() < end and player.poll() is None:
            try:
                _, path = newest_log((directory,))
                if path and not path.is_symlink() and path.name not in previous:
                    stat = path.stat()
                    identity = (stat.st_dev, stat.st_ino)
                    if identity != original.identity and active_clients() == [CLIENTS[client]]:
                        return player, Ticket(client, original.server, identity)
            except (OSError, subprocess.SubprocessError):
                # The UI must retain the new player handle even when log verification fails.
                return player, None
            self.cancel.wait(.4)
        return player, None
