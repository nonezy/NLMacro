"""Read-only preflight. Expose counters and known labels only, never raw log or window data."""
from datetime import datetime, timezone
import os
import shutil
import time

import biome
import desktop_config
from desktop_environment import DESKTOP_MODES, backend_name, background_server, detect_desktop, session_type, uses_uinput
import game
from localization import tr
from merchant_watch import arrival_from_log
from roblox_session import RobloxSession
from runtime_paths import VERSION

TAIL = 2 * 1024 * 1024
CLIENTS = {"nightcap": "Nightcap"}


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


def display_report(mode):
    """Report only fixed labels, never socket names, user paths or display numbers."""
    if getattr(game.desktop, "background", False) is True:
        server = "Xephyr" if os.environ.get("NLMACRO_WINDOW_SERVER") == "Xephyr" else "Xwayland"
        return [f"NLMacro v{VERSION} · " + tr("Фоновое окно") + f" · {server} · XTEST"]
    detected = detect_desktop()
    backend = backend_name(mode=mode)
    protocol = {"x11": "X11", "wayland": "Wayland"}.get(session_type())
    labels = [DESKTOP_MODES[detected]]
    if protocol and protocol not in labels:
        labels.append(protocol)
    if mode != "auto" and mode != detected:
        labels.append(tr("Вручную · {mode}", mode=DESKTOP_MODES[mode]))
    if backend not in labels:
        labels.append(backend)
    if backend != "Hyprland":
        labels.append("XTEST")
    lines = [f"NLMacro v{VERSION} · " + " · ".join(labels)]
    if uses_uinput(backend):
        access = "OK" if os.access("/dev/uinput", os.W_OK) else tr("нет прав на запись")
        lines.append(f"/dev/uinput · {access}")
    if backend == "Hyprland":
        missing = [tool for tool in ("hyprctl", "grim") if not shutil.which(tool)]
        if missing:
            lines.append(tr("Не найдены команды: ") + ", ".join(missing))
    elif not os.environ.get("DISPLAY"):
        if detected == "niri":
            lines.append(tr("Нет DISPLAY. Проверь xwayland-satellite в niri или используй фоновое окно."))
        elif detected in ("sway", "swayfx"):
            lines.append(tr("Нет DISPLAY. Проверь параметр xwayland enable в Sway или используй фоновое окно."))
        else:
            lines.append(tr("Нет DISPLAY для X11. Проверь XWayland или запусти игру в фоновом окне NLMacro."))
    server = background_server()
    tools = [server, "flatpak"]
    missing = [tool for tool in tools if not shutil.which(tool)]
    lines.append(tr("Фоновое окно") + " · " + (tr("Не найдены команды: ") + ", ".join(missing)
                                             if missing else " + ".join(tools)))
    return lines


def report(wait=0, *, paths=None):
    custom = tuple(path.expanduser() for path in paths) if paths else ()
    lines = display_report(desktop_config.load()["desktop_mode"])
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
            lines.append(tr("Переключись в Nightcap и повтори проверку."))
    lines.append("")
    lines.append(tr("Наблюдение · ") + log_summary(custom or biome.LOG_SOURCES))
    lines.append("")
    lines.append(tr("Счётчики учитывают последние 2 МиБ каждого журнала."))
    return "\n".join(lines)


def export_zip(path, stage, running):
    """Export fixed diagnostic labels from the log, without copying free text."""
    import re
    from pathlib import Path
    from zipfile import ZIP_DEFLATED, ZipFile

    from live_session import STAGES

    warnings = {
        "aura_storage_unrecognized", "aura_unequip_unconfirmed", "bite_no_bar",
        "bite_no_bar_timeout", "cast_button_lost", "cast_not_taken", "cast_skipped",
        "catch_failed", "catch_window_closed", "catch_window_unconfirmed", "failsafe",
        "flarg_no_prompt", "flarg_unreached", "sale_not_cleared", "sell_all_unverified",
        "sell_confirm_missing", "sell_confirm_stuck", "sell_incomplete",
        "sell_selection_unverified", "sell_shop_not_opened", "sell_tab_unverified",
    }
    fixed_events = {
        "Could not check the whole board. Retrying in 15 minutes.": "board_check_incomplete",
        "Не удалось проверить всю доску. Повторю через 15 минут.": "board_check_incomplete",
        "The macro stopped.": "macro_stopped",
        "Макрос остановлен.": "macro_stopped",
    }
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    events = []
    try:
        with (state / "mmacro-linux/mmacro.log").open("rb") as log:
            offset = max(0, os.fstat(log.fileno()).st_size - 256 * 1024)
            log.seek(offset)
            recent = log.read(256 * 1024).decode("utf-8", "replace").splitlines()
    except OSError:
        recent = []
    for line in recent:
        stamp, _, message = line.partition(" ")
        if not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}", stamp):
            continue
        if message.startswith("WARN "):
            code = message[5:].partition(" ")[0]
            event = code if code in warnings else None
        elif message.startswith(("NLMacro error:", "Ошибка NLMacro:")):
            event = "macro_error"
        else:
            event = fixed_events.get(message)
        if event:
            events.append(f"{stamp} {event}")
    phase = stage if stage in STAGES else "unknown"
    summary = f"{report()}\n\nRunning: {bool(running)}\nStage: {phase}\n"
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("diagnostics.txt", summary)
        archive.writestr("events.txt", "\n".join(events[-100:]))
