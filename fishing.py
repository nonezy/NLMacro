"""Auto fishing: cast, wait for the bite, reel by the bar colour, close the catch, repeat."""
import re
import time

import cv2
import numpy as np

import game
import fish_points
import local_stages
import fishing_hud
import labels
import ocr
import points
from localization import tr

# VIP: spawn -> Flarg, then shop -> fishing spot
TO_SHOP = [(0.0, 'down', 'w'), (0.7, 'down', 'a'), (5.2, 'up', 'w'), (5.2, 'up', 'a'), (5.3, 'down', 'w'),
           (6.4, 'up', 'w'), (6.7, 'down', 's'), (6.9, 'up', 's'), (7.1, 'down', ' '), (7.125, 'down', 'w'),
           (8.325, 'up', ' '), (8.525, 'up', 'w')]
TO_SPOT = [(0.0, 'down', 'a'), (3.0, 'up', 'a'), (3.0, 'down', 'w'), (5.3, 'up', 'w')]
# same two walks without VIP
TO_SHOP_FREE = [(0.0, 'down', 'w'), (0.875, 'down', 'a'), (6.725, 'up', 'w'), (6.725, 'up', 'a'), (6.825, 'down', 'w'),
                (8.2, 'up', 'w'), (8.5, 'down', 's'), (8.75, 'up', 's'), (8.95, 'down', ' '), (8.975, 'down', 'w'),
                (10.175, 'up', ' '), (10.725, 'up', 'w')]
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
LAST_CAST_WAIT_S = 15.0  # delayed Exit can arrive after all three Fish attempts
SEE_PROMPT_S = 4.0
CAST_READY_S = 12.0
CAST_RETURN_S = 35.0     # in-game cutscenes temporarily hide an existing panel
SPOT_STEP_S = 0.35
RESULT_RECLICK_S = 0.9
RESULT_DISMISS_S = 6.0
SEE_CATCH_S = 5.0
RESULT_STATES = ('catch', 'failed', 'unread_result')
TRIES = 3
TALK_WAIT_S = 3.0
SHOP_TRIPS = 3           # then fish without selling
CAST_ROUTE_RETRIES = 2
INCOMPLETE_SALE_LIMIT = 2
ALIGN_REJOIN = 3
SELL_CLOSE_S = 1.0
SELL_MAX = 100           # each Sell All clears one kind of fish
SLOW_STEP = 0.15         # extra wait when Sell Alls get dropped
SLOW_MAX = 0.6
# shop buttons and read areas (points.py boxes)
BUY_TAB = 'fishingShopBuyTab'
SELL_TAB = 'fishingShopSellTab'
BUY_GRID = 'fishingShopBuyPageFrame'
PRODUCT_NAME = 'fishingShopBuyProductName'      # the same spot on the Sell page
SELLS_FOR = 'sellsFor'                          # "Sells for N": under the name, over Sell All
PURCHASE = 'fishingShopBuyPurchaseButton'
HEADER = 'fishingShopBuyConfirmHeader'          # "Confirm Purchase"
SELL_YES = 'fishingShopSellConfirmSellButton'   # Sell Confirm's "Sell" button
SELL_SLOT = 'fishingShopSellItem[1,1]'
SELL_ALL = 'fishingShopSellAllButton'
AMOUNT_BOX = 'fishingShopBuyConfirmAmountBox'
AMOUNT_TEXT = 'fishingShopBuyConfirmAmountLabel'   # "250 / 1,000" or "[ Sold Out ]"
CONFIRM = 'fishingShopBuyConfirmButton'
PRICE = CONFIRM                                 # the price is written on Confirm
POPUP_X = 'fishingShopBuyConfirmCloseButton'
SLOT = 'fishingShopBuyItem[1,1]'                # one Buy grid item
BUY_WAIT_S = 5.0


def press(key, hold=0.05):
    game.down(key)
    time.sleep(hold)
    game.up(key)


def nap(seconds, halt):
    return wait_seconds(seconds * game.PACE, halt)


def wait_seconds(seconds, halt):
    """Wait for a fixed in-game duration, independently of menu speed."""
    end = time.perf_counter() + seconds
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
        if not wait_seconds(wait * game.LIMIT, halt):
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
    """Return None only if the panel is still absent after the wait."""
    deadline = time.monotonic() + timeout * game.LIMIT
    next_close = time.monotonic() + RESULT_RECLICK_S
    attempts = 0
    waiting_logged = False
    state = None
    while not halt() and time.monotonic() < deadline:
        if not game.handle_daily_rewards(halt, say):
            return 'blocked'
        state = window_state()
        if state in ('fish', 'line'):
            return state
        if not waiting_logged:
            say(tr('Жду кнопку Fish после закрытия результата или загрузки панели.'))
            waiting_logged = True
        if state in RESULT_STATES and attempts < TRIES and time.monotonic() >= next_close:
            result = result_overlay()
            if result is not None:
                clicked = click_result_close(result[1], halt)
                if clicked is False:
                    return 'blocked'
                if clicked:
                    attempts += 1
            next_close = time.monotonic() + RESULT_RECLICK_S
        if not nap(0.15, halt):
            return 'blocked'
    return state


