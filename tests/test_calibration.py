from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import app
import auto_play
import calibration as cal
import desktop_config
import fishing
import game
from linux_desktop import Window
import points
from tests.test_play_layout import synthetic_menu


class CalibrationTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(desktop_config, "CONFIG", self.home / "desktop-beta.json"))
        self.w = Window("g", -1450, 40, 1600, 900, "nightcap")
        self.window = self.enterContext(patch.object(game, "roblox_window", return_value=self.w))
        self.focus = self.enterContext(patch.object(game.desktop, "foreground", return_value=self.w))
        self.cursor = self.enterContext(patch.object(game.desktop, "cursor"))
        self.wait = self.enterContext(patch.object(cal.time, "sleep"))
        self.visible = self.enterContext(patch.object(game.desktop, "point_on_screen",
            side_effect=lambda *pos: self.window.return_value.contains(*pos)))
        self.grab = self.enterContext(patch.object(game.desktop, "grab", side_effect=self.menu))

    def menu(self, area):
        win = self.window.return_value
        self.assertEqual(area, (win.x, win.y, win.x+win.width, win.y+win.height))
        return synthetic_menu(win.width, win.height)[0]

    def center(self, key):
        x, y, r, b = points.rule_box(game.BUILT_IN[key])
        return (x + r) // 2 + 3, (y + b) // 2 + 1

    def test_all_supported_points_are_read_only_and_relative(self):
        with (patch.object(game.desktop, "arm", side_effect=AssertionError),
              patch.object(game.desktop, "click_at", side_effect=AssertionError),
              patch.object(game.desktop, "move", side_effect=AssertionError)):
            for key in cal.BUTTONS:
                self.grab.reset_mock()
                pos = self.cursor.return_value = self.center(key)
                result = cal.measure(key)
                self.assertEqual(result, ["nightcap", 1600, 900, pos[0] - self.w.x, pos[1] - self.w.y])
                self.assertNotIn(key, cal.load())
                cal.save(key, result)
                self.assertEqual(cal.point(key), pos)
                self.assertEqual(game.point_at(key), pos)
                self.assertEqual(self.grab.called, key == "play")
        self.assertEqual(cal.path().stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(cal.load()), len(cal.BUTTONS))
        self.assertFalse(desktop_config.CONFIG.exists())
        cal.save("collection", None)
        self.assertIsNone(cal.point("collection"))
        self.assertIsNotNone(cal.point("items"))

    def test_all_nightcap_sizes(self):
        for width, height in ((1024, 576), (1216, 684), (1280, 720), (1366, 768),
                              (1600, 900), (1920, 1080), (1920, 1009), (2560, 1440)):
            self.window.return_value = self.focus.return_value = replace(self.w, width=width, height=height)
            for key in cal.BUTTONS:
                self.cursor.return_value = self.center(key)
                self.assertTrue(cal.valid(cal.measure(key)), (width, height, key))

    def test_unsafe_targets_non_integer_positions_and_unstable_cursor_are_rejected(self):
        for key in ("use", "fishingShopSellAllButton", "daily_claim", "search", "slot1", "unknown"):
            self.assertIsNone(cal.measure(key))
            with self.assertRaises(ValueError):
                cal.save(key, ["nightcap", 1600, 900, 20, 20])
        self.cursor.assert_not_called()
        self.cursor.side_effect = [self.center("items"), self.center("inventory")]
        self.assertIsNone(cal.measure("collection"))
        self.assertIsNone(cal.measure("collection"))
        self.cursor.side_effect = [self.center("collection"), self.center("inventory")]
        self.assertIsNone(cal.measure("collection"))
        self.cursor.side_effect = None
        self.cursor.return_value = self.center("collection")
        self.focus.side_effect = [self.w, None]
        self.assertIsNone(cal.measure("collection"))
        self.assertFalse(cal.path().exists())

    def test_move_scales_neither_position_nor_client_and_drops_stale_points(self):
        self.cursor.return_value = self.center("aura_storage")
        value = cal.measure("aura_storage")
        cal.save("aura_storage", value)
        self.window.return_value = replace(self.w, x=70, y=273)
        self.assertEqual(cal.point("aura_storage"), (value[3] + 70, value[4] + 273))
        for change in ({"client": "sober"}, {"width": 1599}, {"height": 901}):
            self.window.return_value = replace(self.w, **change)
            self.assertIsNone(cal.point("aura_storage"))
        self.window.return_value = self.w
        self.assertIsNone(cal.point("aura_storage", (0, 0, 100, 100)))
        self.assertIsNone(cal.resolve(value, self.w, None))
        self.window.return_value = None
        self.assertIsNone(cal.point("aura_storage"))

    def test_invalid_configuration_and_out_of_bounds_values_are_ignored(self):
        for data in ("[]", "bad", "x" * 10000, '{"play":["sober",640,360,true,1]}',
                     '{"use":["nightcap",1600,900,20,20]}', '{"play":["sober",640,360,0,360]}'):
            cal.path().write_text(data)
            self.assertEqual(cal.load(), {})
        cal.path().unlink()
        os.mkfifo(cal.path())
        self.assertEqual(cal.load(), {})
        cal.path().unlink()
        cal.save("play", ["nightcap", 1600, 900, 10, 10])
        self.assertIsNone(cal.point("play"))
        cal.path().rename(self.home / "copy")
        cal.path().symlink_to(self.home / "copy")
        self.assertEqual(cal.load(), {})

    def test_play_still_requires_matching_title_screen(self):
        self.cursor.return_value = self.center("play")
        cal.save("play", cal.measure("play"))
        self.grab.side_effect = lambda _: synthetic_menu(self.w.width, self.w.height, header="Join")[0]
        self.assertIsNone(auto_play.locate(self.w))
        self.grab.side_effect = self.menu
        expected = self.center("play")
        self.assertEqual(auto_play.locate(self.w), expected)
        self.visible.assert_called_with(*expected)

    def test_fish_still_requires_matching_button_after_hover(self):
        key = "fishingMinigameFishButton"
        self.cursor.return_value = self.center(key)
        cal.save(key, cal.measure(key))
        box = points.rule_box(key)
        with (patch.object(fishing, "fbox", return_value=box) as bounds,
              patch.object(game, "take_foreground", return_value=self.w),
              patch.object(game, "daily_state", return_value=None),
              patch.object(fishing, "_button_state", return_value="fish") as state,
              patch.object(game, "move_to"), patch.object(game.desktop, "click_at", return_value=True) as click):
            self.assertTrue(fishing.cast_click(lambda: False))
            click.assert_called_once_with(*self.center(key))
            click.reset_mock()
            state.return_value = "exit"
            fishing.cast_click(lambda: False)
            state.return_value = "fish"
            bounds.side_effect = [box, (0, 0, 40, 20)]
            self.assertIsNone(fishing.cast_click(lambda: False))
            click.assert_not_called()

    def test_cli_measures_without_saving_or_starting(self):
        self.cursor.return_value = self.center("collection")
        with (patch.object(app.sys, "argv", ["mmacro", "calibrate", "--point", "collection", "--wait", "0"]),
              patch.object(app, "run_instance", side_effect=AssertionError), redirect_stdout(StringIO()) as out):
            self.assertEqual(app.main(), 0)
            self.assertEqual(json.loads(out.getvalue()), cal.measure("collection"))
            self.assertFalse(cal.path().exists())
        for args in ("run --point play", "calibrate", "calibrate --point use", "calibrate --point play --wait -2"):
            with (patch.object(app.sys, "argv", ["mmacro", *args.split()]), redirect_stderr(StringIO()),
                  self.assertRaises(SystemExit)):
                app.main()

    def test_multiple_client_sizes_independent_save_and_reset(self):
        points = []
        for width, client in ((1600, "nightcap"), (1280, "nightcap"), (1366, "nightcap")):
            self.focus.return_value = self.window.return_value = replace(self.w, width=width, client=client)
            self.cursor.return_value = self.center("collection")
            value = cal.measure("collection")
            cal.save("collection", value)
            points.append((self.focus.return_value, self.cursor.return_value, value))
        self.assertEqual(len(cal.load()["collection"]), 3)
        for window, pos, value in points:
            self.focus.return_value = self.window.return_value = window
            self.assertEqual(cal.point("collection"), pos)
            cal.save("collection", value)
        cal.save("collection", None, reset=points[0][-1])
        self.assertEqual(len(cal.load()["collection"]), 2)
        for i, (window, pos, _) in enumerate(points):
            self.focus.return_value = self.window.return_value = window
            self.assertEqual(cal.point("collection"), pos if i else None)

    def test_legacy_coordinates_are_preserved_but_never_measured_or_used(self):
        legacy = ["sober", 1600, 900, 20, 20]
        cal.path().write_text(json.dumps({"collection": [legacy]}))
        self.assertNotIn("collection", cal.load())
        self.assertFalse(cal.valid(legacy))
        with self.assertRaises(ValueError):
            cal.save("collection", legacy)
        self.cursor.return_value = self.center("collection")
        cal.save("collection", cal.measure("collection"))
        self.assertIn(legacy, json.loads(cal.path().read_text())["collection"])
        cal.save("collection", None)
        self.assertEqual(json.loads(cal.path().read_text())["collection"], [legacy])
        self.window.return_value = self.focus.return_value = replace(self.w, client="sober")
        self.assertIsNone(cal.measure("collection"))
        self.assertIsNone(cal.point("collection"))

    def test_earlier_beta_never_uses_saved_point(self):
        self.cursor.return_value = self.center("play")
        value = cal.measure("play")
        cal.save("play", value)
        with patch.object(cal.season, "STAGE", 5):
            self.assertIsNone(cal.point("play"))
            self.assertIsNone(cal.measure("play"))
            self.assertEqual(cal.main(["--point", "play"]), 1)
            with self.assertRaises(ValueError):
                cal.save("play", None)
        self.assertEqual(cal.point("play"), self.center("play"))
