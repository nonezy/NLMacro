"""Read the remaining MMacro control rectangles during the Beta 2 migration.

This is the only module that knows the old JSON format. It is not a source
of visual evidence. Its return value is just a suggested crop.
"""

from functools import lru_cache
import json

from runtime_paths import resource


@lru_cache(maxsize=1)
def _profiles():
    try:
        table = json.loads(resource("gui_points.json").read_text(encoding="utf-8"))["sizes"]
    except FileNotFoundError:
        # Native recognizers also run in offline replays with no old assets.
        return {}
    return {tuple(map(int, key.split("x"))): row for key, row in table.items()}


def sizes():
    return list(_profiles())


@lru_cache(maxsize=32)
def _profile(width, height):
    profiles = _profiles()
    if not profiles:
        return None
    if (width, height) in profiles:
        return width, height

    # Compare aspect and density separately. A short change in the window
    # decoration must not switch to a distant resolution of similar shape.
    def difference(size):
        w, h = size
        return abs(w * height / (width * h) - 1) * 4 + abs(h / height - 1)

    return min(profiles, key=difference)


def bounds(key, width, height):
    if min(width, height) <= 0:
        return None
    size = _profile(width, height)
    if size is None:
        return None
    stored = _profiles()[size].get(key)
    if stored is None:
        return None
    x, y, w, h = stored
    sx, sy = width / size[0], height / size[1]
    return round(x * sx), round(y * sy), round((x + w) * sx), round((y + h) * sy)
