"""MMacro's screen recognition and inventory routines, adapted to Hyprland."""
import atexit
from contextlib import contextmanager
import difflib
import json
import math
import os
from pathlib import Path
import random
import re
import threading
import time
from time import sleep as _sleep

import cv2
import numpy as np

from linux_desktop import NotFocused, create_desktop
from localization import tr

ABORT = False
desktop = create_desktop()
atexit.register(desktop.close)
APP_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mmacro-linux"
CONFIG_FILE = APP_DIR / "config.json"
DEFAULTS = {"clicks": {}}
class DialogError(RuntimeError):
    """The game may still have a modal open. Stop before sending other input."""


def _kind(value):
    return "bool" if isinstance(value, bool) else "number" if isinstance(value, (int, float)) else type(value).__name__


def load_settings():
    """Settings, with anything unreadable or the wrong type left at its default."""
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            cfg.update({k: v for k, v in stored.items() if k not in DEFAULTS or _kind(v) == _kind(DEFAULTS[k])})
    except (OSError, ValueError):
        pass
    return cfg


_settings_lock = threading.Lock()


def save_settings(cfg):
    """Merge into the stored file. Retries the swap since antivirus can lock it."""
    with _settings_lock:
        merged = load_settings()
        merged.update(cfg)
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2)
        for attempt in range(10):
            try:
                os.replace(tmp, CONFIG_FILE)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.1)
        return merged



RPC_MARKER = "[BloxstrapRPC]"
_decoder = json.JSONDecoder()


def _presence(line):
    """The `data` of a SetRichPresence RPC line, or None."""
    at = line.find(RPC_MARKER)
    if at < 0:
        return None
    try:
        payload, _ = _decoder.raw_decode(line[at + len(RPC_MARKER):].strip())
    except ValueError:
        return None
    if not isinstance(payload, dict) or payload.get("command") != "SetRichPresence":
        return None
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


STEP_DELAY = 0.06
SETTLE_S = 0.3
PACE = 1.0               # menu delay scale
MOUSE_PACE = 1.0         # mouse travel scale
WAIT_FLOOR = 0.6         # shorter waits miss late drawing
LIMIT = 1.0              # show-wait scale, never under 1
ACTION_SPEEDS = {}


def paced(s):
    _sleep(s * PACE)


def held(s):
    """For the game's own animations: never shorter than Normal."""
    _sleep(s * LIMIT)


def set_pace(base):
    global PACE, LIMIT, MOUSE_PACE
    if type(base) not in (int, float) or not .5 <= base <= 2:
        raise ValueError("Invalid UI timing factor")
    PACE, MOUSE_PACE, LIMIT = max(WAIT_FLOOR, base), float(base), max(1., base)


@contextmanager
def action_pace(action):
    """Temporarily change menu timing on the single game input thread."""
    global PACE, MOUSE_PACE, LIMIT
    speed = ACTION_SPEEDS.get(action)
    if speed is None:
        yield
        return
    if type(speed) not in (int, float) or not .5 <= speed <= 2:
        raise ValueError("Invalid action speed")
    previous = PACE, MOUSE_PACE, LIMIT
    set_pace(1 / speed)
    try:
        yield
    finally:
        PACE, MOUSE_PACE, LIMIT = previous


MOVE_DELAY_S = 0.10
INVENTORY_TITLE = (0.46, 0.262, 0.54, 0.29)
INVENTORY_X = (0.7285, 0.2639, 0.7426, 0.2889)

roblox_window = desktop.window
find_roblox_window = desktop.window
take_foreground = desktop.foreground
cursor = desktop.cursor
grab = desktop.grab


def client_rect(window):
    return window.x, window.y, window.width, window.height