def cast(halt, full_check=True, say=print, *, approach=False):
    """Distinguish a confirmed line from a full bag, lost panel, blocked UI or failed cast."""
    if game.take_foreground() is None:
        return 'blocked'
    for attempt in range(1, TRIES + 1):
        waited = CAST_READY_S if approach else CAST_RETURN_S
        state = wait_cast_ready(halt, say, timeout=waited)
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
        if state is None:
            if full_check and bag_full():
                return 'full'
            say('WARN cast_skipped reason="Fish button not visible" waited_s=%g' % (waited * game.LIMIT))
            return 'missing_panel'
        if state != 'fish':
            return 'blocked'
        clicked = cast_click(halt)
        if clicked is None:
            # The panel disappeared during hover. Wait for it again without a blind click.
            say('WARN cast_button_lost attempt=%d/%d' % (attempt, TRIES))
            state = None
            continue
        if not clicked:
            return False
        # Check for a full bag while the toast is visible. After the last
        # attempt, give a late Exit another chance without clicking Fish again.
        waits = (SEE_CAST_S, LAST_CAST_WAIT_S) if attempt == TRIES else (SEE_CAST_S,)
        for seconds in waits:
            deadline = time.monotonic() + seconds
            while not halt() and time.monotonic() < deadline:
                state = window_state()
                if state == 'line' or (state is None and reel_measurement() is not None):
                    say(tr('Заброс подтверждён. Жду поклёвку.'))
                    return True
                if not nap(0.12, halt):
                    return False
            if halt():
                return False
            if full_check and bag_full():
                return 'full'
        say('WARN cast_not_taken attempt=%d/%d' % (attempt, TRIES))
    # No next attempt to check the panel after the final hover or click.
    if state is None and not halt():
        state = wait_cast_ready(halt, say, timeout=waited)
        if halt():
            return False
        if state is None:
            return 'full' if full_check and bag_full() else 'missing_panel'
        if state != 'fish':
            return True if state == 'line' else 'blocked'
    return False


