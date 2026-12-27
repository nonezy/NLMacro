"""Local settings for the desktop launcher."""
import json
import os
from pathlib import Path
import tempfile

from desktop_environment import DESKTOP_MODES

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mmacro-linux" / "desktop.json"
KEYBOARD_LAYOUTS = ("QWERTY", "QWERTZ")
CLICK_ENGINES = ("evdev", "ydotool")
LANGUAGES = {"ru": "Русский", "en": "English"}
THEMES = ("dark", "light")
PC_SPEEDS = tuple(step / 10 for step in range(5, 21))
PACE_ACTIONS = ("aura", "memory", "board", "fishing", "sale", "controllers")
PACE_KEYS = tuple(f"pace_{action}" for action in PACE_ACTIONS)
QUEST_KINDS = {
    "aura": "Охота за аурами",
    "biome": "Прорыв в биоме",
    "meditation": "Медитация",
    "fishing": "Рыбалка",
    "delivery": "Доставка",
    "resonance": "Резонанс",
    "player": "Охота на игроков",
    "clovers": "Клевер",
    "jester": "Джестер",
}
QUEST_TITLES = {
    "aura": [f"{tier} Hunt" for tier in ("Basic", "Epic", "Unique", "Legendary", "Mythic")],
    "biome": [f"{name} Breakthrough" for name in (
        "Windy", "Snowy", "Rainy", "Sandstorm", "Hell", "Starfall", "Corruption", "Null", "Heaven")],
    "meditation": ["Meditation I", "Meditation II"],
    "fishing": ["River Angler", "Minnow Rookie", "Deep-Sea Hunter", "Legendary Fisher"],
    "delivery": [f"Delivery {level}" for level in ("I", "II", "III", "IV", "V")],
    "resonance": [f"Resonance of {name}" for name in (
        "Wind", "Frost", "Sea", "Sand", "Flame", "Star", "Darkness", "Corruption")],
    "player": ["Player Hunt"],
    "clovers": ["A symbol of luck"],
    "jester": ["Finding a person"],
}
LEGACY_OTHER_QUESTS = ("clovers", "jester")
QUEST_NAMES = tuple(title for names in QUEST_TITLES.values() for title in names)
DEFAULT_QUESTS = ("aura", "biome", "meditation")
BIOME_HOLDS = {
    name: "hold_" + name.lower().replace(" ", "_")
    for name in ("NORMAL", "WINDY", "RAINY", "SNOWY", "SAND STORM", "HELL", "STARFALL",
                 "CORRUPTION", "NULL", "HEAVEN")
}
MERCHANT_NOTICES = {"Mari": "notify_mari", "Rin": "notify_rin", "Jester": "notify_jester"}
ACTIVITY_LABELS = {
    "notify_stages": "Этапы работы макроса",
    "capture_stages": "Снимки этапов на диске (без автоудаления)",
    "notify_quests": "Принятые задания и собранные награды",
    "notify_memory": "Результат Memory Match",
    "notify_rejoin": "Успешное возвращение в игру",
    "notify_summary": "Итоги сеанса при остановке",
}
SUMMARY_MINUTES = (0, 15, 30, 60, 120)
NOTIFICATION_LABELS = {
    "notify_biome_start": "Начало биома",
    "notify_biome_end": "Окончание биома",
    "notify_mari": "Прибытие Мари (Mari)",
    "notify_rin": "Прибытие Рин (Rin)",
    "notify_jester": "Прибытие Джестера (Jester)",
    "notify_br": "Успешное использование Biome Randomizer",
    "notify_sc": "Успешное использование Strange Controller",
    "notify_crash": "Краш-лог без личных данных",
    "notify_status": "Запуск и остановка макроса",
    **ACTIVITY_LABELS,
}
DEFAULTS = {
    "desktop_mode": "auto",
    "click_engine": "evdev",
    "language": "ru",
    "theme": "dark",
    "keyboard_layout": "QWERTY",
    "pc_speed": 1.0,
    **dict.fromkeys(PACE_KEYS, 0.0),  # Zero inherits the device speed when a session starts.
    "fishing": True,
    "record_stats": True,
    "memory_match": False,
    "quest_board": False,
    "quest_claim": False,
    "quest_skip": "",
    **{f"quest_{kind}": kind in DEFAULT_QUESTS for kind in QUEST_KINDS},
    "biome_randomizer": True,
    "strange_controller": True,
    **dict.fromkeys(BIOME_HOLDS.values(), False),
    "anti_afk": False,
    "anti_afk_interval": 60,
    "vip": False,
    "sell_every": 25,
    "sell_on_start": True,
    "unequip_once": True,
    "sell_limit": 0,
    "discord": False,
    "webhook_url": "",
    "webhook_url_2": "",
    "private_server": "",
    "proxy_port": "2080",
    "merchant_chat_ocr": True,
    **dict.fromkeys(NOTIFICATION_LABELS, True),
    **dict.fromkeys(ACTIVITY_LABELS, False),
    "summary_minutes": 0,
}


