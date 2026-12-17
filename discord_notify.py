"""Deliver macro events independently to the configured Discord webhooks."""
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
import json
from queue import Full, Queue
import re
from threading import Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit, urlunsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from desktop_config import MERCHANT_NOTICES
from private_server import server_link as server_link
from localization import tr

DISCORD_HOSTS = {"discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"}
WEBHOOK_FIELDS = ("webhook_url", "webhook_url_2")
BLUE, GREEN, RED = 0x5865F2, 0x00FF00, 0xFF0000

FOOTER = "NLMacro · Nonezyy Linux Macro"
# Embed colors and thumbnails follow Parham's GPL-3.0 BiomeMacro.
BIOME_COLORS = {
    "WINDY": 0xFFFFFF, "RAINY": 0x55925F, "SNOWY": 0xFFFFFF,
    "SAND STORM": 0xFFA500, "HELL": 0xFB4F29, "STARFALL": 0xFFFFFF,
    "CORRUPTION": 0x800080, "NULL": 0x808080, "GLITCHED": 0xFFFF00,
    "DREAMSPACE": 0xFF00FF, "CYBERSPACE": 0x4169E1, "BLOOD RAIN": 0x8B0000,
    "PUMPKIN MOON": 0xFF8C00, "GRAVEYARD": 0x4B0082, "HEAVEN": 0xE7DB43, "NORMAL": 0x00FF00,
}
BIOME_THUMBNAILS = {
    "GLITCHED": "https://i.postimg.cc/mDzwFfX1/GLITCHED.png",
    "CYBERSPACE": "https://i.postimg.cc/1XmrGyz3/image.png",
    "HEAVEN": "https://i.postimg.cc/sgVtg88W/heaven.png",
}


def webhook_endpoint(url):
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        parts = None
    if (not parts or parts.scheme != "https" or parts.netloc.lower() not in DISCORD_HOSTS
            or not re.fullmatch(r"/api/(?:v\d+/)?webhooks/\d+/[\w-]+", parts.path, re.ASCII)
            or parts.fragment):
        raise ValueError(tr("Вставь HTTPS-адрес Discord-вебхука из настроек канала."))
    query = parse_qs(parts.query)
    query["wait"] = ["true"]
    return urlunsplit(parts._replace(query=urlencode(query, doseq=True)))


@dataclass(frozen=True, repr=False)
class Webhook:
    number: int
    endpoint: str
    private_server: str


def checked_endpoint(number, url):
    try:
        return webhook_endpoint(url)
    except ValueError as error:
        raise ValueError(tr("Вебхук {number} · {error}", number=number, error=error)) from None


def webhook_settings(settings):
    server = settings["private_server"].strip()
    link = server_link(server) if server else ""
    hooks = []
    seen = set()
    for number, key in enumerate(WEBHOOK_FIELDS, 1):
        url = settings.get(key, "").strip()
        if not url:
            continue
        endpoint = checked_endpoint(number, url)
        # Host aliases, API versions and ?wait must not duplicate a webhook.
        webhook_id = urlsplit(endpoint).path.split("/")[-2]
        if webhook_id in seen:
            raise ValueError(tr("Вебхук указан дважды. Укажи разные адреса или оставь один."))
        seen.add(webhook_id)
        # Privacy is tied to the field, not the order of the non-empty URLs.
        hooks.append(Webhook(number, endpoint, link if number == 1 else ""))
    if not hooks:
        raise ValueError(tr("Укажи хотя бы один вебхук Discord."))
    return tuple(hooks)


def embed_message(title, color, description=""):
    return {
        "allowed_mentions": {"parse": []},
        "embeds": [{
            "title": title,
            "description": description,
            "color": color,
            "footer": {"text": FOOTER},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }],
    }


def status_payload(starting):
    if starting:
        return embed_message("✅ Monitoring Started", GREEN, "Biome monitoring is now active")
    return embed_message("🛑 Monitoring Stopped", RED, "Biome monitoring has been stopped")


