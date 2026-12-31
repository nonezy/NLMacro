"""Owner-bound Discord relay. Pairing is durable, command permissions never are."""
import base64
from collections import deque
from dataclasses import asdict, dataclass
from http.client import HTTPException, HTTPSConnection
import json
import os
import re
import stat
import time

import desktop_config
from remote_control import ID, Session, display_name, sent_at, text, valid_command
import season


HOST = "nlmacro-beta.crashback813.workers.dev"
COMMANDS = {"/status", "/stats", "/stop"}
POLL = 4
DRAIN_POLL = .2
MAX_DRAIN = 5
HEARTBEAT = 40


class CloudError(Exception):
    """Fixed status only. Never include a response, code or credentials in an error."""
    def __init__(self, status=0, retry=0):
        super().__init__("NLMacro relay unavailable")
        self.status, self.retry = status, retry


def is_hex(value, size):
    return isinstance(value, str) and len(value) == size and re.fullmatch("[0-9a-f]+", value)


def pair_code(value):
    value = value.strip().lower()
    code = value.replace("-", "")
    if not is_hex(code, 24) or not re.fullmatch("[0-9a-f]+(?:-[0-9a-f]+)*", value):
        raise CloudError(400)
    return code


def post(action, data, token=None, *, guard=None):
    """One bounded JSON request to a fixed HTTPS origin. Never follow redirects."""
    headers = {"Content-Type": "application/json", "User-Agent": f"NLMacro/{season.VERSION}"}
    if action == "pair" and token is None:
        pass
    elif action in {"open", "poll", "reply", "close", "unlink"} and is_hex(token, 64):
        headers["Authorization"] = "Bearer " + token
    else:
        raise CloudError(400)
    connection = HTTPSConnection(HOST, timeout=7)
    try:
        body = json.dumps(data, separators=(",", ":")).encode()
        # Connecting and encoding a JPEG may take time. Verify the same live
        # game again immediately before giving its bytes to the socket.
        if guard:
            connection.connect()
            if not guard():
                return None
        connection.request("POST", "/phone/" + action, body=body, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            retry = response.getheader("Retry-After") or ""
            delay = int(retry) if re.fullmatch(r"[0-9]{1,6}", retry) else 0
            raise CloudError(response.status, delay)
        result = json.loads(response.read(32768))
        if not isinstance(result, dict):
            raise CloudError(400)
        return result
    except (OSError, HTTPException, ValueError, RecursionError):
        raise CloudError() from None
    finally:
        connection.close()


@dataclass(frozen=True, repr=False)
class Device:
    token: str
    owner: str
    device: str
    id: str

    def __post_init__(self):
        if not (is_hex(self.token, 64) and is_hex(self.id, 16)
                and isinstance(self.owner, str) and ID.fullmatch(self.owner)
                and isinstance(self.device, str) and 1 <= len(self.device) <= 64
                and self.device.isprintable() and self.device.strip()):
            raise CloudError(400)


def path():
    return desktop_config.CONFIG.with_name(f"phone-{season.SUFFIX}.json")


def load():
    """Reject symlinks, non-private permissions and malformed local credentials."""
    try:
        fd = os.open(path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(fd)
            if (not stat.S_ISREG(meta.st_mode) or stat.S_IMODE(meta.st_mode) != 0o600
                    or meta.st_uid != os.getuid() or meta.st_nlink != 1 or meta.st_size > 2048):
                raise CloudError(400)
            return Device(**json.loads(stream.read(2048)))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, RecursionError):
        raise CloudError(400) from None


def forget(device):
    if load() == device:
        path().unlink(missing_ok=True)


def pair(value):
    code = pair_code(value)
    if load() is not None:
        raise CloudError(409)
    try:
        device = Device(**post("pair", {"code": code}))
    except TypeError:
        raise CloudError(400) from None
    try:
        # Same-directory private temporary file and atomic rename, separate
        # from desktop settings, profiles, diagnostics and the game process.
        desktop_config.write_json(path(), asdict(device))
        if load() != device:
            raise CloudError(400)
    except (OSError, CloudError):
        try:
            post("unlink", {}, device.token)
        except CloudError:
            pass
        raise CloudError(400) from None
    return device


def unlink(device):
    try:
        if post("unlink", {}, device.token).get("ok") is not True:
            raise CloudError(400)
    except CloudError as error:
        if error.status not in (401, 403):
            raise
    forget(device)


class CloudSession(Session):
    """Reuse the local Tk command checks, with no access to the private bot."""
    def __init__(self, w, device, *, minimal=False, allow_start=False, images=False, status_only=False, **options):
        if status_only and (minimal or allow_start or images or options.get("rejoin") or options.get("repeat")):
            raise ValueError
        if minimal and (allow_start or images or options.get("rejoin") or w.child is None):
            raise ValueError
        super().__init__(w, allow_start, images, owner="", token="", **options)
        self.device = device
        self.status_only = status_only
        self.bound = w.child if minimal else None
        self.revoked = False
        self.seen = deque(maxlen=256)

    def ended(self):
        return self.bound is not None and (self.w.child is not self.bound or self.bound.poll() is not None)

    def profile_list(self):
        return (text("В /nl profile выбери этот компьютер и укажи точное имя профиля.",
                     "Use /nl profile with this computer and an exact profile name.")
                + "\n" + " · ".join(display_name(name) for name in self.modes))

    def focus_hint(self):
        return text("Оставь исходное окно Nightcap с Sol’s RNG на переднем плане. "
                    "Выбери «К панели» → «Запустить» → «Подтвердить» в новом сообщении. "
                    "Если перезапустил игру, заново разреши запуск на ПК.",
                    "Bring the original Nightcap window with Sol’s RNG to the front. "
                    "Choose Back to panel → Start → Confirm in the new message. "
                    "If Nightcap restarted, enable Start again on the computer.")

    def act(self, command):
        if self.ended() or self.cancel.is_set() or self.w.closing:
            return "Disconnected."
        if self.status_only and command not in ("/status", "/stop"):
            return ("Only Status and Stop are enabled. In Phone control on this computer, "
                    "click Disconnect, choose permissions and enable control again.")
        if self.bound is not None and command not in COMMANDS:
            return "This session allows only status, stats and stop."
        if command == "/help":
            return (text("Открой /nl panel и выбери компьютер. Для смены профиля укажи его имя "
                         "и устройство в /nl profile. Список компьютеров — /nl devices.",
                         "Open /nl panel and choose a computer. Use /nl profile with the profile name "
                         "and device. List computers with /nl devices.") + "\n" + self.profile())
        return super().act(command)

    def handle(self, session, response):
        rows = response.get("commands")
        if not isinstance(rows, list) or len(rows) > 1:
            raise CloudError(400)
        if not rows:
            return
        row = rows[0]
        if not isinstance(row, dict):
            raise CloudError(400)
        ident = row.get("id")
        command = row.get("command")
        if (not isinstance(ident, str) or not ID.fullmatch(ident) or ident in self.seen
                or not isinstance(command, str) or not valid_command(command)):
            return
        # Mark consumed before dispatch. A lost reply must never repeat /start.
        self.seen.append(ident)
        result = self.answer([command], stop_sent=sent_at(ident) if command == "/stop" else None)
        if not result or self.cancel.is_set():
            return True
        data, image, child = result
        payload = {"session": session, "id": ident, "text": data["content"]}
        if image is not None:
            if not self.can_preview(child):
                return True
            payload["image"] = base64.b64encode(image).decode("ascii")
            if self.can_preview(child):
                post("reply", payload, self.device.token, guard=lambda: self.can_preview(child))
        elif not self.cancel.is_set():
            post("reply", payload, self.device.token)
        return True

    def serve(self):
        session = None
        try:
            if self.cancel.is_set() or self.ended():
                return
            opened = post("open", {}, self.device.token)
            if not is_hex(opened.get("session"), 32):
                raise CloudError(400)
            session = opened["session"]
            self.loop(session)
        except CloudError as error:
            if error.status in (401, 403):
                self.revoked = True
                try:
                    forget(self.device)
                except (CloudError, OSError):
                    pass
                self.failure = text("Привязка отозвана. Получи новый код /nl pair.",
                                    "Pairing revoked. Get a new /nl pair code.")
            elif error.status == 409:
                self.failure = text("Сеанс завершён. Подключись снова.", "Session ended. Reconnect.")
            else:
                self.failure = text("Бот NLMacro недоступен. Повтори подключение.",
                                    "NLMacro bot unavailable. Try reconnecting.")
        except Exception:
            self.failure = text("Управление отключено. Повтори подключение.",
                                "Phone control disconnected. Try reconnecting.")
        finally:
            self.connected = False
            if session and not self.revoked:
                try:
                    post("close", {"session": session}, self.device.token)
                except CloudError:
                    pass

    def loop(self, session):
        delay = POLL
        drained = 0
        heartbeat = time.monotonic()
        active = text("Подключено. Открой /nl panel в личке с NLMacro.",
                      "Connected. Open /nl panel in your NLMacro DMs.")
        self.connected = True
        self.notice(active)
        while not self.cancel.wait(delay):
            if self.ended():
                return
            if time.monotonic() - heartbeat >= HEARTBEAT:
                raise CloudError(409)
            try:
                response = post("poll", {"session": session}, self.device.token)
                if self.cancel.is_set() or self.ended():
                    return
                if time.monotonic() - heartbeat >= HEARTBEAT:
                    raise CloudError(409)
                heartbeat = time.monotonic()
                self.connected = True
                try:
                    handled = self.handle(session, response)
                except CloudError as error:
                    if error.status != 410:
                        raise
                    handled = True  # Late reply. Never run this action again.
                if delay > POLL:
                    self.notice(active)
                # The relay grants one job per poll. Drain a short burst before
                # the 15-second deadline, then return to the idle interval.
                drained = drained + 1 if handled and drained < MAX_DRAIN else 0
                delay = DRAIN_POLL if drained else POLL
            except CloudError as error:
                drained = 0
                if error.status == 410:
                    # An interaction can already have been acknowledged by the relay.
                    delay = POLL
                    continue
                if error.status not in (0, 408, 429) and error.status < 500:
                    raise
                self.connected = False
                delay = max(error.retry, min(12, max(POLL, delay) * 2))
                if time.monotonic() + delay - heartbeat >= HEARTBEAT:
                    raise CloudError(409)
                self.notice(text(f"Нет связи. Повтор через {delay} с.", f"Offline. Retrying in {delay} s."))
