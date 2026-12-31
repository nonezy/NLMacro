"""Replay a private Lucky Potion form crop. No selection, typing or payment.

The input contains no client origin. Exercise the locator at different
scales and virtual client positions without claiming different captures.
"""
import argparse
from pathlib import Path
import sys
from unittest.mock import Mock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fishing
import game
import heavenly_fish
import legacy_layout
from linux_desktop import Window
import points
import purchase_panel
import shop_layout
from tests.test_buy_layout import page


def check(image, scale, offset):
    sample = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    height, width = sample.shape[:2]
    frame = np.zeros((1080, 1920, 3), np.uint8)
    x, y = 960 - width//2 + offset, 540 - height//2 - offset
    frame[y:y+height, x:x+width] = sample
    window = Window("sample", -2048, 41, 1920, 1080, "nightcap")

    def capture(box):
        l, t, r, b = box
        assert window.contains(l, t) and window.contains(r-1, b-1)
        return frame[t-window.y:b-window.y, l-window.x:r-window.x]

    with (patch.object(game, "desktop", object()),
          patch.object(game, "take_foreground", side_effect=AssertionError),
          patch.object(game, "roblox_window", return_value=window),
          patch.object(game, "grab", side_effect=capture) as grab,
          patch.object(legacy_layout, "bounds", side_effect=AssertionError)):
        panel = points.order_form()
        assert panel is not None, scale
        for key, px, py in ((fishing.CONFIRM, 328, 196), (fishing.AMOUNT_BOX, 328, 123),
                            (fishing.HEADER, 222, 49), (fishing.POPUP_X, 421, 50),
                            (fishing.AMOUNT_TEXT, 328, 160)):
            left, top, right, bottom = panel.box(key)
            assert left < window.x+x+px*scale < right and top < window.y+y+py*scale < bottom, key
        assert heavenly_fish._order_matches(panel), scale
        grab.assert_called_once()
        data = panel.image.copy()
        for key in purchase_panel.NAMES - {fishing.POPUP_X}:
            panel.crop(key).fill(0)
            assert not heavenly_fish._order_matches(panel), key
            panel.image[:] = data


def check_checkout(image, width, height, scale, *, obscured=False):
    """Replay the real form over a synthetic Buy page with all game I/O replaced."""
    frame, boxes = page(width, height)
    window = Window("sample", -2048, 41, width, height, "nightcap")
    sample = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    calls = []

    def capture(area):
        x, y, r, b = area
        assert window.contains(x, y) and window.contains(r-1, b-1)
        return frame[y-window.y:b-window.y, x-window.x:r-window.x].copy()

    def clicked(x, y):
        i = len(calls)
        calls.append((x, y))
        if i < 2:
            left, top, right, bottom = boxes[(fishing.SLOT, fishing.PURCHASE)[i]]
            assert left < x-window.x < right and top < y-window.y < bottom
        if i == 1:
            h, w = sample.shape[:2]
            l, t = (width-w)//2, (height-h)//2
            frame[t:t+h, l:l+w] = sample
        if i >= 2:
            panel = points.order_form()
            assert panel and i < 5
            left, top, right, bottom = panel.box(fishing.CONFIRM)
            assert (left < x < right and top < y < bottom) == (i == 4)
        return True

    desktop = Mock()
    desktop.foreground.return_value = desktop.require_foreground.return_value = window
    desktop.click_at.side_effect = clicked
    with (patch.object(game, "desktop", desktop),
          patch.object(game, "take_foreground", return_value=window),
          patch.object(game, "roblox_window", return_value=window),
          patch.object(game, "daily_state", return_value=None),
          patch.object(game, "grab", side_effect=capture),
          patch.object(game, "move_to"), patch.object(game, "type_term") as typed,
          patch.object(game, "tap", side_effect=AssertionError),
          patch.object(legacy_layout, "bounds", side_effect=AssertionError),
          patch.object(fishing, "nap", return_value=True),
          patch.object(heavenly_fish, "wait", side_effect=lambda check, halt, seconds: check()),
          patch.object(heavenly_fish.fish_points, "steady",
                       side_effect=lambda *_: 750 if len(calls) == 5 else 7000),
          patch.object(heavenly_fish.fish_points, "read_both", return_value=750)):
        prepared = heavenly_fish._prepare(lambda: False)
        if obscured:
            assert not prepared and len(calls) == 2
            typed.assert_not_called()
            return
        assert prepared and len(calls) == 4, (width, height, scale)
        typed.assert_called_once_with("250")

        if (width, height) == (1920, 1080):
            # Keep the original dialog in exactly the same place. Neither a
            # different selected tier nor a lost price can authorize payment.
            saved = frame.copy()

            def change_product():
                l, t, r, b = shop_layout.bounds(fishing.PRODUCT_NAME, width, height)
                frame[t:b, l:r] = page(width, height, potion="Lucky Potion XL")[0][t:b, l:r]

            def erase_price():
                x, y, r, b = points.order_form().box(fishing.PRICE)
                frame[y-window.y:b-window.y, x-window.x:r-window.x] = 0

            for change in (change_product, erase_price):
                observer = Mock(side_effect=change)
                assert heavenly_fish._confirm(7000, lambda: False, Mock(), observer) is None
                assert len(calls) == 4
                observer.after_click.assert_not_called()
                frame[:] = saved

        def ambient_change():
            # Changing scene behind the translucent left pane. No label changes.
            l, t, _, _ = shop_layout.bounds(fishing.PRODUCT_NAME, width, height)
            frame[t:t+2, l:l+2] = 8

        observer = Mock(side_effect=ambient_change)
        assert heavenly_fish._confirm(7000, lambda: False, Mock(), observer)
        assert len(calls) == 5
        observer.after_click.assert_called_once()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    raw = cv2.imread(str(args.sample))
    if raw is None:
        parser.error("Provide the original Lucky Potion crop")
    image = cv2.cvtColor(raw, cv2.COLOR_BGR2RGB)
    scales = (1, 1.42, .85, 1.16, 2.0, .72, 1.5, 4/3)
    for i, scale in enumerate(scales):
        check(image, scale, -53 if i % 2 else 61)
    print(f"1 source crop, {len(scales)} scale checks, {4*len(scales)} missing-field checks")
    for w, h, k in ((1808, 1018, 1.), (1840, 1035, 1.), (1920, 1052, .85),
                    (1920, 1080, 1.), (3424, 1424, 1.5), (3440, 1440, 1.42)):
        check_checkout(image, w, h, k)
    check_checkout(image, 1808, 1018, 1.42, obscured=True)
    print("6 synthetic Buy pages with the same real form, background changes allowed, "
          "obscured title, switched tier and missing price blocked, all actions mocked")


if __name__ == "__main__":
    main()
