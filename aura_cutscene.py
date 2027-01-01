"""Pause on Sol's RNG opening animations. Never press Skip, Equip or a warning."""
import time

import numpy as np

import game
from localization import tr


MAX_WAIT = 45
POLL = .12
STABLE = .36


def sidebar(strip):
    """Check horizontal strokes and the two upright edges of the icon column."""
    ink = strip.min(axis=2).astype(np.int16)
    d = max(2, round(len(ink) / 144))
    ridges = (ink[d:-d] >= 135) & (ink[d:-d] > np.maximum(ink[:-2*d], ink[2*d:]) + 48)
    if np.count_nonzero(ridges.mean(axis=1) > .19) < 5:
        return False
    upright = (ink[:, d:-d] >= 135) & (ink[:, d:-d] > np.maximum(ink[:, :-2*d], ink[:, 2*d:]) + 48)
    columns = np.flatnonzero(upright.mean(axis=0) > .14)
    return bool(columns.size >= 2 and np.ptp(columns) >= .35 * strip.shape[1])


def opening(band):
    """A central flare against either the usual dim surround or bright shards."""
    h, w = band.shape[:2]
    light = band.max(axis=2)
    side = np.hstack((light[:, :w//8], light[:, -w//8:]))
    r = max(1, round(.30 * h))
    core = light[h//2-r:h//2+r, w//2-r:w//2+r]
    if (side > 95).mean() > .03 or side.mean() > 56:
        return bool((core > 190).mean() > .85 and core.mean() - side.mean() >= 88)
    return bool((core > 125).mean() > .70 or (light < 18).mean() > .98)


class Guard:
    """Synchronous, bound to the armed client. A scene invalidates pending input."""
    def __init__(self, window, report):
        self.window = window
        self.report = report
        self.deadline = None

    def _focus(self):
        if game.take_foreground() != self.window:
            raise game.NotFocused(tr("Игровое окно потеряло фокус"))

    def _sidebar(self):
        self._focus()
        x, y, w, h = game.client_rect(self.window)
        return sidebar(game.grab((x, y+round(.32*h), x+round(.052*w), y+round(.68*h))))

    def blocked(self):
        if self.deadline is not None:
            return True
        if self._sidebar():
            return False
        x, y, w, h = game.client_rect(self.window)
        band = game.grab((x, y+h//2-h//31, x+w, y+h//2+h//31))
        if not opening(band):
            return False
        # Xwayland can deliver a partly drawn icon column for a single
        # capture. A bright avatar against LOST FOREST then looks like a
        # flare. Check the controls again before cancelling movement.
        if self._sidebar():
            return False
        self._focus()
        self.deadline = time.monotonic() + MAX_WAIT
        return True

    def wait(self, halt):
        if halt():
            return False
        if not self.blocked():
            return not halt()
        self.report(tr("Катсцена · жду возвращения интерфейса."))
        since = None
        while not halt():
            if time.monotonic() >= self.deadline:
                raise RuntimeError(tr("После катсцены интерфейс не вернулся. Ввод остановлен."))
            # A white flash can outlast the opening star by several seconds.
            # Require actual controls. Camera alignment may be in Collection.
            clear = self._sidebar() or game.collection_open() is True
            if not clear:
                since = None
            elif since is None:
                since = time.monotonic()
            elif time.monotonic() - since >= STABLE:
                self._focus()
                if halt():
                    return False
                self.deadline = None
                self.report(tr("Катсцена · интерфейс вернулся. Проверяю действие заново."))
                return True
            time.sleep(POLL)
        return False
