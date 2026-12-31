"""Replay private client captures offline. Print counts, never filenames or OCR output.

Run with python -B -m tests.replay_vision --stages PATH. Add --reference
only for the original PC set of 987 captures. The window is deliberately
positioned left of the primary monitor. All control I/O is disconnected.
"""

import argparse
from collections import Counter
from contextlib import ExitStack
import csv
import gzip
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fishing
import game
import legacy_layout
from linux_desktop import Window
import panel_anchors
import panel_titles
import points
import stella_portal


def forbidden(*args, **kwargs):
    raise AssertionError("Unexpected input during replay")


def check(frame, totals):
    h, w = frame.shape[:2]
    window = Window("sample", 115-w, 102, w, h, "nightcap")

    def crop(region):
        x, y, r, b = region
        if not (window.x <= x < r <= window.x+w and window.y <= y < b <= window.y+h):
            raise AssertionError(f"Outside the {w}x{h} client: {region!r}")
        return frame[y-window.y:b-window.y, x-window.x:r-window.x]

    screen = SimpleNamespace(grab=crop, foreground=lambda: window, point_on_screen=window.contains)
    with (patch.object(game, "desktop", screen),
          patch.object(game, "roblox_window", return_value=window),
          patch.object(game, "take_foreground", return_value=window),
          patch.object(game, "grab", crop), patch.object(points, "_seen", {})):
        totals["frames"] += 1
        # A fade alone is not evidence of entering Stella's Sanctuary.
        portal = stella_portal._observe(window)
        if portal in ("entrance", "exit", "title"):
            totals["stella_" + portal] += 1
        if game.collection_open():
            totals["collection"] += 1
        for label, key in (("play", "loadingPlayButton"), ("choice", "dialogueChoice[1 of 1]"),
                           ("merchant", "merchantShopProductListRoot"), ("sale", fishing.SELL_YES),
                           ("offers", fishing.BUY_GRID)):
            if points.box(key) is not None:
                totals[label] += 1
        if panel_anchors.open_chat(frame[:100, :300]):
            totals["chat_open"] += 1
        if points.order_form() is not None:
            totals["purchase_candidate"] += 1
        titles = panel_titles.detect(frame)
        title = game.storage_title()
        if game.inventory_open(frame) != (title == "Inventory"):
            raise AssertionError("The full frame and its header disagree")
        state = game.daily_state()
        if state is not None:
            totals["reward_" + state] += 1
            if game.unobstructed(window, lambda: False):
                raise AssertionError("An overlay authorized an input")
            if fishing.enter_sell_tab(lambda: False, forbidden):
                raise AssertionError("Opened the shop through an overlay")
        if "Daily Rewards" in titles and state is None:
            raise AssertionError("Missed a visible reward")
        if title == "Inventory":
            totals["inventory"] += 1
            totals["items"] += game.items_shown()
            lit = game.use_lit()
            totals["use_lit"] += lit
            if lit:
                # One of the two known controllers, never both.
                read = [game.find_item(term)[0] for term in (game.SC, game.BR)]
                totals["one_controller"] += read.count(0) == 1 and read.count(None) == 1
            else:
                totals["warp_first"] += game.find_item("warp potion")[0] == 0
                totals["godly_second"] += game.find_item("godly potion")[0] == 1
        elif title == "Aura Storage":
            totals["aura"] += 1
            totals["aura_layout"] += bool(fishing.aura_storage_layout())
            if game.inventory_open(frame):
                raise AssertionError("Inventory actions allowed in Aura Storage")
        if (w, h) in ((3440, 1440), (3424, 1424)):
            measurement, _, _ = fishing.read_bite()
            if measurement is not None:
                totals["marker"] += 1
                totals["marker_with_outline"] += bool(fishing.catch_bar_up())
                totals["empty_rail"] += bool(fishing.catch_bar_up(new=True))


def frames(stages, index):
    """Re-run a fixed sample even as the directory gains more sessions."""
    manifest = None
    if index is not None:
        with gzip.open(index, "rt", encoding="utf-8-sig") as file:
            manifest = {(row["session"], row["frame"]): row["sha256"]
                        for row in csv.DictReader(file, delimiter="\t")
                        if row["group"] == "beta-stages"}
        if not manifest:
            raise ValueError("No matching frames in the supplied index")
    for path in sorted(stages.glob("*/*.jpg")):
        key = (path.parent.name, path.stem)
        if manifest is not None and key not in manifest:
            continue
        data = path.read_bytes()
        if manifest is not None and hashlib.sha256(data).hexdigest() != manifest.pop(key):
            raise ValueError("A capture no longer matches the index")
        bgr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("Unreadable capture")
        yield cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    if manifest:
        raise ValueError(f"{len(manifest)} indexed captures are missing")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stages", required=True, type=Path)
    parser.add_argument("--index", type=Path, help="Local pc.tsv.gz with SHA-256 values")
    parser.add_argument("--reference", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    totals = Counter()
    with ExitStack() as stack:
        stack.enter_context(patch.object(game, "desktop", object()))
        for name in ("click", "glide", "move_to", "button", "down", "tap", "up", "type_term"):
            stack.enter_context(patch.object(game, name, forbidden))
        stack.enter_context(patch.object(game, "load_points", return_value={}))
        stack.enter_context(patch.object(game.calibration, "point", return_value=None))
        stack.enter_context(patch.object(fishing, "click_with_hover", forbidden))
        stack.enter_context(patch.object(fishing, "bugged", False))
        if args.reference:
            stack.enter_context(patch.object(legacy_layout, "bounds", side_effect=AssertionError(
                "The reference replay must run without the compatibility table")))
        for rgb in frames(args.stages, args.index):
            check(rgb, totals)
    if not totals:
        parser.error("No captures found")
    print(dict(sorted(totals.items())))
    if args.reference:
        expected = Counter(frames=987, chat_open=143, collection=3, inventory=52, items=52, use_lit=48, one_controller=48,
                           warp_first=4, godly_second=4, aura=31, aura_layout=31,
                           reward_claim=2, reward_covered=1, reward_unreadable=1,
                           # 59 bite events plus two biome snapshots during active reels.
                           marker=61, marker_with_outline=61, empty_rail=59)
        if totals != expected:
            raise AssertionError(f"Missing {expected-totals!r}, extra {totals-expected!r}")


if __name__ == "__main__":
    main()
