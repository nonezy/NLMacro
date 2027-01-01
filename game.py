"""Linux game input, screen checks and inventory actions for NLMacro."""
import atexit
from contextlib import contextmanager
import difflib
import json
import math
import os
from pathlib import Path
import re
import time
from time import sleep as _sleep

import cv2
import numpy as np

import calibration
from biome_names import base_biome
import inventory_signals
import panel_anchors
import panel_titles
import reward_panel
from linux_desktop import NotFocused, create_desktop
from localization import tr

ABORT = False
cutscene = None
desktop = create_desktop()
atexit.register(desktop.close)
APP_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mmacro-linux"
CONFIG_FILE = APP_DIR / "config.json"


class DialogError(RuntimeError):
    """The game may still have a modal open. Stop before sending other input."""


STEP_DELAY = 0.06
SETTLE_S = 0.3
PACE = 1.0               # PC speed: 0.6 fast to 2 potato
MOUSE_PACE = 1.0         # mouse travel scale
WAIT_FLOOR = 0.6         # shorter waits miss late drawing
LIMIT = 1.0              # show-wait scale, never under 1

def paced(s):
    _sleep(s * PACE)


def held(s):
    """For the game's own animations: never shorter than Normal."""
    _sleep(s * LIMIT)


def set_pace(base):
    """Apply a valid timing factor as a unit, preserving the previous settings on failure."""
    global PACE, LIMIT, MOUSE_PACE
    if type(base) not in (int, float) or not .5 <= base <= 2:
        raise ValueError("Invalid UI timing factor")
    # The pointer can travel faster than menus redraw. Only slow machines
    # need longer animation timeouts. Neither affects movement timestamps.
    PACE, MOUSE_PACE, LIMIT = max(WAIT_FLOOR, base), float(base), max(1., base)

ACTION_SPEEDS = {}


@contextmanager
def action_pace(action):
    global PACE, MOUSE_PACE, LIMIT
    speed = ACTION_SPEEDS.get(action)
    if not speed:
        yield
        return
    previous = PACE, MOUSE_PACE, LIMIT
    set_pace(1 / speed)
    try:
        yield
    finally:
        PACE, MOUSE_PACE, LIMIT = previous


MOVE_DELAY_S = 0.10

roblox_window = desktop.window
find_roblox_window = desktop.window
take_foreground = desktop.foreground
cursor = desktop.cursor
grab = desktop.grab


def client_rect(window):
    return window.x, window.y, window.width, window.height


def window_size():
    window = roblox_window()
    return (window.width, window.height) if window else None


def steady_front():
    return not ABORT and take_foreground() is not None


def down(key):
    if stopped():
        raise NotFocused(tr("Выполнение остановлено"))
    desktop.key(key, True)


def up(key):
    desktop.key(key, False)


def tap(key, hold=0.035, gap=0.035):
    if cutscene_blocked():
        return False
    down(key)
    try:
        paced(hold)
    finally:
        up(key)
    paced(gap)
    return True


def move_to(x, y, settle=MOVE_DELAY_S, *, device_motion=False):
    if stopped():
        raise NotFocused(tr("Выполнение остановлено"))
    if device_motion:
        desktop.move_for_click(x, y)
    else:
        desktop.move(x, y)
    if settle:
        paced(settle)
    return True


def park_pointer(window):
    """Keep the pointer clear of central prompts, the sidebar and player profiles."""
    x, y, w, h = client_rect(window)
    move_to(x + round(w * .18), y + round(h * .28), settle=.2, device_motion=True)


def button(name, is_down):
    if is_down and stopped():
        raise NotFocused(tr("Выполнение остановлено"))
    desktop.button(name, is_down)
    return True


def type_term(term, clear=True):
    """Cancel a partial edit. The field can lose focus during an aura roll."""
    if clear:
        if cutscene_blocked():
            return False
        down('ctrl')
        try:
            if not tap('a'):
                return False
        finally:
            up('ctrl')
        if not tap('backspace'):
            return False
        # Some Roblox text fields do not honour Ctrl+A.
        for _ in range(28):
            if not tap('backspace', 0.012, 0.012):
                return False
    for character in term.lower():
        if not tap(desktop.text_key(character)):
            return False
    return True


