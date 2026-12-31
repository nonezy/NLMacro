"""Offline replay of inventory signals, independent of screen and input modules.

Run python -B -m tests.replay_inventory_signals --stages DIR --atlas FILE
Use --reference for the original manually reviewed 52 Inventory images only.
"""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import re

import cv2
import numpy as np

from inventory_signals import has_box, items_tab, use_lit
import panel_titles
from storage_layout import bounds


def atlas_checks(path):
    data = re.search(r'<script id="data" type="application/json">(.*?)</script>',
                     path.read_text(encoding="utf-8"), flags=re.S)
    media = json.loads(data.group(1))["media"]

    def decode(key):
        raw = base64.b64decode(media[key]["photo"].split(",", 1)[1])
        return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]

    failures = 0
    for name, box, expected in (
        ("Items", (108, 282, 211, 314), True),
        ("ItemsAction", (158, 58, 263, 89), True),
        ("WideItems", (145, 327, 250, 358), True),
        ("UpperInventory", (0, 300, 101, 332), False),  # left brackets cropped out
        ("WideItems", (34, 327, 139, 358), False),  # amount
    ):
        x, y, r, b = box
        button = decode(name)[y:b, x:r]
        failures += (items_tab(button), use_lit(button)) != (expected, expected)

    for name, x, y, pitch, expected in (
        ("UpperInventory", 211, 217, 101, (True,) * 6),
        ("Items", 314, 204, 95, (True, False)),
        ("WideItems", 358, 245, 98, (True, False)),
    ):
        image = decode(name)
        for i, present in enumerate(expected):
            failures += has_box((x + i*pitch, y), image, pitch) != present
    print("Atlas failures", failures)
    return failures


def stage_checks(root, reference):
    totals = Counter()
    seen = []
    for path in sorted(root.glob("*/*.jpg")):
        frame = cv2.imread(str(path))
        if frame is None:
            continue
        rgb = frame[:, :, ::-1]
        h, w = rgb.shape[:2]
        box = bounds("inventoryUseButton", w, h)
        if box is None:
            continue
        x, y, r, b = box
        crop = rgb[y:b, x:r]
        totals["supported"] += 1
        if not panel_titles.detect(rgb, only="Inventory"):
            totals["use_without_title"] += items_tab(crop)
            continue

        def centre(index):
            l, t, right, bottom = bounds(f"inventoryInvItem[1,{index}]", w, h)
            return (l + right) // 2, (t + bottom) // 2

        a, b = centre(1), centre(2)
        pitch = b[0] - a[0]
        x, y, r, bottom = bounds("inventoryUseAmount", w, h)
        result = (items_tab(crop), use_lit(crop), has_box(a, rgb, pitch),
                  has_box(b, rgb, pitch), items_tab(rgb[y:bottom, x:r]))
        seen.append(result)
        totals["inventory"] += 1
        for key, value in zip(("items", "lit", "first", "second", "amount_as_use"), result):
            totals[key] += value
    print(json.dumps(totals, sort_keys=True))
    if not totals["supported"]:
        raise ValueError("No readable frames of supported size")
    if not reference:
        return 0
    # In the original set, these four unfiltered grids had two potions and
    # a dim Use. Each other search returned one controller with bright Use.
    if len(seen) != 52:
        raise ValueError("The reference check requires exactly 52 Inventory frames")
    failures = totals["use_without_title"]
    for i, result in enumerate(seen):
        potions = i in (0, 1, 34, 35)
        failures += result != (True, not potions, True, potions, False)
    print("Reference failures", failures)
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--stages", type=Path)
    parser.add_argument("--reference", action="store_true")
    args = parser.parse_args()
    if not (args.atlas or args.stages) or (args.reference and not args.stages):
        parser.error("Provide --atlas or --stages. The reference check needs --stages.")
    errors = 0
    if args.atlas:
        errors += atlas_checks(args.atlas)
    if args.stages:
        errors += stage_checks(args.stages, args.reference)
    raise SystemExit(bool(errors))
