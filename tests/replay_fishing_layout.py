"""Offline geometry check. Pass a local stages directory and pc-events.tsv.gz.

Only aggregate counts are printed. The event index supplies tags and image
names, never coordinates. With --controls, also run the application's OCR
and check the live decision function without sending any input.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
from pathlib import Path
import sys
from unittest.mock import patch

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fishing
import fishing_hud
import fishing_layout
import game
import legacy_layout
from linux_desktop import Window
import panel_titles
import points
import reel_outline


def examine(rgb, tag):
    h, w = rgb.shape[:2]

    def region(key):
        return fishing_layout.bounds(key, w, h)

    def cut(box):
        x1, y1, x2, y2 = box
        return rgb[y1:y2, x1:x2]

    if not region("fishingMinigameBarOuter"):
        return {"unsupported": True}, False

    with patch.object(fishing, "fbox", region):
        marker = cut(fishing.marker_region())
        lower = cut(fishing.catch_region())
    reel = fishing_hud.reel_geometry(marker)
    fresh = reel_outline.visible(lower, new=True)
    active = reel_outline.visible(lower)
    close = fishing.result_close_visible(cut(region("fishingMinigameResultCloseIcon")))
    checks = {
        "arrow_and_bar": reel is not None, "fresh_outline": fresh, "active_outline": active,
        "false_bite": tag != "bite" and fresh, "missed_bite": tag == "bite" and not fresh,
        "x_pixels": close,
    }
    if tag == "bite":
        return checks, fresh and active and reel is not None
    if tag == "catch":
        title = panel_titles.detect(rgb, only=["Fish Caught!"]).get("Fish Caught!")
        l, t, r, b = region("fishingMinigameResultHeaderLabel")
        checks["title_inside"] = bool(title and l <= title[0] < title[2] <= r and t <= title[1] < title[3] <= b)
        return checks, close and checks["title_inside"] and not fresh and not active and reel is None

    button = cut(region("fishingMinigameFishButton"))
    icon = cut(region("fishingMinigameIcon"))
    blue, red, _ = fishing_hud.button_ink(button)
    checks["button_colour"] = (blue if tag == "fish_panel" else red) >= .025
    checks["dark_diamond"] = icon[icon.shape[0] // 2, icon.shape[1] // 2].min() < fishing.BITE_WHITE
    return checks, checks["button_colour"] and not fresh and not active and reel is None


def controls(rgb, tag):
    """Test the consumer as well as the geometry, from a window on a second monitor."""
    h, w = rgb.shape[:2]
    window = Window("sample", -w, 27, w, h, "nightcap")

    def crop(region):
        x, y, r, b = region
        if not (window.x <= x < r <= window.x+w and window.y <= y < b <= window.y+h):
            raise AssertionError("Recognition exceeded the client rectangle")
        return rgb[y-window.y:b-window.y, x-window.x:r-window.x]

    with (patch.object(game, "roblox_window", return_value=window),
          patch.object(game, "desktop", object()),
          patch.object(game, "take_foreground", side_effect=AssertionError),
          patch.object(game, "grab", crop), patch.object(points, "_seen", {}),
          patch.object(legacy_layout, "bounds", side_effect=AssertionError),
          patch.object(fishing, "bugged", False)):
        state = fishing.window_state()
        return not fishing.bugged and state == {
            "fish_panel": "fish", "cast": "line", "catch": "catch", "bite": None,
        }[tag]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stages", type=Path)
    parser.add_argument("events", type=Path)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    counts = defaultdict(Counter)
    missing = 0
    with gzip.open(args.events, "rt", encoding="utf-8-sig") as file:
        for record in csv.DictReader(file, delimiter="\t"):
            tag = record["tag"]
            if tag not in ("cast", "fish_panel", "bite", "catch") or record["group"] != "beta-stages":
                continue
            path = args.stages / record["session"] / (record["frame"] + ".jpg")
            bgr = cv2.imread(str(path)) if path.is_file() else None
            if bgr is None:
                missing += 1
                continue
            h, w = bgr.shape[:2]
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            metrics, ok = examine(rgb, tag)
            if args.controls:
                metrics["correct_control"] = controls(rgb, tag)
                ok = ok and metrics["correct_control"]
            row = counts[(w, h, tag)]
            row.update({name: int(value) for name, value in metrics.items()})
            row.update(total=1, passed=int(ok))
    for (w, h, tag), row in sorted(counts.items()):
        print(f"{w}x{h} {tag}", dict(row))
    print("missing", missing, "false_bites", sum(r["false_bite"] for r in counts.values()),
          "missed_bites", sum(r["missed_bite"] for r in counts.values()))
    return int(bool(missing) or not counts or any(row["passed"] != row["total"] for row in counts.values()))


if __name__ == "__main__":
    raise SystemExit(main())
