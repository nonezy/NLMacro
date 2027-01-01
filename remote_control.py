"""Opt-in Discord personal messages for the visible desktop controller.

The owner must first DM their bot. Commands are literal messages, not
registered interactions. Closing the control dialog revokes access.
"""
from collections import deque
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
import json
import math
import os
from queue import Empty, Queue
import re
import secrets
import subprocess
import sys
import threading
import time

import desktop_config
from discord_limits import rate_limit
from localization import language
import profiles
import phone_game
import recovery
import season


COMMANDS = {"/help", "/status", "/stats", "/profiles", "/profile", "/start", "/stop",
            "/disarm", "/rejoin", "/rejoin status", "/rejoin now", "/screenshot"}
TOKEN = re.compile(r"[a-zA-Z0-9._-]{20,256}")
ID = re.compile(r"[1-9][0-9]{16,19}")
TOKEN_KEY = "NLMACRO_DISCORD_BOT_TOKEN"
OWNER_KEY = "NLMACRO_DISCORD_OWNER_ID"
PAIR_KEY = "NLMACRO_PAIRED_SESSION"
# Leave room for the HTTPS reply within the relay's 25-second claim.
COMMAND_WAIT = 3
STOP_WAIT = 12
STOP_EXPIRED = "Stop not confirmed. Check status and send Stop again."
STOP_CHANGED = "Stop skipped. The session changed. Check status before sending Stop again."
DISARMED = "Remote start disabled. Re-enable locally."
_paired_consent = False
_token = _owner = ""


def prepare():
    """Called before constructing Window, which copies the process environment."""
    global _token, _owner, _paired_consent
    requested = os.environ.pop(PAIR_KEY, "")
    _paired_consent = requested == "1"
    _token = os.environ.pop(TOKEN_KEY, "").strip()
    _owner = os.environ.pop(OWNER_KEY, "").strip()
    return requested == "status"


def open_status(w):
    """An explicit local launch option. Never turn it into a start permission."""
    if not w.closing and season.STAGE >= 6:
        from remote_dialog import show_dialog
        show_dialog(w, _owner, _token, status_only=True)


def text(ru, en):
    return en if language() == "en" else ru


def initialize_dashboard(w):
    """Read the paired label once at startup. No credentials in the WebKit view."""
    import phone_cloud
    try:
        device = phone_cloud.load()
    except phone_cloud.CloudError:
        device = None
    w.phone_device_name = device.device if device else ""


def dashboard(w):
    """Return a detached, public snapshot. The controller polls this on every tick."""
    name = getattr(w, "phone_device_name", "")
    return dict(paired=bool(name), device=name, personal=False, connected=False, connecting=False,
                start=False, repeat=False, images=False, rejoin=False, statusOnly=False,
                profile="", minutes=0, mode="none") | getattr(w, "phone_status", {})


class DiscordError(OSError):
    def __init__(self, status, delay=0, *, global_limit=False):
        super().__init__("Discord request failed")
        self.status = status
        self.delay = delay
        self.global_limit = global_limit


