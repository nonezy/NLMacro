"""A receipt for the wrong item cannot authorize another irreversible action."""
from unittest import TestCase
from unittest.mock import Mock, patch

import event_crafting as craft
from event_actions import Order, ShoppingList
import event_inventory as inv
import game
import quest_actions


def active():
    return False


class SpendingChecks(TestCase):
    def test_broken_coin_prices_are_never_used_as_valid_quotes(self):
        for text in ("price -5 coins", "cost: (30 coins", "purchase 10 coins)", "price: -5 coins"):
            with self.subTest(text=text):
                self.assertIsNone(inv.price([text], "Mari"))
        self.assertEqual(inv.price(["purchase (1,025 coins)"], "Mari"), 1025)

    def test_only_confirm_matching_item_quantity_and_quote(self):
        for response, ok in (
            ("purchased lucky potion", True), ("you successfully purchased 1x lucky potion for 9 coins!", True),
            ("purchased lucky potion xl", False), ("purchased speed potion", False),
            ("purchased 2 lucky potion", False), ("purchased lucky potion for 99 coins", False),
            ("purchased nothing", False),
        ):
            with (self.subTest(response=response), patch.object(inv, "quote", return_value=9),
                  patch.object(inv, "_shop_reply", side_effect=[[], [response]]),
                  patch.object(inv.points, "merchant_panel", return_value=Mock(box=Mock(return_value=(4, 5, 200, 80)))),
                  patch.object(inv, "click", return_value=True) as click,
                  patch.object(inv, "wait", side_effect=lambda check, halt, seconds: check())):
                order = Order("Lucky Potion", 1, 10)
                if ok:
                    self.assertEqual(inv._buy_one("Mari", order, 10, active), 9)
                else:
                    with self.assertRaises(game.DialogError):
                        inv._buy_one("Mari", order, 10, active)
                click.assert_called_once()

    def test_stalled_receipt_blocks_even_another_item(self):
        with (patch.object(inv, "shop_open", return_value=True),
              patch.object(inv, "merchant_name", return_value="Mari"),
              patch.object(inv, "click", return_value=True),
              patch.object(inv, "_field", return_value=["lucky potion"]),
              patch.object(inv.points, "merchant_panel", return_value=Mock(box=Mock(return_value=(4, 5, 200, 80)))),
              patch.object(inv, "_buy_one", return_value=10) as buy,
              patch.object(inv, "wait", return_value=False), patch.object(game, "held")):
            with self.assertRaises(game.DialogError):
                orders = (Order("Lucky Potion", 1, 10), Order("Speed Potion", 1, 10))
                inv.purchase({"Mari": ShoppingList(orders, 20)}, active, Mock())
            buy.assert_called_once()

    def test_bad_ingredient_counts_cannot_confirm_full_recipe(self):
        for row in ("1.5/5", "-1/1", "1/1.5", "1,23/23"):
            with self.subTest(row=row):
                self.assertEqual(craft.amounts([row]), ())

    def test_other_craft_message_does_not_confirm_selected_item(self):
        for unrelated in ((["lucky potion crafted!", "heavenly potion"], []),
                          (["potion crafted!"], ["heavenly potion"]),
                          (["failed to craft", "heavenly potion"], [])):
            with self.subTest(crops=unrelated), patch.object(craft, "read", side_effect=unrelated):
                self.assertFalse(craft._crafted({"toast": 1, "answer": 2}, "Heavenly Potion"))

    def test_excluded_grail_prompt_disallows_offer(self):
        for text in ("Cannot offer", "Not available to offer", "Offer on cooldown", "Offer, Offer"):
            with self.subTest(text=text):
                self.assertFalse(quest_actions.prompt_matches(["x1 Wind Essence required", text], "Wind Essence"))
