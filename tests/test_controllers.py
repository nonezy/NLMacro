import unittest
from unittest.mock import Mock, patch

import numpy as np

import game
import ocr
import points


class ControllerUseTests(unittest.TestCase):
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
