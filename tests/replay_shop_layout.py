"""Offline shop checks. Pass --stages DIR or --atlas FILE (and its data/examples.csv)."""

import argparse
import base64
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from panel_anchors import locate
from shop_layout import bounds


def readers():
    # Keep the actual OCR and numeric parsers. Isolate imports that can
    # access input devices or live windows.
    offline = {
        "game": SimpleNamespace(),
        "points": SimpleNamespace(),
        "linux_desktop": SimpleNamespace(NotFocused=RuntimeError),
        "localization": SimpleNamespace(tr=str),
    }
    with patch.dict(sys.modules, offline):
        from fish_points import _digits, balance
    return _digits, balance


def measure_points(rgb, rect, digits):
    x1, y1, x2, y2 = rect
    crop = rgb[y1:y2, x1:x2]
    red, green, blue = rgb[y1:y2, :x2].astype(np.int16).transpose(2, 0, 1)
    cyan = ((blue > 155) & (green > 120) & (blue - red > 85)
            & (blue - green < 75) & (green - red > 55))
    icon = np.flatnonzero(cyan[:, :x1].any(axis=0))
    x, y, w, h = cv2.boundingRect(cyan[:, x1:].astype(np.uint8))
    # Gap after the last column of the icon, then L, T, R, B text margins.
    margins = (x1 - int(icon[-1]) - 1, x, y, x2 - x1 - x - w, y2 - y1 - y - h)
    return digits(crop, header=True), margins


def assert_areas(rgb, rect, *, overlay=False):
    def region(suffix):
        key = suffix if suffix == "sellsFor" else "fishingShop" + suffix
        x1, y1, x2, y2 = rect(key)
        return rgb[y1:y2, x1:x2]

    def bright(crop):
        return crop.min(axis=2) > 140

    key = "fishingShopSellTab"
    hit = locate(key, rgb, rect(key))
    x1, y1, x2, y2 = rect(key)
    assert hit and abs(hit[0] - (x1 + x2) / 2) <= 2 and abs(hit[1] - (y1 + y2) / 2) <= 2
    buy = region("BuyTab")
    assert bright(buy[:, 2 * buy.shape[1] // 5:3 * buy.shape[1] // 5]).sum() >= 40
    price = region("sellsFor")
    assert bright(price[:, :price.shape[1] // 2]).sum() >= 30
    button = region("SellAllButton")
    red, green, blue = button.astype(np.int16).transpose(2, 0, 1)
    lettering = (blue > 175) & (blue - red > 50) & (green > red)
    assert lettering[:, button.shape[1] // 4:3 * button.shape[1] // 4].mean() > .025
    product = bright(region("BuyProductName"))
    if overlay:
        # A white vertical dialog frame crosses the product name.
        assert product.mean(axis=0).max() > .85
        return
    assert product.any() and product.mean(axis=0).max() < .85
    tile = region("SellItem[1,1]")
    upper = tile[:len(tile) // 5].max(axis=2) >= 70
    if upper.any():
        assert upper[:, :tile.shape[1] // 5].any() and upper[:, -tile.shape[1] // 5:].any()


def stages(folder, digits, balance):
    allowed = {"Flarg · магазин открыт", "Flarg · вкладка продажи открыта", "WARN sell_tab_unverified",
               "Flarg · shop opened", "Flarg · Sell tab opened"}
    counts = Counter()
    margins = []
    for path in sorted(folder.glob("*/events.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry.get("stage") not in allowed or not entry.get("image"):
                continue
            rgb = cv2.imread(str(path.parent / Path(entry["image"]).name))[:, :, ::-1]
            h, w = rgb.shape[:2]
            if (w, h) not in ((3440, 1440), (3424, 1424)):
                continue

            def rect(key):
                return bounds(key, w, h)

            x1, y1, x2, y2 = rect("fishingShopCloseButton")
            close = rgb[y1:y2, x1:x2].min(axis=2) > 170
            assert .04 < close.mean() < .15
            x1, y1, x2, y2 = rect("fishingShopBuyProductName")
            overlay = (rgb[y1:y2, x1:x2].min(axis=2) > 140).mean(axis=0).max() > .85
            assert_areas(rgb, rect, overlay=overlay)
            header, gaps = measure_points(rgb, rect("fishingShopCurrencyText"), digits)
            hud = rgb[round(.88 * h):round(.935 * h), :max(round(.21 * h), round(.085 * w))]
            assert header is not None and header == balance(hud, window_width=w)
            assert min(gaps) > 0
            margins.append(gaps)
            counts[(w, h, "overlay" if overlay else "visible")] += 1
    assert counts, "No supported shop captures found"
    print("PC", dict(counts), "min icon gap and L/T/R/B margins", np.min(margins, axis=0))


def atlas(path, digits):
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>',
                      path.read_text(encoding="utf-8"), flags=re.S)
    images = json.loads(match.group(1))["media"]
    with (path.parent / "data" / "examples.csv").open(encoding="utf-8-sig") as file:
        regions = {row["example"]: json.loads(row["roi"]) for row in csv.DictReader(file)}
    for name in ("Sell", "Flarg", "Daily", "FlargSell"):
        raw = base64.b64decode(images[name]["photo"].split(",", 1)[1])
        rgb = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
        left, top, right, bottom = regions[name]
        w, h = (1920, 1052) if name in ("Sell", "FlargSell") else (3424, 1424)

        def rect(key):
            x1, y1, x2, y2 = bounds(key, w, h)
            sx, sy = rgb.shape[1] / (right - left), rgb.shape[0] / (bottom - top)
            return (round((x1 / w - left) * sx), round((y1 / h - top) * sy),
                    round((x2 / w - left) * sx), round((y2 / h - top) * sy))

        if name == "Sell":
            assert_areas(rgb, rect)
        x1, y1, x2, y2 = rect("fishingShopCurrencyText")
        value, margins = measure_points(rgb, (x1, max(y1, 0), x2, y2), digits)
        if name == "FlargSell":
            assert y1 < 0 and value is None
        else:
            assert min(margins) > 0 and value is not None
        print(name, "icon gap and L/T/R/B margins", margins, "readable", value is not None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--stages", type=Path)
    args = parser.parse_args()
    if not (args.atlas or args.stages):
        parser.error("Provide --atlas or --stages")
    digits, balance = readers()
    if args.atlas:
        atlas(args.atlas, digits)
    if args.stages:
        stages(args.stages, digits, balance)
