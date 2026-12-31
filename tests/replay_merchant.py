"""Verify annotated shop captures with real OCR, without input or network access.

The local cases.tsv lists the PNG name, SHA-256, width and height of the
client, crop origin x and y, merchant, product, slot, stock, amount and total.
Only the shop rectangle is needed. A zero stock row must never get a quote.
"""
import argparse
import csv
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import event_inventory as inventory
import game
from linux_desktop import Window
import merchant_layout
import merchant_offer
import points


def verify(folder, scale=1.):
    with (folder / "cases.tsv").open(encoding="utf-8") as file:
        rows = list(csv.reader(file, delimiter="\t"))
    if not rows:
        raise ValueError("Empty case list")
    seen = set()
    for row in rows:
        name, digest, width, height, x, y, seller, product, slot, stock, amount, total = row
        width, height, x, y, slot, stock, amount, total = map(
            int, (width, height, x, y, slot, stock, amount, total))
        if (Path(name).name != name or name in seen or not (0 <= x < width <= 8192 and 0 <= y < height <= 4320)
                or seller not in ("Mari", "Jester") or not 1 <= slot <= 5
                or min(amount, total) <= 0 or stock < 0):
            raise ValueError("Invalid annotation")
        seen.add(name)
        data = (folder / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Changed fixture: {name}")
        tile = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if tile is None or y + tile.shape[0] > height or x + tile.shape[1] > width:
            raise ValueError(f"Invalid crop: {name}")
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        frame[y:y+len(tile), x:x+tile.shape[1]] = cv2.cvtColor(tile, cv2.COLOR_BGR2RGB)
        if scale != 1.:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            height, width = frame.shape[:2]
        boxes = merchant_layout.locate(frame)
        if not boxes or boxes.keys() != merchant_layout.STACKED_NAMES:
            raise AssertionError(f"Missing shop: {name}")
        view = points.Panel(Window("sample", -1657, 37, width, height, "nightcap"), frame, boxes)
        key = f"merchantShopItem[{slot}]"
        if (not inventory.shop_open(view) or not inventory._card_matches(view, key, product)
                or inventory.merchant_name(view) != seller or merchant_offer.amount(view) != amount
                or merchant_offer.stock(view) != (stock or None) or merchant_offer.cost(view, seller) != total):
            raise AssertionError(f"Fields disagree: {name}")
        other = "Mari" if seller == "Jester" else "Jester"
        if (inventory.quote(product, seller, view, quantity=amount) != (total if stock else None)
                or inventory.quote(product, other, view, quantity=amount) is not None
                or inventory.quote(product, seller, view, quantity=amount+1) is not None):
            raise AssertionError(f"Unsafe quote: {name}")
        print(seller, product, "stock", stock, "amount", amount, "total", total,
              "available" if stock else "blocked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--scale", type=float, default=1., help="resize the full test frame before detection")
    args = parser.parse_args()
    if not .5 <= args.scale <= 2:
        parser.error("--scale must be between 0.5 and 2")
    with (patch.object(game, "desktop", None),
          patch.object(game, "grab", side_effect=AssertionError),
          patch.object(points, "merchant_panel", side_effect=AssertionError)):
        verify(args.folder, args.scale)