def request(path, data=None, image=None, *, token=None):
    """Fixed HTTPS origin, no redirects, proxy auth, credential logging or retries."""
    headers = {"Authorization": "Bot " + (token if token is not None else _token),
               "User-Agent": f"DiscordBot (https://github.com/nonezy/NLMacro, {season.VERSION})"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
        if image is not None:
            marker = secrets.token_hex(18)
            headers["Content-Type"] = "multipart/form-data; boundary=" + marker
            sep = b"--" + marker.encode()
            body = (sep + b'\r\nContent-Disposition: form-data; name="payload_json"\r\n'
                    b'Content-Type: application/json\r\n\r\n' + body + b'\r\n' + sep +
                    b'\r\nContent-Disposition: form-data; name="files[0]"; filename="game.jpg"\r\n'
                    b'Content-Type: image/jpeg\r\n\r\n' + image + b'\r\n' + sep + b'--\r\n')
    connection = HTTPSConnection("discord.com", timeout=6)
    try:
        connection.request("POST" if body else "GET", "/api/v10" + path, body=body, headers=headers)
        response = connection.getresponse()
        if response.status == 429:
            delay, shared = rate_limit(response)
            raise DiscordError(429, math.ceil(delay), global_limit=shared)
        if response.status != 200:
            raise DiscordError(response.status)
        return json.loads(response.read(512 * 1024))
    finally:
        connection.close()


def valid_command(content):
    if content in COMMANDS:
        return True
    if content.startswith("/profile ") and content.isprintable():
        try:
            profiles.name_for(content[9:])
            return True
        except ValueError:
            pass
    return False


def sent_at(ident):
    """Both the relay interaction ID and the personal DM ID are Discord snowflakes."""
    return ((int(ident) >> 22) + 1420070400000) / 1000


class Inbox:
    def __init__(self, owner, channel, api=None):
        if not ID.fullmatch(owner) or not ID.fullmatch(channel.get("id", "")) or channel.get("type") != 1:
            raise ValueError
        if [item.get("id") for item in channel["recipients"]] != [owner]:
            raise ValueError
        self.api = api or request
        self.owner = owner
        self.channel = channel["id"]
        self.path = "/channels/" + self.channel + "/messages"
        # Establish a high-water mark with Discord before accepting commands.
        latest = self.api(self.path + "?limit=1")
        self.last = int(latest[0]["id"]) if latest else 0
        self.since = time.time()
        self.stop_sent = None

    def poll(self):
        rows = self.api(f"{self.path}?after={self.last}&limit=100")
        commands = []
        self.stop_sent = None
        for m in sorted(rows, key=lambda msg: int(msg["id"])):
            ident = int(m["id"])
            if ident <= self.last:
                continue
            self.last = ident
            created = sent_at(ident)
            sender = m.get("author") or {}
            content = m.get("content", "").strip()
            # A personal bot may be offline for longer than the normal command TTL.
            # Only Stop and Disarm survive that delay, within this DM connection.
            age = time.time() - created
            if (self.since <= created and age >= 0 and (age < 15 or content in ("/stop", "/disarm"))
                    and sender.get("id") == self.owner and not sender.get("bot")
                    and m.get("channel_id") == self.channel and m.get("type") == 0
                    and not any(m.get(k) for k in ("guild_id", "webhook_id", "edited_timestamp", "application_id"))
                    and valid_command(content)):
                if content == "/stop":
                    self.stop_sent = created
                commands.append(content)
        # Never restart in the same batch as a stop or a permission revocation.
        priority = [cmd for cmd in ("/stop", "/disarm") if cmd in commands]
        if priority:
            return priority + [cmd for cmd in commands if cmd not in
                               ("/stop", "/disarm", "/start", "/rejoin now", "/screenshot")]
        return commands


def preview():
    """Read exactly one verified game client from NLMacro's nested Xwayland display."""
    import biome
    from nested_desktop import NestedDesktop
    from PIL import Image

    desktop = NestedDesktop()
    try:
        log = biome.BiomeLog(biome.player_sources(desktop.client), track_session=True)
        log.poll()
        match = biome.live_game(log, desktop.client)
        window = desktop.foreground() if match else None
        if (not window or window.client != desktop.client or window.width * window.height > 16_000_000
                or desktop._initial_window() != desktop._xwindow(window.address)):
            return 1
        frame = desktop.grab((window.x, window.y, window.x + window.width, window.y + window.height))
        log.poll()
        if biome.live_game(log, desktop.client) != match or desktop.foreground() != window:
            return 1
        picture = Image.fromarray(frame)
        picture.thumbnail((1280, 720))
        buf = BytesIO()
        picture.save(buf, "JPEG", quality=78)
        sys.stdout.buffer.write(buf.getvalue())
        return 0
    except Exception:
        return 1
    finally:
        desktop.close()


def capture(env):
    from runtime_paths import launcher_command
    result = subprocess.run(launcher_command("--game-preview"), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8)
    data = result.stdout
    if result.returncode or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9") or len(data) > 2_000_000:
        raise ValueError
    return data


@dataclass(frozen=True, repr=False)
class Preview:
    child: subprocess.Popen
    environment: dict


def safe_mode(settings):
    return not any(settings.get(key) for key in (*season.RESOURCE_ACTIONS, "biome_randomizer",
                                                 "strange_controller", "keep_aura"))


def modes(saved):
    """Snapshot only gameplay. Never arm a controller, purchase or item action."""
    stored = profiles.read()
    original = safe_mode(saved)
    label = (text("Сохранённые настройки", "Saved settings") if original else
             text("Копия без расходов", "Copy without spending"))
    current = label
    for i in range(2, len(stored) + 2):
        if current not in stored:
            break
        current = f"{label} {i}"
    # A copy is available only by explicitly choosing it. Start without a
    # selection must still refuse ordinary desktop settings that spend items.
    clean = profiles.gameplay(saved)
    clean.update(biome_randomizer=False, strange_controller=False, unequip_once=False)
    choices = {current: clean}
    for name, cfg in stored.items():
        if safe_mode(cfg):
            choices[name] = profiles.gameplay(cfg) | {"unequip_once": False}
    return current if original else None, choices


def display_name(name):
    # These are local profile names, never arbitrary arguments from Discord.
    return "`" + name.replace("`", "ˋ") + "`"


def stop_target(w):
    """Read plain Python fields only. One scenario may span several workers."""
    for attr in ("scenario_studio", "scenario_dialog"):
        queue = getattr(getattr(w, attr, None), "queue", None)
        if queue is not None and queue.active:
            return queue, queue.started
    child = w.child
    return child, w.session.run.started if child is not None else None


@dataclass(frozen=True)
class StopRequest:
    target: object
    sent: float

    def applies(self, w):
        current, started = stop_target(w)
        return current is self.target and (started is None or self.sent >= started)


class Session:
    def __init__(self, w, allow_start, images, *, repeat=False, rejoin=False, selected=None,
                 minutes=None, owner=None, token=None, target=None):
        self.w = w
        self.host = w.background.host
        self.target = target
        self.cancel = threading.Event()
        self.incoming = Queue()
        self.disarmed = threading.Event()
        self.failure = None
        self.connected = False
        self.owner = _owner if owner is None else owner
        self.token = _token if token is None else token
        self.images = images
        self.rejoin = rejoin
        self.repeat = allow_start and repeat
        self.step = None
        self.selection_failed = False
        self.modes = {}
        self.shot_at = float("-inf")
        if target is not None:
            if (not allow_start or images or self.host is not None or not isinstance(target, phone_game.Target)
                    or phone_game.candidate(w) != target):
                raise ValueError(text("Проверь окно Nightcap и включи управление снова.",
                                      "Check the Nightcap window and enable control again."))
        elif (allow_start or images) and not self.ready():
            raise ValueError(text("Сначала открой фоновое окно игры.", "Open the background game window first."))
        if allow_start:
            import scenarios
            cfg = desktop_config.load()
            current, self.modes = modes(cfg)
            name = current if selected is None else selected
            if name not in self.modes:
                raise ValueError(text("Выбери профиль без расхода предметов, контроллеров и возврата ауры.",
                                      "Select a profile without item use, controllers or Keep Aura."))
            limit = recovery.minutes(cfg["stop_minutes"] if minutes is None else minutes)
            if not limit:
                raise ValueError(text("Укажи таймер от 1 до 1440 минут.", "Set a timer from 1 to 1440 minutes."))
            self.step = scenarios.Step(name, limit, self.modes[name])

    def ready(self):
        return (not self.w.closing and not self.w.background.busy and self.host is not None
                and self.host is self.w.background.host and self.host.running())

    def can_preview(self, child):
        return (self.images and not self.cancel.is_set() and child is not None
                and self.w.child is child and not self.w.stop_requested
                and self.w.session.run.running and self.ready() and child.poll() is None)

    def profile(self):
        if not self.step:
            return "No remote start armed."
        if self.selection_failed:
            return "Start blocked. Select a valid profile first."
        enabled = [key for key in profiles.SWITCHES if self.step.profile[key]]
        limit = "repeat" if self.repeat else "once"
        return (f"Next · {display_name(self.step.name)} · {self.step.minutes} min · {limit} · "
                + (", ".join(enabled) or "Monitor"))

    def profile_list(self):
        return "/profile <name> · " + " · ".join(display_name(name) for name in self.modes)

    def focus_hint(self):
        return text("Открой исходное окно Nightcap с Sol’s RNG и повтори /start. "
                    "Если перезапустил игру, заново разреши запуск на ПК.",
                    "Unavailable. Bring the original Nightcap window with Sol’s RNG to the front "
                    "and retry /start. If Nightcap restarted, enable Start again on the computer.")

    def recovery(self, now):
        w = self.w
        plan = getattr(w, "recovery", None)
        if not plan or not w.child or not plan.config.get("auto_rejoin"):
            return "Auto Rejoin inactive."
        if plan.halted() or w.stop_requested:
            state = "stopped"
        elif plan.pending:
            state = "pending"
        elif plan.attempts >= recovery.MAX_RELAUNCHES:
            state = "exhausted"
        elif not plan.may_retry():
            state = "unarmed"
        elif now:
            if not self.rejoin:
                return "Rejoin not allowed on this PC."
            if w.request_remote_rejoin():
                return "Rejoin requested."
            return "Rejoin unavailable."
        else:
            state = "automatic"
        return f"Auto Rejoin · {plan.attempts} / {recovery.MAX_RELAUNCHES} · {state}"

    def sync_disarm(self):
        if self.disarmed.is_set():
            self.step = None
            self.repeat = False

    def act(self, command):
        """Tk thread. No chat, server links or application logs in the response."""
        import scenarios
        w = self.w
        if self.cancel.is_set() or w.closing:
            return "Disconnected."
        self.sync_disarm()
        run = w.session.run
        if command == "/help":
            return ("/status · /stats · /stop · /screenshot\n"
                    "/profiles · /profile · /profile <name> · /start · /disarm\n"
                    "/rejoin (status) · /rejoin now (local permission required)\n"
                    + self.profile())
        if command == "/stop":
            if not self.repeat:
                self.step = None
            target, _ = stop_target(w)
            scenarios.cancel(w)
            if not w.stop_requested:
                w.stop()
            return ("Stop requested. " if target is not None else "No active session. ") + self.profile()
        if command == "/disarm":
            self.disarmed.set()
            self.sync_disarm()
            return DISARMED
        if command == "/profile":
            return self.profile()
        if command == "/profiles":
            if not self.step:
                return self.profile()
            return self.profile_list()
        if command.startswith("/profile "):
            if not self.step:
                return self.profile()
            # A relay delivers one command per poll. A failed selection must
            # block the old step across polls until a real selection succeeds.
            self.selection_failed = True
            try:
                name = profiles.name_for(command[9:])
            except ValueError:
                return "Invalid profile name. " + self.profile()
            if name not in self.modes:
                return "Unknown or unavailable profile. " + self.profile()
            self.step = scenarios.Step(name, self.step.minutes, self.modes[name])
            self.selection_failed = False
            return self.profile()
        if command == "/start" and self.step and self.selection_failed:
            return "Start skipped. Select a valid profile first."
        if command == "/start":
            # The editor owns the run between two scenario workers as well.
            if w.child is not None or getattr(getattr(w, "scenario_studio", None), "active", False) is True:
                return "Unavailable. A session is already running. Check status or stop it first."
            if not self.step:
                return ("Unavailable. Start is off on this computer. In Phone control, disconnect, "
                        "allow one start, select a profile and timer, then enable again.")
            if w.background.busy:
                return "Unavailable. Wait for the game window to finish opening."
            step = self.step
            if self.target is not None:
                if not phone_game.foreground(w, self.target):
                    return self.focus_hint()
                scenarios.launch_step(w, scenarios.PhonePlan(step, self.target), step.name)
            elif self.ready():
                scenarios.Sequence(w, [step]).launch()
            else:
                return "Unavailable. Reopen the NLMacro background game and enable Start again."
            if not self.repeat:
                self.step = None
            return f"Started · {display_name(step.name)} · {step.minutes} min."
        if command == "/screenshot" and self.can_preview(w.child):
            if time.monotonic() - self.shot_at >= 30:
                self.shot_at = time.monotonic()
                return Preview(w.child, self.host.environment.copy())
            return "Unavailable. One screenshot every 30 s."
        if command == "/screenshot":
            return ("Unavailable. Screenshots require an active macro in NLMacro’s background game "
                    "and local screenshot permission.")
        if command == "/status":
            return f"NLMacro · {run.status()} · {run.clocks()['elapsed']}"
        if command == "/stats":
            c = run.counts
            summary = f"Caught {c['caught']} · Sold {c['sold']} · FP {c['points']} · Quests {c['claimed']}"
            summary += f" · Spent FP {c['spent']} · Net FP {c['points'] - c['spent']}"
            if c['unpriced']:
                summary += f" · Sales with unknown FP {c['unpriced']}"
            return summary
        if command in ("/rejoin", "/rejoin status", "/rejoin now"):
            return self.recovery(command == "/rejoin now")
        return "Unavailable. Check local permissions and the background window."

    def tick(self, info):
        if self.cancel.is_set() or self.w.closing:
            self.cancel.set()
            return
        self.sync_disarm()
        try:
            commands, reply, queued, expected = self.incoming.get_nowait()
        except Empty:
            return
        if reply is None:
            info.set(commands)
            return
        results = []
        for command in commands:
            if self.cancel.is_set():
                break
            limit = STOP_WAIT if command == "/stop" else COMMAND_WAIT
            if time.monotonic() >= queued + limit:
                if command == "/stop":
                    results.append(STOP_EXPIRED)
                elif command == "/disarm" and self.disarmed.is_set():
                    results.append(DISARMED)
                continue
            try:
                if command == "/stop" and (expected is None or not expected.applies(self.w)):
                    result = STOP_CHANGED
                else:
                    result = self.act(command)
            except Exception:
                result = "Local command failed."
            results.append(result)
        if results:
            info.set(text("Подключено. Последняя команда", "Connected. Last command")
                     + " · " + commands[len(results) - 1].split()[0])
        reply.put(results)

    def api(self, path, data=None, image=None):
        return request(path, data, image, token=self.token)

    def answer(self, commands, *, stop_sent=None):
        # Revocation is final for this permission grant, even if Tk is stalled.
        # Only Tk changes the selected step, controls the game or updates the UI.
        if "/disarm" in commands and self.step is not None:
            self.disarmed.set()
        now = time.monotonic()
        stopping = "/stop" in commands
        expected = None
        if stopping:
            # Recheck both races in Tk. A new run may start before the poll
            # returns or while this command is waiting in the controller queue.
            sent = now if stop_sent is None else now - (time.time() - stop_sent)
            expected = StopRequest(stop_target(self.w)[0], sent)
        timeout = STOP_WAIT if stopping else COMMAND_WAIT
        reply = Queue()
        self.incoming.put((commands, reply, now, expected))
        try:
            results = reply.get(timeout=timeout + 1)
        except Empty:
            results = []
            if stopping:
                results.append(STOP_EXPIRED)
            if "/disarm" in commands and self.disarmed.is_set():
                results.append(DISARMED)
        lines = []
        image = child = None
        for result in results:
            if isinstance(result, Preview):
                if not self.can_preview(result.child):
                    continue
                try:
                    image = capture(result.environment)
                    child = result.child
                    result = "Sol’s RNG"
                except Exception:
                    result = "Game preview unavailable."
            lines.append(result)
        if not lines:
            return None
        content = "\n".join(lines)
        # Discord measures its message limit in UTF-16 units, including emoji.
        encoded = content.encode("utf-16-le")
        if len(encoded) > 4000:
            content = encoded[:3998].decode("utf-16-le", errors="ignore") + "…"
        data = {"content": content, "allowed_mentions": {"parse": []}, "flags": 4}
        return data, image, child

    def notice(self, message):
        self.incoming.put((message, None, None, None))

    def serve(self):
        inbox = None
        replies = deque(maxlen=16)
        post_at = 0
        backoff = 3
        while not self.cancel.is_set():
            try:
                if inbox is None:
                    channel = self.api("/users/@me/channels", {"recipient_id": self.owner})
                    if self.cancel.is_set():
                        return
                    inbox = Inbox(self.owner, channel, self.api)
                else:
                    commands = inbox.poll()
                    if commands and not self.cancel.is_set():
                        reply = self.answer(commands, stop_sent=inbox.stop_sent)
                        if reply:
                            if "/stop" in commands or "/disarm" in commands:
                                replies.clear()
                            # Never retain a preview across a rate-limit wait.
                            if reply[1] is None or (not replies and time.monotonic() >= post_at):
                                replies.append((reply, False))
                if replies and not self.cancel.is_set() and time.monotonic() >= post_at:
                    reply, retried = replies.popleft()
                    data, image, child = reply
                    if image is None or self.can_preview(child):
                        try:
                            self.api(inbox.path, data, image)
                        except DiscordError as exc:
                            if exc.status != 429:
                                raise
                            # Only the delivery is retried. Always poll the
                            # inbox before a retry, so Stop can supersede it.
                            if image is None and not retried:
                                replies.appendleft((reply, True))
                            if exc.global_limit:
                                raise
                            post_at = time.monotonic() + max(1, exc.delay)
                            self.notice(text("Discord 429 · ответы на паузе, команды принимаются.",
                                             "Discord 429 · replies paused, still receiving commands."))
            except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
                status = exc.status if isinstance(exc, DiscordError) else None
                if (status is not None and status < 500 and status not in (408, 429)) or (
                        status is None and not isinstance(exc, (OSError, HTTPException, json.JSONDecodeError))):
                    self.failure = text("Нет подключения. Проверь токен, ID и доступ к личке бота.",
                                        "Disconnected. Check token, ID and bot DM access.")
                    return
                delay = max(1, exc.delay) if status == 429 else backoff
                backoff = min(backoff * 2, 60)
                self.connected = False
                # A failed poll can hide a pending Disarm. Do not accept a Start
                # from the outage, even if it is the only fresh DM on reconnect.
                if self.step is not None:
                    self.disarmed.set()
                reason = "Discord 429" if status == 429 else text("Сбой связи", "Connection failed")
                self.notice(f"{reason} · " + text(f"повтор через {delay} с", f"retry in {delay} s"))
                if self.cancel.wait(delay):
                    return
                continue
            except Exception:
                self.failure = text("Управление отключено. Повтори подключение.",
                                    "Phone control disconnected. Try reconnecting.")
                return
            if not self.connected:
                if self.disarmed.is_set():
                    self.notice(text("Связь восстановлена. Для запуска заново дай разрешение на ПК.",
                                     "Reconnected. Re-enable Start locally."))
                else:
                    self.notice(text("Подключено. Команды принимаются в личных сообщениях.",
                                     "Connected. Send commands by direct message."))
                self.connected = True
            backoff = 3
            if self.cancel.wait(3):
                return


def show(w):
    if season.STAGE >= 6:
        from remote_dialog import show_dialog
        show_dialog(w, _owner, _token)



def enable_paired(w, *, consent=None):
    """Tk only. A single explicit opt-in binds minimal controls to this worker."""
    global _paired_consent
    allowed = _paired_consent if consent is None else consent
    _paired_consent = False
    if (season.STAGE < 6 or allowed is not True or w.closing or w.child is None
            or w.stop_requested or w.child.poll() is not None):
        return False
    dialog = getattr(w, "remote_dialog", None)
    if dialog and dialog.winfo_exists():
        return False
    from remote_dialog import show_dialog
    return show_dialog(w, _owner, _token, minimal=True)
