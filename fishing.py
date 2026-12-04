"""Auto fishing: cast, wait for the bite, reel by the bar colour, close the catch, repeat."""
import re
import time

import cv2
import numpy as np

import game
import fishing_hud
import labels
import ocr
import points
from localization import tr

# VIP: spawn -> Flarg, then shop -> fishing spot
TO_SHOP = [(0.0, 'down', 'w'), (0.7, 'down', 'a'), (5.2, 'up', 'w'), (5.2, 'up', 'a'), (5.3, 'down', 'w'),
           (6.4, 'up', 'w'), (6.7, 'down', 's'), (6.9, 'up', 's'), (7.1, 'down', ' '), (7.125, 'down', 'w'),
           (8.325, 'up', ' '), (8.525, 'up', 'w'), (8.825, 'down', 'e'), (9.125, 'up', 'e')]
TO_SPOT = [(0.0, 'down', 'a'), (3.0, 'up', 'a'), (3.0, 'down', 'w'), (5.3, 'up', 'w')]
# same two walks without VIP
TO_SHOP_FREE = [(0.0, 'down', 'w'), (0.875, 'down', 'a'), (6.725, 'up', 'w'), (6.725, 'up', 'a'), (6.825, 'down', 'w'),
                (8.2, 'up', 'w'), (8.5, 'down', 's'), (8.75, 'up', 's'), (8.95, 'down', ' '), (8.975, 'down', 'w'),
                (10.175, 'up', ' '), (10.725, 'up', 'w'), (11.025, 'down', 'e'), (11.325, 'up', 'e')]
TO_SPOT_FREE = [(0.0, 'down', 'a'), (3.75, 'up', 'a'), (3.75, 'down', 'w'), (6.625, 'up', 'w')]
BITE_WHITE = 200         # lit ~245 (~230 over RDP), dark under 40
BITE_CAP = 244           # so a tinted bite still counts
BITE_POLL_S = 0.05       # stays lit all catch
DRY_CASTS = 2            # repeated lost casts before stopping at the water
REEL_S = 9.0
THIN = 20 / 405          # 20 px of a 405 px bar
RUN_TOL = 20             # zone drifts ~15, fill is ~100 off
LOST_S = 1.5             # bar colour gone: click slow
NEXT_PX = 6
FILL_MIN = 130           # fill >= ~166, empty bar = 40% of the world <= ~102; ponytail: a very bright world under HDR can pass it
NO_BITE_S = 30.0
REEL_MIN_S = 1.0
BAR_SHOWS_S = 1.5
GONE_LOOKS = 3          # misses in a row = reel over
CLOSE_WAIT_S = 0.2
SEE_CAST_S = 3.0
SEE_PROMPT_S = 4.0
CAST_READY_S = 12.0
SPOT_STEP_S = 0.35
RESULT_RECLICK_S = 0.9
SEE_CATCH_S = 5.0
RESULT_STATES = ('catch', 'failed', 'unread_result')
TRIES = 3
TALK_WAIT_S = 2.0
SHOP_TRIPS = 3           # then fish without selling
ALIGN_REJOIN = 3
SELL_CLOSE_S = 1.0
SELL_MAX = 100           # each Sell All clears one kind of fish
SLOW_STEP = 0.15         # extra wait when Sell Alls get dropped
SLOW_MAX = 0.6
SALE_LOOKS = 15          # ~4 s for a sale to land
# shop buttons and read areas (points.py boxes)
BUY_TAB = 'fishingShopBuyTab'
BUY_GRID = 'fishingShopBuyPageFrame'
PRODUCT_NAME = 'fishingShopBuyProductName'      # the same spot on the Sell page
SELLS_FOR = 'sellsFor'                          # "Sells for N": under the name, over Sell All
PURCHASE = 'fishingShopBuyPurchaseButton'
HEADER = 'fishingShopBuyConfirmHeader'          # "Confirm Purchase"
SELL_YES = 'fishingShopSellConfirmSellButton'   # Sell Confirm's "Sell" button
AMOUNT_BOX = 'fishingShopBuyConfirmAmountBox'
AMOUNT_TEXT = 'fishingShopBuyConfirmAmountLabel'   # "250 / 1,000" or "[ Sold Out ]"
CONFIRM = 'fishingShopBuyConfirmButton'
PRICE = CONFIRM                                 # the price is written on Confirm
POPUP_X = 'fishingShopBuyConfirmCloseButton'
FISH_POINTS = 'fishingShopCurrencyText'
SLOT = 'fishingShopBuyItem[1,1]'                # one Buy grid item
BUY_WAIT_S = 5.0


def press(key, hold=0.05):
    game.down(key)
    time.sleep(hold)
    game.up(key)


def nap(seconds, halt):
    end = time.perf_counter() + seconds * game.PACE
    while time.perf_counter() < end:
        if halt():
            return False
        time.sleep(0.01)
    return not halt()


def walk(route, halt):
    held, last = set(), 0.0
    try:
        for t, how, key in route:
            end = time.perf_counter() + t - last
            while time.perf_counter() < end:
                if halt():
                    return False
                time.sleep(0.005)
            if how == 'down':
                game.down(key)
                held.add(key)
            else:
                game.up(key)
                held.discard(key)
            last = t
        return not halt()
    finally:
        for key in held:
            game.up(key)


RESPAWNED_S = 3.0           # clicks ignored a bit after respawn


def respawn(halt):
    if game.take_foreground() is None:
        return False
    for key, wait in (('esc', 1.25), ('r', 0.75), ('enter', RESPAWNED_S)):
        press(key)
        if not nap(wait, halt):
            return False
    return True


def pixel(xy):
    return tuple(int(v) for v in game.grab((xy[0], xy[1], xy[0] + 1, xy[1] + 1))[0, 0])


def bad_colour(c):
    """White bite flash, dark backdrop, or the grey fade-in: not a real bar colour."""
    return min(c) >= 245 or max(c) < 100 or max(c) - min(c) < 30


def majority(mask):
    """3x3 majority vote: the see-through bar gets speckled, straight edges survive."""
    h, w = mask.shape
    p = np.pad(mask, 1, mode='edge').astype(np.uint8)
    return sum(p[y:y + h, x:x + w] for y in range(3) for x in range(3)) >= 5


