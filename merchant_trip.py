"""One merchant visit per authorized shopping list, after a fresh server announcement."""
from dataclasses import dataclass
from threading import Lock
import time

import cv2
import numpy as np

from event_actions import MERCHANT_PRODUCTS, message
import event_inventory as inventory
import fishing
import game
import ocr
import points
import proximity


ITEM = "merchant teleporter"
# Reserve time for the inventory, dialogue and checkout. Never start a trip
# using an announcement that sat behind a long fishing or selling batch.
MAX_AGE = 120


@dataclass(frozen=True)
class Arrival:
    name: str
    server: str
    expires: float


class Arrivals:
    """Pass the latest authorized NPC from the log watcher to the game loop."""
    def __init__(self, job, shops=MERCHANT_PRODUCTS):
        self.job = job
        self.shops = frozenset(shops).intersection(MERCHANT_PRODUCTS)
        self.lock = Lock()
        self.latest = None

    def offer(self, name, server, received_at=None):
        age = time.time() - received_at.timestamp() if received_at else 0
        if not server or not -2 <= age < MAX_AGE:
            return False
        with self.lock:
            if name not in self.shops or self.job() != server:
                return False
            self.latest = Arrival(name, server, time.monotonic() + MAX_AGE - max(age, 0))
            return True

    def claim(self, event):
        """Keep this ticket valid in flight, but refuse new tickets for the spent list."""
        with self.lock:
            if (self.latest is not event or event.name not in self.shops
                    or time.monotonic() >= event.expires or self.job() != event.server):
                return False
            self.shops = self.shops.difference((event.name,))
            return True

    def current(self, shops):
        with self.lock:
            event = self.latest
            if event and (time.monotonic() >= event.expires or self.job() != event.server):
                self.latest = None
            if self.latest and self.latest.name in shops:
                return self.latest


def _card():
    if not game.inventory_open() or not game.items_shown():
        return False
    slot, labels = game.find_item(ITEM)
    if slot == 0:
        return True
    # Nightcap 1808x1018: the two-line font can read 'Merchont'.
    # Only accept that exact variant after checking both lines independently.
    if not labels or game.item_key(labels[0]) != "merchontteleporter":
        return False
    pos = game.point_at("slot1")
    box = points.box(game.BUILT_IN["slot1"])
    if not pos or not box:
        return False
    x, y = pos
    width = box[2] - box[0]
    dx, above, below = round(.45 * width), round(.20 * width), round(.215 * width)
    tile = game.grab((x-dx, y-above, x+dx, y+below))
    if tile is None or tile.shape[:2] != (above+below, 2*dx):
        return False
    split = (len(tile) + 1) // 2
    words = [game.item_key(ocr.read_word(cv2.resize(row, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)))
             for row in (tile[:split], tile[split:])]
    return words[0] in ("merchant", "merchont") and words[1] == "teleporter"


def _merchant_label():
    """Read the entire cyan label as one word group, without overlapping OCR boxes."""
    amount, use = points.box("inventoryUseAmount"), points.box("inventoryUseButton")
    if not amount or not use or amount[2] >= use[0]:
        return False
    h = use[3] - use[1]
    pad = round(.8 * h)
    left, top = amount[0] - pad, use[3] + h // 2
    right, bottom = use[2] + pad, use[3] + 3 * h
    if h <= 0 or left >= right:
        return False
    crop = game.grab((left, top, right, bottom))
    if crop is None or crop.shape != (bottom-top, right-left, 3):
        return False
    cyan = cv2.inRange(crop, (0, 150, 150), (140, 255, 255))
    rows = np.flatnonzero(np.count_nonzero(cyan, axis=1) >= max(2, round(.15*h)))
    if not rows.size or not .25*h <= rows[-1] - rows[0] + 1 <= .65*h:
        return False
    cols = np.flatnonzero(cyan[rows[0]:rows[-1]+1].any(axis=0))
    dx, dy = max(1, round(.08*h)), round(.15*h)
    x, y = cols[0] - dx, rows[0] - dy
    r, b = cols[-1] + dx + 1, rows[-1] + dy + 1
    if x < 0 or y < 0 or r > crop.shape[1] or b > crop.shape[0] or r-x < 3*h:
        return False
    word = ocr.read_word(cv2.resize(crop[y:b, x:r], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC))
    return game.item_key(word) == "suspiciousmerchant"


