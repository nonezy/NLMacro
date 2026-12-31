"""Offline geometry check. Run python -B -m tests.replay_storage <capture directory>.

Reports aggregate counts only. Hidden or animated icons, blank item slots and
unreadable titles are intentionally not treated as verified screen elements.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

import cv2
import numpy as np

import ocr
from storage_layout import bounds


def corners(image):
    """Check all four bright corner strokes, including blue and purple accents."""
    h, w = image.shape[:2]
    return all(image[y:y+8, x:x+8].max() >= 180
               for x in (0, w-8) for y in (0, h-8))


def inspect(image, counts):
    h, w = image.shape[:2]

    def crop(name):
        x, y, r, b = bounds(name, w, h)
        return image[y:b, x:r]

    counts["frames"] += 1
    if not bounds("mainInterfaceInventory", w, h):
        return
    # HUD borders are white. Exclude saturated backgrounds that light up
    # only one channel, unlike the coloured tabs on the two menus.
    if all(corners(cv2.cvtColor(crop("mainInterface" + suffix), cv2.COLOR_BGR2GRAY))
           for suffix in ("AuraStorage", "Collection", "Inventory")):
        counts["sidebar_all_three"] += 1

    # Identify the screen from the title above the menu independently of
    # every control under test. Avoid running OCR on featureless backgrounds.
    if not bounds("inventoryItemsTab", w, h):
        return
    scale = min(w/2, h)
    x, y = w//2, round(h/2 - .25 * scale)
    dx, dy = round(scale / 8), round(scale / 60)
    header = cv2.cvtColor(image[y-dy:y+dy, x-dx:x+dx], cv2.COLOR_BGR2GRAY)
    if (header > 170).mean() < .06 or (header < 110).mean() < .55:
        return
    word = ocr.read_word(cv2.cvtColor(header, cv2.COLOR_GRAY2RGB))
    title = "".join(word.lower().split())
    if title == "inventory":
        name = "inventory"
        keys = ("inventoryItemsTab", "inventorySearchContent", "inventoryInvItem[1,1]",
                "inventoryUseAmount", "inventoryUseButton")
    elif title in {"aurastorage", "aurostoroge"}:
        name = "auras"
        keys = ("auraStorageAuraRegularTab", "auraStorageAuraInfoPanel")
    else:
        return
    counts[name] += 1
    if all(corners(crop(key)) for key in keys):
        counts[name + "_frames_aligned"] += 1
    close = crop("inventoryInvClose" if name == "inventory" else "auraStorageAuraCloseButton")
    if np.count_nonzero(close > 190) > close.size * .06:
        counts[name + "_close_visible"] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    totals = {}
    for path in folder.glob("*/*.jpg"):
        frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if frame is None:
            continue
        h, w = frame.shape[:2]
        inspect(frame, totals.setdefault(f"{w}x{h}", Counter()))
    if not totals:
        parser.error("No readable captures")
    print(json.dumps(totals, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
