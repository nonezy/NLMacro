"""Check Stella's Heavenly Potion before travelling to Flarg. Never toggle Auto or add items."""
import re

import numpy as np

import event_crafting as stella
from event_actions import HEAVENLY_BATCH as COUNT, message
import game
from heavenly_progress import checked_additions


_RECIPE = "Heavenly Potion"
_NUMBER = r"0|[1-9][0-9]{0,2}"
_LUCKY = re.compile(
    rf"lucky\s*potion\s*(?:\(\s*({_NUMBER}|o)\s*/\s*{COUNT}\s*[)\]]|({_NUMBER})\s*/\s*{COUNT})",
    re.ASCII | re.IGNORECASE,
)


def _lucky_count(lines):
    # The right parenthesis can look square. Only a bracketed zero can read as O.
    if not lines or not all(isinstance(line, str) for line in lines):
        return None
    text = " ".join(lines).strip().replace("（", "(").replace("）", ")")
    match = _LUCKY.fullmatch(text)
    if not match:
        return None
    raw = match[1] or match[2]
    count = 0 if raw.lower() == "o" else int(raw)
    return count if count <= COUNT else None


def _auto_enabled(boxes):
    # Auto sits immediately to the right of Open Recipe on the fixed-aspect panel.
    left, top, right, bottom = boxes["open"]
    width = right - left
    rgb = game.grab((right + round(.075 * width), top,
                     right + round(.51 * width), bottom - round(.07 * (bottom - top))))
    if rgb is None or not rgb.size or rgb.ndim != 3 or rgb.shape[2] != 3:
        return False
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    # Active fill sampled at (23, 71, 62). Reject blue scenery and dark shadows.
    turquoise = (g >= 50) & (b >= 45) & (b - r > 24) & (g - r > 25) & (abs(b - g) < 18)
    return bool(turquoise.mean() > .35)


def _check(boxes):
    if not stella._screen(boxes) or stella._modal(boxes) or not stella._recipe_label(boxes["name"], _RECIPE):
        raise game.DialogError(message("Стелла · не вижу выбранный рецепт Heavenly Potion.",
                                       "Stella · cannot verify the selected Heavenly Potion recipe."))
    if not _auto_enabled(boxes):
        raise game.DialogError(message("Стелла · проверь, что Auto у Heavenly Potion светится бирюзовым.",
                                       "Stella · check that Auto is turquoise for Heavenly Potion."))
    # Read only the first ingredient row. Another ingredient cannot supply the count.
    left, top, right, bottom = boxes["counts"]
    height = bottom - top
    row = left, top + round(.20 * height), right, top + round(.31 * height)
    count = _lucky_count(stella.read(row))
    if count is None:
        raise game.DialogError(message(f"Стелла · не удалось прочитать количество Lucky Potion из {COUNT}.",
                                       f"Stella · could not read the Lucky Potion count out of {COUNT}."))
    # The count and the toast come from separate frames. A partial addition
    # may post after the count and disappear before the route observer starts.
    if count < COUNT and checked_additions(stella.read(boxes["toast"])):
        raise game.DialogError(message(
            "Стелла · вижу уведомление о добавлении Lucky Potion в рецепт Heavenly Potion. Покупка отменена.",
            "Stella · detected a Lucky Potion addition notice for Heavenly Potion. Purchase cancelled."))
    return count


def visit_stella_and_check_lucky(vip, halt, report):
    """Return the recipe shortfall only after two identical reads and a verified exit."""
    if halt():
        return 0
    boxes = stella.layout()
    if not stella._open(boxes, True, vip, halt, report):
        if halt():
            return 0
        raise game.DialogError(message("Стелла · не удалось открыть мастерскую.",
                                       "Stella · could not open the workshop."))
    if halt():
        return 0
    if not stella._choose_recipe(boxes, _RECIPE, halt):
        if halt():
            return 0
        raise game.DialogError(message("Стелла · не удалось выбрать Heavenly Potion.",
                                       "Stella · could not select Heavenly Potion."))
    if halt():
        return 0
    count = _check(boxes)
    game.held(.25)
    if halt():
        return 0

    def safe_to_close():
        # Check again after moving the pointer, as late as the recipe is visible.
        if _check(boxes) != count:
            raise game.DialogError(message("Стелла · количество Lucky Potion изменилось. Покупка отменена.",
                                           "Stella · the Lucky Potion count changed. Purchase cancelled."))
        return boxes["close"] == stella.layout()["close"]

    def closed():
        return not stella._screen(boxes) and not stella._modal(boxes) and not stella._recipe_label(boxes["name"], _RECIPE)

    if not stella.click(boxes["close"], halt, safe_to_close) or not stella.wait(closed, halt, 7):
        if halt():
            return 0
        raise game.DialogError(message("Стелла · не удалось подтвердить закрытие мастерской.",
                                       "Stella · could not verify that the workshop closed."))
    if halt():
        return 0
    if count == COUNT:
        report(message(f"Стелла · Lucky Potion {COUNT}/{COUNT}. Покупка не нужна.",
                       f"Stella · Lucky Potion {COUNT}/{COUNT}. No purchase needed."))
        return 0
    report(f"Stella · Lucky Potion {count}/{COUNT}")
    return COUNT - count
