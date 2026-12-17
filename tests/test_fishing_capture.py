from unittest import TestCase
from unittest.mock import Mock, patch
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import desktop_config
import fishing
import game
from linux_desktop import Window
import points


def keep_running():
    return False


class CaptureTests(TestCase):
    def test_exact_crops_for_all_stored_sizes_moved_window_and_centered_hud(self):
        def pattern(box):
            x, y, r, b = box
            rows, cols = np.ogrid[y:b, x:r]
            return np.stack([(cols + rows * k) % 256 for k in (3, 5, 17)], axis=-1).astype(np.uint8)

        with (patch.object(game, "grab", side_effect=pattern) as capture,
              patch.object(game, "roblox_window") as window, patch.object(points, "_seen", {})):
            for width, height in points.sizes() + [(1708, 934), (2650, 1150)]:
                window.return_value = Window("window", -width, 25, width, height)
                for shifted in (False, True):
                    with self.subTest(width=width, height=height, shifted=shifted), patch.object(fishing, "bugged", shifted):
                        marker, catch = fishing.marker_region(), fishing.catch_region()
                        bar = fishing.fbox("fishingMinigameBarOuter")
                        capture.reset_mock()
                        views = fishing.hud_crops(marker, catch, bar)
                        capture.assert_called_once()
                        for view, box in zip(views, (marker, catch, bar)):
                            np.testing.assert_array_equal(view, pattern(box))

    def test_optional_regions_and_no_reuse_across_decisions(self):
        with patch.object(game, "grab", side_effect=[np.zeros((2, 4, 3)), np.ones((2, 4, 3))]) as grab:
            self.assertEqual(fishing.hud_crops(None, None), (None, None))
            grab.assert_not_called()
            for expected in [0, 1]:
                part, absent = fishing.hud_crops((-3, -1, 1, 1), None)
                self.assertIsNone(absent)
                self.assertEqual(part.mean(), expected)
            self.assertEqual(grab.call_count, 2)

    def test_arrow_catch_bar_and_icon_in_one_frame(self):
        frame = np.zeros((110, 432, 3), np.uint8)
        frame[109, 431] = (242, 240, 233)
        frame[[70, 82], :360] = 220
        with (patch.object(fishing, "marker_region", return_value=(0, 0, 428, 53)),
              patch.object(fishing, "catch_region", return_value=(0, 58, 360, 94)),
              patch.object(game, "grab", return_value=frame) as grab):
            self.assertEqual(fishing.read_bite((431, 109)), (None, True, 233))
            grab.assert_called_once_with((0, 0, 432, 110))
            frame[70:83, :360] = 220
            self.assertEqual(fishing.read_bite((431, 109)), (None, False, 233))
            frame[7:17, 100:109] = 255
            frame[34:50, 95:135] = (0, 120, 210)
            self.assertEqual(fishing.read_bite((431, 109)), ((104, 95, 135), None, 233))
            self.assertEqual(grab.call_count, 3)

    def test_no_reel_click_without_a_verified_bar(self):
        with (patch.object(fishing, "fbox", return_value=(40, 40, 445, 61)),
              patch.object(fishing, "fcentre", return_value=(40, 95)),
              patch.object(game, "grab", side_effect=lambda b: np.zeros((b[3]-b[1], b[2]-b[0], 3), np.uint8)),
              patch.object(fishing, "BAR_SHOWS_S", .01), patch.object(game, "glide"),
              patch.object(fishing, "fast_click") as click):
            self.assertIsNone(fishing.reel(keep_running))
            click.assert_not_called()


class SalePreferencesTests(TestCase):
    def test_startup_switch_does_not_disable_periodic_or_full_bag_sale(self):
        self.assertTrue(fishing.Fisher().sell_pending)
        fisher = fishing.Fisher(sell_every=2, sell_on_start=False, sell_limit=1, say=Mock())
        self.assertFalse(fisher.sell_pending)
        fisher.pause = True
        fisher.finish_catch(keep_running, "caught", 1)
        self.assertFalse(fisher.sell_pending)
        fisher.finish_catch(keep_running, "caught", 1)
        self.assertTrue(fisher.sell_pending)
        fisher = fishing.Fisher(sell_every=0, sell_on_start=False, sell_limit=1, say=Mock())
        fisher.full_bag()
        self.assertTrue(fisher.sell_pending)

    def test_sale_limit_counts_groups_not_individual_fish(self):
        with (patch.object(fishing, "result_state", return_value=None),
              patch.object(fishing, "open_sell_dialogue", return_value=True),
              patch.object(fishing, "enter_sell_tab", return_value=True),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "to_sell", return_value=True) as stock,
              patch.object(fishing, "sell_all", return_value=True) as sale):
            self.assertEqual(fishing.sell(keep_running, times=2, every=False), (2, True))
            self.assertEqual(stock.call_count, 2)
            self.assertEqual(sale.call_count, 2)

    def test_no_invalid_limit_expands_to_unrestricted_sale(self):
        for limit in (-1, 101, False, "3", 1.1):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                fishing.Fisher(sell_limit=limit)

    def test_bad_limit_in_settings_does_not_restore_sell_all(self):
        with TemporaryDirectory() as folder, patch.object(desktop_config, "CONFIG", Path(folder) / "settings.json"):
            self.assertEqual(desktop_config.load()["sell_limit"], 0)
            desktop_config.CONFIG.write_text('{"sell_limit": "2"}')
            self.assertLess(desktop_config.load()["sell_limit"], 0)

    def test_offer_limit_is_passed_to_the_shop_and_counter_resets(self):
        for limit in (0, 1, 5, 100):
            fisher = fishing.Fisher(sell_limit=limit, say=Mock())
            fisher.since_sell = 10
            with (self.subTest(limit=limit), patch.object(fisher, "prepare_spawn", return_value=True),
                  patch.object(game, "align_camera", return_value=True), patch.object(fishing, "walk", return_value=True),
                  patch.object(fishing, "nap", return_value=True), patch.object(fishing, "talked", return_value=True),
                  patch.object(fishing, "sell", return_value=(1, True)) as sale,
                  patch.object(fishing, "close_fishing_shop", return_value=True),
                  patch.object(fishing, "close_flarg_dialogue", return_value=True),
                  patch.object(fisher, "cast", return_value=True)):
                self.assertTrue(fisher.step(keep_running))
                sale.assert_called_once_with(keep_running, times=limit, every=limit == 0, say=fisher.say, income=None)
                self.assertFalse(fisher.sell_pending)
                self.assertEqual(fisher.since_sell, 0)
