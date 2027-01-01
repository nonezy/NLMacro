"""One-shot resource actions. Keep the same visits across in-game reconnects."""
from dataclasses import dataclass
import re

from biome_names import KNOWN_BIOMES, base_biome
from localization import language


# A single fixed Flarg order. It does not depend on the stock in the backpack.
HEAVENLY_BATCH = 250
LUCKY_FP = 25
ORDER_LIMIT = 12
COUNT_LIMIT = 10
CRAFT_MINUTES = 1440
POP_LIMIT = 100
RULE_LENGTH = 1024
PRICE_LIMIT = 999_999_999


# Item names adapted from Manas' MMacro Linux snapshot 913d006f (GPL-3.0).
_COMMON = (
    "Heavenly Potion", "Godlike Potion", "Potion of Bound", "Warp Potion",
    "Jewelry Potion", "Zombie Potion", "Diver Potion", "Rage Potion",
    *(f"{group} Potion {level}" for group in ("Fortune", "Haste") for level in ("I", "II", "III")),
)
POTIONS = _COMMON + (
    "Oblivion Potion", "Transcendent Potion", "Lucky Potion", "Speed Potion",
    "Red Moon Potion I", "Red Moon Potion II", "Potion of the Dune", "Tear of the Goddess",
)
# Identical "Godly Potion" names with only a colour distinguishing them are excluded.
RECIPES = _COMMON + ("Forbidden Potion I", "Forbidden Potion II", "Forbidden Potion III", "Void Heart")
MERCHANT_PRODUCTS = {
    "Mari": (
        *(f"{kind} Potion{size}" for kind in ("Lucky", "Speed") for size in ("", " L", " XL")),
        "Mixed Potion", "Fortune Spoid I", "Fortune Spoid II", "Fortune Spoid III",
        "Gear A", "Gear B", "Lucky Penny", "Void Coin",
    ),
    "Jester": (
        "Lucky Potion", "Speed Potion", "Random Potion Sack", "Strange Potion I", "Strange Potion II",
        "Stella's Star", "Stella's Candle", "Potion of Bound", "Heavenly Potion", "Merchant Tracker",
        *(f"Rune of {kind}" for kind in ("Wind", "Frost", "Rainstorm", "Dust", "Hell", "Galaxy",
                                        "Corruption", "Nothing", "Everything")),
    ),
}
MERCHANT_CURRENCY = {"Mari": "Coins", "Jester": "Dark Points"}
_BUDGET_KEY = {"Mari": "buy_budget", "Jester": "jester_budget"}
# A competing shop label must veto a purchase even for items outside the order catalog.
PRODUCTS = tuple(dict.fromkeys((*MERCHANT_PRODUCTS["Mari"], *MERCHANT_PRODUCTS["Jester"], "Oblivion Potion")))


def message(ru, en):
    return en if language() == "en" else ru


@dataclass(frozen=True)
class Order:
    item: str
    count: int
    max_price: int = 0
    set_to_max: bool = False
    minutes: int = 0


@dataclass(frozen=True)
class ShoppingList:
    orders: tuple[Order, ...]
    budget: int


def _integer(value, limit, field):
    if (type(value) not in (str, int) or not re.fullmatch(r"[1-9][0-9]{0,8}", str(value))
            or int(value) > limit):
        raise ValueError(f"{field} · 1–{limit}")
    return int(value)


def _orders(settings, key, names, sample):
    source = settings.get(key, "")
    if not isinstance(source, str) or not source.strip() or len(source) > RULE_LENGTH:
        raise ValueError(f"{key} · {sample}")
    seen = set()
    for entry in re.split("[;\n]", source):
        if not entry.strip():
            continue
        group = ""
        choices = names
        price = 0
        if key == "pop_rules":
            label, _, entry = entry.partition("=")
            group = base_biome(label.strip())
            if group not in KNOWN_BIOMES:
                raise ValueError(f"{key} · {sample}")
        elif key == "buy_rules":
            # A pre-split rule does not authorize either merchant or currency.
            label, _, entry = entry.partition("=")
            group = label.strip().capitalize()
            if group not in names:
                raise ValueError(message("buy_rules · выбери Mari или Jester для каждого товара.",
                                         "buy_rules · choose Mari or Jester for every item."))
            choices = names[group]
            entry, _, raw = entry.partition("@")
            price = _integer(raw.strip(), PRICE_LIMIT, f"{group} · {MERCHANT_CURRENCY[group]}")
        item, _, raw = entry.partition("*")
        name = next((name for name in choices if item.strip().casefold() == name.casefold()), None)
        if name is None or (group, name) in seen or len(seen) >= ORDER_LIMIT:
            raise ValueError(f"{key} · {sample}")
        seen.add((group, name))
        if key == "buy_rules" and raw.strip() == "MAX":
            # One transaction for the quantity shown by the shop. Never infer
            # this from a numeric count, including the old upper limit of 10.
            yield group, Order(name, 1, price, set_to_max=True)
            continue
        minutes = 0
        if key == "craft_rules" and "~" in raw:
            raw, _, duration = raw.partition("~")
            if duration.strip() != "0":
                minutes = _integer(duration.strip(), CRAFT_MINUTES, "craft_rules · min")
        limit = POP_LIMIT if key == "pop_rules" else COUNT_LIMIT
        yield group, Order(name, _integer(raw.strip(), limit, key), price, minutes=minutes)
    if not seen:
        raise ValueError(f"{key} · {sample}")


