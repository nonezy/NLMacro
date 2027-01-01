"""Local settings for the desktop launcher."""
import json
import os
from pathlib import Path
import tempfile

import season
from season import AURA_FLOORS
from desktop_environment import DESKTOP_MODES

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mmacro-linux" / f"desktop-{season.SUFFIX}.json"
KEYBOARD_LAYOUTS = ("QWERTY", "QWERTZ")
CLICK_ENGINES = ("evdev", "ydotool")
LANGUAGES = {"ru": "Русский", "en": "English"}
PC_SPEEDS = tuple(step / 10 for step in range(5, 21))
STAR_FILTERS = {level: f"skip_stars_{level}" for level in range(1, 6)}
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
    "notify_eden": "Обнаружение Eden",
    "notify_aura": "Смена экипированной ауры",
    "notify_unknown": "Новые событийные биомы",
    "notify_times": "Время в уведомлениях",
    "notify_connection": "Ожидание входа и ошибки переподключения",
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
PACE_ACTIONS = ("aura", "memory", "board", "fishing", "sale", "controllers")

DEFAULTS = {
    **season.DEFAULTS,
    **{f"pace_{action}": 0.0 for action in PACE_ACTIONS},
    "desktop_mode": "auto",
    "launch_client": "Nightcap",
    "click_engine": "evdev",
    "language": "ru",
    "theme": "dark",
    "keyboard_layout": "QWERTY",
    "pc_speed": 1.0,
    "fishing": True,
    "record_stats": True,
    "memory_match": False,
    "quest_board": False,
    "quest_claim": False,
    "quest_skip": "",
    **dict.fromkeys(STAR_FILTERS.values(), False),
    **{f"quest_{kind}": kind in DEFAULT_QUESTS for kind in QUEST_KINDS},
    "biome_randomizer": True,
    "strange_controller": True,
    **dict.fromkeys(BIOME_HOLDS.values(), False),
    "anti_afk": False,
    "anti_afk_interval": 60,
    "vip": False,
    "sell_every": 25,
    "finish_batch": False,
    "sell_on_start": True,
    "unequip_once": True,
    "sell_limit": 0,
    "discord": False,
    "webhook_url": "",
    "webhook_url_2": "",
    "private_server": "",
    "proxy_port": "2080",
    "merchant_chat_ocr": False,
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


REVIEW = "Настройки повреждены. Автоматические действия отключены. Проверь и сохрани настройки перед запуском."


class NeedsReview(dict):
    """A readable draft. Never persist a marker in the user's settings."""
    def __init__(self, settings):
        super().__init__(settings)
        actions = (*season.RESOURCE_ACTIONS, "merchant_auto", "merchant_expchat",
                   "fishing", "sell_on_start", "unequip_once", "biome_randomizer",
                   "strange_controller", "anti_afk", "daily_rewards", "auto_play",
                   "auto_rejoin", "memory_match", "quest_board", "quest_claim",
                   "discord", "second_webhook_link", "eden_watch", "clip_eden")
        self.update(dict.fromkeys(actions, False))
        self.update(keep_aura=0, clip_aura=0)


def _unique(entries):
    result = dict(entries)
    if len(result) != len(entries):
        raise ValueError("Duplicate settings")
    return result


def load():
    source = CONFIG
    if not source.exists():
        # First launch only. Keep the existing 0.1.6 hotfix profile read-only.
        previous = CONFIG.with_name("desktop-016-beta1.json")
        source = previous if previous.exists() else CONFIG.with_name("desktop.json")
    try:
        with source.open(encoding="utf-8") as file:
            saved = json.load(file, object_pairs_hook=_unique)
    except FileNotFoundError:
        return NeedsReview(DEFAULTS) if source.is_symlink() else DEFAULTS.copy()
    except (OSError, ValueError, RecursionError):
        return NeedsReview(DEFAULTS)
    if not isinstance(saved, dict) or not saved:
        return NeedsReview(DEFAULTS)
    migrate_quest_kinds(saved)
    if type(saved.get("items")) is bool:
        for key in ("biome_randomizer", "strange_controller"):
            saved.setdefault(key, saved["items"])
    settings = {key: saved[key] if type(saved.get(key)) is type(value) else value
                for key, value in DEFAULTS.items()}
    # A damaged restriction must never fall back to "unlimited" or enable
    # an action by inheriting a first-run default. Older fields may be absent.
    damaged = (not DEFAULTS.keys() & saved.keys() or
               any(key in saved and type(saved[key]) is not type(value)
                   for key, value in DEFAULTS.items() if type(value) in (bool, int)) or
               not 0 <= settings["stop_minutes"] <= 1440)
    for key in BIOME_HOLDS.values():
        if key in saved and type(saved[key]) is not bool:
            settings[key] = True
    if source != CONFIG:
        # Preserve readable plans from older desktop files for review. Only this
        # beta's own settings may authorize use, purchase, or transfer of items.
        settings.update(dict.fromkeys((*season.RESOURCE_ACTIONS, "merchant_auto", "merchant_expchat",
                                       "selector_snowy"), False))
    if "selector_snowy" in saved and type(saved["selector_snowy"]) is not bool:
        # A damaged source selection cannot authorize a Drive in NORMAL.
        settings["auto_selector"] = False
    if "sell_limit" in saved and type(saved["sell_limit"]) is not int:
        # A damaged limit must not silently expand to selling every fish.
        settings["sell_limit"] = -1
    if "memory_skip" in saved and not isinstance(saved["memory_skip"], str):
        settings["memory_skip"] = "?"
    if "craft_single" in saved and not isinstance(saved["craft_single"], str):
        # A corrupt single-recipe selection must never activate the full queue.
        settings["auto_craft"] = False
    if "quest_skip" in saved and not isinstance(saved["quest_skip"], str):
        settings["quest_skip"] = "?"
    if settings["desktop_mode"] not in DESKTOP_MODES:
        settings["desktop_mode"] = DEFAULTS["desktop_mode"]
    # Keep the existing profile schema, but never restore a retired launcher.
    settings["launch_client"] = DEFAULTS["launch_client"]
    if settings["click_engine"] not in CLICK_ENGINES:
        settings["click_engine"] = DEFAULTS["click_engine"]
    if settings["keyboard_layout"] not in KEYBOARD_LAYOUTS:
        settings["keyboard_layout"] = DEFAULTS["keyboard_layout"]
    if settings["language"] not in LANGUAGES:
        settings["language"] = DEFAULTS["language"]
    if settings["theme"] not in ("light", "dark"):
        settings["theme"] = DEFAULTS["theme"]
    if settings["pc_speed"] not in PC_SPEEDS:
        settings["pc_speed"] = DEFAULTS["pc_speed"]
    for action in PACE_ACTIONS:
        key = f"pace_{action}"
        if settings[key] not in PC_SPEEDS:
            settings[key] = 0.0
    if settings["anti_afk_interval"] < 1:
        settings["anti_afk_interval"] = DEFAULTS["anti_afk_interval"]
    if settings["summary_minutes"] not in SUMMARY_MINUTES:
        settings["summary_minutes"] = 0
    _retire_event_settings(settings)
    settings = season.sanitize(settings)
    return NeedsReview(settings) if damaged else settings


def _retire_event_settings(settings):
    """Keep unrelated rows, ordering and even malformed drafts for normal validation."""
    if settings["memory_skip"]:
        from memory_rewards import RETIRED_REWARDS
        names = settings["memory_skip"].split(",")
        if any(n.strip() in RETIRED_REWARDS for n in names):
            settings["memory_skip"] = ",".join(n.strip() for n in names if n.strip() not in RETIRED_REWARDS)
    if settings["pop_rules"]:
        from biome_names import RETIRED_BIOMES, base_biome
        rows = settings["pop_rules"].replace("\n", ";").split(";")
        active = [r for r in rows if "=" not in r or base_biome(r.partition("=")[0]) not in RETIRED_BIOMES]
        if len(active) != len(rows):
            settings["pop_rules"] = ";".join(active)
            if not any(r.strip() for r in active):
                settings.update(auto_pop=False, pop_rules="")


def save_appearance(language, theme):
    """Keep the two views in sync without saving unsaved gameplay options."""
    if language not in LANGUAGES or theme not in ("light", "dark"):
        raise ValueError("Invalid language or theme")
    draft = load()
    if isinstance(draft, NeedsReview):
        raise ValueError(REVIEW)
    current = json.loads(CONFIG.read_text(encoding="utf-8"), object_pairs_hook=_unique) if CONFIG.is_file() else draft
    if not isinstance(current, dict):
        raise ValueError("Invalid configuration")
    if current.get("language") != language or current.get("theme") != theme:
        write_json(CONFIG, {**current, "language": language, "theme": theme})


def save(settings):
    interval = settings.get("anti_afk_interval", DEFAULTS["anti_afk_interval"])
    if type(interval) is not int or interval < 1:
        raise ValueError("anti_afk_interval must be a positive integer")
    if CONFIG.is_file() and isinstance(load(), NeedsReview):
        # Do not overwrite the only copy of a damaged profile. The original
        # may contain private URLs, so the backup is private even on umask 022.
        data = CONFIG.read_bytes()
        with tempfile.NamedTemporaryFile(prefix=CONFIG.name + ".damaged-", dir=CONFIG.parent,
                                         delete=False) as backup:
            backup.write(data)
    write_json(CONFIG, settings | {"launch_client": DEFAULTS["launch_client"]})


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
