"""Read-only OCR regression checks on the two private Dec 26 screen recordings.

Pass 06-57-16.mp4 then 07-22-30.mp4 as local paths. With NLMACRO_BUNDLE_DIR
set, run under the extracted AppImage's Python to test its code and OCR models.
No media, user paths or game data are copied into the distribution.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch


def frame(path, second):
    import numpy as np
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-ss", str(second), "-threads", "4",
        "-i", path, "-an", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ], timeout=30)
    # Both recordings are 3440 x 1440 with an eight-pixel Hyprland border.
    return np.frombuffer(raw, np.uint8).reshape((1440, 3440, 3))[8:-8, 8:-8]


def check(first, second):
    if root := os.getenv("NLMACRO_BUNDLE_DIR"):
        lib = Path(root) / "usr/lib"
        sys.path[:0] = [str(lib / "nlmacro.pyz"), str(lib / "nlmacro")]
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    import fishing
    import game
    from linux_desktop import Window
    import memory_match
    import proximity
    import quest_actions
    import questboard

    def grail():
        rgb = game.grab(game.client_box((.15, .15, .85, .85)))
        labels = proximity.labels(rgb, "e", scale=1)
        return next((name for name in ("Rainy Bottle", "Hour Glass")
                     if quest_actions.prompt_matches(labels, name)), None)

    def sanctuary():
        rgb = game.grab(game.client_box((.20, .20, .80, .80)))
        return (proximity.prompt(rgb, "f", "Cauldron", "Craft Potion"),
                proximity.prompt(rgb, "e", "Stella", "Talk"))

    def buff():
        return quest_actions._offer_receipt("Hour Glass")

    cases = (
        (second, 20, fishing.flarg_prompt_visible, False),
        (second, 34, fishing.flarg_prompt_visible, True),
        (second, 36, fishing.flarg_prompt_visible, True),
        (second, 90, fishing.flarg_prompt_visible, True),
        (second, 92, fishing.flarg_prompt_visible, True),
        (second, 42, fishing.window_state, "fish"),
        (second, 100, fishing.window_state, "fish"),
        (second, 100, fishing.flarg_prompt_visible, False),
        (first, 463, sanctuary, (True, True)),
        (first, 518.466, sanctuary, (True, True)),
        (second, 194.88, questboard.board_prompt, True),
        (second, 196, questboard.board_prompt, False),
        (second, 211.56, questboard.board_prompt, True),
        (second, 165.716, memory_match.stand_state, "prompt"),
        (second, 174.05, memory_match.stand_state, "prompt"),
        (first, 163.333, grail, "Rainy Bottle"),
        (first, 388, grail, "Hour Glass"),
        (first, 295, grail, None),
        (first, 164, buff, "buff"),
        (first, 390, buff, "buff"),
        (second, 196, game.collection_open, False),
        (second, 228, game.collection_open, True),
    )
    failed = []
    for path, ts, detect, expected in cases:
        rgb = frame(path, ts)
        window = Window("frame", 0, 0, rgb.shape[1], rgb.shape[0])
        def grab(box):
            l, t, r, b = box
            return rgb[t:b, l:r]

        with (patch.object(game, "roblox_window", return_value=window),
              patch.object(game, "take_foreground", return_value=window),
              patch.object(game, "grab", side_effect=grab),
              patch.object(game, "desktop", SimpleNamespace(window_type=type(None)))):
            result = detect()
        name = f"video {1 if path == first else 2} · {ts} s · {detect.__name__}"
        print(f"{name} = {result}", flush=True)
        if result != expected:
            failed.append(f"{name} expected {expected}")
    if failed:
        raise AssertionError("\n".join(failed))
    print(f"{len(cases)} recorded observations OK. No live route execution.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    check(args.first.resolve(strict=True), args.second.resolve(strict=True))