def _plan(settings):
    for key in ("auto_pop", "auto_craft", "auto_heavenly_fp", "merchant_buy", "merchant_auto",
                "merchant_expchat", "craft_route"):
        if type(settings.get(key, False)) is not bool:
            raise ValueError(key)
    if settings.get("merchant_expchat") and not (settings.get("merchant_buy") and settings.get("merchant_auto")):
        raise ValueError("merchant_expchat")
    pop = {}
    if settings.get("auto_pop"):
        for biome, order in _orders(settings, "pop_rules", POTIONS, "GLITCHED=Heavenly Potion*1"):
            pop.setdefault(biome, []).append(order)
        for biome, orders in pop.items():
            if {"Heavenly Potion", "Oblivion Potion"} <= {order.item for order in orders}:
                raise ValueError(f"{biome} · " + message(
                    "Оставь в очереди одно зелье, Heavenly или Oblivion. Их эффекты несовместимы.",
                    "Choose Heavenly or Oblivion for this queue. Their effects are incompatible."))
    craft = []
    if settings.get("auto_craft"):
        single = settings.get("craft_single", "")
        if single == "":
            craft = [o for _, o in _orders(settings, "craft_rules", RECIPES, "Fortune Potion I*1")]
        elif single in RECIPES:
            craft = [Order(single, 1)]
        else:
            raise ValueError(message("Крафт · выбери один рецепт.", "Crafting · select one recipe."))
    if settings.get("auto_heavenly_fp"):
        if settings.get("merchant_buy"):
            raise ValueError(message("Для Auto Heavenly отключи покупки у торговца.",
                                     "Disable merchant purchases to use Auto Heavenly."))
        if any(o.item == "Heavenly Potion" for o in craft):
            raise ValueError(message("Для Auto Heavenly убери Heavenly Potion из очереди рецептов.",
                                     "Remove Heavenly Potion from the recipe queue to use Auto Heavenly."))
    buy = {}
    if settings.get("merchant_buy"):
        grouped = {}
        for shop, order in _orders(settings, "buy_rules", MERCHANT_PRODUCTS, "Mari=Lucky Potion*2@1000"):
            grouped.setdefault(shop, []).append(order)
        for shop, orders in grouped.items():
            limit = _integer(settings.get(_BUDGET_KEY[shop]), PRICE_LIMIT, f"{shop} · {MERCHANT_CURRENCY[shop]}")
            buy[shop] = ShoppingList(tuple(orders), limit)
    if craft and (buy or settings.get("auto_heavenly_fp")) and not settings.get("craft_route"):
        raise ValueError(message("Для покупки и крафта вместе включи маршрут к Стелле.",
                                 "Enable Stella's route to combine buying and crafting."))
    return pop, craft, buy


def validate(settings):
    """Raise before any action if a rule is malformed or an item is ambiguous."""
    _plan(settings)


def automatic_shops(settings):
    """Only queue arrivals for shops with a validated order and budget."""
    if not (settings.get("merchant_auto") and settings.get("merchant_buy")):
        return frozenset()
    return frozenset(_plan(settings)[2])


class ResourceVisit:
    activity = "controllers"
    next_visit = 0

    def __init__(self, settings, biome_now, vip, *, arrivals=None, record=None, fishing=False):
        self.pop, self.craft, self.buy = _plan(settings)
        self.fishing = fishing
        self.record = record
        self.auto = bool(self.buy and settings.get("merchant_auto"))
        self.arrivals = arrivals
        self.auto_heavenly_fp = settings.get("auto_heavenly_fp", False)
        self.biome_now = biome_now
        self.route = settings.get("craft_route", False)
        self.vip = vip

    def snapshot(self):
        reading = self.biome_now()
        name, revision = reading if isinstance(reading, tuple) else (reading, None)
        return base_biome(name or ""), revision

    def _arrival(self):
        if self.auto and self.arrivals and self.buy:
            return self.arrivals.current(self.buy)

    def due(self):
        return bool(self.auto_heavenly_fp or (self.buy and not self.auto) or self._arrival()
                    or self.craft or (self.pop and self.snapshot()[0] in self.pop))

    def visit(self, halt, report):
        # Claim before input. A timeout, manual stop or disconnect must not replay a spend.
        if halt():
            return
        if self.auto_heavenly_fp:
            self.auto_heavenly_fp = False
            from heavenly_fish import buy_for_heavenly
            if self.record is not None:
                buy_for_heavenly(self.vip, halt, report, record=self.record)
            else:
                buy_for_heavenly(self.vip, halt, report)
        elif arrival := self._arrival():
            from merchant_trip import visit
            # Consume only this NPC's authorization before any input. A
            # delayed receipt or another announcement cannot refill it.
            if not self.arrivals.claim(arrival):
                return False
            order = self.buy.pop(arrival.name)
            return visit(arrival, self.arrivals, order, halt, report)
        elif self.buy and not self.auto:
            from event_inventory import purchase
            shops, self.buy = self.buy, {}
            purchase(shops, halt, report)
        elif self.craft:
            from event_crafting import craft
            orders, self.craft = self.craft, []
            craft(orders, self.route, self.vip, halt, report)
        elif self.pop:
            from event_inventory import consume
            reading = self.snapshot()
            orders = self.pop.pop(reading[0], [])
            if orders:
                still_at_water = consume(orders, lambda: self.snapshot() == reading, halt, report,
                                         check_fishing=self.fishing)
                if still_at_water is True:
                    return False
            else:
                return False
        else:
            return False


def make_visits(settings, biome_now, vip, *, arrivals=None, record=None, fishing=False):
    visit = ResourceVisit(settings, biome_now, vip, arrivals=arrivals, record=record, fishing=fishing)
    return [visit] if visit.auto_heavenly_fp or visit.buy or visit.craft or visit.pop else []