def biome_payload(name, private_server, *, ended=False):
    base = re.sub(r"^\W*EVENT\W*", "", name.upper()).strip(" []")
    title = f"Biome {'Ended' if ended else 'Started'}: {name}"
    description = f"Join the server below:\n{private_server}" if private_server and not ended else ""
    data = embed_message(title, BIOME_COLORS.get(base, BLUE), description)
    if not ended and base != "NORMAL" and base in BIOME_COLORS:
        image = BIOME_THUMBNAILS.get(base) or f"https://maxstellar.github.io/biome_thumb/{quote(base)}.png"
        data["embeds"][0]["thumbnail"] = {"url": image}
    return data


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, newurl):
        return None


def send(endpoint, data):
    request = Request(endpoint, method="POST", data=json.dumps(data).encode("utf-8"),
                      headers={"Content-Type": "application/json", "User-Agent": "NLMacro"})
    opener = build_opener(NoRedirect())
    for attempt in range(2):
        try:
            with opener.open(request, timeout=3) as response:
                return None if response.status in (200, 204) else f"HTTP {response.status}"
        except HTTPError as error:
            if error.code == 429 and attempt == 0:
                try:
                    retry_after = float(json.load(error).get("retry_after", 0))
                except (AttributeError, TypeError, ValueError, OSError):
                    retry_after = 0
                if 0 < retry_after <= 4:
                    time.sleep(retry_after)
                    continue
            return f"HTTP {error.code}"
        except (URLError, OSError, HTTPException):
            return tr("нет ответа от Discord")
    return None


def check_webhook(endpoint):
    """Verify the webhook token using GET without posting to its channel."""
    url = urlunsplit(urlsplit(endpoint)._replace(query=""))
    request = Request(url, headers={"User-Agent": "NLMacro"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=3) as response:
            return None if response.status == 200 else f"HTTP {response.status}"
    except HTTPError as error:
        return f"HTTP {error.code}"
    except (URLError, OSError, HTTPException):
        return tr("нет ответа от Discord")


class _Delivery:
    """One bounded FIFO per destination, including its own Discord rate-limit waits."""

    def __init__(self, hook, log):
        self.hook = hook
        self.log = log
        self.queue = Queue(maxsize=64)
        self.closed = False
        self.worker = Thread(target=self._deliver, name=f"Discord webhook {hook.number}", daemon=True)
        self.worker.start()

    def report(self, text):
        self.log(f"Discord #{self.hook.number} · {text}")

    def enqueue(self, data):
        if self.closed:
            return
        try:
            self.queue.put_nowait(data)
        except Full:
            self.report(tr("Очередь заполнена, уведомление пропущено."))

    def _deliver(self):
        while not self.closed or not self.queue.empty():
            data = self.queue.get()
            if data is None:
                break
            try:
                error = send(self.hook.endpoint, data)
            except Exception:
                # Exceptions from a transport may contain the secret request URL.
                error = tr("ошибка отправки")
            if error:
                self.report(tr("Уведомление не отправлено ({error}).", error=error))
            else:
                self.report(tr("Уведомление отправлено."))

    def finish(self):
        self.closed = True
        try:
            self.queue.put_nowait(None)
        except Full:
            # The worker is already awake and will exit once the FIFO is drained.
            pass


class Notifier:
    def __init__(self, hooks, log, *, events):
        self.events = frozenset(events)
        self.channels = [_Delivery(hook, log) for hook in hooks]

    def _emit(self, event, payload):
        if event in self.events:
            for channel in self.channels:
                channel.enqueue(payload(channel.hook.private_server))

    def emit_status(self, starting):
        self._emit("notify_status", lambda _: status_payload(starting))

    def emit_biome(self, name, *, ended=False):
        event = "notify_biome_end" if ended else "notify_biome_start"
        self._emit(event, lambda link: biome_payload(name, link, ended=ended))

    def emit_merchant(self, name):
        self._emit(MERCHANT_NOTICES[name], lambda link: embed_message(f"Merchant Arrived: {name}", BLUE, link))

    def emit_controller(self, term):
        event = {"biome randomizer": "notify_br", "strange controller": "notify_sc"}[term]
        self._emit(event, lambda _: embed_message(f"{term.title()} Used", GREEN))

    def close(self):
        for channel in self.channels:
            channel.finish()
        deadline = time.monotonic() + 4
        for channel in self.channels:
            channel.worker.join(timeout=max(0, deadline - time.monotonic()))
            if channel.worker.is_alive():
                channel.report(tr("Очередь не успела завершиться."))
