"""Map a control to a rectangle in client pixels, without any desktop calls."""

import buy_layout
import collection_layout
import dialogue_layout
import fishing_layout
import legacy_layout
import reward_panel
import shop_confirmation_layout
import shop_layout
import storage_layout


PLAY = "loadingPlayButton"
SELL_CONFIRM = "fishingShopSellConfirmSellButton"
BUY_CONTROLS = buy_layout.NAMES


def visual_only(key):
    """These controls must never fall back to a stored point, at any size."""
    return (key in (PLAY, SELL_CONFIRM, dialogue_layout.SINGLE)
            or key in BUY_CONTROLS or key.startswith(("merchantShop", "collectionLeft")))


def dialogue(key, width, height):
    # The visible text and the choices share a left edge. Measured from
    # Captain Flarg panels in our windowed 1052, 1424 and 1440 captures.
    span = min(width * .50, height * .82)
    left = (width - span) / 2
    top = .625 * height
    if key == 'dialogueChoicesFrame':
        return (round(left), round(top + .273 * span),
                round(left + span), round(top + .330 * span))
    if key == 'dialogueSkipDialogue':
        return (round(left + .303 * span), round(top + .211 * span),
                round(left + .342 * span), round(top + .230 * span))
    return None


def _valid(name, width, height):
    return (isinstance(name, str) and bool(name) and type(width) is int
            and type(height) is int and width >= 320 and height >= 240)


def local_bounds(name, width, height):
    """Only our own measurements. An unknown layout has no implicit match."""
    if not _valid(name, width, height):
        return None
    if name.startswith("collectionLeft"):
        return collection_layout.bounds(name, width, height)
    if name in (reward_panel.CLAIM, reward_panel.CLOSE):
        layout = reward_panel.layout(width, height)
        if layout is None:
            return None
        return layout.claim if name == reward_panel.CLAIM else layout.close
    if name.startswith('dialogue'):
        return dialogue(name, width, height)
    if name.startswith(('auraStorage', 'inventory', 'mainInterface')):
        return storage_layout.bounds(name, width, height)
    if name.startswith(('fishingShopSellConfirm', 'fishingShopBuyConfirm')):
        return shop_confirmation_layout.bounds(name, width, height)
    if name.startswith('fishingShop') or name == 'sellsFor':
        return shop_layout.bounds(name, width, height)
    if name.startswith('fishingMinigame'):
        return fishing_layout.bounds(name, width, height)
    return None


def bounds(name, width, height):
    """Discard unsupported and off-client targets before adding screen offsets."""
    if not _valid(name, width, height):
        return None
    rect = local_bounds(name, width, height)
    if rect is None:
        if visual_only(name):
            return None
        if name == "sellsFor":
            rect = shop_layout.price_between(
                legacy_layout.bounds("fishingShopBuyProductName", width, height),
                legacy_layout.bounds("fishingShopSellAllButton", width, height))
        elif not name.startswith(("dailyRewards", "fishingShopBuyConfirm")):
            rect = legacy_layout.bounds(name, width, height)
    if rect is None:
        return None
    x, y, r, b = rect
    if 0 <= x < r <= width and 0 <= y < b <= height:
        return rect
    return None