def _selected():
    description = game.item_key(game.selected_description(short=True))
    # At 1600x900 the first OCR box can include part of the next word's
    # capital M. Never accept the spurious N without an exact second read.
    return (all(word in description for word in ("mechanicaldevice", "teleports", "youtothelocation"))
            and ("suspiciousmerchant" in description or
                 ("suspiciousnmerchant" in description and _merchant_label()))
            and _card() and game.use_lit() and game.amount_one(points.grab("inventoryUseAmount")))


def _teleport(halt, report):
    if (not game.open_by_click("inventory", halt) or not game.select_items(halt) or halt()):
        return False
    slot = game.search_item(ITEM, report, halt, game.paced, tries=1)
    if halt() or slot not in (0, None) or not _card():
        return False
    box = points.box(game.BUILT_IN["slot1"])
    at = game.point_at("slot1")
    if not box or not at:
        return False
    # The hand cursor extends below its hotspot. Hover below the two
    # name rows so the final card check reads the same unoccluded title.
    x, y = at[0], at[1] + round((box[3]-box[1]) * .30)
    if not (box[0] <= x < box[2] and box[1] <= y < box[3]):
        return False
    if not inventory.click((x-2, y-2, x+2, y+2), halt, _card):
        return False
    if not inventory.wait(_selected, halt, 3) or halt():
        return False
    # Never click Use twice, even if the inventory or the prompt fails to update.
    use = points.box("inventoryUseButton")
    return inventory.click(game.use_area(use), halt,
                           lambda: points.box("inventoryUseButton") == use and _selected())


def _talk(name):
    """Return horizontal offset and key height only for this NPC's unique E prompt."""
    if game.storage_title() or points.merchant_panel():
        return None
    image = game.grab(game.client_box((.2, .2, .8, .8)))
    caps = list(proximity.keys(image, "e", talk=True))
    if len(caps) != 1:
        return None
    lines = proximity.labels_at(image, caps[0], right=6.5)
    label = game.item_key("".join(lines))
    expected = name.lower()
    if label in (expected + "talk", "merchant" + expected + "talk",
                 expected + "merchanttalk", expected + "themerchanttalk"):
        x, _, height = caps[0]
        return int(x) - image.shape[1] // 2, int(height)
    return None


def _stable_prompt(name, halt):
    # A landing inside the NPC can alternate between the prompt and a
    # close-up of the avatar. Wait for a stable pair instead of pressing E blind.
    if halt():
        return None
    first = _talk(name)
    if not first or halt():
        return None
    second = _talk(name)
    if (second and not halt() and abs(first[0] - second[0]) <= second[1] // 2
            and abs(first[1] - second[1]) <= 2):
        return second
    return None


def _open_choice():
    """Only 'Open' in a merchant menu. Do not select Exchange or Open Shop at Flarg."""
    box = points.box("dialogueChoicesFrame")
    if not box:
        return None
    image = game.grab(box)
    if image is None or not image.size:
        return None
    h, w = image.shape[:2]
    choices = {}
    for polygon, text, confidence in ocr.read_regions(cv2.resize(image, None, fx=2, fy=2)):
        label = game.item_key(text)
        if label not in ("open", "leave", "leove", "exchange", "whoareyou"):
            continue
        if confidence < .8 or label in choices:
            return None
        x, y = np.mean(polygon, axis=0) / 2
        if not (.01*w < x < .99*w and .15*h < y < .85*h):
            return None
        choices[label] = x
    # Leave sits at the opposite end with either three or four options.
    x = choices.get("open")
    if x is None or x >= .3*w or max(choices.get("leave", 0), choices.get("leove", 0)) <= .7*w:
        return None
    # Hover below the word so it can be re-read after moving the pointer.
    return box[0] + round(x), box[1] + round(.83*h)


def _request_shop(halt):
    if game.tap("e", hold=.52, gap=.58) is False:
        return None
    if not halt() and fishing.skip_visible() and not _open_choice():
        points.click("dialogueSkipDialogue", .05, verify=fishing.skip_visible, halt=halt)
    return inventory.wait(_open_choice, halt, 10)


