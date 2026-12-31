"""Observe the entrance to Stella's Sanctuary while all movement keys are up."""
import time

import cv2
import numpy as np

from event_actions import message
import fishing
import game
import ocr


def view(frame):
    """Classify a 2:1 crop centred horizontally, from 16% to 78% of client height."""
    if frame is None or frame.ndim != 3 or frame.shape[2] != 3 or frame.shape[0] < 80:
        return None
    h, w = frame.shape[:2]
    if abs(w - 2*h) > 4:
        return None
    r, g, b = cv2.resize(frame, (160, 80), interpolation=cv2.INTER_AREA).astype(np.int16).transpose(2, 0, 1)
    if (np.maximum(np.maximum(r, g), b) < 19).mean() > .94:
        return "fade"

    # The overhead label is revealed letter by letter. A partial title
    # never proves arrival, even when both ends of the portal look blue.
    name = frame[:round(.08*h), round(.28*w):round(.72*w)]
    red, green, blue = name.astype(np.int16).transpose(2, 0, 1)
    gold = (red > 115) & (green > 88) & (red > blue + 48) & (green > blue + 32)
    if .07 < gold.mean() < .4 and game.fold(ocr.read_word(name)) == game.fold("Stella's Sanctuary"):
        return "title"

    cyan = (b > 177) & (g > 95) & (b-r > 65)
    white = (r > 174) & (g > 203) & (b > 219)
    glow = white | cyan
    # Snow at the pier also borders blue sky and a bronze wall. There
    # the white region is the floor, below the centre of the portal.
    if white[:42].mean() < white[54:].mean() + .08:
        return None
    # Outside the arch, the bright core is framed by tall bronze uprights.
    # Inside, cool light spreads to the sides and the uprights are gone.
    bronze = (r > g+8) & (g > b+4) & (r > 36) & (r < 230)
    uprights = bronze[:56].mean(axis=0) > .55
    if (.025 < cyan.mean() < .30 and .095 < white.mean() < .43
            and .20 < glow.mean() < .46 and glow[12:59, 62:102].mean() > .62
            and (uprights[:41].sum() >= 7 or uprights[-41:].sum() >= 7)):
        return "entrance"
    if (bronze.mean() < .025 and .20 < cyan.mean() < .75 and .04 < white.mean() < .52
            and .29 < glow.mean() < .90 and glow[12:59, 62:102].mean() > .52
            and max(glow[15:56, :32].mean(), glow[15:56, -28:].mean()) > .55):
        return "exit"
    return None


def _observe(window):
    x, y, w, h = game.client_rect(window)
    half = round(.62*h)
    if half < 80 or w < h:
        return None
    radius = min(half, w//2)
    left, top = x + w//2 - radius, y + round(.16*h)
    frame = game.grab((left, top, left + 2*radius, top + half))
    if frame is None or frame.shape != (half, 2*radius, 3):
        return None
    if radius < half:
        # Keep the title and glow centred in narrow windows.
        border = half - radius
        frame = np.pad(frame, ((0, 0), (border, border), (0, 0)))
    return view(frame)


def cross(window, vip, halt, report):
    """Return None only after a full wait with no portal signal. False forbids a retry."""
    def active():
        return not halt() and game.take_foreground() == window and not halt()

    can_step = True
    faded = seen_entrance = seen_portal_signal = False
    inside = outside = 0
    start = time.monotonic()
    while time.monotonic() - start < 5:
        if not active():
            return False
        state = _observe(window)
        elapsed = time.monotonic() - start
        if not active():
            return False
        if state is not None:
            seen_portal_signal = True
        if elapsed >= 5:
            break
        if state == "entrance" and not faded:
            seen_entrance = True
        if state == "fade":
            faded = True
        # A fade alone could also be a respawn. If the entrance or fade
        # went unseen, require the sanctuary title on two separate frames.
        arrived = state == "title" or (seen_entrance and faded and state == "exit")
        inside = inside + 1 if arrived else 0
        if inside >= 2 and elapsed >= 1:
            return True
        outside = outside + 1 if state == "entrance" else 0
        if state in ("fade", "title", "exit"):
            can_step = False  # Never backtrack after a possible arrival.
        if can_step and elapsed >= 2 and outside >= 3:
            report(message("Стелла · стою у входа. Делаю один короткий шаг в портал.",
                           "Stella · still at the entrance. Taking one short step into the portal."))
            if not active() or _observe(window) != "entrance" or not active():
                return False
            step = .40 if vip else .50
            if not fishing.walk([(0., "down", "s"), (step, "up", "s")], halt):
                return False
            can_step = False
            start = time.monotonic()
        if not fishing.wait_seconds(.09, halt):
            return False
    if active():
        if seen_portal_signal:
            report(message("Стелла · переход через портал не подтверждён. Останавливаюсь.",
                           "Stella · portal transition unconfirmed. Stopping here."))
        else:
            report(message("Стелла · не вижу голубой портал. Проверь, дошёл ли персонаж до входа и открыт ли портал на этом аккаунте.",
                           "Stella · no blue portal detected. Check that you reached the entrance and unlocked the portal on this account."))
            return None
    return False
