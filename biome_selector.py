"""Schedule one verified Drive from the configured base biome.

Drive names follow Manas' MMacro Linux selector.py (913d006f, GPL-3.0).
"""
import re
import time

from biome_names import DRIVES, base_biome
from event_actions import message
from event_inventory import click, read, selected_potion, stack, wait
import control_layout
import game
import labels
import ocr
import points


ITEM = "biome selector"
HOUR = 3600


def _source(settings):
    snowy = settings.get("selector_snowy", False)
    if type(snowy) is not bool:
        raise ValueError("selector_snowy")
    return "SNOWY" if snowy else "NORMAL"


def schedule(settings):
    enabled = settings.get("auto_selector", False)
    if type(enabled) is not bool:
        raise ValueError("auto_selector")
    if not enabled:
        return []
    source = _source(settings)
    if settings.get("hold_" + source.lower()):
        raise ValueError(message(f"Для Biome Selector сними защиту {source}.",
                                 f"Remove the {source} hold to use Biome Selector."))
    raw = settings.get("selector_schedule", "")
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 256:
        raise ValueError("Biome Selector · 0=STARFALL;60=RAINY")
    entries = []
    for row in raw.split(";"):
        minute, _, name = row.strip().partition("=")
        name = " ".join(name.upper().split())
        if name == "SANDSTORM":
            name = "SAND STORM"
        if not re.fullmatch(r"[0-9]{1,4}", minute.strip()) or name not in DRIVES:
            raise ValueError("Biome Selector · 0=STARFALL;60=RAINY")
        if name == source:
            raise ValueError(message("В зимнем режиме убери SNOWY из целей Biome Selector.",
                                     "Remove SNOWY from the Biome Selector targets in winter mode."))
        minute = int(minute)
        if minute > 1440 or len(entries) >= 6 or (entries and minute < entries[-1][0] + 60):
            raise ValueError(message("До 6 записей, 0–1440 мин, шаг от 60 мин.",
                                     "Up to 6 entries, 0–1440 min, at least 60 min apart."))
        stop = settings.get("stop_minutes", 0)
        if stop and minute >= stop:
            raise ValueError(message(f"Biome Selector · смена на {minute} мин не успеет до остановки.",
                                     f"Biome Selector · change at {minute} min must precede the stop timer."))
        entries.append((minute, name))
    return entries


def validate(settings):
    schedule(settings)


class _Cooling(Exception):
    """Observed before selecting a Drive. Never raised by the Confirm reader."""
    def __init__(self, server, delay, close):
        self.server = server
        self.delay = delay
        self.close = close


def _cooldown(text):
    # These estimates only delay a visit. Only a fresh READY can permit Use.
    if labels.ready_text(text) or any(token in labels.compact(text) for token in
                                      ("areyousure", "confirm", "cancel", "youhaveselected")):
        return None
    server = re.search(r"\bconnection\s*unstable\b", text)
    personal = re.search(r"\b(?:recharg(?:ing|e)|cool\s*down)\b", text)
    if bool(server) == bool(personal):
        return None
    if labels.blocked(text[:(server or personal).start()] + text[(server or personal).end():]):
        return None
    minutes = 20 if server else 60
    delay = 60
    clock = re.search(r"(?<![\d:])(\d{1,2}):([0-5]\d)(?![\d:])", text)
    percent = re.search(r"\brecharging\W*(100|[0-9]{1,2})\s*%", text)
    if clock:
        delay = min(minutes * 60, max(15, int(clock[1]) * 60 + int(clock[2])))
    elif percent and personal:
        delay = max(60, (100 - int(percent[1])) * 36)
    return bool(server), delay