def _enter(name, window, halt):
    if (not inventory.wait(lambda: _stable_prompt(name, halt), halt, 8)
            or not game.unobstructed(window, halt)):
        return False
    at = _request_shop(halt)
    if not at and not halt():
        # If E never opened a dialog, make room for the camera once. Never
        # repeat a teleport, a menu click or a payment during this recovery.
        prompt = _stable_prompt(name, halt)
        if (prompt and not fishing.skip_visible() and not points.dialogue_choices()
                and not _open_choice() and not game.inventory_open()
                and game.unobstructed(window, halt)):
            offset, height = prompt
            if height <= abs(offset) <= 6 * height:
                game.tap("a" if offset > 0 else "d", hold=.055 / game.PACE, gap=.45)
            if (inventory.wait(lambda: _stable_prompt(name, halt), halt, 5)
                    and not fishing.skip_visible() and not points.dialogue_choices()
                    and not _open_choice() and game.unobstructed(window, halt)):
                at = _request_shop(halt)
    if halt():
        return False
    if not at:
        raise game.DialogError(message("Auto Buy · не вижу Open в диалоге торговца.",
                                       "Auto Buy · cannot verify Open in merchant dialogue."))
    x, y = at

    def unchanged():
        fresh = _open_choice()
        return fresh and abs(fresh[0]-x) <= 4 and abs(fresh[1]-y) <= 4

    def ready():
        view = points.merchant_panel()
        return (view is not None and view.window == window and inventory.shop_open(view)
                and inventory.merchant_name(view) == name)

    if (inventory.click((x-2, y-2, x+2, y+2), halt, unchanged)
            and inventory.wait(ready, halt, 5)):
        return True
    raise game.DialogError(message("Auto Buy · магазин не подтверждён. Покупки отменены.",
                                   "Auto Buy · unconfirmed shop. Orders cancelled."))


def _close_inventory(window, halt):
    if not halt() and game.inventory_open():
        if not game.unobstructed(window, halt) or not game.close_inventory():
            raise game.DialogError(message("Auto Buy · проверь инвентарь.", "Auto Buy · check the inventory."))


def visit(event, arrivals, order, halt, report):
    window = game.take_foreground()
    shops = {event.name: order}

    def interrupted():
        return halt() or game.take_foreground() != window

    def expired():
        return interrupted() or arrivals.current(shops) is not event

    if not window or expired():
        return False
    if not fishing.dismiss_catch_result(expired) or expired():
        return False
    if (game.storage_title() or points.merchant_panel() or fishing.skip_visible() or _open_choice()
            or not game.unobstructed(window, expired)):
        if expired():
            return False
        raise game.DialogError(message("Auto Buy · закрой открытое окно перед телепортом.",
                                       "Auto Buy · close the current panel before teleporting."))
    report(f"Auto Buy · {event.name} · Merchant Teleporter")
    if not _teleport(expired, report):
        _close_inventory(window, interrupted)
        report(message("Auto Buy · телепорт не подтверждён, повтора не будет.",
                       "Auto Buy · teleport unconfirmed. No retry."))
        return True

    if not fishing.wait_seconds(1.6, interrupted):
        return True
    _close_inventory(window, interrupted)
    if interrupted():
        return True
    if not _enter(event.name, window, expired):
        if interrupted():
            return True
        # A failed landing is safe to leave by respawning. A dialogue or
        # unrecognized shop must never receive the fishing route's next input.
        if game.storage_title() or points.merchant_panel() or fishing.skip_visible() or _open_choice():
            raise game.DialogError(message("Auto Buy · проверь окно торговца. Покупки отменены.",
                                           "Auto Buy · check the merchant window. Orders cancelled."))
        report(message("Auto Buy · торговец не подтверждён, пропускаю визит.",
                       "Auto Buy · merchant not confirmed. Skipping visit."))
        return True
    # Once inside the shop its identity, stock and price are live evidence.
    # An expiring announcement cannot interrupt receipt verification.
    inventory.purchase(shops, interrupted, report, window=window)
    if not interrupted() and not inventory.wait(lambda: points.merchant_panel() is None
                                                and not fishing.skip_visible() and not _open_choice(), interrupted):
        raise game.DialogError(message("Auto Buy · закрой магазин.", "Auto Buy · close the shop."))
    # Session runner clears at_spot/spawn_ready, retains catch and sale counters.
    return True