def bag_full():
    """The red 'Cannot Fish / not enough inventory space' note, bottom right."""
    w = game.roblox_window()
    if w is None:
        return False
    x0, y0, cw, ch = game.client_rect(w)
    img = game.grab((x0 + round(cw * 0.76), y0 + ch // 2, x0 + cw, y0 + ch))
    a = img.astype(int)
    red = (a[..., 0] >= 200) & (a[..., 0] > a[..., 1] + 90) & (a[..., 0] > a[..., 2] + 90)
    if red.sum() < 40:
        return False
    ys, xs = np.nonzero(red)
    crop = img[max(0, ys.min() - 10):ys.max() + 10, max(0, xs.min() - 10):xs.max() + 10]
    if labels.cannot_fish(crop, cw, ch) is False:
        return False
    # "You can't fish there now" shares the same title and red styling.
    # A title or a template match alone must never trigger a trip to Flarg.
    if cw < 1600:
        crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    text = ' '.join(ocr.read_lines(crop))
    return game.fuzzy_has(text, 'cannot fish', cutoff=0.88) and game.fuzzy_has(text, 'inventory space', cutoff=0.86)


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
        measurement, up, level = read_bite(icon)
        peak = max(peak, level)
        if level < white:
            dipped = True
        if measurement is not None or up:
            return True
        if dipped and level >= white:
            # A bright scene can light the icon position after the line has
            # vanished. A visible Fish button means the lure is not in play.
            return _button_state(bugged) != 'fish'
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


def cast_click(halt, *, expected='fish'):
    """Return None if the panel moved or vanished during hover, False on input failure."""
    box = fbox('fishingMinigameFishButton')
    if box is None or halt():
        return False
    left, top, right, bottom = box
    # The left interior clicks the button without covering its short label.
    at = left + round((right - left) * 0.23), (top + bottom) // 2
    game.move_to(*at, settle=0.24, device_motion=True)
    state = _button_state(bugged)
    if halt():
        return False
    if state is None:
        return None
    # Fish and Exit share a target. If a delayed response already switched
    # the button, leave it alone and let the caller confirm the new state.
    return state != expected or game.desktop.click_at(*at)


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


def result_close_visible(rgb):
    """Allow a dim neutral X, retaining the dark background and title checks."""
    if not rgb.size or _share(rgb, 'dark') < 0.5:
        return False
    pixels = rgb.astype(np.int16)
    bright = (pixels.min(axis=2) >= 180) & (pixels.max(axis=2) - pixels.min(axis=2) <= 40)
    return float(bright.mean()) >= 0.03


def result_overlay():
    """Return the current result and the close target in screen coordinates."""
    head = points.box('fishingMinigameResultHeaderLabel')
    close = points.box('fishingMinigameResultCloseIcon')
    if head is None or close is None:
        return None
    left, top, right, bottom = head
    scale = (right - left) / 324    # width of the result heading at 1080p
    if scale <= 0:
        return None

    def px(value):
        return round(value * scale)

    panel_top = top - px(19)
    start = panel_top - px(26)
    scan_left = left - px(22)
    scan = game.grab((scan_left, start, right + px(22), panel_top + px(118)))
    if not scan.size:
        return None

    x0, y0, x1, y1 = close
    at = ((x0 + x1) // 2, (y0 + y1) // 2)
    shot = scan[y0 - start:y1 - start, x0 - scan_left:x1 - scan_left]
    frame = None
    if result_close_visible(shot):
        frame = result_frame_verified(at)
        if frame is not False:
            margin = (bottom - top) // 8
            line = scan[top + margin - start:bottom - margin - start, left - scan_left:x0 - scan_left]
            if line.size:
                title = ocr.read_word(cv2.resize(line, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
                state = result_title_state(title)
                if state is None:
                    state = result_title_state(' '.join(ocr.read_lines(
                        scan[top - start:bottom - start, left - scan_left:right - scan_left])))
                if state is not None:
                    return state, at
    # Animated results move away from the recorded coordinates. Align the
    # captures to a full top border and its two vertical edges before reading.
    bright = scan.min(axis=2) >= 165
    lines = bright.mean(axis=1) > 0.75
    for i in np.flatnonzero(lines & ~np.r_[False, lines[:-1]]):
        sides = bright[i + px(4):i + px(33)]
        edge = max(2, px(7))
        if sides.shape[0] < px(27) or sides[:, edge:-edge].mean() > 0.55:
            continue
        if any(section.any(axis=1).mean() < 0.7 for section in (sides[:, :edge], sides[:, -edge:])):
            continue
        panel = start + int(i)
        shift = panel - panel_top
        cross = game.grab((x0, y0 + shift, x1, y1 + shift))
        if not result_close_visible(cross):
            continue
        title = game.grab((left, panel + px(25), x0, panel + px(65)))
        if not title.size:
            continue
        state = result_title_state(ocr.read_word(cv2.resize(title, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))
        if state is None:
            reward = game.grab((left, panel + px(296), right, panel + px(339)))
            if game.fuzzy_has(' '.join(ocr.read_lines(reward)), "you've got", cutoff=0.875):
                state = 'catch'
        if state is not None:
            return state, (at[0], at[1] + shift)
    return ('unread_result', at) if frame else None


def result_state():
    """Recognize the result independently of the fishing controls behind it."""
    result = result_overlay()
    return result[0] if result is not None else None


def click_result_close(at, halt):
    """Return None if the target moved, False on failure, True for a real click."""
    if halt():
        return False
    game.move_to(*at, settle=0.24, device_motion=True)
    fresh = result_overlay()
    if halt():
        return False
    if fresh is None or max(abs(a - b) for a, b in zip(at, fresh[1])) > 3:
        return None
    return game.desktop.click_at(*at)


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


def catch_region():
    b = fbox('fishingMinigameCatchBarOuter')
    if b is None:
        return None
    pad = max(3, b[3] - b[1])                                # windowed Roblox draws it a few px off
    return b[0], b[1] - pad, b[2], b[3] + pad


def catch_visible(rgb, new=False):
    """Is there a long light outline? A fresh catch bar also needs an empty interior."""
    if rgb is None:
        return None
    v = rgb.min(axis=2)
    on = np.flatnonzero((v >= 120).mean(axis=1) >= 0.9)
    if not on.size:
        return False
    rows = v[on[0]:on[-1] + 1].mean(axis=1)
    return not new or bool(rows.min() < rows.max() - 40)     # darker inside than its lines


def marker_region():
    bar = fbox('fishingMinigameBarOuter')
    if not bar:
        return None
    l, t, r, b = bar
    sx, sy = (r - l) / 405, (b - t) / 21
    return round(l - 13 * sx), round(t - 33 * sy), round(l + 415 * sx), round(t + 20 * sy)


def hud_crops(*boxes):
    """Read adjacent indicators together. Keep the captured pixels local to this decision."""
    present = [box for box in boxes if box is not None]
    if not present:
        return (None,) * len(boxes)
    left, top, right, bottom = zip(*present)
    x, y = min(left), min(top)
    rgb = game.grab((x, y, max(right), max(bottom)))
    return tuple(None if box is None else rgb[box[1] - y:box[3] - y, box[0] - x:box[2] - x]
                 for box in boxes)


def read_bite(icon=None):
    point = (icon[0], icon[1], icon[0] + 1, icon[1] + 1) if icon is not None else None
    marker, catch, light = hud_crops(marker_region(), catch_region(), point)
    measured = fishing_hud.reel_geometry(marker) if marker is not None else None
    up = catch_visible(catch, new=True) if measured is None else None
    return measured, up, int(light.min()) if light is not None else None


def reel_measurement():
    box = marker_region()
    return fishing_hud.reel_geometry(game.grab(box)) if box is not None else None


def catch_bar_up(new=False):
    box = catch_region()
    return catch_visible(game.grab(box), new) if box is not None else None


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
        local_stages.emit("Поклёвка · вываживание")
        return reel_fishsol(halt, park, initial)
    game.glide(*park)
    end = time.perf_counter() + BAR_SHOWS_S
    up = catch_bar_up(True)
    while not up and time.perf_counter() < end and not halt():
        time.sleep(0.02)
        initial, up, _ = read_bite()
        if initial is not None:
            local_stages.emit("Поклёвка · вываживание")
            return reel_fishsol(halt, park, initial)
    if not up:
        return None                              # without the reel HUD a click could hit Exit
    local_stages.emit("Поклёвка · вываживание")
    bar = bar_rows(bar)
    colour = sample(bar, halt)
    bar = bar_rows(bar)
    thin = max(3, round(THIN * (bar[2] - bar[0])))
    start = time.perf_counter()
    clicks, end, seen, gone = 0, start + REEL_S, False, 0
    missing, plain = None, False
    while time.perf_counter() < end and not halt():
        good = colour is not None and not bad_colour(colour)
        catch, img = hud_crops(catch_region(), bar if good else None)
        up = catch_visible(catch)
        seen = seen or bool(up)
        gone = gone + 1 if seen and up is False else 0
        if gone >= GONE_LOOKS and time.perf_counter() - start >= REEL_MIN_S:
            break                                # don't click the catch window
        if not good:
            fast_click()                         # no bar colour: click slow
            clicks += 1
            time.sleep(0.15)
            continue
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
    deadline = time.monotonic() + RESULT_DISMISS_S * game.LIMIT
    attempts = 0
    while not halt() and time.monotonic() < deadline:
        result = result_overlay()
        if result is None:
            if not nap(0.25, halt):
                return False
            result = result_overlay()
            if result is None:
                return True
        if attempts >= TRIES:
            if not nap(0.2, halt):
                return False
            continue
        clicked = click_result_close(result[1], halt)
        if clicked is False:
            return False
        if clicked:
            attempts += 1
            if not nap(0.4, halt):
                return False
    return not halt() and result_state() is None and nap(0.25, halt) and result_state() is None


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
    local_stages.emit("Окно результата рыбалки · " + str(st))
    if not dismiss_catch_result(halt):
        return False if halt() else 'blocked'
    return 'caught' if st == 'catch' else st


def flarg_prompt_visible():
    # The prompt follows the NPC, even when the character lands off-centre.
    box = game.client_box((0.24, 0.34, 0.76, 0.63))
    if box is None:
        return False
    words = ocr.read_lines(game.grab(box))
    return (any(game.fuzzy_has(word, 'captain flarg', cutoff=0.9) for word in words)
            and any(game.fold(word) == game.fold('talk') for word in words))


def wait_flarg_prompt(halt, say):
    """Return None on interruption, False on timeout."""
    def read_prompt():
        if halt():
            return None
        # Keep clear of Talk and the player list on the right, which opens
        # profile cards on hover and can cover the Inventory close button.
        window = game.roblox_window()
        if window is not None:
            game.park_pointer(window)
        return _until(flarg_prompt_visible, TALK_WAIT_S, halt)

    prompt = read_prompt()
    if not prompt and not halt() and game.daily_state() is not None:
        # Daily Rewards can open during the walk and cover Talk at the pier.
        if not game.handle_daily_rewards(halt, say):
            return None
        prompt = read_prompt()
    if halt():
        return None
    return prompt


def talked(halt, say=print):
    """Wait for Flarg's choices, skipping his introduction only before choices appear."""
    for _ in range(2):
        if sell_fish_option() is not None or fishing_shop_open():
            return not halt()
        prompt = wait_flarg_prompt(halt, say)
        if prompt is None:
            return False
        if not prompt:
            return sell_fish_option() is not None and not halt()
        press('e', hold=0.3)
        end = time.perf_counter() + TALK_WAIT_S * game.LIMIT
        skipped = False
        while not halt() and time.perf_counter() < end:
            if flarg_choices_visible() or sell_fish_option() is not None:
                return True
            if not skipped and _text('dialogueSkipDialogue') == 'skip':
                if halt():
                    return False
                points.click('dialogueSkipDialogue', 0.05)
                skipped = True
            if not nap(0.15, halt):
                return False
    return not halt() and (sell_fish_option() is not None or fishing_shop_open())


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
    if red and 'leave' in labels:
        # The hand cursor can cover the middle of Leave. Exclude the frame
        # and require the neighbouring Sell Fish choice for ambiguous text.
        dx, dy = round(width * 0.09), round(height * 0.34)
        inner = filtered[y-dy:y+dy, x-dx:x+dx]
        if inner.size:
            word = fishing_hud.ui_word(ocr.read_word(cv2.resize(inner, None, fx=2, fy=2)))
            if word in labels or (word in ('lenve', 'lemve', 'letve') and sell_fish_option() is not None):
                return crop[0] + x, crop[1] + y
    for image in (rgb, filtered):
        for label, found_x, found_y in located_text(image, crop, scale=2):
            if label in labels:
                return found_x, found_y
    return None


def sell_fish_option():
    return dialogue_option(('sellfish', 'selfish'))


def flarg_choices_visible():
    """Flarg has Open Shop on the left and Leave on the right."""
    box = points.box('dialogueChoicesFrame')
    if not box:
        return False
    left, top, right, bottom = box
    green = points.choice('green')
    red = points.choice('red')
    third = (right - left) / 3
    return bool(green and red and green[0] < left + third and red[0] > right - third
                and abs(green[1] - red[1]) <= (bottom - top) / 2)


def close_flarg_dialogue(halt, say):
    for _ in range(3):
        if halt():
            return False
        at = dialogue_option(('leave', 'leove'), red=True)
        if at:
            if not click_with_hover(at, halt):
                return False
        elif not flarg_choices_visible() and sell_fish_option() is None:
            return True
        if not nap(0.45, halt):
            return False
    if not flarg_choices_visible() and sell_fish_option() is None and dialogue_option(('leave', 'leove'), red=True) is None:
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
            or (_text(BUY_TAB) == 'buy' and _text(SELL_TAB) == 'sell'))


def click_with_hover(at, halt, *, device_motion=False):
    """Click the verified target after its hover registers."""
    if halt():
        return False
    game.move_to(*at, settle=0.24, device_motion=device_motion)
    if device_motion:
        return not halt() and game.desktop.click_at(*at)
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
        if not click_with_hover(at, halt, device_motion=True):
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


def sell_page():
    """Only Sell has an undimmed blue Sell All button, even with no fish picked."""
    button = points.grab(SELL_ALL)
    if button is None or not button.size:
        return False
    h, w = button.shape[:2]
    # On ultrawide clients the button stretches, but the lettering scales by height.
    # Keep scenery showing through the sides out of both the blue mask and OCR.
    inset = round(w / 2 - 1.2 * h) if w > 4 * h else round(.12 * w)
    label = button[round(.15 * h):round(.85 * h), inset:w-inset]
    if not label.size:
        return False
    r, g, b = label.astype(np.int16).transpose(2, 0, 1)
    blue = (b >= 195) & (b - r >= 50) & (b - g < 140) & (g > r)
    if blue.mean() < .025:
        return False
    scale = 56 / len(label)

    def read(rgb):
        image = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        return game.fold(ocr.read_word(image))

    text, expected = read(label), game.fold('Sell All')
    if text == expected:
        return True
    # Scenery visible through the shop can add a vertical stroke to "All".
    # Only retry this ambiguous ending. The blue lettering must read exactly.
    if text not in (expected[:-1], expected + expected[-1]):
        return False
    return read(np.where(blue[..., None], label, 0)) == expected


def enter_sell_tab(halt, say):
    for _ in range(2):
        if halt():
            return False
        if sell_page():
            return True
        if not fishing_shop_open():
            break
        at = points.centre(SELL_TAB)
        if at is None or not click_with_hover(at, halt, device_motion=True):
            return False
        if _until(sell_page, 1.5, halt):
            return True
    if not halt():
        say('WARN sell_tab_unverified')
    return False


def product_cleared():
    """The ellipsis replaces the selected fish's name after a sale."""
    product = points.grab(PRODUCT_NAME)
    if product is None or not product.size:
        return False
    height, width = product.shape[:2]
    dots = product[height // 7:height * 6 // 7].min(axis=2) >= 145
    strokes = list(fishing_hud.runs(dots.sum(axis=0) >= max(2, height // 18)))
    if len(strokes) != 3 or dots.any(axis=1).sum() > height * 0.20:
        return False
    if any(not width * 0.008 <= right - left <= width * 0.06 for left, right in strokes):
        return False
    return width * 0.35 < strokes[0][0] < strokes[-1][1] < width * 0.65


def sell_grid_empty():
    """An empty Sell page has the ellipsis placeholder and no first fish tile."""
    if not product_cleared():
        return False
    slot = points.grab(SELL_SLOT)
    if slot is None or not slot.size:
        return False
    # A dim tile can still have a visible border or a readable fish name.
    upper_tile = slot[:max(1, slot.shape[0] // 5)]
    if (upper_tile.max(axis=2) >= 70).mean(axis=1).max() >= 0.65:
        return False
    label_area = slot[slot.shape[0] * 3 // 5:]
    return not any(re.search(r'[a-z0-9]', word.lower()) for word in ocr.read_lines(label_area))


def to_sell(halt):
    """Select fish, confirm a blank grid, or return None when the state is unclear."""
    for _ in range(TRIES):
        if halt():
            return None
        if sell_grid_empty() and nap(0.25, halt) and sell_grid_empty():
            return False
        at = points.centre(SELL_SLOT)
        if at is None or not _until(sell_page, .8, halt) or not click_with_hover(at, halt, device_motion=True):
            return None
        if not nap(0.3 + slow, halt):
            return None
        if product_cleared():
            # A late tile click must not send Sell All for a blank selection.
            continue
        n = sells_for()
        if n or (n is None and re.search('[a-z0-9]', _text(PRODUCT_NAME))):     # a name read as "00" still counts
            return True
    return None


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
                if not _until(product_cleared, 3.0, halt):
                    if not halt():
                        say('WARN sale_not_cleared')
                    return False
                return fishing_shop_open()
        if halt() or attempt == 3:
            break
        # A stationary pointer can cover Sell and fail to trigger another hover.
        # Move off the button, then reread the actual dialog before another click.
        box = points.box(SELL_YES)
        if box is None:
            return False
        left, top, right, bottom = box
        game.move_to((left + right) // 2, top - (bottom - top) // 2, settle=.18, device_motion=True)
        if halt():
            return False
        confirm = sell_confirmation()
        if confirm is None or confirm[0] is None:
            continue
        say('WARN sell_confirm_again')
        slower(say)
        if not click_with_hover(confirm[0], halt, device_motion=True):
            return False
    if not halt():
        say('WARN sell_confirm_stuck')
    return False


def confirm_up(halt, say):
    """Wait for Sell Confirm and for its Sell label to become readable."""
    confirm = None
    for _ in range(10):
        if not game.handle_daily_rewards(halt, say):
            return None
        confirm = sell_confirmation()
        if confirm is not None and confirm[0] is not None:
            return confirm
        if not nap(0.2 + slow, halt):
            break
    return confirm


def sell_all(halt, say=print):
    """Complete one verified Sell All transaction."""
    for _ in range(2):
        if not game.handle_daily_rewards(halt, say):
            return False
        confirm = sell_confirmation()
        if confirm is None:
            at = points.centre(SELL_ALL)
            # Retry a transient caption miss before clicking, never the transaction itself.
            if at is None or not _until(sell_page, .8, halt):
                if not halt():
                    say('WARN sell_all_unverified')
                return False
            if not click_with_hover(at, halt, device_motion=True):
                return False
        if confirm is None or confirm[0] is None:
            confirm = confirm_up(halt, say)
        if confirm is not None and confirm[0] is not None:
            break
        if halt():
            return False
    else:
        say('WARN sell_confirm_missing tries=2 next=stop_selling')
        return False
    if not click_with_hover(confirm[0], halt, device_motion=True):
        return False
    return answer(halt, say)


def sell(halt, times=1, say=print, every=True, *, income=None):
    """Return the number of transactions and whether the sale completed."""
    if result_state() and not dismiss_catch_result(halt):
        return 0, False
    if not open_sell_dialogue(halt, say):
        return 0, False
    say("Flarg · магазин открыт")
    before = fish_points.steady(halt, nap) if income else None
    done, complete = sell_groups(halt, times, say, every)
    if income and done and not halt():
        after = fish_points.steady(halt, nap, above=before) if before is not None else None
        if before is not None and after is not None and after > before:
            gain = after - before
            income("points", gain)
            say(tr("Выручка у Flarg — {gain} FP.", gain=gain))
        elif not halt():
            income("unpriced")
            say(tr("Не удалось подтвердить выручку у Flarg."))
    return done, complete


def sell_groups(halt, times, say, every):
    if not enter_sell_tab(halt, say):
        return 0, False
    say("Flarg · вкладка продажи открыта")
    done = 0
    while done < (SELL_MAX if every else max(1, times)):
        if not game.handle_daily_rewards(halt, say):
            return done, False
        left = to_sell(halt)
        if left is None:
            if not halt():
                say('WARN sell_selection_unverified')
            return done, False
        if not left:
            return done, True
        if not sell_all(halt, say):
            return done, False
        done += 1
        say(f"Flarg · продажа группы {done}")
    return done, not every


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
    window = game.roblox_window()
    if window is not None and (price := points.measured_box(area, game.client_rect(window))):
        return price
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
    if not image.size:
        return None
    state = labels.equip_button(image)
    left, top, right, bottom = box
    cx, cy = (left + right) // 2, (top + bottom) // 2
    w, h = right - left, bottom - top
    words = [entry for entry in located_text(image, box, scale=2)
             if abs(entry[1] - cx) <= w / 4 and abs(entry[2] - cy) <= h / 4]
    if any(game.fold(word) == game.fold('remove') for word, _, _ in words):
        return None
    for word, x, y in words:
        if state and game.fold(word) == game.fold(state):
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
    boxes = {AURA_REGULAR: regular, **{name: points.rule_box(name)
                                     for name in (AURA_FIRST, AURA_INFO, AURA_EQUIP, AURA_CLOSE)}}
    if any(box is None for box in boxes.values()):
        return None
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


@game.action_pace("aura")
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


@game.action_pace("aura")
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

    def read_target():
        return aura_equip_target(layout[AURA_EQUIP]) if find_layout() else None

    def button(expected=None):
        nonlocal target
        target = read_target()
        return target is not None and (expected is None or target[0] == expected)

    def toggle(expected):
        for _ in range(2):
            if halt():
                return False
            target = read_target()
            if target is not None and target[0] == expected:
                at = target[1]
                # Hover inside the button, clear of the text we must re-read.
                left, top, right, bottom = layout[AURA_EQUIP]
                click_at = (left + (right - left) // 6, (top + bottom) // 2)
                game.move_to(*click_at, settle=0.24, device_motion=True)
                fresh = read_target()
                if fresh is not None and fresh[0] == expected and max(abs(a - b) for a, b in zip(at, fresh[1])) <= 3:
                    return not halt() and game.desktop.click_at(*click_at)
            if not nap(0.2, halt):
                return False
        return False

    selection_seen = False
    for _ in range(2):
        if (find_layout() and click(AURA_REGULAR) and nap(0.4, halt)
                and click(AURA_FIRST) and _until(selected, 3.0, halt)):
            if not selection_seen:
                say('aura_first_selected')
            selection_seen = True
            if _until(button, 4.0, halt):
                break
        if halt():
            return False
    else:
        phase = 'equip_state' if selection_seen else 'select_first'
        say('WARN aura_unequip_unconfirmed phase=' + phase)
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
    def __init__(self, vip=False, sell_every=25, say=print, *, unequip_on_spawn=True,
                 sell_on_start=True, sell_limit=0, record=None, track_points=False):
        self.shop_route, self.spot_route = (TO_SHOP, TO_SPOT) if vip else (TO_SHOP_FREE, TO_SPOT_FREE)
        self.record = record
        self.track_points = track_points
        self.sell_every = max(0, int(sell_every or 0))
        if type(sell_limit) is not int or not 0 <= sell_limit <= SELL_MAX:
            raise ValueError(tr('Укажи от 0 до 100 видов рыбы за продажу.'))
        self.sell_limit = sell_limit
        global slow, bugged
        slow, bugged = 0.0, False
        self.say = say
        self.unequip_on_spawn = unequip_on_spawn
        self.before_cast = None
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
        self.route_retries = 0
        self.incomplete_sales = 0
        self.after_sell = False
        self.failure = None
        self.sell_pending = sell_on_start
        self.unbarred = None        # cast already logged as lit with no bar

    # The first cast can be part of the same step as a sale.
    @game.action_pace("fishing")
    def cast(self, halt, *, approach=False):
        global peak, dipped
        if self.before_cast is not None and not self.before_cast():
            self.line_out = False
            return not halt()
        done = cast(halt, say=self.say, approach=approach)
        if done == 'full':
            return self.full_bag()
        self.line_out = done is True and nap(0.5, halt)
        if not self.line_out:
            if halt():
                return False
            at_flarg = done != 'blocked' and flarg_prompt_visible()
            if halt():
                return False
            if at_flarg or done == 'missing_panel':
                return self.retry_route('cast_returned_to_flarg' if at_flarg else 'fishing_panel_lost')
            self.failure = tr('Не удалось подтвердить заброс.')
            return False
        self.after_sell = False
        self.incomplete_sales = 0
        self.pending_result = None
        self.cast_at, self.idle, peak, dipped = time.monotonic(), icon_level(), 0, False
        return True

    def retry_route(self, reason):
        """Let the normal spawn and camera checks run again, preserving sales and catches."""
        self.at_spot = self.spawn_ready = self.line_out = False
        self.pending_result = self.cast_at = self.unbarred = None
        self.stage = self.dry = 0
        if self.route_retries >= CAST_ROUTE_RETRIES:
            self.failure = tr('Не удалось вернуться к рыбалке после повторных проходов маршрута.')
            return False
        self.route_retries += 1
        self.say('WARN %s action=retry_route attempt=%d/%d' %
                 (reason, self.route_retries, CAST_ROUTE_RETRIES))
        return True

    def full_bag(self):
        """Schedule a sale when the next cast says the bag is full."""
        self.line_out = self.at_spot = False
        if self.after_sell or self.incomplete_sales >= INCOMPLETE_SALE_LIMIT:
            self.failure = tr('После продажи сумка всё ещё полная.')
        else:
            self.sell_pending = True
            self.say('WARN failsafe msg="inventory full: selling"')
        return True


    def reel_in(self, halt):
        """Press Exit, only if it's showing (the same spot is Fish otherwise)."""
        if window_state() == 'line':
            clicked = cast_click(halt, expected='line')
            # With no panel, the next cast waits through cutscenes before retrying the route.
            if clicked is False or wait_state('fish', SEE_PROMPT_S, halt) not in ('fish', None):
                if not halt():
                    self.failure = tr('Не удалось убрать леску. Персонаж оставлен у воды.')
                return False
        self.line_out = False
        return not halt()

    @game.action_pace("fishing")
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
            if self.spawn_ready and self.unequip_on_spawn:
                # Consume before input: a disconnect can interrupt confirmation
                # after the toggle. Rejoining must never equip the aura again.
                self.unequip_on_spawn = False
                if not unequip_first_aura(halt, self.say):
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
            reached = talked(halt, self.say) if selling else wait_flarg_prompt(halt, self.say)
            if reached:
                break
            if halt():
                return False
            warning = 'flarg_no_dialogue' if selling else 'flarg_no_prompt'
            self.say('WARN %s attempt=%d/%d' % (warning, trip, SHOP_TRIPS))
        else:
            # A missed approach is recoverable: the next step starts at spawn
            # again. Keep the pending sale and catch count until sale succeeds.
            self.at_spot = self.spawn_ready = self.line_out = False
            self.pending_result = self.cast_at = self.unbarred = None
            self.stage = self.dry = 0
            self.say('WARN flarg_unreached action=restart_stage_with_reset selling=%s' % selling)
            return not halt()

        sale_complete = False
        if selling:
            sold, sale_complete = sell(halt, times=self.sell_limit, every=self.sell_limit == 0, say=self.say,
                                       income=self.record if self.track_points else None)
            if self.record and sold:
                self.record("sold", sold)
            if halt():
                return False
            if sale_complete:
                self.say('sell_done sell_alls=%d caught_since=%d' % (sold, self.since_sell))
                self.since_sell = 0
                self.incomplete_sales = 0
            else:
                self.say('WARN sell_incomplete sell_alls=%d caught_since=%d action=continue_to_water' %
                         (sold, self.since_sell))
                self.incomplete_sales += 1
            self.sell_pending = False
            if not close_fishing_shop(halt, self.say):
                if not halt():
                    self.failure = tr('Не удалось закрыть магазин. Персонаж оставлен у Captain Flarg.')
                return False
            self.say("Flarg · магазин закрыт")
            if not close_flarg_dialogue(halt, self.say):
                if not halt():
                    self.failure = tr('Не удалось закрыть диалог. Персонаж оставлен у Captain Flarg.')
                return False

        if not walk(self.spot_route, halt):
            return False
        self.at_spot = True
        self.after_sell = sale_complete
        self.say(tr('Маршрут к воде завершён. Проверяю панель рыбалки.'))
        return self.cast(halt, approach=True)


    def foiled(self, halt, how):
        if self.record:
            self.record("failed")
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
            # A brief Exit prompt can precede another displacement.
            self.route_retries = 0
            self.caught += 1
            self.since_sell += 1
            if self.record:
                self.record("caught")
            self.say('catch n=%d reel_clicks=%d%s' % (
                self.caught, clicks, ' bag=%d/%d' % (self.since_sell, self.sell_every) if self.sell_every else ''))
            if self.sell_every and self.since_sell >= self.sell_every:
                self.sell_pending = True
                self.at_spot = False
                return True
        else:
            if self.record:
                self.record("uncertain")
            if landed == 'unread_result':
                self.say('WARN catch_window_closed result=unreadable reel_clicks=%d' % clicks)
            else:
                self.say('WARN catch_window_unconfirmed reel_clicks=%d' % clicks)
        if self.pause:
            self.say('cast_paused until=scheduled_action')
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
            self.say('WARN no_bite wait_s=%d waiting_for=scheduled_action then=reel_in' % NO_BITE_S)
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
