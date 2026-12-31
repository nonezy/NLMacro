"""Optional button points, confined to a known game button, client and resolution."""
import argparse
import json
import sys
import time

import desktop_config
import season


BUTTONS = {
    "collection": "Collection",
    "exit_collection": "Collection → Exit",
    "aura_storage": "Aura Storage",
    "inventory": "Inventory",
    "items": "Inventory → Items",
    "play": "Play",
    "fishingMinigameFishButton": "Fish / Exit",
}


def path():
    return desktop_config.CONFIG.with_name(f"calibration-{season.SUFFIX}.json")


def _stored(value):
    if not (isinstance(value, list) and len(value) == 5 and value[0] in ("sober", "nightcap")
            and all(type(n) is int for n in value[1:])):
        return False
    _, width, height, x, y = value
    return 640 <= width <= 16384 and 360 <= height <= 16384 and 0 <= x < width and 0 <= y < height


def valid(value):
    return _stored(value) and value[0] == "nightcap"


def load(*, include_archived=False):
    """Preserve old calibration on disk without offering it to Nightcap."""
    if season.STAGE < 6:
        return {}
    try:
        file = path()
        if not file.is_file() or file.is_symlink() or file.stat().st_size > 64 * 1024:
            return {}
        data = json.loads(file.read_bytes())
        if isinstance(data, dict):
            clean = {}
            for name, entries in data.items():
                if name in BUTTONS and isinstance(entries, list):
                    check = _stored if include_archived else valid
                    points = [v for v in entries if check(v)]
                    if points:
                        clean[name] = points
            return clean
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def save(name, value, *, reset=None):
    if (season.STAGE < 6 or name not in BUTTONS or (value is not None and not valid(value))
            or (reset is not None and not valid(reset))):
        raise ValueError
    data = load(include_archived=True)
    previous = value or reset
    entries = [v for v in data.get(name, ()) if not valid(v) or (previous and v[:3] != previous[:3])]
    if value:
        entries.append(value)
    if entries:
        data[name] = entries
    else:
        data.pop(name, None)
    if len(json.dumps(data, indent=2)) >= 64 * 1024:
        raise ValueError
    desktop_config.write_json(path(), data)


def resolve(value, window, box):
    if not (valid(value) and box and window and value[:3] == [window.client, window.width, window.height]):
        return None
    x, y = window.x + value[3], window.y + value[4]
    left, top, right, bottom = box
    if left + 1 <= x < right - 1 and top + 1 <= y < bottom - 1:
        return x, y
    return None


def point(name, box=None):
    entries = load().get(name) if name in BUTTONS else None
    if not entries:
        return None
    import game
    import points
    window = game.roblox_window()
    if box is None:
        box = points.rule_box(game.BUILT_IN[name])
    for value in entries:
        pos = resolve(value, window, box)
        if pos:
            return pos
    return None


def measure(name):
    """Sample a steady pointer twice, without arming input or capturing the screen."""
    import game
    import points
    if season.STAGE < 6 or name not in BUTTONS:
        return None
    window = game.desktop.foreground()
    if not window or window != game.roblox_window():
        return None
    box = points.rule_box(game.BUILT_IN[name])
    x, y = game.desktop.cursor()
    value = [window.client, window.width, window.height, x - window.x, y - window.y]
    if not resolve(value, window, box):
        return None
    time.sleep(.25)
    if (game.desktop.foreground() == window and game.desktop.cursor() == (x, y)
            and points.rule_box(game.BUILT_IN[name]) == box and game.desktop.foreground() == window):
        return value
    return None


def main(argv):
    """Return one measurement to the desktop dialog. Never arm input or save to disk."""
    from Xlib import error as xerror
    from localization import language
    if season.STAGE < 6:
        return 1
    parser = argparse.ArgumentParser(prog="NLMacro calibrate")
    parser.add_argument("--point", required=True, choices=BUTTONS)
    parser.add_argument("--wait", type=int, default=5)
    args = parser.parse_args(argv)
    if not 0 <= args.wait <= 60:
        parser.error("--wait 0–60")
    try:
        time.sleep(args.wait)
        value = measure(args.point)
    except (OSError, RuntimeError, xerror.ConnectionClosedError, xerror.DisplayError):
        value = None
    if value is None:
        print("Check the button position and game window." if language() == "en"
              else "Проверь окно игры и положение курсора.", file=sys.stderr)
        return 1
    print(json.dumps(value))
    return 0
