"""Inspect full client screenshots offline. Never print account details or OCR text.

Provide PNG or JPEG files cropped to the game client. Use --expect to require
one or more confirmed UI states in each screenshot. This does not start the
application, send input or query the current desktop.
"""

import argparse
from contextlib import ExitStack
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import event_inventory
import fishing
import game
import heavenly_fish
import legacy_layout
from linux_desktop import Window
import points


STATES = ("play", "collection", "choice", "sale", "buy", "purchase", "lucky", "selected",
          "order", "merchant", "mari", "jester")


def forbidden(*args, **kwargs):
    raise AssertionError("Unexpected input or legacy lookup in offline mode")


def inspect(frame):
    h, w = frame.shape[:2]
    win = Window("sample", 100-w, -16, w, h, "nightcap")

    def crop(rect):
        x, y, r, b = rect
        if not (x < r and y < b and win.contains(x, y) and win.contains(r-1, b-1)):
            raise AssertionError("Outside the client")
        return frame[y-win.y:b-win.y, x-win.x:r-win.x]

    screen = SimpleNamespace(grab=crop, foreground=lambda: win, point_on_screen=win.contains)
    states = set()
    with ExitStack() as stack:
        for name, value in (("desktop", screen), ("roblox_window", lambda: win),
                            ("take_foreground", lambda: win), ("grab", crop)):
            stack.enter_context(patch.object(game, name, value))
        for name in ("click", "glide", "move_to", "button", "down", "tap", "up", "type_term"):
            stack.enter_context(patch.object(game, name, forbidden))
        stack.enter_context(patch.object(points, "_seen", {}))
        stack.enter_context(patch.object(legacy_layout, "bounds", forbidden))
        if points.box("loadingPlayButton"):
            states.add("play")
        if game.collection_open() and points.box("collectionLeftExitButton"):
            states.add("collection")
        if points.box("dialogueChoice[1 of 1]"):
            states.add("choice")
        if all(fishing.sell_confirmation() or (False,)):
            states.add("sale")
        page = points.buy_page()
        if page and page.box(fishing.BUY_GRID) and page.box(fishing.SLOT):
            states.add("buy")
            if page.box(fishing.PURCHASE):
                states.add("purchase")
            if heavenly_fish._offer(page):
                states.add("lucky")
                if heavenly_fish._selected(page):
                    states.add("selected")
        if heavenly_fish._quote():
            states.add("order")
        view = points.merchant_panel()
        if view and event_inventory.shop_open(view):
            who = event_inventory.merchant_name(view)
            if who in ("Mari", "Jester"):
                states.update(("merchant", who.lower()))
    return states


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", type=Path, nargs="+")
    parser.add_argument("--expect", choices=STATES + ("none",), action="append", default=[])
    args = parser.parse_args()
    if "none" in args.expect and set(args.expect) != {"none"}:
        parser.error("--expect none cannot be combined with a visible control")
    cv2.setNumThreads(1)
    errors = 0
    for index, file in enumerate(args.images, start=1):
        try:
            rgb = cv2.imdecode(np.frombuffer(file.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        except (OSError, cv2.error):
            rgb = None
        if rgb is None:
            print(f"Image {index} is unreadable", file=sys.stderr)
            errors += 1
            continue
        result = inspect(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB))
        print(index, f"{rgb.shape[1]}x{rgb.shape[0]}", ", ".join(sorted(result)) or "none")
        if args.expect and not set(args.expect).issubset(result or {"none"}):
            errors += 1
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
