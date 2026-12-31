import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

import fishing
from linux_desktop import Window


class FishingOcrTests(unittest.TestCase):
    def test_framed_inventory_warning_routes_to_flarg_instead_of_retrying_cast(self):
        # A 1808x1018 Nightcap window. Only one red pixel on either side of
        # the heading is enough to extend its bounding box across the toast.
        warning = np.full((509, 434, 3), 28, np.uint8)
        red = (250, 94, 101)
        cv2.rectangle(warning, (62, 253), (423, 355), red, 1)
        cv2.putText(warning, "Cannot Fish", (177, 283), cv2.FONT_HERSHEY_DUPLEX, .65, red, 1, cv2.LINE_AA)
        cv2.putText(warning, "You do not have enough inventory space.", (80, 313),
                    cv2.FONT_HERSHEY_DUPLEX, .43, red, 1, cv2.LINE_AA)
        window = Window("game", 0, 0, 1808, 1018)
        clock = SimpleNamespace(now=0.)

        def wait(seconds, halt):
            clock.now += seconds
            return not halt()

        fisher = fishing.Fisher(vip=True, sell_every=25, sell_on_start=False, say=lambda _: None)
        fisher.caught = fisher.since_sell = 21
        fisher.at_spot = True
        with (patch.object(fishing.game, "roblox_window", return_value=window),
              patch.object(fishing.game, "take_foreground", return_value=window),
              patch.object(fishing.game, "handle_daily_rewards", return_value=True),
              patch.object(fishing.game, "grab", return_value=warning),
              patch.object(fishing, "window_state", return_value="fish"),
              patch.object(fishing, "flarg_prompt_visible", return_value=False),
              patch.object(fishing.time, "monotonic", side_effect=lambda: clock.now),
              patch.object(fishing, "nap", side_effect=wait),
              patch.object(fishing, "cast_click", return_value=True) as cast,
              patch.object(fishing, "sell", side_effect=AssertionError)):
            self.assertTrue(fisher.cast(lambda: False), fisher.failure)
            self.assertEqual(cast.call_count, 1)
            self.assertTrue(fisher.sell_pending)
            self.assertFalse(fisher.at_spot)
            self.assertIsNone(fisher.failure)
            self.assertEqual((fisher.caught, fisher.since_sell), (21, 21))

    def test_flarg_rejects_reversed_floor_colours(self):
        image = np.zeros((47, 834, 3), dtype=np.uint8)
        image[:, :130, 0] = 180
        image[:, 130:, 1] = 180
        with (patch.object(fishing.points, 'box', return_value=(487, 866, 1321, 913)),
              patch.object(fishing.game, 'grab', return_value=image)):
            self.assertFalse(fishing.flarg_choices_visible())
            image[:] = 0
            image[10:36, 90:170, 1] = 220
            image[10:36, 660:750, 0] = 220
            self.assertFalse(fishing.flarg_choices_visible())  # solid floor tiles
            image[:, ::3] = 0  # separated strokes
            self.assertTrue(fishing.flarg_choices_visible())

    def test_skip_is_an_exact_single_word_and_allows_its_trailing_dots(self):
        tile = np.zeros((13, 30, 3), np.uint8)
        with patch.object(fishing.points, 'grab', return_value=tile):
            for label in ('skip.', 'Skip...', 'SKIP', 'skip…', 'Skip All', 'skip2', 'X skip', ''):
                with self.subTest(label=label), patch.object(fishing.ocr, 'read_word', return_value=label):
                    self.assertEqual(fishing.skip_visible(), label in ('skip.', 'Skip...', 'SKIP', 'skip…'))

    def test_only_inventory_space_errors_schedule_a_sale(self):
        image = np.zeros((54, 96, 3), dtype=np.uint8)
        image[20:35, 40:70, 0] = 255
        window = SimpleNamespace(x=0, y=0, width=192, height=108)
        for reason, expected in (("You con'tfish there now.", False),
                                 ("You donothoveenouohinventoryspoce.", True),
                                 ("", False)):
            with (self.subTest(reason=reason),
                  patch.object(fishing.game, 'roblox_window', return_value=window),
                  patch.object(fishing.game, 'grab', return_value=image),
                  patch.object(fishing.labels, 'cannot_fish', return_value=True),
                  patch.object(fishing.ocr, 'read_lines', return_value=['ConnotFish', reason])):
                self.assertEqual(fishing.bag_full(), expected)

    def test_result_can_be_read_from_body_during_animation(self):
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        top = 332
        frame[top, 779:1141] = 255
        frame[top:784, (779, 1140)] = 255
        frame[783, 779:1141] = 255
        frame[top + 21:top + 32, 1108:1119] = 255
        frame[top + 312, 813:926, 1] = 255

        def grab(box):
            left, upper, right, lower = box
            return frame[upper:lower, left:right]

        def read(image):
            return ["You've", "got Tunovox!"] if image[..., 1].max() > image[..., 0].max() else []

        window = SimpleNamespace(x=0, y=0, width=1920, height=1080)
        with (patch.object(fishing.game, 'roblox_window', return_value=window),
              patch.object(fishing.game, 'grab', side_effect=grab),
              patch.object(fishing.ocr, 'read_word', return_value='unreadable'),
              patch.object(fishing.ocr, 'read_lines', side_effect=read)):
            self.assertEqual(fishing.result_overlay(), ('catch', (1113, 362)))
            frame.fill(0)
            self.assertIsNone(fishing.result_state())

    def test_dim_failed_result_requires_its_title(self):
        from pathlib import Path
        from PIL import Image
        frame = np.zeros((1018, 1808, 3), dtype=np.uint8)
        frame[270:415, 726:1080] = np.asarray(Image.open(
            Path(__file__).parent / 'fixtures/fishing_failed_dim.png').convert('RGB'))
        window = SimpleNamespace(x=0, y=0, width=1808, height=1018)
        def grab(box):
            left, top, right, bottom = box
            return frame[top:bottom, left:right]
        with (patch.object(fishing.game, 'roblox_window', return_value=window),
              patch.object(fishing.game, 'client_rect', return_value=(0, 0, 1808, 1018)),
              patch.object(fishing.game, 'grab', side_effect=grab),
              patch.object(fishing.ocr, 'read_word', return_value='Fishing Foiled') as read,
              patch.object(fishing.ocr, 'read_lines', return_value=[])):
            self.assertEqual(fishing.result_overlay(), ('failed', (1053, 315)))
            read.return_value = 'Inventory'
            self.assertIsNone(fishing.result_overlay())
            frame[:] = 0
            read.return_value = 'Fishing Foiled'
            self.assertIsNone(fishing.result_overlay())

    def test_aura_remove_label_overrides_conflicting_equip_color(self):
        image = np.zeros((27, 252, 3), dtype=np.uint8)
        with (patch.object(fishing.game, 'grab', return_value=image),
              patch.object(fishing.labels, 'equip_button', return_value='equip'),
              patch.object(fishing, 'located_text', return_value=[('remove', 126, 13), ('equip', 126, 13)])):
            self.assertIsNone(fishing.aura_equip_target((0, 0, 252, 27)))

    def test_dismiss_does_not_click_if_result_moves_during_hover(self):
        observed = [('catch', (1113, 342)), ('catch', (1113, 362)), None, None]
        with (patch.object(fishing, 'result_overlay', side_effect=observed),
              patch.object(fishing.game, 'take_foreground', return_value=Window('game', 0, 0, 1920, 1080)),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing.game.desktop, 'click_at') as click):
            self.assertTrue(fishing.dismiss_catch_result(lambda: False))
        click.assert_not_called()

    def test_moving_result_does_not_spend_the_click_budget_on_hover(self):
        def result(y):
            return 'catch', (1113, y)

        # Two missed hovers, one click, then the panel slides out of view.
        observed = [result(y) for y in (342, 336, 336, 343, 343, 343, 397)] + [None, None, None]
        with (patch.object(fishing, 'result_overlay', side_effect=observed),
              patch.object(fishing.game, 'take_foreground', return_value=Window('game', 0, 0, 1920, 1080)),
              patch.object(fishing.game, 'daily_state', return_value=None),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing.game.desktop, 'click_at', return_value=True) as click):
            self.assertTrue(fishing.dismiss_catch_result(lambda: False))
        click.assert_called_once_with(1113, 343)

    def test_aura_reselects_once_when_equip_is_temporarily_unreadable(self):
        layout = {control: (i, 0, i + 5, 5) for i, control in enumerate(
            (fishing.AURA_REGULAR, fishing.AURA_FIRST, fishing.AURA_INFO, fishing.AURA_EQUIP))}
        layout[fishing.AURA_EQUIP] = (475, 620, 775, 660)
        equip = ('equip', (625, 640))
        unequip = ('unequip', (625, 640))
        observed = [None, equip, equip, equip, unequip, unequip, unequip, equip]
        with (patch.object(fishing, 'aura_storage_layout', return_value=layout),
              patch.object(fishing, 'click_aura_control', return_value=True) as select,
              patch.object(fishing, 'aura_equip_target', side_effect=observed),
              patch.object(fishing, 'located_text', return_value=[('rolledat', 0, 0)]),
              patch.object(fishing, '_until', side_effect=lambda see, *_: see()),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'close_aura_storage', return_value=True),
              patch.object(fishing.game, 'grab'),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing.game.desktop, 'click_at', return_value=True) as toggle):
            self.assertTrue(fishing.unequip_first_aura(lambda: False, lambda _: None))
        self.assertEqual([call.args[0] for call in select.call_args_list],
                         [layout[fishing.AURA_REGULAR], layout[fishing.AURA_FIRST]] * 2)
        self.assertEqual([call.args for call in toggle.call_args_list], [(525, 640)] * 2)


if __name__ == '__main__':
    unittest.main()
