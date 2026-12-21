"""Read-only preflight. Expose counters and known labels only, never raw log or window data."""
from datetime import datetime, timezone
import os
import time

import biome
import desktop_config
from desktop_environment import DESKTOP_MODES, detect_desktop, uses_xwayland
import game
from localization import tr
from merchant_watch import arrival_from_log
from roblox_session import RobloxSession
from runtime_paths import VERSION

TAIL = 2 * 1024 * 1024
CLIENTS = {"nightcap": "Nightcap", "sober": "Sober"}


def log_summary(sources):
    source, path = biome.newest_log(sources)
    if path is None:
        return tr("журнал не найден")
    try:
        with path.open("rb") as file:
            st = os.fstat(file.fileno())
            start = max(0, st.st_size - TAIL)
            if start:
                file.seek(start - 1)
                partial = file.read(1) != b"\n"
            data = file.read(TAIL)
            if start and partial:
                data = data.partition(b"\n")[2]
    except OSError:
        return tr("нет доступа к журналу")
    age = max(0, int(time.time() - st.st_mtime))
    rpc = joins = merchants = 0
    epoch = datetime.fromtimestamp(0, timezone.utc)
    for raw in data.split(b"\n")[:-1]:
        if len(raw) > 65536:
            continue
        if b"[BloxstrapRPC]" in raw:
            try:
                rpc += int(bool(biome.name_from_line(raw.decode("utf-8", "replace"))))
            except RecursionError:
                continue
        if b"! Joining game" in raw:
            joins += int(bool(RobloxSession().read(raw.decode("utf-8", "replace")).job))
        if b"[merchant]" in raw.lower():
            merchants += int(bool(arrival_from_log(raw.decode("utf-8", "replace"), epoch, allow_undated=True)))
    label = tr("другой источник")
    for client, name in CLIENTS.items():
        if source in biome.player_sources(client):
            label = name + " Player"
        elif source == biome.WRAPPER_LOG_SOURCES[client] or (client == "nightcap" and source == biome.NATIVE_WRAPPER):
            label = name + " wrapper"
    return tr("{source} · {age} с назад\nBiome RPC {rpc} · Join {joins} · Merchant {merchants}",
              source=label, age=age, rpc=rpc, joins=joins, merchants=merchants)


def active_window(wait):
    end = time.monotonic() + wait
    try:
        while True:
            window = game.desktop.foreground()
            if window is not None:
                return window
            remaining = end - time.monotonic()
            if remaining <= 0:
                return None
            time.sleep(min(remaining, 0.25))
    finally:
        game.desktop.close()


def report(wait=0, *, paths=None):
    custom = tuple(path.expanduser() for path in paths) if paths else ()
    mode = desktop_config.load()["desktop_mode"]
    mode = detect_desktop() if mode == "auto" else mode
    backend = "XWayland" if uses_xwayland(mode=mode) else "Hyprland"
    access = "OK" if os.access("/dev/uinput", os.W_OK) else tr("нет прав на запись")
    desktop = DESKTOP_MODES[mode]
    if desktop != backend:
        desktop += " · " + backend
    lines = [f"NLMacro v{VERSION} · {desktop} · /dev/uinput {access}"]
    if getattr(game.desktop, "background", False) is True:
        lines = [f"NLMacro v{VERSION} · " + tr("Фоновое окно") + " · Xwayland · XTEST"]
    try:
        window = active_window(wait)
    except Exception:
        # Backends can include arbitrary command output in errors. Do not copy it to a support report.
        lines.append(tr("Окно игры недоступно. Проверь рабочее окружение."))
    else:
        if window and window.client in CLIENTS:
            lines.append(tr("Активное окно · {client} · {width}×{height}", client=CLIENTS[window.client],
                            width=window.width, height=window.height))
            lines.append("")
            lines.append(tr("В игре · ") + log_summary(custom or biome.player_sources(window.client)))
        else:
            lines.append(tr("Переключись в Sober или Nightcap и повтори проверку."))
    lines.append("")
    lines.append(tr("Наблюдение · ") + log_summary(custom or biome.LOG_SOURCES))
    lines.append("")
    lines.append(tr("Счётчики учитывают последние 2 МиБ каждого журнала."))
    return "\n".join(lines)
