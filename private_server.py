"""Validate and normalize Roblox private-server links."""
import re
from urllib.parse import parse_qs, urlsplit, urlunsplit
from localization import tr

PLACE_ID = "15532962292"
ROBLOX_HOSTS = {"roblox.com", "www.roblox.com", "web.roblox.com"}


def _parse_link(url):
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        parts = None
    if (not parts or parts.scheme != "https" or parts.netloc.lower() not in ROBLOX_HOSTS
            or parts.fragment or any(char.isspace() or ord(char) < 32 or char in "<>" for char in url)
            or len(url) > 1000):
        raise ValueError(tr("Вставь HTTPS-ссылку Roblox на приватный сервер во вкладке «Уведомления»."))
    query = parse_qs(parts.query, keep_blank_values=True)
    if parts.path.rstrip("/") in ("/share", "/share-links") and query.get("type") == ["Server"]:
        code = query.get("code", [])
        if len(code) == 1 and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", code[0]):
            return url, urlunsplit(parts._replace(path="/share-links"))
    if re.fullmatch(rf"/games/{PLACE_ID}(?:/[^/]*)?/?", parts.path):
        code = query.get("privateServerLinkCode", [])
        if len(code) == 1 and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", code[0]):
            return url, url
    raise ValueError(tr("Нужна ссылка «Share Server» или ссылка Sol’s RNG с privateServerLinkCode."))


def server_link(url):
    return _parse_link(url)[0]


def browser_url(url):
    return _parse_link(url)[1]


def game_uri(url, client):
    """Translate a validated private-server URL for the local Flatpak client."""
    parts = urlsplit(server_link(url))
    query = parse_qs(parts.query)
    if parts.path.rstrip("/") in ("/share", "/share-links"):
        if client == "nightcap":
            raise ValueError(tr("Для Nightcap нужна прямая ссылка с privateServerLinkCode. "
                                "Сними галочку и выбери приватный сервер в игре через Servers."))
        return "roblox://navigation/share_links?code=" + query["code"][0] + "&type=Server"
    return "roblox://experiences/start?placeId=" + PLACE_ID + "&linkCode=" + query["privateServerLinkCode"][0]