def _mouse(flags, data=0, dx=0, dy=0):
    if stopped():
        raise NotFocused(tr("Выполнение остановлено"))
    desktop.relative(dx, dy) if flags == 0x0001 else desktop.scroll(data // 120)
    return True


def client_box(fractions):
    """Convert a client-relative crop. Never guess a desktop area without a client."""
    window = roblox_window()
    if window is None or min(window.width, window.height) <= 0:
        raise NotFocused(tr("Игровое окно потеряло фокус"))
    l, t, r, b = fractions
    if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
        raise ValueError("Invalid client crop")
    # Round local edges before translating, including on monitors left of the origin.
    left, top = int(l * window.width), int(t * window.height)
    return (window.x + left, window.y + top,
            window.x + max(left + 1, int(r * window.width)),
            window.y + max(top + 1, int(b * window.height)))


_STORAGE_TITLES = ("Inventory", "Aura Storage", reward_panel.TITLE)


def storage_title(rgb=None):
    """Classify both side panels together. Their outer frames and X are identical."""
    if rgb is None:
        window = roblox_window()
        if window is None:
            return None
        size = window.width, window.height
        l, t, r, b = panel_titles.region(*size, only=_STORAGE_TITLES)
        image = grab((window.x+l, window.y+t, window.x+r, window.y+b))
        found = panel_titles.detect_region(image, *size, only=_STORAGE_TITLES)
    else:
        found = panel_titles.detect(rgb, only=_STORAGE_TITLES)
    if reward_panel.TITLE in found or len(found) > 1:
        return "blocked"
    return next(iter(found), None)


def inventory_open(rgb=None):
    return storage_title(rgb) == "Inventory"


def runs(idx, gap):
    """Group occupied rows or columns into inclusive text spans."""
    if len(idx):
        for span in np.split(idx, np.flatnonzero(np.diff(idx) > gap) + 1):
            yield int(span[0]), int(span[-1])


def move_path(start, end, most=12):
    """Bounded pointer interpolation with an exact final pixel, even on a small X."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    count = max(1, min(most, math.ceil(math.hypot(dx, dy) / 32)))
    path = []
    for i in range(1, count):
        t = i / count
        weight = t * t * (3 - 2 * t)
        path.append((round(start[0] + dx * weight), round(start[1] + dy * weight)))
    return path + [end]


GLIDE_S = 0.3


def glide(x, y, settle=MOVE_DELAY_S, travel=GLIDE_S):
    path = move_path(cursor(), (x, y))
    delay = travel * MOUSE_PACE / (PACE * len(path))
    for px, py in path[:-1]:
        move_to(px, py, settle=delay)
    move_to(*path[-1], settle=settle)


def click(x, y, park=True, settle=MOVE_DELAY_S, travel=GLIDE_S, *, verify=None):
    """Reject stale targets after the hover, including after a slow verification."""
    window = take_foreground()
    if not window or stopped() or not window.contains(x, y):
        return False
    glide(x, y, settle, travel)
    if (stopped() or take_foreground() != window or
            (verify is not None and not verify()) or cutscene_blocked() or stopped() or take_foreground() != window):
        return False
    if not button("left", True):
        return False
    try:
        time.sleep(.09 * LIMIT)
    finally:
        button("left", False)
    if park and not stopped() and take_foreground() == window:
        park_pointer(window)
    return True


def close_inventory():
    """Only close a named Inventory panel, never the overlapping Aura Storage X."""
    import points
    window = take_foreground()
    if not window or stopped() or not wait_for_cutscene(stopped) or not inventory_open():
        return False
    at = points.centre("inventoryInvClose")

    # A compositor warp alone may leave Nightcap's hit target in Search.
    # Use the same verified device motion as the item cards.
    if not inventory_click(at, lambda: stopped() or take_foreground() != window):
        return False
    for _ in range(5):
        paced(.2)
        if stopped() or take_foreground() != window:
            return False
        if not inventory_open():
            return True
    return False


BUILT_IN = {'play': 'loadingPlayButton', 'collection': 'mainInterfaceCollection',
            'exit_collection': 'collectionLeftExitButton', 'inventory': 'mainInterfaceInventory',
            'items': 'inventoryItemsTab', 'search': 'inventorySearchContent', 'slot1': 'inventoryInvItem[1,1]',
            'slot2': 'inventoryInvItem[1,2]', 'slot3': 'inventoryInvItem[1,3]',
            'use': 'inventoryUseButton', 'aura_storage': 'mainInterfaceAuraStorage'}
RANKED_POTION = re.compile(r"(haste|fortune) potion (i{1,3})", re.I | re.ASCII)
SC, BR = 'strange controller', 'biome randomizer'
CONTROLLER_SECONDS = {BR: 35 * 60, SC: 20 * 60}


INTERRUPT = None

def stopped():
    return ABORT or bool(INTERRUPT and INTERRUPT())


FOLD = str.maketrans('aq0l1|!5', 'oooiiiis')


def fold(text):
    """Screen-read text with the font's look-alikes made one: lower case, no spaces or marks, a/q/0 as o,
    l/1/|/! as i, 5 as s, rn as m, vv as w."""
    s = (text or '').lower().replace('rn', 'm').replace('vv', 'w').translate(FOLD)
    return re.sub(r'[^a-z0-9]', '', s)


def fuzzy_has(text, word, cutoff=0.8):
    """Search OCR text for a phrase with a bounded number of glyph errors.

    Compute a local edit distance in one pass. Each zero at the beginning
    of a row lets the next letter start a new match inside the longer text.
    """
    phrase = fold(word)
    if not phrase or not 0 < cutoff <= 1:
        return False
    source = fold(text)
    if phrase in source:
        return True
    errors = math.floor(len(phrase) * (1 - cutoff) + 1e-9)
    if len(phrase) < 5 or not errors or len(source) + errors < len(phrase):
        return False
    row = list(range(len(phrase) + 1))
    for symbol in source:
        previous, row = row, [0]
        for i, wanted in enumerate(phrase):
            row.append(min(row[i]+1, previous[i+1]+1, previous[i]+(symbol != wanted)))
        if row[-1] <= errors:
            return True
    return False


def fuzzy_same(a, b, cutoff=0.8):
    """Two screen reads of the same words?"""
    a, b = fold(a), fold(b)
    return bool(a) and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= cutoff



DAILY_POINTS = (('daily_claim', 'Daily rewards: Claim button'), ('daily_close', 'Daily rewards: Close button'))
FISH_POINTS = (
    ('fishingMinigameFishButton', 'Fish button'),
    ('fishingMinigameResultCloseButton', 'Close the catch (X)'),
    ('dialogueSkipDialogue', 'Skip dialogue'),
    ('dialogueChoice[1 of 1]', "Captain Flarg's choice"),
    ('fishingShopSellTab', 'Fish shop: Sell tab'),
    ('fishingShopSellItem[1,1]', 'Fish shop: first fish'),
    ('fishingShopSellAllButton', 'Fish shop: Sell All'),
    ('fishingShopSellConfirmSellButton', 'Fish shop: Confirm'),
    ('fishingShopCloseButton', 'Fish shop: close (X)'),
)
MERCHANT_POINTS = (
    ('inventoryInvClose', 'Inventory: close (X)'),
    ('merchantShopSetToMaxButton', 'Merchant shop: Set to Max'),
    ('merchantShopPurchaseAmountBox', 'Merchant shop: amount box'),
    ('merchantShopPurchaseButton', 'Merchant shop: Purchase'),
    ('merchantShopCloseButton', 'Merchant shop: close (X)'),
)
BUILT_IN.update({name: name for name, _ in FISH_POINTS})
BUILT_IN.update({'daily_claim': 'dailyRewardsClaimButton', 'daily_close': 'dailyRewardsCloseButton'})


class DailyClaims:
    """One local grant for the armed game session, shared by every route."""
    def __init__(self, enabled=False, on_uncertain=None):
        self.enabled = enabled is True
        self.pending = False
        self.on_uncertain = on_uncertain

    @property
    def allowed(self):
        return self.enabled and not self.pending


daily_claims = DailyClaims()


def daily_state():
    """Interpret one capture so an earlier heading cannot authorize a later button."""
    window = roblox_window()
    if window is None:
        return 'unreadable'
    geometry = reward_panel.layout(window.width, window.height)
    if geometry is None:
        return 'unreadable'
    l, t, r, b = geometry.capture
    frame = grab((window.x + l, window.y + t, window.x + r, window.y + b))
    state = reward_panel.read(frame, geometry)
    return state if roblox_window() == window else 'unreadable'


def wait_for_cutscene(halt):
    return cutscene is None or cutscene.wait(halt)


def cutscene_blocked():
    """Check just before input. A detected scene invalidates the old target."""
    return cutscene is not None and cutscene.blocked()


def unobstructed(window, halt):
    """Approve a hover only while the same client is in front and no reward covers it."""
    if window is None or halt() or take_foreground() != window:
        return False
    # Reading a title can take time. Revalidate focus and cancellation afterwards.
    # Waiting here could approve a stale purchase. Discard the pending click.
    return (daily_state() is None and not halt() and not cutscene_blocked()
            and take_foreground() == window and not halt())


def press_daily(state, halt, *, dismiss=False):
    """Recheck the header and action after hovering, using the same boxes as the reader."""
    import points
    if state not in ('claim', 'claimed', 'disabled', 'inactive') or halt():
        return False
    claim = state == 'claim' and not dismiss
    if claim and not daily_claims.allowed:
        return False
    window = take_foreground()
    if window is None:
        return False
    name = 'daily_claim' if claim else 'daily_close'
    box = points.rule_box(BUILT_IN[name])
    if not box or halt():
        return False
    left, top, right, bottom = box
    spot = point_at(name)
    if not spot or not (left <= spot[0] < right and top <= spot[1] < bottom):
        return False
    if claim and abs(spot[0] - (left+right)//2) < (right-left)//4:
        # Centre the pointer in the blank part of the button to the left of the word.
        spot = left + (right-left)//5, (top+bottom)//2

    # Nightcap can draw the cursor over Claim but keep the previous hover
    # target until a device motion arrives. Re-read the same panel afterwards.
    if halt() or stopped() or take_foreground() != window or not window.contains(*spot):
        return False
    move_to(*spot, settle=.24, device_motion=True)
    if (halt() or stopped() or take_foreground() != window or daily_state() != state
            or points.rule_box(BUILT_IN[name]) != box or cutscene_blocked() or halt() or stopped()
            or take_foreground() != window):
        return False
    # False means the desktop rejected the click before pressing the button.
    # An exception after button-down is ambiguous and must keep the latch.
    if claim:
        daily_claims.pending = True
    if not desktop.click_at(*spot):
        if claim:
            daily_claims.pending = False
        return False
    paced(1.2 if claim else 0.6)
    return True


def handle_daily_rewards(halt, say):
    """Resolve the popup synchronously, without restarting the current activity."""
    try:
        cleared = _resolve_daily_rewards(halt, say)
    finally:
        if daily_claims.pending and daily_claims.on_uncertain:
            daily_claims.on_uncertain()
    return cleared and not halt()


def _resolve_daily_rewards(halt, say):
    attempted_claim = False
    claim_reported = False
    attempted_close = False
    cleared_pointer = False
    for attempt in range(6):
        if halt():
            return False
        state = daily_state()
        if state is None:
            if attempted_claim or attempted_close:
                paced(0.25)
                if halt():
                    return False
                if daily_state() is not None:
                    continue
            if attempted_claim and not claim_reported:
                say(tr('Daily Rewards · Claim нажат, получение не подтверждено.'))
            if attempted_close or attempted_claim:
                say(tr('Окно Daily Rewards закрыто.'))
            return True
        if attempted_claim and state == 'claimed' and not claim_reported:
            daily_claims.pending = False
            say(tr('Ежедневная награда получена.'))
            claim_reported = True
        if attempt == 5:
            break
        if attempted_close:
            paced(0.4)
        elif state == 'covered' and not cleared_pointer:
            window = take_foreground()
            if window is None or halt() or window != roblox_window():
                return False
            park_pointer(window)
            cleared_pointer = True
        elif state == 'claim' and not attempted_claim:
            if daily_claims.allowed:
                attempted_claim = press_daily(state, halt)
            else:
                # The modal can cover Sell or Talk even when claiming is off.
                attempted_close = press_daily(state, halt, dismiss=True)
        elif state in ('claimed', 'disabled') or (attempted_claim and state == 'inactive'):
            attempted_close = press_daily(state, halt)
        else:
            paced(0.4)
    return False


def items_shown():
    """Confirm both the Inventory title and its framed Use label."""
    import points
    return inventory_shown() and inventory_signals.items_tab(points.grab("inventoryUseButton"))


def select_items(halt):
    """Confirm the tab after the click before typing into search."""
    if items_shown():
        return True
    for _ in range(3):
        if halt() or not press_point('items', settle=0.45):
            return False
        if items_shown():
            return True
    return False


def item_pass(biome_now, say=print, terms=(BR, SC), *, cooldowns=None):
    """Use one of each item in `terms` in one Inventory visit; None if the Inventory couldn't be seen."""
    if stopped():
        return []
    if not steady_front():
        say('WARN item_pass_skipped reason="Roblox not staying in front" used=[]')
        return None
    paced(SETTLE_S)
    used, unseen = [], True
    if open_by_click('inventory', stopped) and not stopped() and select_items(stopped):
        say(tr("Инвентарь · предметы открыты"))
        unseen = False
        for term in terms:
            if stopped():
                break
            say(tr("Поиск предмета · {term}", term=term))
            slot = search_item(term, say, stopped, paced)        # reopens Inventory if Use shut it
            if slot is not None and not stopped() and press_use(slot, term, say, biome_now, cooldowns=cooldowns):
                used.append(term)
            elif not stopped():
                unseen = unseen or not inventory_shown()
                if not cooldowns or term not in cooldowns:
                    say('WARN item_not_used term="%s"' % term)
    if unseen and not used and not stopped():
        say('WARN item_pass_unseen reason="Inventory not on screen"')
        used = None
    if INTERRUPT and INTERRUPT():
        return used                             # left open for merchant or pop
    if not stopped():
        close_inventory()
    return used


def load_points():
    """Only import old clicks recorded at this size. Current calibration is per client."""
    try:
        if not CONFIG_FILE.is_file() or CONFIG_FILE.is_symlink() or CONFIG_FILE.stat().st_size > 65536:
            return {}
        config = json.loads(CONFIG_FILE.read_bytes())
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(config, dict) or not isinstance(config.get("clicks"), dict):
        return {}
    size = window_size()
    if size is None:
        return {}
    points = {}
    for key, entry in config["clicks"].items():
        if key not in BUILT_IN or not isinstance(entry, list) or len(entry) != 4:
            continue
        x, y, width, height = entry
        if (type(width) is int and type(height) is int and (width, height) == size
                and all(type(v) in (float, int) and 0 <= v < 1 for v in (x, y))):
            points[key] = x, y
    return points


def press_point(name, settle=0.3, travel=GLIDE_S):
    """Keep the original client through lookup, hover and the actual click."""
    window = find_roblox_window()
    if window is None or stopped():
        return False
    at = point_at(name)
    if at is None or take_foreground() != window:
        return False
    if not (window.x <= at[0] < window.x+window.width and window.y <= at[1] < window.y+window.height):
        return False
    glide(*at, settle=0, travel=travel)
    if stopped() or take_foreground() != window:
        return False
    # Nightcap needs device motion after a compositor warp.
    move_to(*at, settle=.18, device_motion=True)
    if name in ("items", "search") and (stopped() or not inventory_open()):
        return False
    if not unobstructed(window, stopped) or not desktop.click_at(*at):
        return False
    paced(settle)
    return True


def point_at(name):
    """Use client-specific calibration first. Validate legacy clicks inside the control."""
    adjusted = calibration.point(name)
    if adjusted:
        return adjusted
    if name in BUILT_IN:
        import points
        return points.centre(BUILT_IN[name])
    return None


def collection_open():
    """Is Collection up? Looks for the thin bright lines around its list buttons. None if its box is unknown."""
    import points
    b = points.box('collectionLeftScroll')
    if b is None:
        return None
    l, t, r, bottom = b
    w, h = r - l, bottom - t
    image = grab((l + w // 20, t + h * 2 // 5, r - w // 20, bottom))
    if image is None or not image.size or not np.ptp(image):
        return None
    v = image.astype(np.int16).min(axis=2)
    line = (v[2:-2] >= v[:-4] + 30) & (v[2:-2] >= v[4:] + 30)
    # The leaderboard and Stella's recipe panel also have long separators.
    # Collection repeats a row about every 1/12 of this crop. Some frames
    # show both edges of each button, separated by a much smaller gap.
    rows = np.flatnonzero(line.mean(axis=1) >= .8)
    gaps = np.diff(rows)
    regular = (gaps >= .05 * len(v)) & (gaps <= .105 * len(v))
    return bool(np.count_nonzero(regular) >= 5 and rows[-1] - rows[0] >= len(v) // 3)


after_align = None       # once after next camera squaring (daily rewards)
align_fails = 0


ZOOM_OUT_STEPS = 40


def _camera_settled(window, stop):
    """Wait for a visible, steady viewport after scrolling, without reading the HUD."""
    x, y, w, h = client_rect(window)
    box = (x + w // 6, y + h // 3, x + 5*w // 6, y + 3*h // 4)
    previous = None
    for _ in range(5):
        if stop() or stopped() or take_foreground() != window:
            return False
        frame = grab(box)
        if frame is None or not frame.size:
            return False
        grey = cv2.cvtColor(cv2.resize(frame, (120, 48), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
        # Exclude the animated avatar. Dark or blank transition frames alone
        # cannot establish a stable view of the world.
        sides = np.hstack((grey[:, :40], grey[:, -40:]))
        if sides.std() < 3:
            previous = None
        else:
            if previous is not None and (cv2.absdiff(previous, sides) < 12).mean() >= .80:
                return not stop() and not stopped() and take_foreground() == window
            previous = sides
        _sleep(.12)
    return False


def zoom_out_camera(stop):
    """Scroll over the viewport until the game clamps the camera distance."""
    if stop():
        return False
    window = take_foreground()
    if window is None:
        return False
    x, y, width, height = client_rect(window)
    move_to(x + width // 2, y + height // 2, settle=0.1)
    # Separate wheel events work with both uinput and nested XWayland.
    for _ in range(ZOOM_OUT_STEPS):
        if stop() or stopped():
            return False
        desktop.scroll(-1)
        _sleep(0.03)
    return _camera_settled(window, stop)


def _late_collection(window, stop):
    """Allow one delayed transition after the last sidebar press, without more input."""
    seen = False
    for _ in range(4):
        _sleep(.12)
        if stop() or stopped() or take_foreground() != window:
            return False
        state = collection_open()
        if state is None or stop() or stopped() or take_foreground() != window:
            return False
        if state and seen:
            return True
        seen = state
    return False


def align_camera(stop=lambda: False):
    """Open and close Collection to square the camera. False if it never opened or shut."""
    global after_align, align_fails
    if stop() or stopped() or (window := take_foreground()) is None:
        return False

    def failed(reason):
        global align_fails
        if not stop() and not stopped():
            print('WARN camera_unverified step=%s' % reason)
            align_fails += 1
        return False

    for go in range(1, 4):
        if stop() or stopped() or not wait_for_cutscene(stop):
            return False
        state = collection_open()
        if state is None:
            return failed('collection_state')
        if state is True:
            break
        clicked = press_point('collection', settle=1.0, travel=0.6)
        if clicked:
            if not wait_for_cutscene(stop):
                return False
            state = collection_open()
            if state is True:
                break
            if state is None:
                return failed('collection_open')
            if go == 3:
                if not _late_collection(window, stop):
                    return failed('collection_open')
                print('collection_open_delayed')
                break
        if stop() or stopped() or take_foreground() != window:
            return False
        print('WARN collection_open_failed attempt=%d/3' % go)
        x, y = cursor()
        # In first person the pointer snaps back to the centre. Release it once
        # before retrying the sidebar, then still verify Collection and zoom.
        if not clicked and go == 1:
            left, top, width, height = client_rect(window)
            if max(abs(x - left - width // 2), abs(y - top - height // 2)) <= 3:
                if take_foreground() != window or not zoom_out_camera(stop):
                    return failed('first_person_zoom')
                continue
        glide(x + 60, y + 120)                  # off it to hover fresh
    else:
        return failed('collection_open')

    for go in range(4):
        if stop() or stopped() or not wait_for_cutscene(stop) or take_foreground() != window:
            return False
        # A visible chat can intercept Exit. Don't repeat a blocked click
        # before checking the toolbar and the panel behind it.
        if go and press_chat():
            if stop() or stopped() or take_foreground() != window:
                return False
            state = collection_open()
            if state is False:
                break
            if state is None:
                return failed('collection_exit')
        if not press_point('exit_collection', settle=0.5):
            return failed('collection_exit_click')
        if not wait_for_cutscene(stop):
            return False
        state = collection_open()
        if state is False:
            break
        if state is None:
            return failed('collection_exit')
        print('WARN collection_still_open attempt=%d/4' % (go + 1))
    else:
        return failed('collection_exit')
    if after_align and not stop() and not stopped():
        go, after_align = after_align, None
        go()
    if not zoom_out_camera(stop):
        return failed('zoom')
    if collection_open() is not False:
        return failed('collection_after_zoom')
    align_fails = 0
    return True


TILT_STEPS, TILT_STEP = 20, 10


def tilt_up(stop=stopped, *, steps=TILT_STEPS):
    """Hold right click and drag down so the camera looks down from above."""
    w = take_foreground()
    if w is None or stop():
        return False
    x0, y0, cw, ch = client_rect(w)
    move_to(x0 + cw // 2, y0 + ch // 2, 0.2)
    button('right', True)
    try:
        paced(0.2)
        for _ in range(steps):
            if stop():
                return False
            _mouse(0x0001, dy=TILT_STEP)
            time.sleep(0.03)
        paced(0.2)
    finally:
        button('right', False)
    paced(0.3)
    return not stop()


def press_chat():
    """Clear chat only when it is visibly open and Collection is still behind it."""
    window = take_foreground()
    if not window or stopped() or collection_open() is not True:
        return False
    x, y, width, height = client_rect(window)
    box = (x, y, x + min(width, 300), y + min(height, 100))
    target = panel_anchors.open_chat(grab(box))
    if not target:
        return False

    def unchanged():
        return (unobstructed(window, stopped) and collection_open() is True
                and panel_anchors.open_chat(grab(box)) == target)

    at = x+target[0], y+target[1]
    if not window.contains(*at) or take_foreground() != window or stopped():
        return False
    move_to(*at, settle=.12, device_motion=True)
    if not unchanged() or cutscene_blocked() or stopped() or take_foreground() != window or not desktop.click_at(*at):
        return False
    paced(.3)
    return True


def inventory_shown():
    """Check that the Inventory is visible before interacting with it."""
    return inventory_open()


def reopened(halt=stopped):
    """Resume only in the same client. Do not open Inventory on top of a different panel."""
    if halt():
        return False
    window = take_foreground()
    deadline = time.monotonic() + BACK_S * LIMIT

    def interrupted():
        return halt() or take_foreground() != window

    while window and not interrupted():
        panel = storage_title()
        if panel:
            return panel == "Inventory" and not interrupted()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return unobstructed(window, interrupted) and open_by_click("inventory", interrupted)
        _sleep(min(.2 * PACE, remaining))
    return False


def amount_one(rgb):
    """Does the Use amount box read 1? A 1 is one narrow upright stroke; a caret is too thin to count."""
    if rgb is None or not rgb.size:
        return False
    h, w = rgb.shape[:2]
    # The tab-derived calibration can shift the box by a few pixels.
    # Exclude corner brackets but keep the entire centred number.
    field = rgb[h // 6:h * 5 // 6, w // 6:w * 5 // 6]
    white = field.min(-1)
    if not (white > 150).any():
        return False
    ink = white > 130  # include the antialiased cap on small digits
    rows, cols = np.nonzero(ink)
    if not rows.size:
        return False
    tall = int(rows[-1] - rows[0] + 1)
    left, right = int(cols.min()), int(cols.max())
    if tall < .30 * h or abs((left + right) / 2 - field.shape[1] / 2) > .10 * w:
        return False
    # Count the whole ink span, including any second digit. A blinking
    # insertion caret alone is too thin and has no left-facing top cap.
    if not max(1, .12 * tall) < right - left + 1 < .45 * tall:
        return False
    glyph = ink[rows[0]:rows[-1] + 1, left:right + 1]
    stem = glyph[max(1, tall // 3):max(2, tall - 1)]
    return bool(stem.all(axis=0).sum() >= max(1, round(tall * .12)) and glyph[:max(1, tall // 3), 0].any()
                and not stem[:, 0].any())


def single_controller_available(slot, term):
    """Verify the filtered card and its stack count before trusting a dim amount."""
    import points
    from ocr import read_word

    if find_item(term)[0] != slot:
        return False
    card = points.box(BUILT_IN['slot%d' % (slot + 1)])
    if card is None:
        return False
    left, top, right, bottom = card
    width, height = right - left, bottom - top
    count = grab((left + round(width * 0.55), top + round(height * 0.63),
                  right - round(width * 0.06), bottom - round(height * 0.13)))
    if not count.size:
        return False
    text = read_word(cv2.resize(count, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC))
    return text.strip().casefold().replace('×', 'x').rstrip('.,') == 'x1'


def controller_amount_one(slot, term):
    """Accept a visible 1, or a dim 1 backed by the matching card's x1 count."""
    import points
    from ocr import read_word

    rgb = points.grab('inventoryUseAmount')
    if rgb is None or not rgb.size:
        return False
    if amount_one(rgb):
        return True
    height, width = rgb.shape[:2]
    field = rgb[height // 6:height * 5 // 6, width // 6:width * 5 // 6]
    if not field.size or (field.min(axis=2) > 150).sum() > 4:
        return False
    middle = rgb[height // 6:height * 5 // 6, round(width * 0.35):round(width * 0.65)]
    if not middle.size:
        return False
    lower = middle[round(height * 0.12):]
    if all(read_word(cv2.resize(crop, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)).strip() != '1'
           for crop in (middle, lower) if crop.size):
        return False
    return single_controller_available(slot, term)


def use_one(slot, term, halt):
    """Check the existing amount without typing into a layout-dependent field."""
    return not halt() and inventory_shown() and controller_amount_one(slot, term)


SEARCH_TRIES = 2
RESULTS_S = 2.0
BACK_S = 2.0


def use_lit():
    """The selected card and amount still need independent verification."""
    import points
    return inventory_signals.use_lit(points.grab("inventoryUseButton"))


def controller_description_matches(description, term):
    """Distinguish the two controllers by the effect shown in the selected-item pane."""
    markers = {
        BR: ("fully functional", "regardless of"),
        SC: ("somewhat flimsy", "according to"),
    }
    return term in markers and all(fuzzy_has(description, phrase, cutoff=0.90) for phrase in markers[term])


def selected_description(*, short=False):
    """Read the effect text without including unrelated sections below it."""
    import points
    from ocr import read_lines
    amount = points.box('inventoryUseAmount')
    use = points.box('inventoryUseButton')
    if amount is None or use is None:
        return ""
    height = use[3] - use[1]
    # At 1600×900 both controller effects wrap onto a fifth line.
    # Potions and the merchant locator have shorter, independent signatures.
    depth = 2.83 if short else 4.23
    box = (amount[0] - round(height * 0.87), use[3] + round(height * 0.50),
           use[2] + round(height * 0.93), use[3] + round(height * depth))
    crop = grab(box)
    if crop is None or not crop.size:
        return ""
    return " ".join(read_lines(cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))


def inventory_click(at, halt, *, verify=None):
    """Keep the original window and item panel through the hover."""
    if halt() or not at:
        return False
    window = take_foreground()
    if not window or not window.contains(*at):
        return False
    move_to(*at, settle=.24, device_motion=True)
    return (not halt() and inventory_open() and (verify is None or verify())
            and not halt() and unobstructed(window, halt)
            and desktop.click_at(*at))


def select_controller(slot, term, say, halt=stopped):
    """Click the verified card until that controller is shown in the details pane."""
    import points
    if halt() or not items_shown():
        return False
    if find_item(term)[0] != slot:
        say('WARN use_skipped term="%s" reason="slot changed"' % term)
        return False
    name = 'slot%d' % (slot + 1)
    at = point_at(name)
    cell = points.box(BUILT_IN[name])
    if at is None or cell is None:
        return False
    l, t, r, b = cell
    # The first click may only release the search field. Retry inside the card
    # and verify the details pane which otherwise keeps the old selection.
    target = (at[0], at[1] - round((b - t) * 0.29))
    for _ in range(3):
        if not inventory_click(target, halt):
            return False
        paced(0.5)
        if halt():
            return False
        if controller_description_matches(selected_description(), term) and use_lit():
            say('item_selected term="%s" slot=%d' % (term, slot + 1))
            return True
    say('WARN use_skipped term="%s" reason="selected item description not confirmed"' % term)
    return False


def _biome_name(reading):
    return reading[0] if isinstance(reading, tuple) else reading


def await_biome_change(before, biome_now, halt, timeout=2.5):
    """Wait for a new biome from the game log after Use."""
    original = base_biome(_biome_name(before) or "")
    deadline = time.monotonic() + timeout
    while True:
        current = _biome_name(biome_now())
        if current and base_biome(current) != original:
            return current
        if halt() or time.monotonic() >= deadline:
            return None
        _sleep(0.12)


def _controller_seconds(term, lines):
    """Nightcap uses a middle dot and can omit the leading zero in seconds."""
    matches = [s for s in lines if fuzzy_has(s, term + ' cooldown', cutoff=.93)]
    if len(matches) != 1:
        return None
    text = ''.join(matches[0].lower().split())
    found = re.fullmatch(r'([a-z]+)cooldown([0-9]{1,2})[:.·-]([0-5]?[0-9])[li]eft', text)
    if not found or fold(found[1]) != fold(term):
        return None
    remaining = 60 * int(found[2]) + int(found[3])
    return remaining if 0 < remaining <= CONTROLLER_SECONDS.get(term, 0) else None


def _ambiguous_clock(term, caption):
    """Only a constraint. Never use this reading to start a timer by itself."""
    text = ''.join(caption.lower().split())
    found = re.fullmatch(r'([a-z]+)cooldown([0-9a-z]{1,2})[:.·-]([0-9a-z]{1,2})[li]eft', text)
    if not found:
        return None
    fields = found[2] + found[3]
    # The enlarged panel can say "Stronoe" even when both the original
    # and the isolated row show the correct name. Still require both.
    name, expected = fold(found[1]), fold(term)
    if (fields.isalpha() or len(name) != len(expected)
            or sum(a != b for a, b in zip(name, expected)) > 1
            or (name == expected and fields.isdigit())):
        return None
    return tuple(re.sub('[a-z]', '?', value) for value in (found[2], found[3]))


def _agrees_with_clock(partial, digits):
    """Letters carry no information. Widths and all actual digits must agree."""
    return (len(digits) == 2 and all(len(a) == len(b) and all(x == y or x == '?' for x, y in zip(a, b))
                                     for a, b in zip(partial, digits)))


def _isolated_clock(term, row, clock_words, primary):
    """Read an ambiguous number separately without turning a letter into a digit."""
    from ocr import read_word

    minutes, seconds = clock_words
    r, g, b = cv2.split(row)
    ink = (r >= 130) & (cv2.subtract(r, g) > 58) & (cv2.subtract(r, b) > 52)
    runs = np.flatnonzero(np.diff(np.r_[False, ink.any(axis=0), False])).reshape(-1, 2)
    # "ft" in "left" can touch at 900p. Accept only a single placement
    # with a short separator, full-height digits and a gap on either side.
    n, m = len(minutes), len(seconds)
    candidates = []
    for suffix in (4, 3):
        start = len(runs) - suffix - n - m - 1
        if start < 1:
            continue
        clock = runs[start:-suffix]
        heights = [ink[:, l:r].any(axis=1).sum() for l, r in clock]
        if heights[n] > .25 * len(row) or min(heights[:n] + heights[n+1:]) < .35 * len(row):
            continue
        left, right = clock[0, 0], clock[-1, 1]
        if left - runs[start-1, 1] >= 3 and runs[-suffix, 0] - right >= 3:
            candidates.append((left, right))
    if len(candidates) != 1:
        return None
    left, right = candidates[0]
    area = row[:, left-2:right+2]
    reads = []
    for image in (area, cv2.cvtColor(area[:, :, 0], cv2.COLOR_GRAY2RGB)):
        value = ''.join(read_word(image).split())
        digits = re.fullmatch(r'([0-9]{1,2})[:.·-]([0-9]{1,2})', value)
        if not digits or not all(_agrees_with_clock(parts, digits.groups()) for parts in (clock_words, primary)):
            return None
        reads.append(_controller_seconds(term, [term + ' cooldown ' + value + ' left']))
    return reads[0] if reads[0] == reads[1] else None


def _controller_caption(crop):
    """Isolate one red warning line below the heading, excluding the red frame."""
    h, w = crop.shape[:2]
    margin = max(1, w // 25)
    if w < 120 or h < 72:
        return None
    r, g, b = cv2.split(crop[:, margin:-margin])
    red = (r >= 130) & (cv2.subtract(r, g) > 58) & (cv2.subtract(r, b) > 52)
    kernel = np.ones((max(1, round(.009 * h)), round(.042 * w)), np.uint8)
    stats = cv2.connectedComponentsWithStats(cv2.dilate(red.astype(np.uint8), kernel))[2][1:]
    candidates = [(x, y, width, height) for x, y, width, height, _ in stats
                  if width > .41 * w and .02 * h <= height < .11 * h]
    if len(candidates) != 1:
        return None
    x, y, width, height = candidates[0]
    pad = max(2, round(.014 * h))
    if y < pad or y + height + pad >= h:
        return None
    return crop[y-pad:y+height+pad-1, margin+x:margin+x+width]


def _caption_seconds(term, row, primary):
    """Confirm the red timer without replacing an OCR letter with a digit."""
    from ocr import read_word

    caption = read_word(row)
    seconds = _controller_seconds(term, [caption])
    if seconds is not None:
        digits = re.findall(r'[0-9]+', caption)
        if not _agrees_with_clock(primary, digits):
            return None
        red = cv2.cvtColor(row[:, :, 0], cv2.COLOR_GRAY2RGB)
        other = read_word(red)
        if _controller_seconds(term, [other]) == seconds:
            return seconds
        partial = _ambiguous_clock(term, other)
        if partial and _agrees_with_clock(partial, digits):
            # The red channel may lose a zero in the caption ("1·3o").
            # Require two more complete reads of the numeric region alone.
            return _isolated_clock(term, row, digits, primary)
        return None
    parts = _ambiguous_clock(term, caption)
    if not parts or tuple(map(len, parts)) != tuple(map(len, primary)):
        return None
    # The full toast may say "0·4o" and the text line "O·40".
    # Retry at two scales only if every digit is clear in at least one.
    if all(a.isdigit() or b.isdigit() for a, b in zip(''.join(primary), ''.join(parts))):
        red = cv2.cvtColor(row[:, :, 0], cv2.COLOR_GRAY2RGB)
        first = read_word(red)
        seconds = _controller_seconds(term, [first])
        if seconds is None or not all(_agrees_with_clock(p, re.findall(r'[0-9]+', first))
                                      for p in (parts, primary)):
            return None
        larger = cv2.resize(red, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return seconds if _controller_seconds(term, [read_word(larger)]) == seconds else None
    return _isolated_clock(term, row, parts, primary)


def controller_on_cooldown(term, cooldowns=None):
    """Read the game's item-specific cooldown toast while it is still visible."""
    from ocr import read_lines, read_word

    crop = grab(client_box((0.79, 0.62, 1.0, 0.86)))
    if crop is None or not crop.size:
        return False
    small = crop.shape[1] < 360
    zoom = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC) if small else crop
    lines = read_lines(zoom)
    matches = [line for line in lines if fuzzy_has(line, term + ' cooldown', cutoff=.93)]
    if not matches:
        return False
    if cooldowns is None or len(matches) != 1:
        return True
    # Either scale can confuse a digit with a letter, such as 2·3s for 2·35.
    # A fuzzy match blocks another Use. Setting the timer needs two full reads.
    seconds = _controller_seconds(term, matches)
    partial = _ambiguous_clock(term, matches[0])
    if seconds is None and not partial:
        return True
    other = crop if small else cv2.resize(crop, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    native = [line for line in read_lines(other) if fuzzy_has(line, term + ' cooldown', cutoff=.93)]
    if len(native) > 1:
        return True
    other_seconds = _controller_seconds(term, native)
    if seconds is not None and other_seconds is not None:
        if seconds == other_seconds:
            cooldowns[term] = seconds
        return True
    if seconds is not None:
        partial = _ambiguous_clock(term, native[0]) if native else None
    elif other_seconds is not None:
        matches, seconds = native, other_seconds
    elif native and partial != _ambiguous_clock(term, native[0]):
        # Both scales are incomplete. Never let a cropped row override
        # conflicting digits, field widths or an out-of-range clock.
        return True
    if not partial:
        return True
    row = _controller_caption(crop)
    if row is None:
        return True
    if seconds is None:
        seconds = _caption_seconds(term, row, partial)
        if seconds is not None:
            cooldowns[term] = seconds
    elif (_agrees_with_clock(partial, re.findall(r'[0-9]+', matches[0]))
          and _controller_seconds(term, [read_word(row)]) == seconds):
        cooldowns[term] = seconds
    return True


def use_area(box):
    """Keep the cursor left of the Use lettering during the final OCR check."""
    if box is None:
        return None
    l, t, r, b = box
    return l, t, l + 2 * round((r - l) * .15), t + 2 * round((b - t) * .37)


def press_use(slot, term, say, biome_now, halt=stopped, *, cooldowns=None):
    import points
    if term not in (BR, SC) or not select_controller(slot, term, say, halt):
        return False
    reset = not use_one(slot, term, halt)
    box = points.box('inventoryUseButton')
    if box is None:
        return False
    l, t, r, b = use_area(box)
    at = ((l + r) // 2, (t + b) // 2)
    before = biome_now()
    if halt() or not _biome_name(before):
        return False
    attempts = 2 if reset else 1
    for attempt in range(1, attempts + 1):
        if halt() or not inventory_shown() or not use_lit():
            return False
        # A previous potion count (or a "+" on some layouts) is cleared by
        # Use itself. Only a verified x1 stack permits that first click.
        check = single_controller_available if reset and attempt == 1 else controller_amount_one
        verified = check(slot, term)
        if attempt == 2 and not verified and not halt():
            # A caret or cursor can briefly obscure the reset amount.
            held(.3)
            verified = use_one(slot, term, halt) and use_lit()
        if not verified:
            say('WARN use_skipped term="%s" reason="quantity not confirmed"' % term)
            return False
        if not controller_description_matches(selected_description(), term):
            say('WARN use_skipped term="%s" reason="selected item changed before Use"' % term)
            return False
        if biome_now() != before:
            say('WARN use_skipped term="%s" reason="biome changed"' % term)
            return False
        def still_selected():
            # Hover can change selection, amount or the biome. Compare the
            # revision too, so even a quick A → B → A cancels this attempt.
            return (biome_now() == before
                    and controller_description_matches(selected_description(), term)
                    and not halt() and items_shown() and find_item(term)[0] == slot and check(slot, term)
                    and not halt() and use_lit() and points.box('inventoryUseButton') == box
                    and biome_now() == before)

        if not inventory_click(at, halt, verify=still_selected):
            if not halt():
                say('WARN use_skipped term="%s" reason="Use click rejected"' % term)
            return False
        say('item_use_clicked term="%s" slot=%d attempt=%d' % (term, slot + 1, attempt))
        notice_ready = time.monotonic() + .6
        current = await_biome_change(before, biome_now, halt)
        if not current and halt():
            break
        # A natural biome can expire in the same second as a rejected Use.
        # Let the warning slide in even when the log changes immediately.
        remaining = notice_ready - time.monotonic()
        if current and remaining > 0:
            held(remaining)
        if controller_on_cooldown(term, cooldowns):
            say('WARN item_use_cooldown term="%s"' % term)
            return False
        if current or halt():
            break
        if attempt == attempts:
            current = await_biome_change(before, biome_now, halt)
    if current:
        say('item_use_confirmed term="%s" biome="%s"' % (term, current))
        return True
    if not halt():
        say('WARN item_use_unconfirmed term="%s" attempts=%d' % (term, attempt))
    return False


def search_item(term, say, halt, wait, tries=SEARCH_TRIES):
    """Type `term` in the Inventory search and return the slot to use (read the same twice), or None."""
    for go in range(tries):
        again = 'retry' if go < tries - 1 else 'give_up'
        if halt():
            return None
        if not inventory_shown() and not reopened(halt):
            say('ERROR item_search_failed term="%s" reason="Inventory gone, would not reopen"' % term)
            return None
        if not select_items(halt):
            say('WARN item_search_failed reason="Items tab not verified"')
            return None
        if not press_point('search', settle=0.08) or not press_point('search', settle=0.2, travel=0):
            return None
        if not items_shown():
            continue
        if not type_term(term):
            return None
        wait(0.6)
        slot, colours = None, []
        end = time.monotonic() + RESULTS_S * LIMIT
        while not halt():
            slot, colours = find_item(term)
            if slot is not None:
                wait(0.3)
                if find_item(term)[0] == slot:  # grid may still redraw
                    return slot
            if time.monotonic() >= end or colours == ['no Inventory']:
                break
            wait(0.4)
        if halt():
            return None
        say('WARN item_search term="%s" results=[%s]%s attempt=%d/%d next=%s'
            % (term, ','.join(colours), '' if colours else ' slot_spots=false', go + 1, tries, again))
    return None


OPEN_TRIES = 4           # cutscenes eat clicks up to 6 s
OPEN_WAIT = 1.5


def open_by_click(name, halted=stopped):
    """Wait for the Inventory title before typing, even on a new screen size."""
    if name != "inventory":
        return False
    for _ in range(OPEN_TRIES):
        if halted() or not wait_for_cutscene(halted):
            return False
        current = storage_title()
        if current:
            return current == "Inventory" and not halted()
        if halted() or not press_point(name, settle=.4):
            return False
        if not halted() and inventory_open():
            return not halted()
        paced(OPEN_WAIT)
    return not halted() and inventory_open()


def _small_potion_label(crop, pitch):
    """Keep the separated L or XL on tiny potion cards in the same OCR row."""
    from ocr import read_word

    r, g, b = crop.astype(np.int16).transpose(2, 0, 1)
    green = (g >= 80) & (g - r >= 25) & (g - b >= 25)
    blue = (b >= 80) & (b - r >= 35) & (b - g >= 18)
    if max(green.sum(), blue.sum()) < .005 * pitch ** 2:
        return None
    speed = blue.sum() > green.sum()
    mask = blue if speed else green
    rows = list(runs(np.flatnonzero(mask.any(axis=1)), 1))
    if len(rows) != 2:
        return ""
    words = []
    for top, bottom in rows:
        # Ignore only the vertical frame. Include *all* ink across the row,
        # even a disconnected glyph or a suffix of a different colour.
        margin = max(1, round(.07 * pitch))
        ink = crop[top:bottom + 1, margin:-margin].max(axis=(0, 2)) >= 48
        cols = np.flatnonzero(ink)
        if (not cols.size or cols[0] < 2 or cols[-1] >= len(ink) - 2
                or top < 2 or bottom >= len(crop) - 2):
            return ""
        # Normalize the coloured ink against the translucent card. The same
        # label otherwise changes with the world and weather behind it.
        row = crop[top - 2:bottom + 3, margin + cols[0] - 1:margin + cols[-1] + 2, 2 if speed else 1]
        row = np.maximum(row.astype(float) - np.percentile(row, 20), 0)
        if not row.max():
            return ""
        row = cv2.cvtColor(np.rint(row * 135 / row.max()).astype(np.uint8), cv2.COLOR_GRAY2RGB)
        # Preserve the tiny suffix strokes. Only the blue S needs smoothing
        # to keep its two open loops from reading as a B.
        method = cv2.INTER_LINEAR if speed and not words else cv2.INTER_NEAREST
        readings = [read_word(cv2.resize(row, None, fx=k, fy=k, interpolation=method)).strip()
                    for k in (3, 4)]
        if not readings[0] or readings[0].casefold() != readings[1].casefold():
            return ""
        words.append(readings[0])

    # A bright background at Flarg makes the rounded second 'o' read
    # as 'a' at both scales. Keep the independent tier-width check below.
    if words[1].casefold() == "potian":
        words[1] = "Potion"
    match = re.fullmatch(r'Potion(?: ?(XL|L))?', words[1], re.I | re.ASCII)
    if words[0].casefold() != ('speed' if speed else 'lucky') or not match:
        return ""
    suffix = match[1]
    parts = list(runs(cols, max(2, round(.04 * pitch))))
    # A clipped OCR result must never turn a larger potion into a plain one.
    if len(parts) != (2 if suffix else 1) or not .35 <= (parts[0][1] - parts[0][0] + 1) / pitch <= .46:
        return ""
    if suffix:
        width = (parts[-1][1] - parts[-1][0] + 1) / pitch
        lower, upper = (.05, .10) if len(suffix) == 1 else (.11, .20)
        if not lower <= width <= upper:
            return ""
    return ' '.join(words)


def _ranked_potion_label(crop, pitch, family):
    """Read both words and count the I strokes separately on Haste/Fortune cards."""
    from ocr import read_word

    r, g, b = cv2.split(crop)
    blue = family == "haste"
    ink = cv2.subtract(b, r) if blue else cv2.subtract(g, cv2.max(r, b))
    margin = max(1, round(.07 * pitch))
    ink[:, :margin] = ink[:, -margin:] = 0
    split = len(ink) // 2
    if not split or ink.max() < 30:
        return ""
    # OCR may drop the entire suffix or report II as !l. Separate the word
    # and numeral by their wider gap, then require a centered, complete row.
    bottom = ink[split:]
    cols = (bottom > max(12, .46 * bottom.max())).sum(axis=0)
    parts = list(runs(np.flatnonzero(cols >= .016 * pitch), round(.043 * pitch)))
    if len(parts) != 2:
        return ""
    (left, end), (start, right) = parts
    if (not .37 <= (end - left + 1) / pitch <= .44
            or abs(left + right + 1 - ink.shape[1]) > .035 * pitch):
        return ""
    bars = list(runs(np.flatnonzero(cols[start:right + 1] >= .055 * pitch), 1))
    if (not 1 <= len(bars) <= 3
            or any(not .01 <= (b - a + 1) / pitch <= .034 for a, b in bars)
            or abs((right - start + 1) / pitch - (.042 * len(bars) - .021)) > .016
            or any(not .025 <= (c - a) / pitch <= .056 for (a, _), (c, _) in zip(bars, bars[1:]))):
        return ""
    normalized = (ink.astype(float) * 195 / ink.max()).astype(np.uint8)

    def word(row, scale=3):
        rgb = cv2.cvtColor(row, cv2.COLOR_GRAY2RGB)
        enlarged = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        return read_word(enlarged).strip().casefold()

    names = ("haste", "hoste") if blue else ("fortune",)
    second = word(normalized[split:, :start - 1])
    if second == "ppotion":
        # The large dark margin on small Haste I cards can duplicate P.
        # Trim only blank space before the measured first stroke.
        second = word(normalized[split:, max(0, left-9):start - 1])
    if second != "potion":
        return ""
    top = normalized[:split]
    if word(top) not in names:
        # A dim aura behind the name can look like a trailing digit.
        foreground = np.where(top >= 42, top, 0)
        if not any(word(foreground, k) in names for k in (3, 4)):
            return ""
    return family.title() + " Potion " + "I" * len(bars)


def _compact_card_words(crop):
    """Remove the thin frame and blank margins. Preserve separated suffixes."""
    from ocr import read_word
    margin = round(.065 * crop.shape[1])
    for row in np.array_split(crop, 2):
        light = row[:, margin:-margin].max(axis=2)
        light[light <= 85] = 0
        columns = np.flatnonzero(light.any(axis=0))
        if not columns.size:
            yield ""
            continue
        text = np.pad(light[:, columns[0]:columns[-1]+1], ((0, 0), (5, 5)))
        text = cv2.cvtColor(text, cv2.COLOR_GRAY2RGB)
        yield read_word(cv2.resize(text, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)).strip().casefold()


def item_label(rgb, centre, pitch, *, term=None):
    """Read the name in a grid slot while excluding its count and frame."""
    from ocr import read_lines, read_word
    x, y = map(round, centre)
    half_width = round(pitch * 0.46)
    above, below = round(pitch * 0.26), round(pitch * 0.24)
    crop = rgb[max(0, y - above):y + below, max(0, x - half_width):x + half_width]
    if not crop.size:
        return ""
    ranked = term and RANKED_POTION.fullmatch(term)
    if ranked:
        return _ranked_potion_label(crop, pitch, ranked[1].lower())
    if 48 <= pitch <= 90 and (term is None or re.fullmatch(r'(?:lucky|speed) potion(?: xl| l)?', term, re.I)):
        label = _small_potion_label(crop, pitch)
        if label is not None or term is not None:
            return label or ""
    enlarged = cv2.resize(crop, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
    label = " ".join(read_lines(enlarged))
    if term == SC and label.casefold() == "stronge contraller" and 48 <= pitch <= 90:
        # A second reading must independently meet the same full-name rule.
        retry = " ".join(_compact_card_words(crop))
        if controller_label_matches(retry, SC):
            return retry
    if term and (term.casefold(), label.casefold()) in (
            ("heavenly potion", "heovenly potion"), ("rage potion", "roge potion")):
        # Two small cards have a square "a". Verify the entire second line,
        # including any suffix, and the distinct title colour before accepting.
        top, bottom = (cv2.resize(row, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
                       for row in np.array_split(crop, 2))
        r, g, b = cv2.split(top)
        pink = (cv2.subtract(r, g) > 45) & (cv2.subtract(b, g) > 25) & (b > 140)
        red = cv2.subtract(r, cv2.max(g, b)) > 90
        colour = pink if term.casefold() == "heavenly potion" else red
        if colour.mean() > .025:
            if term.casefold() == "heavenly potion" and 48 <= pitch <= 90:
                first, second = _compact_card_words(crop)
            else:
                first, second = (read_word(row).strip().casefold() for row in (top, bottom))
            if first in (label.split()[0].casefold(), term.split()[0].casefold()) and second == "potion":
                return term.title()
    # The two-line recognizer confuses a and o on the Warp card. Require
    # independent exact reads of both rows, including the absence of a tier.
    if term and term.casefold() == "warp potion" and label.casefold() == "worp potion":
        split = len(crop) // 2
        top = read_word(crop[:split]).strip().casefold().rstrip(".")
        bottom = read_word(crop[split:]).strip().casefold()
        if (top, bottom) == ("warp", "potion"):
            return "Warp Potion"
    if term and term.casefold() == "rainy bottle" and label.casefold() in ("", "roiny bottle"):
        # The two-line recognizer misses dim ink or confuses A with O. Read
        # the rows separately, keeping their full widths and any suffix.
        def row(part):
            tile = cv2.resize(part, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
            return read_word(tile).strip().casefold()

        split = len(crop) // 2
        if split and row(crop[:split]) == "rainy" and row(crop[split:]) == "bottle":
            return "Rainy Bottle"
    return label


def item_key(text):
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def controller_label_matches(label, term):
    """Allow the A/O substitution observed in the inventory font."""
    seen, target = item_key(label), item_key(term)
    if seen == target:
        return True
    if term not in (BR, SC) or len(seen) != len(target):
        return False
    differences = [(actual, expected) for actual, expected in zip(seen, target) if actual != expected]
    return differences in ([('o', 'a')], [('a', 'o')])


def find_item(term):
    """Verify the full card name, including any potion rank or size."""
    window = roblox_window()
    if window is None:
        return None, []
    a, b = point_at('slot1'), point_at('slot2')
    # Searching for "Potion I" can return III and II ahead of I. Limit
    # the extra slot to ranked potions, never expand controller searches.
    third = point_at('slot3') if RANKED_POTION.fullmatch(term) else None
    if a is None or b is None or roblox_window() != window:
        return None, []
    left, top = window.x, window.y
    rgb = grab((left, top, left + window.width, top + window.height))
    if (not isinstance(rgb, np.ndarray) or rgb.shape != (window.height, window.width, 3)
            or not inventory_open(rgb) or roblox_window() != window):
        return None, ['no Inventory']
    pitch = math.hypot(b[0] - a[0], b[1] - a[1])
    spots = [(x - left, y - top) for x, y in (a, b)]
    if third is not None:
        spots.append((third[0] - left, third[1] - top))
    labels = []
    for slot, spot in enumerate(spots):
        label = item_label(rgb, spot, pitch, term=term) if inventory_signals.has_box(spot, rgb, pitch) else ""
        labels.append(label or "empty/unreadable")
        if controller_label_matches(label, term):
            return slot, labels
    return None, labels