def window_scale(window):
    # Capture and input both use Hyprland's logical coordinates.
    return 1.0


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
    down(key)
    try:
        paced(hold)
    finally:
        up(key)
    paced(gap)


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
    if clear:
        down('ctrl')
        try:
            tap('a')
        finally:
            up('ctrl')
        tap('backspace')
        # Some Roblox text fields do not honour Ctrl+A.
        for _ in range(28):
            tap('backspace', 0.012, 0.012)
    for character in term.lower():
        tap(desktop.text_key(character))


def _mouse(flags, data=0, dx=0, dy=0):
    if stopped():
        raise NotFocused(tr("Выполнение остановлено"))
    desktop.relative(dx, dy) if flags == 0x0001 else desktop.scroll(data // 120)
    return True

def client_box(fractions):
    """A rectangle given as fractions of the Roblox client, in screen pixels."""
    try:
        w = roblox_window()
    except Exception:
        w = None
    if w is None:
        cw, ch, x0, y0 = 2560, 1440, 0, 0
    else:
        x0, y0, cw, ch = client_rect(w)
    l, t, r, b = fractions
    box = (int(x0 + l * cw), int(y0 + t * ch), int(x0 + r * cw), int(y0 + b * ch))
    return box[0], box[1], max(box[0] + 1, box[2]), max(box[1] + 1, box[3])


def area_scale():
    l, t, r, b = client_box((0.0, 0.0, 1.0, 1.0))
    return max(0.05, (r - l) * (b - t) / (2560.0 * 1440.0))

def hsv(rgb):
    """H 0..179, S and V 0..255."""
    a = rgb.astype(np.int32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    v = a.max(axis=-1)
    c = v - a.min(axis=-1)
    safe = np.where(c == 0, 1, c)
    h = np.where(v == r, 30 * (g - b) / safe,
                 np.where(v == g, 60 + 30 * (b - r) / safe, 120 + 30 * (r - g) / safe))
    h = np.where(c == 0, 0, h) % 180
    s = np.where(v == 0, 0, 255 * c / np.where(v == 0, 1, v))
    return h, s, v


def window_part(box, w, h):
    """Inventory fractions use a centred layout with width capped by height."""
    width = min(w, 2 * h)
    def x(fraction):
        return round(w / 2 + (fraction - 0.5) * width)
    def y(fraction):
        return round(h / 2 + (fraction - 0.5) * width * 9 / 16)
    return x(box[0]), y(box[1]), x(box[2]), y(box[3])


WINDOW_TOP = 0.2556      # top edge on a 16:9 client


def inventory_open(rgb=None):
    """Is the Inventory / Aura Storage up? White title and X on darker, plus the window's top edge."""

    if rgb is None:
        rgb = grab(client_box((0.0, 0.0, 1.0, 1.0)))
    h, w = rgb.shape[:2]

    def lettering(box):
        x0, y0, x1, y1 = window_part(box, w, h)
        c = rgb[max(0, y0):y1, x0:x1].astype(np.int16)
        if not c.size:
            return 0.0, 255.0
        white = (c.min(-1) > 185) & (c.max(-1) - c.min(-1) < 40)
        rest = c.mean(-1)[~white]
        return float(white.mean()), float(rest.mean()) if rest.size else 255.0

    title, behind = lettering(INVENTORY_TITLE)
    cross, _ = lettering(INVENTORY_X)
    if not (0.06 <= title <= 0.5 and behind < 120 and 0.02 <= cross <= 0.5):
        return False
    top = window_part((0, WINDOW_TOP, 0, WINDOW_TOP), w, h)[1]
    g = rgb[:, int(0.27 * w):int(0.73 * w)].mean(-1)
    d = max(2, int(round(w / 512.0)))
    edge = max((float((g[y] - g[y + 3 * d] >= 20).mean()) for y in range(top - 3 * d, top + 3 * d + 1)
                if 0 <= y < h - 3 * d), default=0.0)
    return edge >= 0.7


def _group(mask, origin, row_gap, col_gap, min_area):
    out = []
    rows = np.flatnonzero(mask.any(axis=1))
    if not rows.size:
        return out
    for r0, r1 in runs(rows, row_gap):
        band = mask[r0:r1 + 1]
        for c0, c1 in runs(np.flatnonzero(band.any(axis=0)), col_gap):
            area = int(band[:, c0:c1 + 1].sum())
            if area >= min_area:
                ys, xs = np.nonzero(band[:, c0:c1 + 1])
                out.append((origin[0] + c0 + xs.mean(), origin[1] + r0 + ys.mean(), area))
    out.sort(key=lambda b: -b[2])
    return out


def runs(idx, gap):
    """Split sorted indices wherever they jump by more than gap."""
    cuts = np.flatnonzero(np.diff(idx) > gap)
    start = 0
    for c in cuts:
        yield int(idx[start]), int(idx[c])
        start = c + 1
    yield int(idx[start]), int(idx[-1])


def move_path(start, end, jitter=3.0, most=40):
    """Slightly bowed pointer path to near the target: speeds up, then about half the time goes on the last 20%."""
    sx, sy = start
    tx = end[0] + random.uniform(-jitter, jitter)
    ty = end[1] + random.uniform(-jitter, jitter)
    dist = math.hypot(tx - sx, ty - sy)
    steps = max(min(8, most), min(most, int(dist / 18)))
    bow = random.uniform(-1, 1) * dist * 0.06
    nx, ny = (-(ty - sy) / dist, (tx - sx) / dist) if dist else (0.0, 0.0)
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        e = 1 - (1 - t) ** 4 * (1 + 4 * t)          # fast start, long slow finish
        k = math.sin(math.pi * e) * bow
        out.append((sx + (tx - sx) * e + nx * k + random.uniform(-0.6, 0.6),
                    sy + (ty - sy) * e + ny * k + random.uniform(-0.6, 0.6)))
    out[-1] = (tx, ty)
    return out


GLIDE_S = 0.3


def glide(x, y, settle=MOVE_DELAY_S, travel=GLIDE_S):
    path = move_path(cursor(), (x, y), most=12)
    # move_to already scales its settle time. Apply the mouse multiplier only once.
    step = travel * MOUSE_PACE / (PACE * len(path))
    for i, (px, py) in enumerate(path):
        last = i == len(path) - 1
        move_to(int(round(px)), int(round(py)), settle=settle if last else step * random.uniform(0.8, 1.2))


def click(x, y, park=True, settle=MOVE_DELAY_S, travel=GLIDE_S):
    """Focus Roblox, glide there, click. Nothing is sent if Roblox won't come forward."""
    if take_foreground() is None:
        return False
    glide(x, y, settle, travel)                                   # button needs the hover
    if not button('left', True):
        return False
    try:
        time.sleep(0.09 * LIMIT)
    finally:
        button('left', False)
    if park:
        time.sleep(0.1 * LIMIT)
        glide(int(x + random.uniform(-40, 40)), int(y + random.uniform(140, 200)))
    return True


def close_guis():
    """Shut the Inventory if it was left open."""
    if ABORT or not steady_front():
        return False
    shut_by_sight()
    return True


def shut_by_sight():
    """close_inventory that never raises."""
    try:
        close_inventory()
    except Exception:
        pass


def close_inventory():
    """Close the Inventory by its X if it's up. True if it was."""
    global _side_open
    _side_open = None
    if take_foreground() is None or not inventory_open():
        return False
    import points
    at = points.centre('inventoryInvClose')       # Aura Storage's X is under it too
    if at is None:
        return False
    print('inventory_close')
    for _ in range(3):
        click(*at)
        time.sleep(0.5)
        if not inventory_open():
            return True
    print('WARN inventory_close_failed tries=3')
    return False



BUILT_IN = {'play': 'loadingPlayButton', 'collection': 'mainInterfaceCollection',
            'exit_collection': 'collectionLeftExitButton', 'inventory': 'mainInterfaceInventory',
            'items': 'inventoryItemsTab', 'search': 'inventorySearchContent', 'slot1': 'inventoryInvItem[1,1]',
            'slot2': 'inventoryInvItem[1,2]', 'use': 'inventoryUseButton', 'aura_storage': 'mainInterfaceAuraStorage'}
SC, BR = 'strange controller', 'biome randomizer'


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
    """Does `word` show in screen-read `text`: exactly once folded, or (5+ letters) as a close stretch of it."""
    t, w = fold(text), fold(word)
    if not w or w in t:
        return bool(w)
    if len(w) < 5:                                     # one letter off a short word is another word
        return False
    m = difflib.SequenceMatcher(b=w, autojunk=False)
    for n in (len(w) - 1, len(w), len(w) + 1):
        for i in range(max(1, len(t) - n + 1)):
            m.set_seq1(t[i:i + n])
            if m.ratio() >= cutoff:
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
def daily_state():
    """Find the Daily Rewards window and read its Claim button state."""
    import points
    import ocr

    claim = points.rule_box('dailyRewardsClaimButton')
    close = points.rule_box('dailyRewardsCloseButton')
    if claim is None or close is None:
        return None
    left, top, right, bottom = claim
    side = max(1, close[3] - close[1])
    margin = max(2, round(side * 0.25))
    header = grab((left, close[1] - margin, right, close[3] + margin))
    if not header.size:
        return None
    # Look for a title bar edge before spending time on OCR. On small
    # windows one of the thin lines can vanish when rasterized.
    edge = (header.min(axis=2) > 145).mean(axis=1) > 0.65
    bordered = edge[:margin + 1].any() or edge[-margin - 1:].any()
    title = header[margin + max(1, round(side * 0.06)):-margin - 1]
    # Overlapping shop dialogs and UI scaling can obscure both thin edges.
    # Require bright title lettering before spending time on the fallback.
    if not bordered and (title.min(axis=2) > 145).mean() < .01:
        return None
    verified = bordered and fuzzy_has(''.join(ocr.read_lines(title)), 'daily rewards', cutoff=.9)
    rgb = grab((left, top, right, bottom))
    if not rgb.size:
        return 'unreadable' if verified else None
    label = cv2.resize(rgb, None, fx=2, fy=2) if bottom - top < 35 else rgb
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    greenish = (g - r > 40) & (g - b > 30) & (b >= r - 5)
    pad = rgb.shape[1] // 4
    bright_text = (greenish & (g > 145))[:, pad:-pad].mean() > .035
    if not verified:
        if not bright_text and (rgb.min(axis=2) > 160).mean() < .015:
            return None
        words = ''.join(ocr.read_lines(header[margin:-margin]))
        if not fuzzy_has(words, 'daily rewards', cutoff=.8):
            return None
    word = fold(ocr.read_word(label))
    if bright_text and word != fold('claim'):
        center = label.shape[1] // 4
        if fold(ocr.read_word(label[:, center:-center])) == fold('claim'):
            word = fold('claim')
    if word in (fold('claimed'), fold('already claimed')):
        return 'claimed'
    if not verified:
        if bright_text and word == fold('claim'):
            return 'claim'
        return 'unreadable'
    enabled = bright_text or (greenish & (g > 200)).mean() > 0.03
    if word == fold('claim'):
        return 'claim' if enabled else 'claimed'
    return 'unreadable' if enabled else 'inactive'


def handle_daily_rewards(halt, say):
    """Claim and dismiss a visible reward before sending other game input."""
    attempted_claim = False
    claim_reported = False
    attempted_close = False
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
                say(tr('Ежедневная награда получена.'))
            if attempted_close or attempted_claim:
                say(tr('Окно Daily Rewards закрыто.'))
            return True
        if attempt == 5:
            break
        if state == 'claim':
            if not press_point('daily_claim', settle=1.2):
                return False
            attempted_claim = True
        elif state == 'claimed' or (attempted_claim and state == 'inactive'):
            if attempted_claim and not claim_reported:
                say(tr('Ежедневная награда получена.'))
                claim_reported = True
            if not press_point('daily_close', settle=0.6):
                return False
            attempted_close = True
        else:
            paced(0.4)
    return False


def items_shown():
    """Only Items displays a Use button beside the amount control."""
    import points
    from ocr import read_word

    if not inventory_shown():
        return False
    rgb = points.grab('inventoryUseButton')
    if rgb is None or not rgb.size:
        return False
    height, width = rgb.shape[:2]
    inset = rgb[height // 8:height * 7 // 8, width // 4:width * 3 // 4]
    return item_key(read_word(cv2.resize(inset, None, fx=3, fy=3))) == "use"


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


def item_pass(biome_now, say=print, terms=(BR, SC)):
    """Use one of each item in `terms` in one Inventory visit; None if the Inventory couldn't be seen."""
    if stopped():
        return []
    if not steady_front():
        say('WARN item_pass_skipped reason="Roblox not staying in front" used=[]')
        return None
    paced(SETTLE_S)
    used, unseen = [], True
    if open_by_click('inventory', stopped) and not stopped() and select_items(stopped):
        say("Инвентарь · предметы открыты")
        unseen = False
        for term in terms:
            if stopped():
                break
            say(f"Поиск предмета · {term}")
            slot = search_item(term, say, stopped, paced)        # reopens Inventory if Use shut it
            if slot is not None and not stopped() and press_use(slot, term, say, biome_now):
                used.append(term)
            elif not stopped():
                unseen = unseen or not inventory_shown()
                say('WARN item_not_used term="%s"' % term)
    if unseen and not used and not stopped():
        say('WARN item_pass_unseen reason="Inventory not on screen"')
        used = None
    if INTERRUPT and INTERRUPT():
        return used                             # left open for merchant or pop
    if not stopped():
        close_inventory()
    return used


def raw_points():
    """Saved clicks: {name: [fx, fy, width, height]} (old ones have no size)."""
    try:
        return dict(load_settings().get('clicks') or {})
    except Exception:
        return {}

def load_points():
    """Calibrated points as {name: (fx, fy)}. A built-in button's only counts at the size it was set at."""
    size = False
    out = {}
    for name, value in raw_points().items():
        try:
            if name in BUILT_IN:
                if size is False:
                    size = window_size()
                if size is None or tuple(int(v) for v in value[2:4]) != size:
                    continue
            out[name] = (float(value[0]), float(value[1]))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def save_point(name, point):
    stored = raw_points()
    stored[name] = [round(point[0], 5), round(point[1], 5)] + list(window_size() or ())
    save_settings({'clicks': stored})
    return stored


def forget_point(name):
    """Back to the built-in spot."""
    stored = raw_points()
    stored.pop(name, None)
    save_settings({'clicks': stored})


def _window_rect():
    box = client_box((0.0, 0.0, 1.0, 1.0))
    return box[0], box[1], max(1, box[2] - box[0]), max(1, box[3] - box[1])


def to_fraction(x, y):
    left, top, w, h = _window_rect()
    return (x - left) / float(w), (y - top) / float(h)


def to_screen(point):
    left, top, w, h = _window_rect()
    return int(round(left + point[0] * w)), int(round(top + point[1] * h))


def press_point(name, settle=0.3, travel=GLIDE_S):
    """Click a button. False if it has no spot, there is no Roblox window or it won't come forward."""
    if find_roblox_window() is None:
        print('WARN click_skipped point=%s reason="no Roblox window"' % name)
        return False
    at = point_at(name)
    if at is None or not click(*at, park=False, travel=travel):
        return False
    paced(settle)
    return True


def point_at(name):
    """Screen spot of a button: calibrated, else built in."""
    stored = load_points()
    if name in stored:
        return to_screen(stored[name])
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
    v = grab((l + w // 20, t + h * 2 // 5, r - w // 20, bottom)).astype(int).min(axis=2)
    line = (v[2:-2] >= v[:-4] + 30) & (v[2:-2] >= v[4:] + 30)
    return int((line.mean(axis=1) >= 0.8).sum()) >= 3


after_align = None       # once after next camera squaring (daily rewards)
align_fails = 0


ZOOM_OUT_STEPS = 40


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
    return not stop() and not stopped()


def align_camera(stop=lambda: False):
    """Open and close Collection to square the camera. False if it never opened or shut."""
    global after_align, align_fails
    if stop() or take_foreground() is None:
        return False
    for go in range(1, 4):
        if collection_open() is True:
            break
        # slow: a fast glide may only hover
        if press_point('collection', settle=1.0, travel=0.6) and collection_open() is not False:
            break
        if stop():
            return False
        print('WARN collection_open_failed attempt=%d/3' % go)
        x, y = cursor()
        glide(x + 60, y + 120)                  # off it to hover fresh
    else:
        align_fails += 1
        return False
    press_point('exit_collection', settle=0.5)
    for go in range(3):
        if stop() or not collection_open():
            break
        # below 1440p chat covers Exit; hide it (last go shows it again)
        print('WARN collection_still_open attempt=%d/3 chat=%s' % (go + 1, 'true' if go else 'false'))
        if go:
            press_chat()
        press_point('exit_collection', settle=0.5)
    else:
        if collection_open():
            print('ERROR collection_close_failed tries=3')
            align_fails += 1                    # else it retries for ever
            return False
    align_fails = 0
    if after_align and not stop():
        go, after_align = after_align, None
        go()
    return zoom_out_camera(stop)


TILT_STEPS, TILT_STEP = 20, 10   # camera stops at straight down


def tilt_up(stop=stopped):
    """Hold right click and drag down so the camera looks down from above."""
    w = take_foreground()
    if w is None or stop():
        return False
    x0, y0, cw, ch = client_rect(w)
    move_to(x0 + cw // 2, y0 + ch // 2, 0.2)
    button('right', True)
    try:
        paced(0.2)
        for _ in range(TILT_STEPS):
            _mouse(0x0001, dy=TILT_STEP)
            time.sleep(0.03)
        paced(0.2)
    finally:
        button('right', False)
    paced(0.3)
    return not stop()


CHAT_BUTTON = (138, 34)  # from client top left, not scaled


def press_chat():
    w = find_roblox_window()
    if w is None:
        return
    x0, y0 = client_rect(w)[:2]
    s = window_scale(w)
    click(int(x0 + CHAT_BUTTON[0] * s), int(y0 + CHAT_BUTTON[1] * s), park=False)
    paced(0.3)


def inventory_shown():
    """Check that the Inventory is visible before interacting with it."""
    return inventory_open()


def reopened(halt=stopped):
    """Bring the Inventory back after a cutscene or window shut it. Its search and pick survive."""
    end = time.monotonic() + BACK_S * LIMIT
    while not inventory_shown() and time.monotonic() < end:     # cutscenes give it back
        if halt():
            return False
        paced(0.3)
    return inventory_shown() or open_by_click('inventory', halt)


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
    """Set the Use amount to 1. False if it doesn't read 1 after, or the Inventory went away."""
    import points
    if halt() or not inventory_shown():
        return False
    if controller_amount_one(slot, term):
        return True
    box = points.box('inventoryUseAmount')
    if box is None:
        return False
    left, top, right, bottom = box
    if not inventory_click(((left + right) // 2, (top + bottom) // 2), halt):
        return False
    if halt() or not inventory_shown():
        return False
    for key in ("backspace", "delete"):
        for _ in range(8):
            tap(key, hold=0.01, gap=0.01)
    tap("1")
    return until(lambda: halt() or controller_amount_one(slot, term), 0.1, 2.0, paced) and not halt() and inventory_shown()


SEARCH_TRIES = 2
RESULTS_S = 2.0
BACK_S = 2.0


def use_lit():
    """Is Use live (an item picked)? Unpicked, its word is dimmed but its white corner marks stay bright."""
    import points
    rgb = points.grab('inventoryUseButton')
    if rgb is None or not rgb.size:
        return False
    h, w = rgb.shape[:2]
    return int((rgb[h // 5:h * 4 // 5, w // 5:w * 4 // 5].min(-1) > 215).sum()) > 4


def controller_description_matches(description, term):
    """Distinguish the two controllers by the effect shown in the selected-item pane."""
    markers = {
        BR: ("fully functional", "regardless of"),
        SC: ("somewhat flimsy", "according to"),
    }
    return term in markers and all(fuzzy_has(description, phrase, cutoff=0.90) for phrase in markers[term])


def selected_description():
    """Read the description below the Use and quantity controls."""
    import points
    from ocr import read_lines
    amount = points.box('inventoryUseAmount')
    use = points.box('inventoryUseButton')
    if amount is None or use is None:
        return ""
    height = use[3] - use[1]
    # Leave room for the final "of" in "Regardless of" at small window sizes.
    box = (amount[0] - round(height * 0.87), use[3] + round(height * 0.50),
           use[2] + round(height * 0.93), use[3] + round(height * 2.83))
    crop = grab(box)
    if not crop.size:
        return ""
    return " ".join(read_lines(cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))


def inventory_click(at, halt):
    """Click a verified inventory target without moving away or obscuring its label."""
    if halt():
        return False
    move_to(*at, settle=0.24, device_motion=True)
    return not halt() and desktop.click_at(*at)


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


def await_biome_change(before, biome_now, halt, timeout=2.5):
    """Wait for a new biome from the game log after Use."""
    deadline = time.monotonic() + timeout
    while True:
        current = biome_now()
        if current and current != before:
            return current
        if halt() or time.monotonic() >= deadline:
            return None
        _sleep(0.12)


def controller_on_cooldown(term):
    """Read the game's item-specific cooldown toast while it is still visible."""
    from ocr import read_lines

    crop = grab(client_box((0.79, 0.62, 1.0, 0.86)))
    if not crop.size:
        return False
    if crop.shape[1] < 360:
        crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return any(fuzzy_has(line, term + ' cooldown', cutoff=0.93) for line in read_lines(crop))


def press_use(slot, term, say, biome_now, halt=stopped):
    import points
    if not select_controller(slot, term, say, halt):
        return False
    if halt() or not use_one(slot, term, halt):
        if not halt():
            say('WARN use_skipped term="%s" reason="quantity not confirmed"' % term)
        return False
    box = points.box('inventoryUseButton')
    if box is None:
        return False
    l, t, r, b = box
    at = (l + round((r - l) * 0.25), t + round((b - t) * 0.29))
    before = biome_now()
    if halt() or not before:
        return False
    for check, reason in ((inventory_shown, "inventory closed"), (use_lit, "Use inactive"),
                          (lambda: controller_amount_one(slot, term), "quantity changed before Use")):
        if not check():
            say('WARN use_skipped term="%s" reason="%s"' % (term, reason))
            return False
    if not controller_description_matches(selected_description(), term):
        say('WARN use_skipped term="%s" reason="selected item changed before Use"' % term)
        return False
    if biome_now() != before:
        say('WARN use_skipped term="%s" reason="biome changed"' % term)
        return False
    if not inventory_click(at, halt):
        if not halt():
            say('WARN use_skipped term="%s" reason="Use click rejected"' % term)
        return False
    say('item_use_clicked term="%s" slot=%d attempt=1' % (term, slot + 1))
    current = await_biome_change(before, biome_now, halt)
    if not current and not halt():
        if controller_on_cooldown(term):
            say('WARN item_use_cooldown term="%s"' % term)
            return False
        current = await_biome_change(before, biome_now, halt)
    if current:
        say('item_use_confirmed term="%s" biome="%s"' % (term, current))
        return True
    if not halt():
        say('WARN item_use_unconfirmed term="%s" attempts=1' % term)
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
        type_term(term)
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


def until(check, first, most, wait):
    """Wait `first`, then keep looking until check() holds or `most` seconds have gone."""
    wait(first)
    end = time.monotonic() + (most - first) * LIMIT
    while not check():
        if time.monotonic() >= end:
            return False
        wait(0.3)
    return True


OPEN_TRIES = 4           # cutscenes eat clicks up to 6 s
OPEN_WAIT = 1.5


_sees_windows = None     # Inventory misses count only at these sizes


def _size_key():
    size = window_size()
    return '%dx%d' % size if size else ''


def sees_windows():
    global _sees_windows
    if _sees_windows is None:
        try:
            saved = load_settings().get('sees_windows')
            _sees_windows = set(saved) if isinstance(saved, list) else set()
        except Exception:
            _sees_windows = set()
    return _size_key() in _sees_windows


def window_seen():
    if not inventory_open():
        return False
    key = _size_key()
    if key and not sees_windows():
        _sees_windows.add(key)
        try:
            save_settings({'sees_windows': sorted(_sees_windows)})
        except Exception:
            pass
    return True


_side_open = None


def open_by_click(name, halted=lambda: False):
    """Click a side button until its window shows; one click is trusted where windows aren't recognised."""
    global _side_open
    if name == 'inventory' and inventory_open():
        return True
    close_inventory()
    for _ in range(OPEN_TRIES):
        if halted() or not press_point(name, settle=0.4):
            return False
        if not window_seen():
            paced(OPEN_WAIT)
            if not window_seen():
                continue
        _side_open = name
        return True
    return False


def _grab_window():
    return grab(client_box((0.0, 0.0, 1.0, 1.0)))


def item_label(rgb, centre, pitch):
    """Read the name in a grid slot while excluding its count and frame."""
    from ocr import read_lines
    x, y = map(round, centre)
    half_width = round(pitch * 0.46)
    above, below = round(pitch * 0.26), round(pitch * 0.24)
    crop = rgb[max(0, y - above):y + below, max(0, x - half_width):x + half_width]
    if not crop.size:
        return ""
    enlarged = cv2.resize(crop, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
    return " ".join(read_lines(enlarged))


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
    """Verify the named controller, rejecting short matches and other variants."""
    a, b = point_at('slot1'), point_at('slot2')
    if a is None or b is None:
        return None, []
    left, top, _, _ = _window_rect()
    rgb = _grab_window()
    if not inventory_open(rgb):
        return None, ['no Inventory']
    pitch = math.hypot(b[0] - a[0], b[1] - a[1])
    spots = [(x - left, y - top) for x, y in (a, b)]
    labels = []
    for slot, spot in enumerate(spots):
        label = item_label(rgb, spot, pitch) if has_box(spot, rgb, pitch) else ""
        labels.append(label or "empty/unreadable")
        if controller_label_matches(label, term):
            return slot, labels
    return None, labels


def has_box(centre, rgb, pitch):
    """Is there an item box in this slot? At least three of its four corner marks are bright."""
    x, y = int(centre[0]), int(centre[1])
    a, b = int(0.30 * pitch), int(0.47 * pitch)
    sq = rgb[max(0, y - b):y + b, max(0, x - b):x + b]
    if sq.shape[0] < 2 * b or sq.shape[1] < 2 * b:
        return False
    lit = sq.max(-1) > 90
    n = b - a
    corners = [lit[:n, :n], lit[:n, -n:], lit[-n:, :n], lit[-n:, -n:]]
    return sum(c.mean() >= 0.04 for c in corners) >= 3
