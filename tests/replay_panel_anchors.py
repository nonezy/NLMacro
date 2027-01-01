"""Offline geometry checks on an explicitly provided UI atlas / local stage capture.

Run from the checkout with Python -B tests/replay_panel_anchors.py --atlas
PATH --stages DIR. Nothing is written and no game or input modules are used.
"""

import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import re
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from panel_anchors import locate


ICON = "mainInterfaceInventory"
ITEMS = "inventoryItemsTab"
REGULAR = "auraStorageAuraRegularTab"
SELL = "fishingShopSellTab"

# Bounds measured on UI panels. Some atlas crops end before the far edge.
ATLAS = {
    "Items": (ITEMS, (553, 62, 860, 86)),
    "WideItems": (ITEMS, (606, 98, 923, 122)),
    "UpperInventory": (ITEMS, (465, 66, 793, 92)),
    "Aura": (REGULAR, (269, 56, 574, 80)),
    "WideAura": (REGULAR, (285, 98, 600, 122)),
    "Regular": (REGULAR, (67, 49, 377, 73)),
    "Flarg": (SELL, (864, 57, 1328, 85)),
    "Daily": (SELL, (864, 57, 1328, 85)),  # Sell visible above the overlay
    "Sell": (SELL, (637, 79, 950, 104)),
    "FlargSell": (SELL, (203, 27, 565, 55)),
    "InventoryIcon": (ICON, (8, 68, 53, 113)),
    "Icons": (ICON, (9, 150, 58, 200)),
    "CollectionIcon": (ICON, (8, 138, 54, 183)),
}
ABSENT = {
    "Items": (ITEMS, (244, 62, 549, 86)),  # Gears
    "SalePrompt": (SELL, (2, 192, 268, 250)),  # green confirmation button
    "SaleSecond": (SELL, (2, 192, 268, 250)),
    "ItemsAction": (ITEMS, (158, 59, 263, 89)),  # Use
}

# Screen dimensions are exclusively used by this test fixture.
PC = {
    (3424, 1424): {
        ICON: (9, 622, 97, 709),
        ITEMS: (1930, 390, 2420, 427),
        REGULAR: (1433, 390, 1922, 427),
        SELL: (2000, 390, 2644, 427),
    },
    (3440, 1440): {
        ICON: (9, 630, 97, 718),
        REGULAR: (1437, 394, 1933, 432),
        SELL: (2009, 394, 2658, 432),
    },
    (1714, 1428): {ICON: (9, 666, 54, 711)},
}
UI_STAGES = {
    "Инвентарь · предметы открыты": ITEMS,
    "Inventory · Items tab opened": ITEMS,
    "aura_storage_open": REGULAR,
    "Flarg · магазин открыт": SELL,
    "Flarg · вкладка продажи открыта": SELL,
    "Flarg · shop opened": SELL,
    "Flarg · Sell tab opened": SELL,
    "WARN sell_tab_unverified": SELL,  # visible, regardless of tab state
    "Окно результата рыбалки · catch": None,
    "Fishing result · catch": None,
    "Cast confirmed. Waiting for a bite.": None,
    "Доска квестов открыта": None,
}


def atlas_cases(path):
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>',
                      path.read_text(encoding="utf-8"), flags=re.S)
    media = json.loads(match.group(1))["media"]
    for regions, present in [(ATLAS, True), (ABSENT, False)]:
        for name, (key, box) in regions.items():
            raw = base64.b64decode(media[name]["photo"].split(",", 1)[1])
            rgb = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
            yield name, rgb, key, box, present
            if present and key != ICON:
                for other in (SELL, REGULAR, ITEMS):
                    if other != key:
                        yield name, rgb, other, box, False


def stage_cases(root):
    count = 0
    for log in sorted(root.glob("*/events.jsonl")):
        for line in log.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("stage") not in UI_STAGES or not row.get("image"):
                continue
            path = log.parent / Path(row["image"]).name
            rgb = cv2.imread(str(path))[:, :, ::-1]
            bounds = PC.get(rgb.shape[1::-1])
            if not bounds:
                continue
            count += 1
            name = f"stage {count}"
            for key, box in bounds.items():
                yield name, rgb, key, box, key in (ICON, UI_STAGES[row["stage"]])
            # The neighbouring icons have the same corners.
            x1, y1, x2, y2 = bounds[ICON]
            for dy in (-1, 1):
                offset = round(1.09 * (y2 - y1)) * dy
                yield name, rgb, ICON, (x1, y1 + offset, x2, y2 + offset), False
    if not count:
        raise ValueError("No matching UI stages found")


def check(cases):
    stats = Counter()
    failures = 0
    for name, rgb, key, box, present in cases:
        x1, y1, x2, y2 = box
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        w, h = x2 - x1, y2 - y1
        for direction in ((0, -1, 1) if present else (0,)):
            ratio = 1 + .12 * direction
            dx = direction * w * (.15 if key == ICON else .06)
            dy = direction * h * (.18 if key == ICON else .45)
            cx, cy = x + dx, y + dy
            expected = (cx - w * ratio / 2, cy - h * ratio / 2,
                        cx + w * ratio / 2, cy + h * ratio / 2)
            result = locate(key, rgb, expected)
            stats["shifted" if direction else "present" if present else "absent"] += 1
            if present and result is not None:
                a, b, scale, score = result
                if max(abs(x - a), abs(y - b)) <= 3 and abs(scale * ratio - 1) < .06 and .75 <= score <= 1:
                    continue
            if not present and result is None:
                continue
            failures += 1
            if failures <= 12:
                print(name, key, "expected" if present else "absent", expected, "found", result)
    print(dict(stats), "failures", failures)
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--stages", type=Path)
    args = parser.parse_args()
    if not (args.atlas or args.stages):
        parser.error("Provide --atlas or --stages")
    errors = 0
    if args.atlas:
        errors += check(atlas_cases(args.atlas))
    if args.stages:
        errors += check(stage_cases(args.stages))
    raise SystemExit(bool(errors))