def run_span(rgb, colour):
    """(width, left x) of the longest run of the bar colour on any row, or None if it's not there."""
    diff = np.abs(rgb.astype(int) - np.array(colour))
    run = majority(np.all(diff <= RUN_TOL, axis=2))
    if run.sum() < 6:
        return None
    best = (0, 0)
    for row in run:
        idx = np.flatnonzero(row)
        if idx.size:
            gaps = np.flatnonzero(np.diff(idx) > 1)
            starts, ends = np.r_[0, gaps + 1], np.r_[gaps, idx.size - 1]
            k = int((idx[ends] - idx[starts]).argmax())
            best = max(best, (int(idx[ends[k]] - idx[starts[k]]) + 1, int(idx[starts[k]])))
    return best


def run_width(rgb, colour):
    span = run_span(rgb, colour)
    return None if span is None else span[0]


def left_of(rgb, x):
    """Just left of a run: the fill (bright) or the empty bar (dark)? None at the bar's left end."""
    if x < NEXT_PX + 2:
        return None
    side = rgb[:, x - NEXT_PX - 2:x - 2].reshape(-1, 3).astype(int)
    return 'fill' if side.max(axis=1).mean() >= FILL_MIN else 'empty'


def bar_rows(bar):
    """The bar between its two light outline lines, looked for a few px around the box; the box itself if unseen."""
    pad = max(4, (bar[3] - bar[1]) // 2)
    img = game.grab((bar[0], bar[1] - pad, bar[2], bar[3] + pad))
    if img is None or img.size == 0:
        return bar
    on = np.flatnonzero((img.min(axis=2) >= 110).mean(axis=1) >= 0.9)
    if on.size < 2 or on[-1] - on[0] < 0.6 * (bar[3] - bar[1]) or on[-1] - on[0] > 1.5 * (bar[3] - bar[1]):
        return bar
    top = bar[1] - pad
    return bar[0], top + int(on[0]) + 1, bar[2], top + int(on[-1])


def sample(bar, halt):
    """The zone colour: most common colour in a full-height block where the zone starts, once two looks agree."""
    w = bar[2] - bar[0]
    x0, x1 = bar[0] + w * 186 // 405, bar[0] + w * 206 // 405
    last = None
    for _ in range(60):
        px = game.grab((x0, bar[1], x1, bar[3])).reshape(-1, 3).astype(int)
        hi, lo = px.max(axis=1), px.min(axis=1)
        px = px[(lo < 200) & (hi >= 100) & (hi - lo >= 30)]          # no text, backdrop or grey fade-in
        c = None
        if len(px) >= 20:
            _, which, count = np.unique(px // 12, axis=0, return_inverse=True, return_counts=True)
            c = tuple(int(v) for v in px[which.ravel() == count.argmax()].mean(axis=0))
        if c is not None and last is not None and max(abs(a - b) for a, b in zip(c, last)) <= 8:
            return c
        if halt():
            break
        last = c
        time.sleep(0.02)
    return last


def fast_click():
    game.button('left', True)
    try:
        time.sleep(0.025)
    finally:
        game.button('left', False)


def wait_cast_ready(halt, say, timeout=CAST_READY_S):
    """Wait through the result overlay and the transition back to Fish."""
    deadline = time.monotonic() + timeout * game.LIMIT
    next_close = time.monotonic() + RESULT_RECLICK_S
    attempts = 0
    waiting_logged = False
    while not halt() and time.monotonic() < deadline:
        if not game.handle_daily_rewards(halt, say):
            return None
        state = window_state()
        if state in ('fish', 'line'):
            return state
        if not waiting_logged:
            say(tr('Жду кнопку Fish после закрытия результата или загрузки панели.'))
            waiting_logged = True
        if state in RESULT_STATES and attempts < TRIES and time.monotonic() >= next_close:
            at = points.centre('fishingMinigameResultCloseButton')
            if at is not None and not click_with_hover(at, halt, device_motion=True):
                return None
            attempts += 1
            next_close = time.monotonic() + RESULT_RECLICK_S
        if not nap(0.15, halt):
            return None
    return None


def cast(halt, full_check=True, say=print, *, approach=False):
    """Click a verified Fish button and wait for the Exit label or the reel HUD."""
    if game.take_foreground() is None:
        return False
    for attempt in range(1, TRIES + 1):
        waited = CAST_READY_S
        state = wait_cast_ready(halt, say)
        if halt():
            return False
        if approach and attempt == 1 and state is None:
            state = window_state()
        if approach and attempt == 1 and state is None:
            if full_check and bag_full():
                return 'full'
            if halt():
                return False
            say(tr('Кнопка Fish не появилась после маршрута. Делаю короткий шаг вперёд.'))
            if not walk([(0.0, 'down', 'w'), (SPOT_STEP_S, 'up', 'w')], halt):
                return False
            state = wait_cast_ready(halt, say, timeout=SEE_PROMPT_S)
            waited += SEE_PROMPT_S
            if halt():
                return False
        if state == 'line':
            return True
        if state != 'fish':
            if full_check and bag_full():
                return 'full'
            say('WARN cast_skipped reason="Fish button not visible" waited_s=%g' % (waited * game.LIMIT))
            return False
        if not cast_click(halt):
            return False
        deadline = time.monotonic() + SEE_CAST_S
        while not halt() and time.monotonic() < deadline:
            state = window_state()
            if state == 'line' or (state is None and reel_measurement() is not None):
                say(tr('Заброс подтверждён. Жду поклёвку.'))
                return True
            if not nap(0.12, halt):
                return False
        if not halt() and full_check and bag_full():
            return 'full'
        say('WARN cast_not_taken attempt=%d/%d' % (attempt, TRIES))
    return False


def bag_full():
    """The red 'Cannot Fish / not enough inventory space' note, bottom right."""
    w = game.roblox_window()
    if w is None:
        return False
    x0, y0, cw, ch = game.client_rect(w)
    img = game.grab((x0 + cw // 2, y0 + ch // 2, x0 + cw, y0 + ch))
    a = img.astype(int)
    red = (a[..., 0] >= 200) & (a[..., 0] > a[..., 1] + 90) & (a[..., 0] > a[..., 2] + 90)
    if red.sum() < 40:
        return False
    ys, xs = np.nonzero(red)
    crop = img[max(0, ys.min() - 10):ys.max() + 10, max(0, xs.min() - 10):xs.max() + 10]
    seen = labels.cannot_fish(crop, cw, ch)             # look first, OCR if unsure
    if seen is not None:
        return seen
    try:
        text = ''.join(ocr.read_lines(crop)).lower().replace(' ', '')
    except Exception:
        return False
    return 'inventory' in text or 'cannotfish' in text


def icon_level():
    icon = fcentre('fishingMinigameIcon')
    return 0 if icon is None else min(pixel(icon))


def cutoff(idle):
    return min(BITE_CAP, max(BITE_WHITE, idle + 30))


def bitten(within, halt, idle=0):
    """True once the icon lights up after being dark since the cast, or the catch bar shows."""
    icon = fcentre('fishingMinigameIcon')
    if icon is None:
        return False
    global peak, dipped
    white = cutoff(idle)
    end = time.perf_counter() + within
    while time.perf_counter() < end and not halt():
        level = min(pixel(icon))
        peak = max(peak, level)
        if level < white:
            dipped = True
        elif dipped:
            return True
        if reel_measurement() is not None or catch_bar_up(True):
            return True
        time.sleep(BITE_POLL_S)
    return False


peak = 0
dipped = False


def _share(rgb, colour):
    a = rgb.astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    if colour == 'blue':
        hit = (b >= 140) & (b > r + 30) & (b > g + 30)
    elif colour == 'red':
        hit = (r >= 140) & (r > g + 50) & (r > b + 20)
    elif colour == 'text':          # white or any bright colour
        hi, lo = a.max(axis=2), a.min(axis=2)
        hit = (lo >= 225) | ((hi >= 180) & (hi - lo >= 90))
    elif colour == 'dark':
        hit = a.max(axis=2) <= 120
    else:
        hit = a.min(axis=2) >= 225
    return float(hit.mean())


bugged = False      # window sometimes centred, buttons higher


def _shift(on):
    """Vertical offset of the bugged (centred) window, or 0."""
    if not on:
        return 0
    w, root = game.roblox_window(), points.box('fishingMinigamePromptWindowRoot')
    if w is None or root is None:
        return 0
    _, y0, _, ch = game.client_rect(w)
    return round(y0 + ch / 2 - (root[1] + root[3]) / 2)


def fbox(name, on=None):
    b, dy = points.box(name), _shift(bugged if on is None else on)
    return None if b is None else (b[0], b[1] + dy, b[2], b[3] + dy)


def fcentre(name):
    c = points.centre(name)
    dy = 0 if name.startswith('fishingMinigameResult') else _shift(bugged)     # the catch window never moves
    return None if c is None else (c[0], c[1] + dy)


def _button_state(on):
    btn = fbox('fishingMinigameFishButton', on)
    if btn is None:
        return None
    rgb = game.grab(btn)
    blue, red = _share(rgb, 'blue'), _share(rgb, 'red')
    if max(blue, red, _share(rgb, 'white')) < 0.012:
        return None
    state = fishing_hud.button_word(rgb)
    if state:
        return state
    # With the pointer on it, "Fish" may be read as "Fih". Use button color
    # only when the caption on the enclosing panel proves this is fishing.
    if blue >= 0.025 and red < 0.012:
        state = 'fish'
    elif red >= 0.025 and blue < 0.012:
        state = 'line'
    if not state:
        return None
    root = fbox('fishingMinigamePromptWindowRoot', on)
    if root is None:
        return None
    left, top, right, bottom = root
    width, height = right - left, bottom - top
    heading = (left + round(width * 0.30), top + round(height * 0.05),
               right - round(width * 0.30), top + round(height * 0.26))
    return state if fishing_hud.panel_heading(game.grab(heading)) else None


def cast_click(halt):
    box = fbox('fishingMinigameFishButton')
    if box is None:
        return False
    left, top, right, bottom = box
    # The left interior clicks the button without covering its short label.
    at = left + round((right - left) * 0.23), (top + bottom) // 2
    return click_with_hover(at, halt)


def result_frame_verified(close):
    """Check the result frame at 1080p. Other sizes use the title for identification."""
    w = game.roblox_window()
    if not w:
        return False
    x, y, width, height = game.client_rect(w)
    if (width, height) != (1920, 1080):
        return None
    l, t, r, b = 780, 312, 1140, 768
    return fishing_hud.result_frame(game.grab((x + l, y + t, x + r, y + b)),
                                   (close[0] - x - l, close[1] - y - t))


def result_state():
    """Recognize the result independently of the fishing controls behind it."""
    head, x = points.box('fishingMinigameResultHeaderLabel'), points.box('fishingMinigameResultCloseIcon')
    shot = game.grab(x) if head and x else None             # X on the dark body,
    if shot is not None and _share(shot, 'white') >= 0.03 and _share(shot, 'dark') >= 0.5:   # not a white sky
        frame = result_frame_verified(((x[0] + x[2]) // 2, (x[1] + x[3]) // 2))
        if frame is False:
            return None
        # The result has a single-line title. Crop out the X before OCR.
        l, t, r, b = head
        margin = (b - t) // 8
        line = game.grab((l, t + margin, min(r, x[0]), b - margin))
        title = ocr.read_word(cv2.resize(line, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
        state = result_title_state(title)
        if state is None:
            state = result_title_state(' '.join(ocr.read_lines(game.grab(head))))
        return state or ('unread_result' if frame else None)
    return None


def result_title_state(title):
    if game.fuzzy_has(title, 'fish caught', cutoff=0.9):
        return 'catch'
    if any(game.fuzzy_has(title, label, cutoff=0.9) for label in
           ('cannot fish', 'failed', 'got away', 'fish escaped', 'fish lost')):
        return 'failed'
    return None


def window_state():
    """Recognize the result or the fishing controls and update their position."""
    global bugged
    result = result_state()
    if result:
        return result
    for on in (False, True):                      # normal spot first, odd reads don't stick
        st = _button_state(on)
        if st is not None:
            if on != bugged:
                bugged = on
                print('window_moved centred=%s' % ('true' if on else 'false'))
            return st
    return None


def wait_state(want, seconds, halt):
    """Wait for a state (or a test on one); returns the last seen. None counts only after 3 looks in a row."""
    test = want if callable(want) else (lambda st: st == want)
    end, st, blank = time.perf_counter() + seconds * game.LIMIT, None, 0
    while time.perf_counter() < end and not halt():
        st = window_state()
        blank = blank + 1 if st is None else 0
        if test(st) and (st is not None or blank >= 3):
            return st
        time.sleep(0.1)
    return st


def catch_bar_up(new=False):
    """Catch bar showing (a long light outline line)? None if unknown. `new` also wants it still empty inside."""
    b = fbox('fishingMinigameCatchBarOuter')
    if b is None:
        return None
    pad = max(3, b[3] - b[1])                                # windowed Roblox draws it a few px off
    v = game.grab((b[0], b[1] - pad, b[2], b[3] + pad)).min(axis=2).astype(int)
    on = np.flatnonzero((v >= 120).mean(axis=1) >= 0.9)
    if not on.size:
        return False
    rows = v[on[0]:on[-1] + 1].mean(axis=1)
    return not new or bool(rows.min() < rows.max() - 40)     # darker inside than its lines


def reel_measurement():
    bar = fbox('fishingMinigameBarOuter')
    if not bar:
        return None
    l, t, r, b = bar
    sx, sy = (r - l) / 405, (b - t) / 21
    box = (round(l - 13 * sx), round(t - 33 * sy),
           round(l + 415 * sx), round(t + 20 * sy))
    return fishing_hud.reel_geometry(game.grab(box))


def reel_fishsol(halt, position, initial):
    """Keep the FishSol marker near the lower end of the colored target."""
    game.move_to(*position, settle=0)
    end = time.monotonic() + 9.5
    last_valid = time.monotonic()
    last_click = 0
    clicks = 0
    measurement = initial
    while not halt() and time.monotonic() < end:
        now = time.monotonic()
        if measurement is not None:
            last_valid = now
            marker, left, right = measurement
            if marker <= left + (right - left) * 0.30 and now - last_click >= 0.09:
                fast_click()
                last_click = time.monotonic()
                clicks += 1
        elif now - last_valid > 0.4 and not catch_bar_up():
            break
        time.sleep(0.012)
        measurement = reel_measurement()
    return clicks


def reel(halt):
    """Click while the bar colour is thin or gone, until the catch bar goes. Returns the click count."""
    bar, park = fbox('fishingMinigameBarOuter'), fcentre('fishingMinigameFishButton')
    if bar is None or park is None:
        return 0
    initial = reel_measurement()
    if initial is not None:
        return reel_fishsol(halt, park, initial)
    game.glide(*park)
    end = time.perf_counter() + BAR_SHOWS_S
    up = catch_bar_up(True)
    while not up and time.perf_counter() < end and not halt():
        time.sleep(0.02)
        initial = reel_measurement()
        if initial is not None:
            return reel_fishsol(halt, park, initial)
        up = catch_bar_up(True)
    if not up:
        return None                              # without the reel HUD a click could hit Exit
    bar = bar_rows(bar)
    colour = sample(bar, halt)
    bar = bar_rows(bar)
    thin = max(3, round(THIN * (bar[2] - bar[0])))
    start = time.perf_counter()
    clicks, end, seen, gone = 0, start + REEL_S, False, 0
    missing, plain = None, False
    while time.perf_counter() < end and not halt():
        up = catch_bar_up()
        seen = seen or bool(up)
        gone = gone + 1 if seen and up is False else 0
        if gone >= GONE_LOOKS and time.perf_counter() - start >= REEL_MIN_S:
            break                                # don't click the catch window
        if colour is None or bad_colour(colour):
            fast_click()                         # no bar colour: click slow
            clicks += 1
            time.sleep(0.15)
            continue
        img = game.grab(bar)
        span = run_span(img, colour)
        width = None if span is None else span[0]
        missing = None if width is not None else missing or time.perf_counter()
        if missing and time.perf_counter() - missing >= LOST_S:
            fast_click()
            clicks += 1
            time.sleep(0.15)
            continue
        side = None if width is None or width < thin else left_of(img, span[1])     # a stray few px: clicked anyway
        if side == 'empty':
            plain = True                         # a late look took the zone without the fill under it
        elif side == 'fill' and plain:
            c = np.median(img[:, span[1] - NEXT_PX - 2:span[1] - 2].reshape(-1, 3), axis=0)
            if not bad_colour(c):
                colour, plain = tuple(int(v) for v in c), False      # the fill is in the zone now: its colour
        if width is None or width < thin or side == 'empty':
            fast_click()
            clicks += 1
        time.sleep(0.01)
    return clicks


def dismiss_catch_result(halt):
    """Close a visible result and confirm it stays gone."""
    for _ in range(TRIES):
        if halt():
            return False
        if result_state() is None:
            if not nap(0.25, halt):
                return False
            if result_state() is None:
                return True
        at = points.centre('fishingMinigameResultCloseButton')
        if at is None or not click_with_hover(at, halt, device_motion=True) or not nap(0.4, halt):
            return False
    return result_state() is None and nap(0.25, halt) and result_state() is None


def close_catch(halt, say):
    """Wait for the result and confirm its dismissal before reporting the outcome."""
    if not nap(CLOSE_WAIT_S, halt):
        return False
    st = wait_state(lambda state: state in RESULT_STATES, SEE_CATCH_S, halt)
    if not game.handle_daily_rewards(halt, say):
        return False
    if st not in RESULT_STATES:
        st = window_state()
    if st not in RESULT_STATES:
        return 'lost' if st == 'fish' else 'pending'
    if not dismiss_catch_result(halt):
        return False if halt() else 'blocked'
    return 'caught' if st == 'catch' else st


def talked(halt):
    """Wait for Flarg's choices, skipping his introduction only before choices appear."""
    for attempt in range(2):
        if halt():
            return False
        if attempt:
            if fishing_shop_open():
                return True
            press('e')
        end = time.perf_counter() + TALK_WAIT_S * game.LIMIT
        skipped = False
        while not halt() and time.perf_counter() < end:
            if points.dialogue_up() or sell_fish_option() is not None:
                return True
            if not skipped and 'skip' in _text('dialogueSkipDialogue'):
                points.click('dialogueSkipDialogue', 0.05)
                skipped = True
            if not nap(0.15, halt):
                return False
    return False


def dialogue_option(labels, *, red=False):
    """Locate a named choice, reading its color inside the button border."""
    box = points.box('dialogueChoicesFrame')
    if box is None:
        return None
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    pad = max(4, height // 4)
    crop = left - pad, top - pad, right + pad, bottom + pad
    rgb = game.grab(crop)
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    if red:
        coloured = (r >= 130) & (r >= g + 40) & (r >= b + 25)
    else:
        coloured = (b >= 130) & (b >= r + 25)
    filtered = np.repeat((coloured.astype(np.uint8) * 255)[..., None], 3, axis=2)
    x = (round(width * 0.85) if red else width // 2) + pad
    y = height // 2 + pad
    half_width, half_height = max(1, round(width * 0.11)), max(1, round(height * 0.26))
    label_crop = filtered[y-half_height:y+half_height, x-half_width:x+half_width]
    if label_crop.size:
        label = fishing_hud.ui_word(ocr.read_word(cv2.resize(label_crop, None, fx=2, fy=2)))
        if label in labels:
            return crop[0] + x, crop[1] + y
    for image in (rgb, filtered):
        for label, found_x, found_y in located_text(image, crop, scale=2):
            if label in labels:
                return found_x, found_y
    return None


def sell_fish_option():
    return dialogue_option(('sellfish', 'selfish'))


def close_flarg_dialogue(halt, say):
    for _ in range(3):
        if halt():
            return False
        at = dialogue_option(('leave', 'leove'), red=True)
        if at:
            if not click_with_hover(at, halt):
                return False
        elif not points.dialogue_up() and sell_fish_option() is None:
            return True
        if not nap(0.45, halt):
            return False
    if not points.dialogue_up() and sell_fish_option() is None and dialogue_option(('leave', 'leove'), red=True) is None:
        return True
    if not halt():
        say('WARN flarg_dialogue_still_open')
    return False


def fishing_shop_open():
    close = points.box('fishingShopCloseButton')
    product = points.box(PRODUCT_NAME)
    if close is None or product is None:
        return False
    side = close[3] - close[1]
    left = product[0] - round(side / 3)
    box = (left, close[1] - side // 10, left + side * 8, close[3])
    rgb = game.grab(box)
    if not rgb.size:
        return False
    title = ocr.read_word(cv2.resize(rgb, None, fx=2, fy=2))
    if re.sub(r'[^a-z]', '', title.lower()) == 'fishingshop':
        return True
    labels = [label for label, _, _ in located_text(rgb, box, scale=2) if label]
    return (any(game.fuzzy_has(label, 'fishingshop', cutoff=0.9) for label in labels)
            or (_text(BUY_TAB) == 'buy' and _text('fishingShopSellTab') == 'sell'))


def click_with_hover(at, halt, *, device_motion=False):
    """Click the verified target after its hover registers."""
    if halt():
        return False
    game.move_to(*at, settle=0.24, device_motion=device_motion)
    if halt() or not game.button('left', True):
        return False
    try:
        return nap(0.14, halt)
    finally:
        game.button('left', False)


def open_sell_dialogue(halt, say):
    if fishing_shop_open():
        return True
    for attempt in range(1, 4):
        if not game.handle_daily_rewards(halt, say):
            return False
        at = sell_fish_option()
        if at is None:
            # The dialogue normally vanishes before the shop finishes drawing.
            if _until(fishing_shop_open, 1.5, halt):
                return True
            continue
        if not click_with_hover(at, halt):
            return False
        say('sell_choice_clicked attempt=%d x=%d y=%d' % (attempt, *at))
        if _until(fishing_shop_open, 5.0, halt):
            return True
    if not halt():
        state = 'dialogue_still_visible' if sell_fish_option() else 'dialogue_gone_shop_unrecognized'
        say('WARN sell_shop_not_opened state=%s' % state)
    return False


def sells_for():
    """N from "Sells for N" (0 with nothing picked), or None unread."""
    t = _text(SELLS_FOR)
    nums = re.findall(r'\d[\d,.]*', t)
    return int(re.sub(r'\D', '', nums[-1])) if nums and game.fuzzy_has(t, 'sells for') else None


def to_sell(halt, sold=False):
    """The first slot clicked: fish there if it sells for more than 0 (unread: if the panel names one). An empty
    bag shows 0 every try, as a click right after a sale can be ignored (or lost). None on Stop or a failed click."""
    for _ in range(SALE_LOOKS if sold else 0):              # the sold fish stays picked till the sale is done
        if not sells_for():
            break
        if not nap(0.2 + slow, halt):
            return None
    for _ in range(TRIES):
        if halt() or not points.click('fishingShopSellItem[1,1]', 0.3 + slow):
            return None
        n = sells_for()
        if n or (n is None and re.search('[a-z0-9]', _text(PRODUCT_NAME))):     # a name read as "00" still counts
            return True
    return False


slow = 0.0


def slower(say):
    global slow
    if slow < SLOW_MAX:
        slow = round(min(SLOW_MAX, slow + SLOW_STEP), 2)
        say('WARN sell_slowed extra_s=%.2f' % slow)


def sell_confirmation():
    """Return the visible confirmation's Sell and Cancel targets, if readable."""
    box = points.box(SELL_YES)
    window = game.roblox_window()
    if box is None or window is None:
        return None
    left, top, right, bottom = box
    x, _, width, _ = game.client_rect(window)
    middle = x + width // 2
    h = bottom - top
    title = (middle - (right - left), top - 3 * h,
             middle + (right - left), top - h)
    words = ''.join(word for word, _, _ in located_text(game.grab(title), title, scale=1.5))
    if not game.fuzzy_has(words, 'sell confirm', cutoff=0.9):
        return None

    def target(label, area):
        for word, px, py in located_text(game.grab(area), area, scale=2):
            if game.fold(word) == game.fold(label):
                return px, py
        return None

    return target('sell', box), target('cancel', (2 * middle - right, top, 2 * middle - left, bottom))


def answer(halt, say):
    """Retry only the visible confirmation and report whether it cleared."""
    for attempt in range(4):
        if not nap(SELL_CLOSE_S + slow, halt) or not game.handle_daily_rewards(halt, say):
            return False
        confirm = sell_confirmation()
        if confirm is None:
            if not nap(0.25, halt):
                return False
            confirm = sell_confirmation()
            if confirm is None:
                return True
        if halt() or attempt == 3:
            break
        if confirm[0] is None:
            continue
        say('WARN sell_confirm_again')
        slower(say)
        if not click_with_hover(confirm[0], halt, device_motion=True):
            return False
    return False


def confirm_up(halt, say):
    """Wait for the Sell Confirm dialog, including a temporarily unreadable button."""
    for _ in range(10):
        if not game.handle_daily_rewards(halt, say):
            return None
        confirm = sell_confirmation()
        if confirm is not None:
            return confirm
        if not nap(0.2 + slow, halt):
            break
    return None


def sell_all(halt, say=print):
    """True once sold, None when Sell Confirm never shows (stop selling), False on Stop or a failed click."""
    for _ in range(2):
        if not game.handle_daily_rewards(halt, say) or not points.click('fishingShopSellAllButton', 0.3 + slow):
            return False
        confirm = confirm_up(halt, say)
        if confirm is not None:
            break
        if halt():
            return False
    else:
        say('WARN sell_confirm_missing tries=2 next=stop_selling')
        return None
    if confirm[0] is None or not click_with_hover(confirm[0], halt, device_motion=True):
        return False
    return answer(halt, say)


def sell(halt, times=1, say=print, every=True):
    """Sells the fish at Captain Flarg, a Sell All per kind till the bag is empty (Sell all off: `times` at most).
    Returns the Sell Alls done, or False."""
    if result_state() and not dismiss_catch_result(halt):
        return False
    if not open_sell_dialogue(halt, say):
        return False
    if halt() or not points.click('fishingShopSellTab', 0.1):
        return False
    done = 0
    while done < (SELL_MAX if every else max(1, times)):
        if not game.handle_daily_rewards(halt, say):
            return done or False
        left = to_sell(halt, done > 0)
        if left is None:
            return done or False
        if not left:
            break
        sold = sell_all(halt, say)
        if not sold:
            return done or False
        done += 1
    return done


def close_fishing_shop(halt, say):
    """Close the main shop even after an interrupted or empty sale."""
    if not game.handle_daily_rewards(halt, say):
        return False
    if result_state() and not dismiss_catch_result(halt):
        return False
    for _ in range(3):
        if not game.handle_daily_rewards(halt, say):
            return False
        confirm = sell_confirmation()
        if confirm is not None:
            if confirm[1] is None or not click_with_hover(confirm[1], halt, device_motion=True):
                return False
            if not _until(lambda: sell_confirmation() is None, 1.2, halt):
                continue
        if not fishing_shop_open():
            return True
        at = points.centre('fishingShopCloseButton')
        if at is None or not click_with_hover(at, halt, device_motion=True):
            return False
        if _until(lambda: not fishing_shop_open(), 1.2, halt):
            return True
        say('WARN shop_close_again')
    return False


def _box(area):
    if area != SELLS_FOR:
        return points.box(area)
    a, b = points.box(PRODUCT_NAME), points.box('fishingShopSellAllButton')
    return None if a is None or b is None else (a[0], a[3], b[2], b[1])


def located_text(image, box, scale=1):
    """OCR text with its center in screen coordinates."""
    if image.size == 0:
        return []
    left, top = box[:2]
    if scale != 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    result, _ = ocr.reader()(np.ascontiguousarray(image[..., ::-1]), use_cls=False)
    return [
        (re.sub(r'[^a-z0-9/.,]', '', text.lower()),
         round(left + (corners[0][0] + corners[2][0]) / (2 * scale)),
         round(top + (corners[0][1] + corners[2][1]) / (2 * scale)))
        for corners, text, _ in result or []
    ]


def _lines(area):
    """Read part of the shop or dialogue."""
    box = _box(area)
    return [] if box is None else located_text(game.grab(box), box)


def _text(area):
    return ''.join(q[0] for q in _lines(area))


def _points(area=FISH_POINTS):
    """Fish points from the shop's top bar (or a price), or None."""
    m = re.search(r'(\d[\d,.]*)([kmb]?)', _text(area))
    try:
        return float(m.group(1).replace(',', '')) * {'': 1, 'k': 1e3, 'm': 1e6, 'b': 1e9}[m.group(2)]
    except (AttributeError, ValueError):
        return None



def _until(seen, seconds, halt):
    end = time.perf_counter() + seconds * game.LIMIT
    while time.perf_counter() < end:
        if seen():
            return True
        if not nap(0.2, halt):
            return None
    return seen()



AURA_REGULAR = 'auraStorageAuraRegularTab'
AURA_FIRST = 'auraStorageAuraCell[1,1]'
AURA_INFO = 'auraStorageAuraInfoPanel'
AURA_EQUIP = 'auraStorageAuraEquipButton'
AURA_CLOSE = 'auraStorageAuraCloseButton'


class AuraStorageError(RuntimeError):
    """The aura controls could not be used or closed safely."""


def aura_equip_target(box):
    """Return a target only when the button's colour template and exact label agree."""
    image = game.grab(box)
    state = labels.equip_button(image)
    left, top, right, bottom = box
    cx, cy = (left + right) // 2, (top + bottom) // 2
    w, h = right - left, bottom - top
    for word, x, y in located_text(image, box, scale=2):
        if state and game.fold(word) == game.fold(state) and abs(x - cx) <= w / 4 and abs(y - cy) <= h / 4:
            return state, (x, y)
    # Particles behind the translucent panel can split or obscure the label in the full button crop.
    # Read its central strip as a single word, keeping only the bright ink of the requested colour.
    ink = image[h // 7:h - h // 7, w // 4:w - w // 4]
    for candidate, plane in (('equip', labels.green), ('unequip', labels.red)):
        if state is not None and candidate != state:
            continue
        mask = plane(ink) > 55
        if not mask.any():
            continue
        glyphs = np.repeat((mask.astype(np.uint8) * 255)[..., None], 3, axis=2)
        word = ocr.read_word(cv2.resize(glyphs, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC))
        if game.fold(word) == game.fold(candidate):
            ys, xs = np.nonzero(mask)
            x = left + w // 4 + round((int(xs.min()) + int(xs.max())) / 2)
            y = top + h // 7 + round((int(ys.min()) + int(ys.max())) / 2)
            if abs(x - cx) <= w / 8 and abs(y - cy) <= h / 4:
                return candidate, (x, y)
    return None


def aura_storage_layout():
    """Use the visible storage header or both tab labels to locate its controls."""
    regular = points.rule_box(AURA_REGULAR)
    if regular is None:
        return None
    left, top, right, bottom = regular
    width, height = right - left, bottom - top
    boxes = {name: points.rule_box(name) for name in (AURA_REGULAR, AURA_FIRST, AURA_INFO, AURA_EQUIP, AURA_CLOSE)}
    # The title is centred in the panel. Its larger lettering is easier to read over animated backgrounds.
    cx = (left + right) // 2 + round(0.07 * width)
    title_box = (cx - width // 2, top - 2 * height, cx + width // 2, top - height // 4)
    title = ' '.join(ocr.read_lines(game.grab(title_box)))
    if game.fuzzy_has(title, 'aura storage', cutoff=0.9):
        return boxes

    gap = round(0.02 * width)
    regular_area = (left, top - height // 2, right, bottom + height // 2)
    special_area = (right + gap, top - height // 2, right + gap + width, bottom + height // 2)
    regular_labels = located_text(game.grab(regular_area), regular_area)
    special_labels = located_text(game.grab(special_area), special_area)
    for label, x, y in regular_labels:
        if not game.fuzzy_has(label, 'regular', cutoff=0.9):
            continue
        for word, sx, sy in special_labels:
            if (game.fuzzy_same(word, 'special', cutoff=0.9) and abs(y - sy) <= height
                    and 0.75 * width <= sx - x <= 1.4 * width):
                # Regular may OCR without its count, shifting the centre of its text.
                # Special is a single centred label, so anchor the profile to that tab.
                dx = round(sx - (right + gap + width / 2))
                dy = round(sy - (top + bottom) / 2)
                return {
                    name: (l + dx, t + dy, r + dx, b + dy)
                    for name, (l, t, r, b) in boxes.items()
                }
    return None


def click_aura_control(box, halt):
    x0, y0, x1, y1 = box
    at = (x0 + x1) // 2, (y0 + y1) // 2
    if halt():
        return False
    game.move_to(*at, settle=0.24, device_motion=True)
    return not halt() and game.desktop.click_at(*at)


def close_aura_storage(halt, layout=None):
    """Close a recognized storage window and confirm it is gone."""
    layout = layout or aura_storage_layout()
    if layout is None:
        if not nap(0.35, halt):
            return False
        layout = aura_storage_layout()
        if layout is None:
            return not halt()
    close = layout[AURA_CLOSE]
    cross = ocr.read_word(game.grab(close)).strip().casefold()
    return (cross in {'x', '×', '✕'} and click_aura_control(close, halt)
            and _until(lambda: aura_storage_layout() is None, 2.0, halt)
            and nap(0.35, halt) and aura_storage_layout() is None)


def unequip_first_aura(halt, say):
    """Select the first Regular aura and wait for each button state before toggling it."""
    if halt():
        return False
    layout = None

    def find_layout():
        nonlocal layout
        layout = aura_storage_layout()
        return layout is not None

    if not find_layout():
        gear = game.point_at('aura_storage')
        if gear is None or not click_with_hover(gear, halt, device_motion=True) or not _until(find_layout, 6.0, halt):
            if not halt():
                size = game.window_size()
                say('WARN aura_storage_unrecognized window=%s' % ('%dx%d' % size if size else 'unknown'))
            return False
    say('aura_storage_open')

    def click(name):
        return click_aura_control(layout[name], halt)

    def selected():
        box = layout[AURA_INFO]
        info = ' '.join(word for word, _, _ in located_text(game.grab(box), box, scale=2))
        return game.fuzzy_has(info, 'rolled at', cutoff=0.9) or game.fuzzy_has(info, 'time discovered', cutoff=0.9)

    target = None

    def button(expected=None):
        nonlocal target
        target = aura_equip_target(layout[AURA_EQUIP])
        return target is not None and (expected is None or target[0] == expected)

    def toggle(expected):
        target = aura_equip_target(layout[AURA_EQUIP])
        if halt() or target is None or target[0] != expected:
            return False
        at = target[1]
        game.move_to(*at, settle=0.24, device_motion=True)
        fresh = aura_equip_target(layout[AURA_EQUIP])
        if fresh is None or fresh[0] != expected or max(abs(a - b) for a, b in zip(at, fresh[1])) > 3:
            return False
        return not halt() and game.desktop.click_at(*at)

    for _ in range(2):
        if click(AURA_REGULAR) and nap(0.4, halt) and click(AURA_FIRST) and _until(selected, 3.0, halt):
            break
        if halt():
            return False
    else:
        say('WARN aura_unequip_unconfirmed phase=select_first')
        return False
    say('aura_first_selected')
    if not _until(button, 4.0, halt):
        say('WARN aura_unequip_unconfirmed phase=equip_state')
        return False
    if target[0] == 'equip' and (not toggle('equip') or not _until(lambda: button('unequip'), 8.0, halt)):
        say('WARN aura_unequip_unconfirmed phase=wait_unequip')
        return False
    if not toggle('unequip') or not _until(lambda: button('equip'), 8.0, halt):
        say('WARN aura_unequip_unconfirmed phase=wait_equip')
        return False
    say('aura_unequipped')
    return close_aura_storage(halt, layout)


class Fisher:
    def __init__(self, vip=False, sell_every=25, say=print, *, unequip_on_spawn=True):
        self.shop_route, self.spot_route = (TO_SHOP, TO_SPOT) if vip else (TO_SHOP_FREE, TO_SPOT_FREE)
        self.sell_every = max(0, int(sell_every or 0))
        global slow, bugged
        slow, bugged = 0.0, False
        self.say = say
        self.unequip_on_spawn = unequip_on_spawn
        self.at_spot = False
        self.spawn_ready = False
        self.cast_at = None
        self.idle = 0
        self.stage = 0
        self.caught = self.since_sell = 0
        self.pending_result = None
        self.pause = False          # SC/BR: land the fish, then wait uncast
        self.line_out = False
        self.dry = 0
        self.after_sell = False
        self.failure = None
        self.sell_pending = True
        self.unbarred = None        # cast already logged as lit with no bar

    def cast(self, halt, *, approach=False):
        global peak, dipped
        done = cast(halt, say=self.say, approach=approach)
        if done == 'full':
            return self.full_bag()
        self.line_out = bool(done and nap(0.5, halt))
        if not self.line_out:
            if not halt():
                self.failure = tr('Не удалось подтвердить заброс. Персонаж оставлен у воды.')
            return False
        self.after_sell = False
        self.pending_result = None
        self.cast_at, self.idle, peak, dipped = time.monotonic(), icon_level(), 0, False
        return True

    def full_bag(self):
        """Schedule a sale when the next cast says the bag is full."""
        self.line_out = self.at_spot = False
        if self.after_sell:
            self.failure = tr('После продажи сумка всё ещё полная.')
        else:
            self.sell_pending = True
            self.failsafe('inventory full: selling')
        return True

    def failsafe(self, what):
        self.say('WARN failsafe msg="%s"' % what)
        if _points() is not None:
            points.click('fishingShopCloseButton', 0.2)


    def reel_in(self, halt):
        """Press Exit, only if it's showing (the same spot is Fish otherwise)."""
        if window_state() == 'line':
            if not cast_click(halt) or wait_state('fish', SEE_PROMPT_S, halt) != 'fish':
                if not halt():
                    self.failure = tr('Не удалось убрать леску. Персонаж оставлен у воды.')
                return False
        self.line_out = False
        return not halt()

    def prepare_spawn(self, halt):
        """Reset once and leave the character at spawn for the due controllers."""
        if not self.spawn_ready and not halt():
            if result_state() and not dismiss_catch_result(halt):
                if not halt():
                    self.failure = tr('Не удалось закрыть окно результата рыбалки.')
                return False
            self.say('respawn_for_fishing')
            self.spawn_ready = respawn(halt)
            if self.spawn_ready and not game.handle_daily_rewards(halt, self.say):
                self.spawn_ready = False
                return False
            if self.spawn_ready and self.unequip_on_spawn and not unequip_first_aura(halt, self.say):
                self.spawn_ready = False
                if not halt():
                    raise AuraStorageError(tr('Не удалось безопасно завершить работу с хранилищем аур.'))
                return False
        return self.spawn_ready and not halt()

    def to_spot(self, halt, selling=True):
        """Walk from spawn via Flarg to the fishing spot."""
        self.say('walk_to_spot flarg=%s' % ('sell' if selling else 'route'))
        for trip in range(1, SHOP_TRIPS + 1):
            if not self.prepare_spawn(halt):
                return False
            self.spawn_ready = False
            if not game.align_camera(halt):
                if game.align_fails >= ALIGN_REJOIN and not halt():
                    self.failure = tr('Не удалось открыть или закрыть Collection для выравнивания камеры.')
                return False
            if not walk(self.shop_route, halt) or not nap(0.3, halt):
                return False
            if talked(halt):
                break
            if halt():
                return False
            self.say('WARN flarg_no_dialogue attempt=%d/%d' % (trip, SHOP_TRIPS))
        else:
            self.failure = tr('Не удалось дойти до Captain Flarg и открыть диалог.')
            return False

        if selling:
            sold = sell(halt, say=self.say)
            if halt():
                return False
            if sold is False:
                self.say('WARN sell_failed action=continue_to_water')
            else:
                self.say('sell_done sell_alls=%d caught_since=%d' % (sold, self.since_sell))
                self.since_sell = 0
            self.sell_pending = False
            if not close_fishing_shop(halt, self.say):
                if not halt():
                    self.failure = tr('Не удалось закрыть магазин. Персонаж оставлен у Captain Flarg.')
                return False
        if not close_flarg_dialogue(halt, self.say):
            if not halt():
                self.failure = tr('Не удалось закрыть диалог. Персонаж оставлен у Captain Flarg.')
            return False

        if not walk(self.spot_route, halt):
            return False
        self.at_spot = True
        self.after_sell = selling
        self.say(tr('Маршрут к воде завершён. Проверяю панель рыбалки.'))
        return self.cast(halt, approach=True)


    def foiled(self, halt, how):
        self.say('WARN catch_failed %s' % how)
        self.line_out = False
        return True if self.pause else self.cast(halt)

    def finish_catch(self, halt, landed, clicks):
        self.pending_result = None
        self.stage = self.dry = 0
        if landed == 'blocked':
            self.failure = tr('Не удалось закрыть окно результата рыбалки.')
            return False
        if landed == 'failed':
            return self.foiled(halt, 'reel_clicks=%d' % clicks)
        self.line_out = False
        if landed == 'caught':
            self.caught += 1
            self.since_sell += 1
            self.say('catch n=%d reel_clicks=%d%s' % (
                self.caught, clicks, ' bag=%d/%d' % (self.since_sell, self.sell_every) if self.sell_every else ''))
            if self.sell_every and self.since_sell >= self.sell_every:
                self.sell_pending = True
                self.at_spot = False
                return True
        elif landed == 'unread_result':
            self.say('WARN catch_window_closed result=unreadable reel_clicks=%d' % clicks)
        else:
            self.say('WARN catch_window_unconfirmed reel_clicks=%d' % clicks)
        if self.pause:
            self.say('cast_paused until=sc_br')
            return True
        return self.cast(halt)

    def step(self, halt, wait=8.0):
        """Wait up to `wait` s for a bite and land it. False if stopped."""
        if self.failure:
            return not halt()
        if not self.at_spot:
            return self.to_spot(halt, selling=self.sell_pending)
        if not self.line_out:
            if self.pause:
                return not halt()
            return self.cast(halt)
        if self.pending_result is not None:
            deadline, clicks = self.pending_result
            landed = close_catch(halt, self.say)
            if halt() or not landed:
                return False
            if landed == 'pending':
                if time.monotonic() < deadline:
                    return True
                if window_state() == 'line':
                    self.pending_result = None
                    self.cast_at = time.monotonic()
                    return True
            return self.finish_catch(halt, landed, clicks)
        if bitten(wait, halt, self.idle):
            clicks = reel(halt)
            if clicks is None and window_state() not in RESULT_STATES:
                if time.monotonic() - self.cast_at < NO_BITE_S:
                    if self.cast_at != self.unbarred:       # once per cast, not every look
                        self.unbarred = self.cast_at
                        self.say('WARN bite_no_bar peak=%d needs=%d' % (peak, cutoff(self.idle)))
                    return not halt()
                self.say('WARN bite_no_bar_timeout wait_s=%d' % NO_BITE_S)
                return self.no_bite(halt)
            clicks = clicks or 0
            landed = close_catch(halt, self.say)
            if halt() or not landed:
                return False
            if landed == 'pending':
                self.pending_result = time.monotonic() + SEE_CATCH_S * game.LIMIT, clicks
                return True
            return self.finish_catch(halt, landed, clicks)
        if halt():
            return False
        st = window_state()
        if st in RESULT_STATES:
            landed = close_catch(halt, self.say)
            if halt() or not landed:
                return False
            if landed == 'pending':
                self.pending_result = time.monotonic() + SEE_CATCH_S * game.LIMIT, 0
                return True
            return self.finish_catch(halt, landed, 0)
        if st == 'fish' and nap(0.3, halt) and window_state() == 'fish':
            if self.pause:
                self.line_out = False
                return True
            self.dry += 1
            if self.dry > DRY_CASTS:
                if bag_full():
                    return self.full_bag()
                self.failure = tr('Леска несколько раз исчезла после заброса. Персонаж оставлен у воды.')
                return False
            self.say('WARN line_not_out dry=%d/%d' % (self.dry, DRY_CASTS))
            return self.cast(halt)
        if time.monotonic() - self.cast_at < NO_BITE_S:
            return not halt()
        return self.no_bite(halt)

    def no_bite(self, halt):
        """Recast in place after a quiet line while the fishing panel still responds."""
        if self.pause:
            self.say('WARN no_bite wait_s=%d waiting_for=sc_br then=reel_in' % NO_BITE_S)
            return self.reel_in(halt)
        if bag_full():
            return self.full_bag()
        self.stage += 1
        if self.stage > TRIES:
            self.failure = tr('Нет поклёвки после нескольких забросов. Персонаж оставлен у воды.')
            return False
        self.say('WARN no_bite action=recast attempt=%d/%d' % (self.stage, TRIES))
        if not self.reel_in(halt):
            return False
        return self.cast(halt)
