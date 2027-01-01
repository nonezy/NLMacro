"""Offline cross-checks of the standalone Sells for reader against local captures."""

import argparse
import base64
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shop_layout import bounds
from shop_price import read


def atlas_cases(path):
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>',
                      path.read_text(encoding="utf-8"), flags=re.S)
    images = json.loads(match.group(1))["media"]
    with (path.parent / "data" / "examples.csv").open(encoding="utf-8-sig") as file:
        regions = {row["example"]: json.loads(row["roi"]) for row in csv.DictReader(file)}
    for name in ("Sell", "Flarg", "Daily"):
        raw = base64.b64decode(images[name]["photo"].split(",", 1)[1])
        rgb = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
        left, top, right, bottom = regions[name]
        w, h = (1920, 1052) if name == "Sell" else (3424, 1424)
        l, t, r, b = bounds("sellsFor", w, h)
        sx, sy = rgb.shape[1] / (right - left), rgb.shape[0] / (bottom - top)
        yield rgb[max(0, round((t/h-top)*sy)):round((b/h-top)*sy),
                  max(0, round((l/w-left)*sx)):round((r/w-left)*sx)]


def pc_cases(folder):
    allowed = {"Flarg · магазин открыт", "Flarg · вкладка продажи открыта", "WARN sell_tab_unverified",
               "Flarg · shop opened", "Flarg · Sell tab opened"}
    for path in sorted(folder.glob("*/events.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry.get("stage") not in allowed or not entry.get("image"):
                continue
            image = cv2.imread(str(path.parent / Path(entry["image"]).name))
            h, w = image.shape[:2]
            if (w, h) not in ((3440, 1440), (3424, 1424)):
                continue
            l, t, r, b = bounds("sellsFor", w, h)
            yield image[t:b, l:r, ::-1]


def verify(cases, expected):
    counts = Counter()
    for i, crop in enumerate(cases, 1):
        value = read(crop)
        counts[value] += 1
        without_number = crop.copy()
        without_number[:, round(.56 * crop.shape[1]):] = 0
        if read(without_number) is not None:
            raise AssertionError(f"Accepted a blank amount in sample {i}")
        if value in (13, 18, 33, 48):
            # Cover the first digit and retain the trailing one.
            cut = crop.copy()
            cut[:, 139:145 if value < 20 else 150] = 0
            if read(cut) is not None:
                raise AssertionError(f"Accepted a partial amount in sample {i}")
    print("Observed price frequencies:", dict(counts))
    if counts != expected:
        raise AssertionError("Price counts differ from the manually reviewed sample set")


def verify_compact(folder):
    """Local 1808 x 1018 Sells for crops. Keep the actual game pixels outside git."""
    counts = Counter()
    seen = set()
    with (folder / "labels.tsv").open(encoding="ascii") as file:
        for name, value, digest in csv.reader(file, delimiter="\t"):
            if Path(name).name != name or name in seen:
                raise ValueError(f"Bad crop name: {name}")
            seen.add(name)
            data = (folder / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Changed fixture: {name}")
            image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if image is None or image.shape != (23, 131, 3):
                raise ValueError(f"Unexpected size: {name}")
            crop = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            if value != "mask":
                actual = read(crop)
                if actual != int(value):
                    raise AssertionError((name, actual, value))
                counts[int(value)] += 1
            crop[:, 76:] = 0
            if read(crop) is not None:
                raise AssertionError(f"Obscured price accepted: {name}")
            counts["hidden"] += 1
    if counts != {8: 72, 23: 3, 173: 3, "hidden": 162}:
        raise AssertionError(counts)
    print("Real 1808 x 1018 Sells for crops", dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--stages", type=Path)
    parser.add_argument("--compact", type=Path, help="directory with labelled laptop crops and labels.tsv")
    args = parser.parse_args()
    if not (args.atlas or args.stages or args.compact):
        parser.error("Provide --atlas, --stages or --compact")
    if args.compact:
        verify_compact(args.compact)
    if args.atlas:
        verify(atlas_cases(args.atlas), {0: 3})
    if args.stages:
        verify(pc_cases(args.stages), {0: 48, 13: 4, 18: 10, 33: 4, 48: 6})