def migrate_quest_kinds(settings):
    """Split the former combined choice without overriding individual settings."""
    if type(settings.get("quest_other")) is bool:
        enabled = settings.pop("quest_other")
        for kind in LEGACY_OTHER_QUESTS:
            settings.setdefault(f"quest_{kind}", enabled)


def quest_kinds(settings):
    return tuple(kind for kind in QUEST_KINDS if settings[f"quest_{kind}"])


def skipped_quests(value):
    """Canonical board titles only, so a filter typo can't silently enable a quest."""
    if not isinstance(value, str):
        raise ValueError
    names = {name.strip() for name in value.split(",") if name.strip()}
    if names.difference(QUEST_NAMES):
        raise ValueError
    return names


def held_biomes(settings):
    return tuple(name for name, key in BIOME_HOLDS.items() if settings[key])


def load():
    source = CONFIG if CONFIG.exists() else CONFIG.with_name("desktop.json")
    try:
        with source.open(encoding="utf-8") as file:
            saved = json.load(file)
    except (OSError, ValueError):
        return DEFAULTS.copy()
    if not isinstance(saved, dict):
        return DEFAULTS.copy()
    migrate_quest_kinds(saved)
    if type(saved.get("items")) is bool:
        for key in ("biome_randomizer", "strange_controller"):
            saved.setdefault(key, saved["items"])
    settings = {key: saved[key] if type(saved.get(key)) is type(value) else value
                for key, value in DEFAULTS.items()}
    if "sell_limit" in saved and type(saved["sell_limit"]) is not int:
        # A damaged limit must not silently expand to selling every fish.
        settings["sell_limit"] = -1
    if "quest_skip" in saved and not isinstance(saved["quest_skip"], str):
        settings["quest_skip"] = "?"
    if settings["desktop_mode"] not in DESKTOP_MODES:
        settings["desktop_mode"] = DEFAULTS["desktop_mode"]
    if settings["click_engine"] not in CLICK_ENGINES:
        settings["click_engine"] = DEFAULTS["click_engine"]
    if settings["keyboard_layout"] not in KEYBOARD_LAYOUTS:
        settings["keyboard_layout"] = DEFAULTS["keyboard_layout"]
    if settings["language"] not in LANGUAGES:
        settings["language"] = DEFAULTS["language"]
    if settings["theme"] not in THEMES:
        settings["theme"] = DEFAULTS["theme"]
    for key in ("pc_speed", *PACE_KEYS):
        speed = saved.get(key)
        settings[key] = float(speed) if type(speed) in (int, float) and speed in PC_SPEEDS else DEFAULTS[key]
    if settings["anti_afk_interval"] < 1:
        settings["anti_afk_interval"] = DEFAULTS["anti_afk_interval"]
    if settings["summary_minutes"] not in SUMMARY_MINUTES:
        settings["summary_minutes"] = 0
    return settings


def save_appearance(language, theme):
    """Persist only appearance changes, preserving other options on disk."""
    if not isinstance(language, str) or language not in LANGUAGES or theme not in THEMES:
        raise ValueError("Invalid language or theme")
    current = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.is_file() else load()
    if not isinstance(current, dict):
        raise ValueError("Invalid configuration")
    if current.get("language") != language or current.get("theme") != theme:
        write_json(CONFIG, {**current, "language": language, "theme": theme})


def save(settings):
    interval = settings.get("anti_afk_interval", DEFAULTS["anti_afk_interval"])
    if type(interval) is not int or interval < 1:
        raise ValueError("anti_afk_interval must be a positive integer")
    for key in PACE_KEYS:
        speed = settings.get(key, 0.)
        if type(speed) not in (int, float) or (speed != 0 and speed not in PC_SPEEDS):
            raise ValueError(f"Invalid menu speed for {key}")
    write_json(CONFIG, settings)


def write_json(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(file.name)
    try:
        with file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
