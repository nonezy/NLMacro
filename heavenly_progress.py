"""Watch in-game auto-craft receipts while Stella's counter is off screen."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import re
from threading import Event
import time

import cv2

from event_actions import HEAVENLY_BATCH, RECIPES, message
import game
import ocr


CRAFT_WINDOW = 8
_CRAFT_TITLE = game.fold("Auto Crafted")
_CRAFT_BODY = game.fold("Your Heavenly Potion was automatically crafted")
_ADD_TITLE = game.fold("Potion Auto Added")
_HEAVENLY = game.fold("Heavenly Potion")
_HEAVENLY_TARGET = game.fold("automatically added to Heavenly Potion")
_LUCKY = game.fold("Lucky Potion")
_HEADINGS = re.compile(f"({_CRAFT_TITLE}|{_ADD_TITLE})")
_OTHER_RECIPES = tuple(recipe for recipe in RECIPES if recipe != "Heavenly Potion")
_OTHER_CRAFTS = tuple(game.fold(f"Your {item} was automatically crafted") for item in _OTHER_RECIPES)
_OTHER_ADDITIONS = tuple(game.fold(f"automatically added to {item}") for item in _OTHER_RECIPES)
_AURA_INGREDIENTS = tuple(map(game.fold, ("Celestial", "Exotic", "Powered", "Quartz")))


def _crafted(lines):
    """Require the full English receipt. A tier, amount or another recipe invalidates it."""
    for i, line in enumerate(lines):
        if not re.fullmatch(r"[a-zA-Z\s]+", line) or game.fold(line) != _CRAFT_TITLE:
            continue
        # OCR can put the complete body on one line or split it over two.
        for body in (lines[i+1:i+2], lines[i+1:i+3]):
            text = "".join(body).strip()
            if re.fullmatch(r"[a-zA-Z\s]+[.!]?", text) and game.fold(text.rstrip("!.")) == _CRAFT_BODY:
                return True
    return False


def _receipt_visible(lines):
    # Do not let an incomplete pre-purchase toast become proof when OCR improves.
    return any(game.fold(line) == _CRAFT_TITLE or game.fold("Your Heavenly Potion") in game.fold(line)
               for line in lines)


def _additions(lines):
    """Count only Lucky additions to Heavenly. A completed recipe always cancels."""
    found = Counter()
    for i, line in enumerate(lines):
        title = game.fold(line)
        if title not in (_ADD_TITLE, _CRAFT_TITLE):
            continue
        # The English toast has a heading and two short lines. OCR can join them.
        body = re.sub(r"\s+", "", "".join(lines[i+1:i+3])).lower()
        if _HEAVENLY not in game.fold(body):
            continue
        if title == _CRAFT_TITLE:
            return Counter({HEAVENLY_BATCH: 1})
        if _LUCKY in game.fold(body):
            amount = re.search(r"your([1-9]\d{0,2})lucky", body, re.ASCII)
            # An unreadable quantity could have filled the outstanding requirement.
            found[int(amount[1]) if amount else HEAVENLY_BATCH] += 1
    return found


def checked_additions(lines):
    """Block a possible reset or a receipt whose target or amount was lost to OCR."""
    changes = _additions(lines)
    # Keep raw digits for _additions. In this second pass only look at the
    # surrounding text, independent of how OCR split the headings and bodies.
    text = game.fold("".join(lines))
    sections = _HEADINGS.split(text)
    # The first exposed lines may belong to a toast whose heading has
    # already scrolled away. A shop label alone is not a receipt.
    prefix = sections[0]
    unclear = (game.fold("Your Heavenly Potion") in text
               or game.fold("Heavenly Potion was automatically") in text
               or _HEAVENLY_TARGET in prefix
               or (re.search(r"your[a-z0-9]{0,3}" + _LUCKY, prefix)
                   and not any(target in prefix for target in _OTHER_ADDITIONS)))
    expected = 0
    for title, body in zip(sections[1::2], sections[2::2]):
        if title == _CRAFT_TITLE:
            # A recognisable Fortune I receipt does not reset Heavenly.
            if not body.startswith(_OTHER_CRAFTS):
                unclear = True
        elif not any(target in body for target in _OTHER_ADDITIONS):
            if _HEAVENLY_TARGET not in body:
                unclear = True
            elif _LUCKY in body:
                expected += 1
            elif not any(aura in body for aura in _AURA_INGREDIENTS):
                unclear = True
    if unclear or expected > changes.total():
        raise game.DialogError(message(
            "Стелла · рецепт мог обновиться или уведомление неполное. Покупка отменена.",
            "Stella · recipe may have reset or notification is incomplete. Purchase cancelled."))
    return changes


def require_shortfall(missing):
    if missing <= 0:
        raise game.DialogError(message(
            "Стелла · игра могла заполнить рецепт Heavenly Potion. Покупка отменена.",
            "Stella · the game may have filled the Heavenly Potion recipe. Purchase cancelled."))


def _watch(window, box, missing, finish, cancel):
    # Independent read-only display. OCR must never delay a route's key releases.
    previous = Counter()
    with closing(game.create_desktop()) as source:
        while not cancel.is_set():
            last = finish.is_set()
            if source.require_foreground() != window:
                raise game.NotFocused(message("Окно игры изменилось.", "Game window changed."))
            image = source.grab(box)
            if image is None or not image.size:
                raise game.DialogError(message(
                    "Стелла · не удалось получить кадр с уведомлениями. Покупка отменена.",
                    "Stella · notification capture failed. Purchase cancelled."))
            lines = ocr.read_lines(image)
            current = checked_additions(lines)
            # The same notification can remain on screen for several frames.
            missing -= sum((current - previous).elements())
            require_shortfall(missing)
            if last:
                return _receipt_visible(lines)
            previous = current
            finish.wait(.6)


def _observe_craft(window, box, stale, deadline, cancel):
    """Read independently of the two FP counters so even an early toast is visible."""
    hits = clear = 0
    with closing(game.create_desktop()) as source:
        while not cancel.is_set() and time.monotonic() < deadline:
            if source.require_foreground() != window:
                raise game.NotFocused(message("Окно игры изменилось.", "Game window changed."))
            lines = ocr.read_lines(source.grab(box))
            if cancel.is_set() or time.monotonic() >= deadline:
                return False
            if stale:
                clear = 0 if _receipt_visible(lines) else clear + 1
                stale = clear < 2
            else:
                hits = hits + 1 if _crafted(lines) else 0
                if hits == 2:
                    return True
            cancel.wait(.25)
    return False


class _Progress:
    def __init__(self, worker, missing):
        self.worker = worker
        self.window = game.desktop.require_foreground()
        self.box = game.client_box((.79, .40, 1, .90))
        self.finish, self.cancel = Event(), Event()
        self.before = worker.submit(_watch, self.window, self.box, missing, self.finish, self.cancel)

    def check_route(self):
        """Forward a completed observer's error without waiting during movement."""
        if self.before.done():
            self.before.result()

    def __call__(self):
        """Join the final check before the irreversible click."""
        self.finish.set()
        self.stale = self.before.result()

    def after_click(self):
        # Reuse the warmed-up OCR thread. No click, retry or game input here.
        self.after = self.worker.submit(_observe_craft, self.window, self.box, self.stale,
                                        time.monotonic() + CRAFT_WINDOW, self.cancel)

    def crafted(self, halt):
        while not halt() and not self.after.done():
            self.cancel.wait(.05)
        try:
            return not halt() and self.after.result()
        except game.NotFocused:
            # Let the runner stop before it can touch another game window.
            raise
        except (OSError, ValueError, RuntimeError, cv2.error):
            # A failed optional receipt read cannot undo a verified debit.
            return False


@contextmanager
def watch_progress(missing):
    """Cancel any pending receipt observation on stop or error."""
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="Heavenly") as worker:
        progress = _Progress(worker, missing)
        try:
            yield progress
        finally:
            progress.cancel.set()
            progress.finish.set()