def _screen(drive, prompt, *, visible_only=False):
    """Cross-check the located labels against a full reading before returning targets."""
    if drive not in DRIVES.values():
        return {}
    left, top, right, bottom = game.client_box((0, 0, 1, 1))
    w, h = right-left, bottom-top
    if w <= 0 or h <= 0:
        return {}
    # Fit the search area to the client height on ultrawide displays. Keep
    # room around the central menu for title animation and error messages.
    half = min(.45, .55 * h / w)
    origin = game.client_box((.5-half, .12, .5+half, .88))
    frame = game.grab(origin)
    if frame is None or not frame.size:
        return True if visible_only else {}
    lines = labels.selector(frame, w, h, "Confirm" if prompt else drive,
                            drive if prompt else None)
    boxes = dict(lines or ())
    if visible_only:
        if labels.TITLE in boxes:
            return True
        words = labels.compact(" ".join(ocr.read_lines(frame)))
        if any(token in words for token in ("recharg", "cooldown", "connectionunstable", "areyousure",
                                               "confirm", "youhaveselected", "isreadytobeused")):
            return True
        if any(labels.compact(name) in words for name in labels.DRIVES):
            return True
        # The query remains in Search after the panel closes. Only a
        # positively identified Items tab can disambiguate this lone title.
        return "biomeselector" in words and not game.items_shown()
    if not boxes or len(boxes) != len(lines) or labels.TITLE not in boxes:
        return {}
    text = " ".join(" ".join(ocr.read_lines(frame)).casefold().split())
    if labels.blocked(text) or any(labels.blocked(name) for name in boxes):
        blocked = None if prompt else _cooldown(text)
        if blocked and "Confirm" not in boxes and labels.compact(labels.TITLE) in labels.compact(text):
            expected = control_layout.bounds("biomeSelectorCloseButton", w, h)
            close = labels.selector_close(frame, boxes[labels.TITLE], expected,
                                          (origin[0] - left, origin[1] - top), boxes.get("Close"))
            if close:
                x, y, r, b = close
                close = (x+left, y+top, r+left, b+top)
            raise _Cooling(*blocked, close)
        return {}
    if prompt:
        if ("Confirm" not in boxes or not labels.confirmation_text(text, drive) or
                any(name in boxes for name in labels.DRIVES if name != drive)):
            return {}
        targets = {"Confirm": boxes["Confirm"]}
    else:
        if (not labels.ready_text(text) or "Confirm" in boxes or
                any(word in labels.compact(text) for word in ("confirm", "cancel", "areyousure", "youhaveselected"))):
            return {}
        targets = {name: box for name, box in lines if name in labels.DRIVES}
        if any(not labels.names_drive(text, name) for name in targets):
            return {}
    result = {}
    for name, (x, y, r, b) in targets.items():
        if not (0 <= x < r <= frame.shape[1] and 0 <= y < b <= frame.shape[0]):
            return {}
        result[name] = (origin[0]+x, origin[1]+y, origin[0]+r, origin[1]+b)
    return result


def _receipt(drive):
    """A missing final card is not evidence that the last Drive was consumed."""
    lines = read(game.client_box((.76, .40, 1, .90)))
    pattern = rf"(?:used|consumed) (?:(?:1x?|x1) )?{re.escape(drive.lower())}[.!]?"
    return any(re.fullmatch(pattern, line) for line in lines)


