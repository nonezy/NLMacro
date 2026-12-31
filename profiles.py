"""Local gameplay presets. Never import or export connection or notification settings."""
import json
import unicodedata

import desktop_config as config
from season import SUFFIX
from localization import tr

MAX_PROFILES = 30
SWITCHES = ("fishing", "memory_match", "quest_board", "quest_claim",
            "biome_randomizer", "strange_controller", "anti_afk")
KEYS = (*SWITCHES, "anti_afk_interval", "vip", "sell_every", "sell_limit", "sell_on_start", "unequip_once",
        *config.BIOME_HOLDS.values(), *("quest_" + kind for kind in config.QUEST_KINDS), "quest_skip",
        *config.STAR_FILTERS.values(), "finish_batch")
PRESETS = {
    "Наблюдение": (),
    "Anti-AFK": ("anti_afk",),
    "Рыбалка": ("fishing", "anti_afk"),
    "Квесты": ("quest_board", "anti_afk"),
    "Memory Match": ("memory_match", "anti_afk"),
}


def preset(label):
    return {key: key in PRESETS[label] for key in SWITCHES}


def gameplay(fields):
    """Extract and validate the same switches and limits for profiles and Start."""
    data = {key: fields[key] for key in KEYS}
    for key, low, high, message in (
        ("sell_every", 0, None, "Укажи число уловов от 0 и выше."),
        ("sell_limit", 0, 100, "Укажи от 0 до 100 видов рыбы за продажу."),
        ("anti_afk_interval", 1, None, "Укажи интервал Anti-AFK целым числом секунд от 1."),
    ):
        try:
            if type(data[key]) not in (str, int):
                raise ValueError
            data[key] = int(data[key])
            if data[key] < low or (high is not None and data[key] > high):
                raise ValueError
        except ValueError:
            raise ValueError(tr(message)) from None
    if any(type(value) is not type(config.DEFAULTS[key]) for key, value in data.items()):
        raise ValueError(tr("Проверь настройки профиля."))
    if data["quest_board"] and not config.quest_kinds(data):
        raise ValueError(tr("Выбери хотя бы один тип задания на вкладке «Квесты»."))
    try:
        config.skipped_quests(data["quest_skip"])
    except ValueError:
        raise ValueError(tr("Проверь исключения на вкладке «Квесты».")) from None
    return data


def name_for(value):
    name = unicodedata.normalize("NFC", value.strip()) if isinstance(value, str) else ""
    if not name or len(name) > 30 or not name.isprintable():
        raise ValueError(tr("Введи название профиля от 1 до 30 символов."))
    return name


def path():
    return config.CONFIG.with_name(f"profiles-{SUFFIX}.json")


def read():
    try:
        source = path()
        if not source.exists():
            source = source.with_name("profiles-016-beta1.json")
        with source.open(encoding="utf-8") as file:
            stored = json.load(file)
        if not isinstance(stored, dict) or len(stored) > MAX_PROFILES:
            raise ValueError
        for name, data in stored.items():
            if isinstance(data, dict):
                config.migrate_quest_kinds(data)
                data.setdefault("finish_batch", False)
                for key in config.STAR_FILTERS.values():
                    data.setdefault(key, False)
                # Before beta.20, aura removal was always enabled.
                data.setdefault("unequip_once", config.DEFAULTS["unequip_once"])
            if isinstance(data, dict) and data.keys() == set(KEYS) - {"quest_skip"}:
                # The original profile format (beta.8 to beta.10) had no title filter.
                data["quest_skip"] = ""
            if name_for(name) != name or not isinstance(data, dict) or data.keys() != set(KEYS):
                raise ValueError
            if any(type(data[key]) is not type(config.DEFAULTS[key]) for key in KEYS):
                raise ValueError
            gameplay(data)
        return stored
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        raise ValueError(tr("Файл профилей повреждён.")) from None


def save(name, fields, *, overwrite=False):
    name = name_for(name)
    stored = read()
    if name in stored and not overwrite:
        raise FileExistsError
    if name not in stored and len(stored) >= MAX_PROFILES:
        raise ValueError(tr("Можно сохранить до 30 профилей."))
    stored[name] = gameplay(fields)
    config.write_json(path(), stored)
    return name


def delete(name):
    name = name_for(name)
    stored = read()
    if name not in stored:
        raise ValueError(tr("Выбери сохранённый профиль."))
    del stored[name]
    config.write_json(path(), stored)
