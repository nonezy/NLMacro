"""Send macro events to a configured Discord webhook without blocking gameplay."""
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


def webhook_settings(url, private_server):
    return webhook_endpoint(url), server_link(private_server) if private_server.strip() else ""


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


class Notifier:
    def __init__(self, endpoint, private_server, log, *, events):
        self.endpoint = endpoint
        self.private_server = private_server
        self.log = log
        self.events = frozenset(events)
        self.queue = Queue(maxsize=64)
        self.worker = Thread(target=self._deliver, name="Discord webhook", daemon=True)
        self.worker.start()

    def emit_status(self, starting):
        if "notify_status" in self.events:
            self._enqueue(status_payload(starting))

    def emit_biome(self, name, *, ended=False):
        event = "notify_biome_end" if ended else "notify_biome_start"
        if event in self.events:
            self._enqueue(biome_payload(name, self.private_server, ended=ended))

    def emit_merchant(self, name):
        if MERCHANT_NOTICES[name] in self.events:
            self._enqueue(embed_message(f"Merchant Arrived: {name}", BLUE, self.private_server))

    def emit_controller(self, term):
        event = {"biome randomizer": "notify_br", "strange controller": "notify_sc"}[term]
        if event in self.events:
            self._enqueue(embed_message(f"{term.title()} Used", GREEN))

    def _enqueue(self, data):
        try:
            self.queue.put_nowait(data)
        except Full:
            self.log(tr("Discord: очередь заполнена, уведомление пропущено."))

    def _deliver(self):
        while (data := self.queue.get()) is not None:
            if error := send(self.endpoint, data):
                self.log(tr("Discord: уведомление не отправлено ({error}).", error=error))
            else:
                self.log(tr("Discord: уведомление отправлено."))

    def close(self):
        try:
            self.queue.put(None, timeout=0.2)
        except Full:
            self.log(tr("Discord: очередь не успела завершиться."))
            return
        self.worker.join(timeout=4)
        if self.worker.is_alive():
            self.log(tr("Discord: очередь не успела завершиться."))
