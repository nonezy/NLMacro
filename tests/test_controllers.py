import unittest
from unittest.mock import Mock, patch

import numpy as np

import game
import ocr
import points


class ControllerUseTests(unittest.TestCase):
    def test_description_includes_end_of_biome_effect_at_1808x1018(self):
        boxes = {'inventoryUseAmount': (483, 532, 585, 562),
                 'inventoryUseButton': (592, 532, 694, 562)}
        with (patch.object(points, 'box', side_effect=boxes.get),
              patch.object(game, 'grab', return_value=np.zeros((70, 265, 3), np.uint8)) as grab,
              patch.object(ocr, 'read_lines', return_value=['Fully Functional', 'Regardless of'])):
            description = game.selected_description()
        grab.assert_called_once_with((457, 577, 722, 647))
        self.assertTrue(game.controller_description_matches(description, game.BR))
        self.assertFalse(game.controller_description_matches(description, game.SC))

    def test_use_is_not_clicked_again_when_no_biome_change_is_seen(self):
        say = Mock()
        with (
            patch.object(game, "select_controller", return_value=True),
            patch.object(game, "use_one", return_value=True),
            patch.object(game, "controller_amount_one", return_value=True),
            patch.object(game, "inventory_shown", return_value=True),
            patch.object(game, "use_lit", return_value=True),
            patch.object(game, "selected_description", return_value="somewhat flimsy according to"),
            patch.object(game, "inventory_click", return_value=True) as click,
            patch.object(game, "await_biome_change", return_value=None),
            patch.object(game, "controller_on_cooldown", return_value=True),
            patch.object(points, "box", return_value=(10, 10, 30, 30)),
        ):
            self.assertFalse(game.press_use(0, game.SC, say, lambda: "NORMAL", lambda: False))
        click.assert_called_once()
        say.assert_any_call('WARN item_use_cooldown term="strange controller"')

    def test_use_requires_verification_after_amount_edit(self):
        say = Mock()
        with (
            patch.object(game, "select_controller", return_value=True),
            patch.object(game, "use_one", return_value=True),
            patch.object(game, "controller_amount_one", return_value=False),
            patch.object(game, "inventory_shown", return_value=True),
            patch.object(game, "use_lit", return_value=True),
            patch.object(game, "selected_description", return_value="somewhat flimsy according to"),
            patch.object(game, "inventory_click") as click,
            patch.object(points, "box", return_value=(10, 10, 30, 30)),
        ):
            self.assertFalse(game.press_use(0, game.SC, say, lambda: "NORMAL", lambda: False))
        click.assert_not_called()

    def test_dim_amount_needs_a_verified_single_item_stack(self):
        dim_field = np.full((31, 108, 3), 35, dtype=np.uint8)
        for count, expected in (("x1", True), ("x11", False), ("x2", False), ("", False)):
            with (
                self.subTest(count=count),
                patch.object(points, "box", return_value=(0, 0, 103, 103)),
                patch.object(points, "grab", return_value=dim_field),
                patch.object(game, "grab", return_value=dim_field),
                patch.object(game, "find_item", return_value=(0, [game.SC])),
                patch.object(ocr, "read_word", side_effect=["1", count]),
            ):
                self.assertEqual(game.controller_amount_one(0, game.SC), expected)

    def test_quantity_ignores_shifted_corner_and_requires_one(self):
        # 1920x1052, amount box shifted by the cached inventory tab scale.
        field = np.zeros((32, 109, 3), dtype=np.uint8)
        field[25, 4:13] = 255
        field[25, 103:] = 255
        self.assertFalse(game.amount_one(field))
        field[5:19, 56:59] = 255
        self.assertFalse(game.amount_one(field))  # insertion caret
        field[5, 54:59] = 255
        self.assertTrue(game.amount_one(field))
        field[5:19, 47:50] = 255
        field[5, 45:50] = 255
        self.assertFalse(game.amount_one(field))  # 11

    def test_quantity_rejects_other_digits_and_multiple_items(self):
        import cv2
        for text in ("0", "2", "7", "10", "11", "21", "100", "999"):
            with self.subTest(text=text):
                field = np.zeros((32, 109, 3), dtype=np.uint8)
                size = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, .6, 2)[0]
                cv2.putText(field, text, ((109 - size[0]) // 2, 22),
                            cv2.FONT_HERSHEY_SIMPLEX, .6, (255,)*3, 2)
                self.assertFalse(game.amount_one(field))

    def test_small_antialiased_one(self):
        field = np.zeros((22, 77, 3), dtype=np.uint8)
        field[6:16, 37:39] = 230
        field[6, 36] = 140
        self.assertTrue(game.amount_one(field))
