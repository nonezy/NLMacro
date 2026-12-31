"""Finite scenario recipes shared by the editor and the isolated worker."""
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timedelta
import json
import re
import time
import unicodedata

from biome_names import KNOWN_BIOMES
import desktop_config as config
from localization import language
import profiles
import season


def text(ru, en):
    return en if language() == "en" else ru


MAX_STEPS = 12
MAX_RECIPES = 30
# One-shot actions never inherit other activities from a saved desktop profile.
ACTIONS = {"sell": "Рыбалка", "board": "Квесты", "memory": "Memory Match"}
COUNTS = {"caught": "fishing", "sold": "fishing", "board": "quest_board", "rounds": "memory_match"}
NAMED = {"biome": sorted(KNOWN_BIOMES), "merchant": tuple(config.MERCHANT_NOTICES)}


def clock_value(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError(text("Укажи время в формате ЧЧ:ММ.", "Enter local time as HH:MM."))
    return value


def next_clock(value):
    """Anchor a local wall time to the same monotonic clock as the runner's stop timer."""
    hour, minute = map(int, clock_value(value).split(":"))
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return time.monotonic_ns() + int((target.timestamp() - now.timestamp()) * 1e9)


def choices(profile):
    return ("timer", "clock", *(key for key, flag in COUNTS.items() if profile[flag]), *NAMED)


class Goal:
    """Consume only structured Recorder events. Memory counts rounds, not pairs."""
    def __init__(self, condition="timer", target=0):
        self.condition = condition
        self.target = target
        self.total = 0
        self.reached = False
        if condition in COUNTS:
            if type(target) is not int or not 1 <= target <= 99999:
                raise ValueError(text("Укажи количество от 1 до 99999.", "Enter a count of 1–99999."))
        elif condition in NAMED:
            if target not in NAMED[condition]:
                raise ValueError(text("Выбери биом или торговца.", "Select a biome or merchant."))
        elif condition != "timer" or type(target) is not int or target:
            raise ValueError(text("Проверь условие перехода.", "Check the transition condition."))

    def record(self, kind, n=1, name=""):
        if self.reached or self.condition == "timer" or type(n) is not int:
            return
        if self.condition in NAMED:
            self.reached = kind == self.condition and n == 1 and name == self.target
        elif self.condition == "rounds":
            if kind == "memory" and 0 <= n <= 10:
                self.total += 1
        elif kind == self.condition and 1 <= n <= 100:
            self.total += n
        if self.condition in COUNTS:
            self.reached = self.total >= self.target


def recipe_name(value):
    name = unicodedata.normalize("NFC", value.strip()) if isinstance(value, str) else ""
    if not name or len(name) > 48 or not name.isprintable():
        raise ValueError(text("Название должно содержать 1–48 символов.", "Enter a name of 1–48 characters."))
    return name


def destination(value):
    """Explicit step numbers are one-based in the file and in both editors."""
    if value in ("stop", "next"):
        return None
    if isinstance(value, str) and re.fullmatch(r"step:[1-9][0-9]?", value):
        number = int(value[5:])
        if number <= MAX_STEPS:
            return number
    raise ValueError(text("Проверь переход между этапами.", "Check the step destination."))


@dataclass(frozen=True)
class Step:
    name: str
    minutes: int
    profile: dict
    action: str = "timed"
    condition: str = "timer"
    target: int | str = 0
    on_timeout: str = "stop"
    on_success: str = "next"

    def checked(self):
        if type(self.minutes) is not int or not 1 <= self.minutes <= 1440:
            raise ValueError(text("Укажи от 1 до 1440 минут.", "Enter 1 to 1440 minutes."))
        if (not isinstance(self.profile, dict) or not set(profiles.KEYS) <= self.profile.keys()
                or not isinstance(self.action, str) or self.action not in ("timed", *ACTIONS)):
            raise ValueError(text("Проверь настройки этапа.", "Check the step settings."))
        destination(self.on_timeout)
        destination(self.on_success)
        source = self.profile
        if self.action in ACTIONS:
            source = source | profiles.preset(ACTIONS[self.action]) | {"anti_afk": False}
            if self.action == "sell":
                source.update(sell_limit=0, sell_every=0, sell_on_start=True)
        play = profiles.gameplay(source)
        play.update(biome_randomizer=False, strange_controller=False, unequip_once=False)
        if (self.condition not in choices(play)
                or (self.action != "timed" and self.condition != "timer")
                or (self.condition == "timer" and self.on_timeout != "stop")):
            raise ValueError(text("Условие не подходит для выбранного действия.",
                                  "The condition does not match the selected action."))
        if self.condition == "clock":
            clock_value(self.target)
        else:
            Goal(self.condition, self.target)
        return replace(self, name=recipe_name(self.name), profile=play)


@dataclass(frozen=True)
class Scenario:
    steps: tuple[Step, ...]
    stop_time: str = ""
    daily_rewards: bool = False

    def checked(self):
        if type(self.daily_rewards) is not bool:
            raise ValueError(text("Проверь настройку Daily Rewards.", "Check the Daily Rewards setting."))
        if not 1 <= len(self.steps) <= MAX_STEPS or not all(isinstance(item, Step) for item in self.steps):
            raise ValueError(text("Добавь от 1 до 12 этапов.", "Add 1 to 12 steps."))
        if self.stop_time != "":
            clock_value(self.stop_time)
        steps = tuple(step.checked() for step in self.steps)
        for number, step in enumerate(steps, 1):
            for value in (step.on_timeout, step.on_success):
                target = destination(value)
                if target is not None and not number < target <= len(steps):
                    raise ValueError(text(f"Этап {number}. Выбери один из следующих этапов.",
                                          f"Step {number}. Choose a later step."))
        return Scenario(steps, self.stop_time, self.daily_rewards)

    def branched(self):
        return any(s.on_success != "next" or s.on_timeout not in ("stop", "next") for s in self.steps)


def action_name(action):
    return {
        "sell": text("Продать всю рыбу", "Sell all fish"),
        "board": text("Проверить доску", "Check board"),
        "memory": text("Memory Match, если доступна", "Memory Match if available"),
    }[action]


def overnight(settings, *, include_board=None):
    """No sale at the start or after a fixed number of catches. Full-bag protection remains."""
    source = {key: settings[key] for key in profiles.KEYS}
    if include_board is None:
        include_board = bool(config.quest_kinds(source))
    fish = source | profiles.preset("Рыбалка") | {"sell_every": 0, "sell_on_start": False}
    return Scenario((
        Step(text("Рыбалка", "Fishing"), 120, fish),
        *(Step(action_name(action), 10, source, action) for action in ACTIONS
          if include_board or action != "board"),
        Step("Anti-AFK", 1440, source | profiles.preset("Anti-AFK")),
    ), "08:00").checked()


def path():
    return config.CONFIG.with_name(f"scenarios-{season.SUFFIX}.json")


def _stored_step(item, version):
    # Version 1 was strictly linear. In a branching library a missing success
    # destination must never turn a deliberate jump into an automatic sale.
    if not isinstance(item, dict):
        raise ValueError
    keys = {field.name for field in fields(Step)}
    if version == 1 or (version is None and "on_success" not in item):
        keys.remove("on_success")
    if item.keys() != keys or (version == 1 and item["on_timeout"] not in ("stop", "next")):
        raise ValueError
    profile = item["profile"]
    if (not isinstance(profile, dict) or profile.keys() != set(profiles.KEYS)
            or any(type(profile[key]) is not type(config.DEFAULTS[key]) for key in profiles.KEYS)):
        raise ValueError
    return Step(**item)


def decode(raw, *, version=None):
    """The editor can add new steps to an older snapshot before saving."""
    keys = {"steps", "stop_time"}
    if version == 2 or (version is None and isinstance(raw, dict) and "daily_rewards" in raw):
        keys.add("daily_rewards")
    if (not isinstance(raw, dict) or raw.keys() != keys
            or not isinstance(raw["steps"], list) or len(raw["steps"]) > MAX_STEPS):
        raise ValueError
    snapshot = Scenario(tuple(_stored_step(item, version) for item in raw["steps"]), raw["stop_time"],
                        raw.get("daily_rewards", False))
    # Do not silently expand permissions or substitute actions in stored snapshots.
    if snapshot.checked() != snapshot:
        raise ValueError(text("Проверь действие и настройки этапа.", "Check the action and step settings."))
    return snapshot


def read():
    try:
        with path().open(encoding="utf-8") as file:
            data = json.load(file)
        if (not isinstance(data, dict) or data.keys() != {"version", "recipes"}
                or type(data["version"]) is not int or data["version"] not in (1, 2)
                or not isinstance(data["recipes"], dict) or len(data["recipes"]) > MAX_RECIPES):
            raise ValueError
        recipes = {}
        for name, recipe in data["recipes"].items():
            if name != recipe_name(name):
                raise ValueError
            recipes[name] = decode(recipe, version=data["version"])
        if data["version"] == 2 and not recipes:
            raise ValueError
        return recipes
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(text("Повреждён файл сценариев.", "Invalid scenarios file.")) from None


def write(recipes):
    # Preserve compatibility with older Beta 5 clients for linear libraries.
    version = 2 if any(recipe.branched() or recipe.daily_rewards for recipe in recipes.values()) else 1
    data = {k: asdict(v) for k, v in recipes.items()}
    if version == 1:
        for recipe in data.values():
            del recipe["daily_rewards"]
            for step in recipe["steps"]:
                del step["on_success"]
    config.write_json(path(), {"version": version, "recipes": data})


def save(name, recipe, *, overwrite=False):
    name = recipe_name(name)
    recipes = read()
    if name in recipes and not overwrite:
        raise FileExistsError
    if name not in recipes and len(recipes) >= MAX_RECIPES:
        raise ValueError(text("Можно сохранить до 30 сценариев.", "Save up to 30 scenarios."))
    recipes[name] = recipe.checked()
    write(recipes)
    return name


def delete(name):
    recipes = read()
    if name not in recipes:
        raise ValueError(text("Выбери сценарий.", "Select a scenario."))
    del recipes[name]
    write(recipes)
