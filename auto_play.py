"""Click Play only inside the confirmed Sol's RNG title screen."""
import time

import calibration
import game
import points
from localization import tr


def require_on_screen(point):
    if not game.desktop.point_on_screen(*point):
        raise game.NotFocused(tr(
            "Кнопка Play за пределами экрана. Перемести или уменьши окно игры и запусти макрос снова."))


def locate(window, *, hover=None):
    """Verify the current menu from a fresh client capture on every pass."""
    if game.desktop.foreground() != window:
        return None
    box = points.rule_box("loadingPlayButton")
    if not box or game.desktop.foreground() != window:
        return None
    left, top, right, bottom = box
    if not (window.contains(left, top) and window.contains(right - 1, bottom - 1)):
        return None
    # Hover on the left padding so the pointer stays clear of the blue word.
    point = calibration.point("play", box) or (left + (right - left) // 5, (top + bottom) // 2)
    if not (left <= point[0] < right and top <= point[1] < bottom):
        return None
    if hover is not None and point != hover:
        # Hover grows Play by 5% around its centre. At the left padding
        # that shifts our target left by about 1.5% of the width. Keep
        # the original pointer only within that small, reverified area.
        width, height = right - left, bottom - top
        if not (0 <= hover[0] - point[0] <= .02 * width
                and abs(hover[1] - point[1]) <= max(1, .025 * height)
                and left + .18 * width <= hover[0] <= left + .24 * width
                and top + .4 * height <= hover[1] <= top + .6 * height):
            return None
        point = hover
    require_on_screen(point)
    return point


class PlayButton:
    """Keep waiting for gameplay after one click. A second click needs a fresh verified join."""
    def __init__(self, source, target, report):
        self.sources = source if isinstance(source, tuple) else (source,)
        self.target = target
        self.report = report
        self.job = None
        self.pressed = None
        self.next_check = 0.

    def check(self, stop, log, session):
        if not (session.menu and session.accepted and session.job and not session.ready):
            return
        identity = log.identity
        key = identity, session.generation, session.job
        if self.pressed == key or time.monotonic() < self.next_check:
            return
        self.next_check = time.monotonic() + 1

        def current():
            path = log.path
            if (not path or path.parent not in self.sources or path.is_symlink() or log.identity != identity
                    or stop.is_set() or log.session != session):
                return False
            try:
                st = path.stat()
            except OSError:
                return False
            return (identity == (st.st_dev, st.st_ino) and 0 <= time.time() - st.st_mtime <= 90)

        if not current():
            return
        d = game.desktop
        window = d.foreground()
        if not window or (window.address, window.client) != (self.target.address, self.target.client):
            return
        point = locate(window)
        if not point or not current() or d.foreground() != window:
            return
        try:
            d.arm(window)
            if not current() or d.foreground() != window:
                return
            require_on_screen(point)
            d.move_for_click(*point)
            if (stop.wait(.18) or not current() or d.foreground() != window or locate(window, hover=point) != point
                    or not current() or d.foreground() != window):
                return
            if d.click_at(*point):
                self.pressed = key
                self.report(tr("Нажал Play в Sol’s RNG. Жду подтверждения входа."))
        finally:
            d.close()
