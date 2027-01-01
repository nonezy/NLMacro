"""Deliver macro events independently to the configured Discord webhooks."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import stat
from queue import Full, Queue
import re
from threading import Lock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit, urlunsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from biome_names import KNOWN_BIOMES, base_biome
from desktop_config import MERCHANT_NOTICES, QUEST_NAMES, SUMMARY_MINUTES
from discord_limits import rate_limit
from private_server import server_link as server_link
from localization import tr

DISCORD_HOSTS = {"discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"}
WEBHOOK_FIELDS = ("webhook_url", "webhook_url_2")
BLUE, GREEN, RED = 0x5865F2, 0x00FF00, 0xFF0000

# MMacro concert durations. Estimate only after an observed transition.
CONCERT_SECONDS = {"うっせぇわ": 191, "唱": 189, "踊": 208, "ビバリウム": 271, "モンストロ": 193}
MAX_PNG = 1024 * 1024
FOOTER = "NLMacro · Nonezyy Linux Macro"
# Embed colors and thumbnails follow Parham's GPL-3.0 BiomeMacro.
BIOME_COLORS = {
    "WINDY": 0xFFFFFF, "RAINY": 0x55925F, "SNOWY": 0xFFFFFF,
    "SAND STORM": 0xFFA500, "HELL": 0xFB4F29, "STARFALL": 0xFFFFFF,
    "CORRUPTION": 0x800080, "NULL": 0x808080, "GLITCHED": 0xFFFF00,
    "DREAMSPACE": 0xFF00FF, "CYBERSPACE": 0x4169E1, "HEAVEN": 0xE7DB43, "NORMAL": 0x00FF00,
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
    local_images: bool = False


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
        share = number == 1 or (number == 2 and settings.get("second_webhook_link") is True)
        hooks.append(Webhook(number, endpoint, link if share else "",
                             local_images=settings.get("local_biome_images") is True))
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


def elapsed(seconds):
    hours, seconds = divmod(max(0, int(seconds)), 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def summary_payload(seconds, counts, final):
    c = counts
    lines = [f"Run time · {elapsed(seconds)}",
             f"Biomes · {c['biome']}   Merchants · {c['merchant']}"]
    if c['caught'] or c['failed'] or c['sold']:
        lines.append(f"Caught · {c['caught']}   Lost · {c['failed']}   Groups sold · {c['sold']}")
    if c['uncertain']:
        lines.append(f"Unconfirmed catches · {c['uncertain']}")
    if c['points'] or c['unpriced']:
        points = f"{c['points']:,}" if c["points"] else "—"
        lines.append(f"Confirmed FP · {points}   Sales without a reading · {c['unpriced']}")
    if c['spent']:
        lines.append(f"Spent FP · {c['spent']:,}   Net confirmed FP · {c['points'] - c['spent']:,}")
    lines.append(f"Board checks · {c['board']} complete · {c['board_failed']} failed")
    lines.append(f"Accepted · {c['accepted']}   Rewards · {c['claimed']}")
    if c['invalid_quest'] or c['claim_failed']:
        lines.append(f"Invalid quest · {c['invalid_quest']}   Unconfirmed claims · {c['claim_failed']}")
    if c['rounds']:
        lines.append(f"Memory Match games · {c['rounds']}   Pairs · {c['memory']}")
    if c['br'] or c['sc'] or c['rejoin']:
        lines.append(f"BR · {c['br']}   SC · {c['sc']}   Rejoins · {c['rejoin']}")
    return embed_message("Session summary" if final else "Session update", BLUE, "\n".join(lines))


def biome_payload(name, private_server, *, ended=False):
    base = base_biome(name)
    if base not in KNOWN_BIOMES:
        base, private_server = "UNKNOWN", ""
    name = base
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


def _thumbnail(name):
    """Read only allowlisted PNGs, with bounded decoding and no source metadata."""
    if name not in KNOWN_BIOMES:
        return None
    from PIL import Image
    root = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "nlmacro/biomes"
    try:
        with os.fdopen(os.open(root / f"{name}.png", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PNG:
                return None
            raw = f.read(MAX_PNG + 1)
        if len(raw) > MAX_PNG:
            return None
        with Image.open(BytesIO(raw), formats=["PNG"]) as source:
            if max(source.size) > 1024:
                return None
            pixels = source.convert("RGBA")
            pixels.thumbnail((320, 320))
            pixels.info.clear()
            out = BytesIO()
            pixels.save(out, format="PNG")
            return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _body(data):
    payload = data.copy()
    local = payload.pop("_local_biome", None)
    png = _thumbnail(local) if local else None
    if not png:
        return json.dumps(payload).encode("utf-8"), "application/json"
    boundary = secrets.token_hex(24)
    payload["embeds"] = [dict(payload["embeds"][0], thumbnail={"url": "attachment://biome.png"})]
    payload["attachments"] = [{"id": 0, "filename": "biome.png"}]
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
            f'Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="biome.png"\r\n'
            'Content-Type: image/png\r\n\r\n').encode() + png + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


_global_lock = Lock()
_global_until = 0.


def send(endpoint, data):
    global _global_until
    body, media_type = _body(data)
    request = Request(endpoint, method="POST", data=body,
                      headers={"Content-Type": media_type, "User-Agent": "NLMacro"})
    opener = build_opener(NoRedirect())
    for attempt in range(2):
        with _global_lock:
            wait = _global_until - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            with opener.open(request, timeout=3) as response:
                return None if response.status in (200, 204) else f"HTTP {response.status}"
        except HTTPError as error:
            if error.code == 429:
                with error:
                    delay, shared = rate_limit(error)
                if shared:
                    with _global_lock:
                        _global_until = max(_global_until, time.monotonic() + delay)
                # Each destination has a dedicated FIFO. Even the last
                # failed attempt must hold the next message behind the limit.
                time.sleep(delay)
                if attempt == 0:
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

    _CAPACITY = 64
    # Serialize only producer admission. Network I/O, limits and logging
    # stay outside the lock and never stall a different destination.
    _admission = Lock()

    def __init__(self, hook, log):
        self.hook = hook
        self.log = log
        self.queue = Queue(maxsize=self._CAPACITY + 2)
        self.closed = False
        self.worker = Thread(target=self._deliver, name=f"Discord webhook {hook.number}", daemon=True)
        self.worker.start()

    def report(self, text):
        self.log(f"Discord #{self.hook.number} · {text}")

    def enqueue(self, data, *, final=False):
        # Keep two slots for the final summary and Stopped, in order.
        with self._admission:
            if self.closed:
                return
            if final or self.queue.qsize() < self._CAPACITY:
                try:
                    self.queue.put_nowait(data)
                    return
                except Full:
                    pass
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
        with self._admission:
            if self.closed:
                return
            self.closed = True
            try:
                self.queue.put_nowait(None)
            except Full:
                # The worker is already awake and will exit once the FIFO is drained.
                pass


class Notifier:
    def __init__(self, hooks, log, *, events, summary_minutes=0):
        self.events = frozenset(events)
        self.started = time.monotonic()
        self.rejoined = None
        self.observed = None
        self.observed_since = None
        self.connection = None
        self.period = 60 * summary_minutes if summary_minutes in SUMMARY_MINUTES else 0
        self.next_report = self.started + self.period
        self.counts = Counter()
        self.finished = False
        self.lock = Lock()
        self.channels = [_Delivery(hook, log) for hook in hooks]

    def _emit(self, event, payload, *, final=False):
        if event in self.events:
            for channel in self.channels:
                channel.enqueue(payload(channel.hook.private_server), final=final)

    def emit_crash(self, error):
        import crash_report
        self._emit("notify_crash", lambda _: crash_report.payload(crash_report.describe(error)))

    def emit_status(self, starting):
        if not starting:
            self.poll_summary(final=True)
        self._emit("notify_status", lambda _: status_payload(starting), final=not starting)

    def record_activity(self, kind, n, label):
        """Receive validated game events in memory, even with local recording off."""
        if "notify_summary" in self.events:
            with self.lock:
                self.counts[kind] += n
                if kind == "memory":
                    self.counts["rounds"] += 1
        if kind in ("accepted", "claimed"):
            title = "Quest accepted" if kind == "accepted" else "Quest rewards claimed"
            description = label if label in QUEST_NAMES else ""
            self._emit("notify_quests", lambda _: embed_message(title, GREEN, description))
        elif kind == "memory":
            self._emit("notify_memory", lambda _: embed_message("Memory Match complete", GREEN, f"Pairs · {n}"))
        elif kind == "rejoin":
            self.rejoined = time.monotonic()
            self.connection = None
            self._emit("notify_rejoin", lambda _: embed_message("Rejoined the game", GREEN))

    def poll_summary(self, *, final=False):
        if "notify_summary" not in self.events or (not final and not self.period):
            return
        now = time.monotonic()
        with self.lock:
            if self.finished or (not final and now < self.next_report):
                return
            self.finished = final
            self.next_report = now + self.period
            self._emit("notify_summary", lambda _: summary_payload(now - self.started, self.counts, final),
                       final=final)

    def _time_fields(self, *, observed_for=None, concert=None):
        if "notify_times" not in self.events:
            return []
        now, wall = time.monotonic(), int(time.time())
        fields = [("Observed", f"<t:{wall}:R>"), ("Run time", elapsed(now - self.started))]
        if self.rejoined is not None:
            fields.append(("Since rejoin", elapsed(now - self.rejoined)))
        if observed_for is not None:
            fields.append(("Time observed", elapsed(observed_for)))
        if concert in CONCERT_SECONDS:
            fields.append(("Estimated song end", f"<t:{wall + CONCERT_SECONDS[concert]}:R>"))
        return [{"name": k, "value": v, "inline": True} for k, v in fields]

    def observe_biome(self, current, *, first=False):
        """Suppress aliases and duplicate starts. Never forward untrusted presence text."""
        name = base_biome(current) if current else None
        if name is not None and name not in KNOWN_BIOMES:
            name = "UNKNOWN"
        if self.observed == name:
            return
        previous, since = self.observed, self.observed_since
        self.observed, self.observed_since = name, time.monotonic()
        if first or not name:
            return
        if previous in KNOWN_BIOMES:
            self.emit_biome(previous, ended=True, observed_for=self.observed_since - since)
        if name != "UNKNOWN" or "notify_unknown" in self.events:
            self.emit_biome(name, transition=bool(previous))

    def emit_biome(self, name, *, ended=False, observed_for=None, transition=False):
        event = "notify_biome_end" if ended else "notify_biome_start"
        if event not in self.events:
            return
        base = base_biome(name)
        if base not in KNOWN_BIOMES:
            base = "UNKNOWN"
        fields = self._time_fields(observed_for=observed_for if ended else None,
                                   concert=base if transition and not ended else None)
        for channel in self.channels:
            hook = channel.hook
            data = biome_payload(base, hook.private_server, ended=ended)
            embed = data["embeds"][0]
            if fields:
                embed["fields"] = fields
            if not ended and base in KNOWN_BIOMES and hook.local_images:
                embed.pop("thumbnail", None)
                data["_local_biome"] = base
            channel.enqueue(data)

    def emit_merchant(self, name):
        fields = self._time_fields()

        def payload(link):
            data = embed_message(f"Merchant Arrived: {name}", BLUE, link)
            if fields:
                data["embeds"][0]["fields"] = fields
            return data

        self._emit(MERCHANT_NOTICES[name], payload)

    def emit_connection(self, state):
        if self.connection == state:
            return
        title, note = {
            "waiting": ("Waiting for Roblox to reconnect", "Game actions are paused."),
            "failed": ("Could not confirm rejoin", "Check the game window before restarting."),
            "changed": ("Roblox log changed", "Restart after joining the game."),
        }[state]
        self.connection = state
        self._emit("notify_connection", lambda _: embed_message(title, BLUE if state == "waiting" else RED, note))

    def emit_aura(self, name, odds):
        self._emit("notify_aura", lambda _: embed_message("Equipped aura", BLUE,
                                                         f"{name} · Estimated rarity 1 in {odds:,}"))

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