def _press(drive, prompt, halt, *, last=False):
    key = "Confirm" if prompt else drive
    rows = wait(lambda: _screen(drive, prompt), halt, 6)
    if not rows:
        return False
    for _ in range(3):
        if key in rows or prompt or halt():
            break
        # Scroll only within a currently recognised Drive list.
        visible = sorted(rows.values(), key=lambda box: box[1])
        if not visible:
            return False
        x, y, r, b = visible[len(visible) // 2]
        game.move_to((x+r)//2, (y+b)//2, settle=.12, device_motion=True)
        if halt():
            return False
        game.desktop.scroll(-1)
        game.held(.5)
        rows = _screen(drive, False)
    box = rows.get(key)
    if not box:
        return False

    def aligned():
        # The panel moves with an idle animation. Never reuse stale positions.
        fresh = _screen(drive, prompt).get(key)
        if not fresh:
            return False
        x, y, r, b = fresh
        return (x < (box[0]+box[2])//2 < r and y < (box[1]+box[3])//2 < b
                and not (prompt and last and _receipt(drive)))

    return click(box, halt, aligned)


def _drive_count(drive, halt, report):
    if halt() or not game.open_by_click("inventory", halt) or halt() or not game.select_items(halt):
        return None
    found = game.search_item(drive.lower(), report, halt, game.paced)
    if found is None or halt():
        return None
    count = stack(found, drive)
    if not count or halt() or stack(found, drive) != count:
        return None
    return count


def _close_inventory(halt):
    if not halt() and game.inventory_shown() and not game.close_inventory():
        raise game.DialogError("Biome Selector · " + message("закрой инвентарь", "close inventory"))


def _open(drive, halt, report):
    """Return the verified initial count only if the selector was opened."""
    before = _drive_count(drive, halt, report)
    if not before or halt():
        return None
    slot = game.search_item(ITEM, report, halt, game.paced)
    if slot is None or halt():
        return None
    card = points.box(game.BUILT_IN[f"slot{slot + 1}"])
    if not click(card, halt, lambda: game.find_item(ITEM)[0] == slot):
        return None
    if not wait(lambda: selected_potion(slot, ITEM), halt):
        return None
    use = points.box("inventoryUseButton")
    if not click(game.use_area(use), halt,
                 lambda: points.box("inventoryUseButton") == use and selected_potion(slot, ITEM)):
        return False
    return before


class Selector:
    activity = "selector"
    pace = "controllers"

    def __init__(self, plan, biome_now, source="NORMAL"):
        start = time.monotonic()
        self.pending = [(start + minute * 60, name) for minute, name in plan]
        self.biome_now = biome_now
        self.source = source
        self.available = start
        self.retried = None
        self.dialog = None
        self.clear_frames = 0

    @property
    def next_visit(self):
        return max(self.pending[0][0], self.available) if self.pending else 0

    def _snapshot(self):
        reading = self.biome_now()
        return reading if isinstance(reading, tuple) else (reading, None)

    def _ready(self):
        if self.pending and time.monotonic() >= self.next_visit:
            reading = self._snapshot()
            # Only the literal base label authorizes a spend. Event aliases
            # and unknown names may refer to a different, protected biome.
            if (reading[0] or "").strip().upper() == self.source:
                return reading

    def due(self):
        return self.dialog is None and self._ready() is not None

    def _defer(self, drive, notice, halt, report):
        # Require an independent reading. The slower estimate wins, but
        # neither estimate ever authorizes a Drive or a confirmation.
        if halt():
            return
        game.held(.2)
        try:
            _screen(drive, False)
        except _Cooling as again:
            if again.server == notice.server:
                delay = max(notice.delay, again.delay)
                self.available = time.monotonic() + delay
                reason = "CONNECTION UNSTABLE" if again.server else "RECHARGING"
                report(f"Biome Selector · {reason} · " + message(
                    f"проверю через {delay} с", f"checking again in {delay} s"))
                self.dialog = drive
                self.clear_frames = 0
                if again.close and not halt():
                    x, y, r, b = again.close

                    def aligned():
                        try:
                            _screen(drive, False)
                        except _Cooling as fresh:
                            if not fresh.close or fresh.server != notice.server:
                                return False
                            l, t, right, bottom = fresh.close
                            return l == x and right == r and max(abs(t-y), abs(b-bottom)) <= (b-y) // 10
                        return False

                    # Keep the pointer off the middle of the X.
                    if click((x, y + (b-y)*2//3, x + (r-x)//3, b), halt, aligned):
                        game.held(.5)
                        return
                if not halt():
                    report("Biome Selector · " + message(
                        "не вижу крестик. Закрой окно селектора и открой Items. До этого ввод на паузе.",
                        "close button unclear. Close the selector and open Items to resume input."))
                return
        raise game.DialogError("Biome Selector · " + message(
            "состояние перезарядки изменилось, проверь окно", "cooldown changed, inspect the dialogue"))

    def check_dialog(self, halt):
        """Keep other routes out until the cooldown panel has disappeared."""
        if not self.dialog or halt():
            return
        if (_screen(self.dialog, False, visible_only=True) or halt() or
                not (game.items_shown() or points.centre("mainInterfaceInventory"))):
            self.clear_frames = 0
            return
        self.clear_frames += 1
        if self.clear_frames >= 2:
            _close_inventory(halt)
            self.dialog = None

    def visit(self, halt, report):
        if halt() or self.dialog:
            return
        initial = self._ready()
        if initial is None:
            return
        # Skip stale entries on a late return. Never replay a possibly spent Drive.
        while len(self.pending) > 1 and self.pending[1][0] <= time.monotonic():
            self.pending.pop(0)
        row = self.pending[0]
        _, target = row
        drive = DRIVES[target]

        def interrupted():
            # The revision also catches a change away and back in one log poll.
            return halt() or self._snapshot() != initial

        before = _open(drive, interrupted, report)
        if not before:
            if halt():
                return
            _close_inventory(halt)
            if before is None and self.retried != row and time.monotonic() < row[0] + 60:
                self.retried = row
                # Allow one recheck for a missing item during the first
                # minute of the slot. An explicit cooldown is handled
                # separately, even on a late return.
                self.available = min(time.monotonic() + 60,
                                     self.pending[1][0] if len(self.pending) > 1 else float("inf"))
                report(f"Biome Selector · {drive} · " + message(
                    "проверю инвентарь ещё раз", "will recheck inventory once"))
                return False
            self.pending.pop(0)
            report("Biome Selector · " + drive + message(" или селектор не подтверждены", " or selector unverified"))
            return False
        try:
            selected = not interrupted() and _press(drive, False, interrupted)
        except _Cooling as notice:
            self._defer(drive, notice, halt, report)
            return False
        # From this point a Confirm might be sent. Retire the entry before
        # touching it, including on lost focus, Stop and ambiguous receipts.
        self.pending.pop(0)
        if (not selected or interrupted() or not _press(drive, True, interrupted, last=before == 1)):
            if not halt():
                raise game.DialogError("Biome Selector · " + drive + message(
                    " не подтверждён, проверь окно", " not confirmed, inspect the dialogue"))
            return
        # Opening the inventory can fail without ever sending a request.
        # Only a Confirm click starts the cooldown for the next entry.
        self.available = time.monotonic() + HOUR
        # A toast can expire while the player log catches up. Larger stacks
        # can be counted after the biome changes and the selector disappears.
        spent = before == 1 and wait(lambda: _receipt(drive), halt, 6)
        if halt():
            return
        changed = game.await_biome_change(self.source, lambda: base_biome(self._snapshot()[0] or ""), halt, 22)
        if halt():
            return
        # GLITCHED can replace any biome change. Only STARFALL can roll
        # SINGULARITY. Neither result on its own proves a Drive was spent.
        if changed not in (target, "GLITCHED") and not (target == "STARFALL" and changed == "SINGULARITY"):
            raise game.DialogError("Biome Selector · " + target + message(
                " не подтверждён в журнале", " not confirmed in log"))
        try:
            if before > 1:
                spent = _drive_count(drive, halt, report) == before - 1
        finally:
            _close_inventory(halt)
        if halt():
            return
        if not spent:
            raise game.DialogError(f"Biome Selector · {target} · " + message(
                f"расход 1 × {drive} не подтверждён. Повтора не будет.",
                f"could not verify use of 1 × {drive}. No retry."))
        report(f"Biome Selector · {drive} ×{before} → ×{before - 1} · {changed}")


def make_visits(settings, biome_now, vip):
    plan = schedule(settings)
    return [Selector(plan, biome_now, _source(settings))] if plan else []
