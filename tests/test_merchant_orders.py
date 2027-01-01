"""Model an already open shop. Nothing in these tests can send game input."""
from unittest import TestCase
from unittest.mock import Mock, patch

import event_actions as actions
from linux_desktop import Window
import event_inventory as inv
import game
import season


def active():
    return False


def plan(rules, **budgets):
    settings = dict(merchant_buy=True, buy_rules=rules, **budgets)
    return actions.make_visits(settings, Mock(), False)[0]


class MerchantPlans(TestCase):
    def test_explicit_opt_in_and_positive_budget_for_every_list(self):
        self.assertFalse(season.DEFAULTS["merchant_buy"])
        self.assertEqual((season.DEFAULTS["buy_budget"], season.DEFAULTS["jester_budget"]), (0, 0))
        self.assertIn("jester_budget", season.allowed(5))
        self.assertEqual(actions.make_visits(dict(buy_rules="Mari=Lucky Potion*1@5", buy_budget=10),
                                             Mock(), False), [])
        rules = "Jester=Lucky Potion*1@7;Mari=Lucky Potion*2@100"
        for limits in (dict(buy_budget=5), dict(jester_budget=7), dict(buy_budget=100, jester_budget=0),
                       dict(buy_budget=5, jester_budget=True), dict(buy_budget=5, jester_budget=10**9)):
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                plan(rules, **limits)
        season.validate(dict(season.DEFAULTS, merchant_buy=True, buy_rules=rules,
                             buy_budget="100", jester_budget="7"))

    def test_legacy_unlabelled_wrong_shop_and_exchange_only_items_are_rejected(self):
        for rule in ("Lucky Potion*1@5", "Rin=Lucky Potion*1@5", "Jester=Oblivion Potion*1@5",
                     "Mari=Heavenly Potion*1@5", "Jester=Void Coin*1@5", "Mari=Rune of Wind*1@5",
                     "Mari=Lucky Potion*1@5;mari=lucky potion*2@10", "Jester=Lucky Potion*1@0"):
            with self.subTest(rule=rule), self.assertRaises(ValueError):
                plan(rule, buy_budget=50, jester_budget=50)
        self.assertIn("Oblivion Potion", actions.PRODUCTS)  # Keep old Delivery recognition intact.

    def test_max_requires_exact_per_product_opt_in(self):
        rules = "Mari=Lucky Potion*MAX@10;Mari=Speed Potion*10@50"
        shop = plan(rules, buy_budget=500).buy["Mari"]
        self.assertEqual(shop.orders, (actions.Order("Lucky Potion", 1, 10, set_to_max=True),
                                       actions.Order("Speed Potion", 10, 50)))
        for token in ("0", "Max", "MAX2", "11", "MAX@0", "MAX*3"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                plan(f"Mari=Speed Potion*{token}@50", buy_budget=500)
        for data in (dict(auto_pop=True, pop_rules="NORMAL=Speed Potion*MAX"),
                     dict(auto_craft=True, craft_rules="Fortune Potion I*MAX"),
                     dict(merchant_buy=True, buy_rules=rules, buy_budget=0)):
            with self.assertRaises(ValueError):
                actions.validate(data)

    def test_lists_are_separate_and_keep_order(self):
        visit = plan("jester=Lucky Potion*1@7; mari=Lucky Potion*2@100;Jester=Rune of Wind*1@9",
                     buy_budget=200, jester_budget=12)
        self.assertEqual(visit.buy["Mari"], actions.ShoppingList((actions.Order("Lucky Potion", 2, 100),), 200))
        self.assertEqual(visit.buy["Jester"], actions.ShoppingList(
            (actions.Order("Lucky Potion", 1, 7), actions.Order("Rune of Wind", 1, 9)), 12))


class ShopChecks(TestCase):
    def test_prices_require_a_single_matching_currency(self):
        for shop, line, expected in (("Mari", "Purchase ($1,500)", 1500), ("Mari", "99 coins", 99),
                                     ("Jester", "100P", 100), ("Jester", "Price: 1,000 Dark Points", 1000),
                                     ("Jester", "Purchase (100 P)", 100)):
            with self.subTest(line=line):
                self.assertEqual(inv.price([line], shop), expected)
                self.assertIsNone(inv.price([line], "Jester" if shop == "Mari" else "Mari"))
                self.assertIsNone(inv.price([line], "Rin"))
        for shop in ("Mari", "Jester"):
            valid = "100P" if shop == "Jester" else "$100"
            for bad in ("1 FP", "10 XP", "1 Void Coin", "2 Robux", "5 tokens", "Exchange", "100",
                        "5Robux", "1VoidCoin", "5tokens", "90DP", "5DarkPoints", "100FP",
                        "1,23P", "-2P", "1.5P", "$1P", "100P + 5 Coins", "Price $100 + $10",
                        "+ 100 Gems", "+ 100 Gold", "x10", "×10", "Pack of 10"):
                with self.subTest(shop=shop, line=bad):
                    self.assertIsNone(inv.price([bad], shop))
                    self.assertIsNone(inv.price([valid, bad], shop))

    def test_only_header_text_can_select_a_merchant(self):
        with patch.object(self.view, "box", side_effect=self.box):
            for lines, expected in ((["mari"], "Mari"), (["jester’s", "shop"], "Jester"),
                                    (["merchant: mari"], "Mari"), ([], None), (["rin"], None),
                                    (["mari", "jester"], None), (["mari has arrived"], None)):
                with self.subTest(lines=lines), patch.object(inv, "_field", return_value=lines) as read:
                    self.assertEqual(inv.merchant_name(), expected)
                    read.assert_called_once_with(self.view, self.header)

    def test_only_one_product_and_price_per_card(self):
        for item in actions.PRODUCTS:
            with self.subTest(item=item), patch.object(inv, "_field", return_value=[item, "$10"]):
                self.assertTrue(inv._card_matches(self.view, "sample", item))
        for extra in ("+$100", "x10", "10 coins", "Lucky Potion", "Lucky Potion L", "Speed Potion"):
            with self.subTest(extra=extra), patch.object(inv, "_field", return_value=["Lucky Potion", "$10", extra]):
                self.assertFalse(inv._card_matches(self.view, "sample", "Lucky Potion"))

    # Rectangles at a sample client size. The header excludes item names, chat and the close button.
    header = (579, 221, 1196, 248)
    detail = (735, 248, 1211, 396)
    choose = (604, 495)
    pay = (664, 455)
    maximum = (1090, 455)
    close = (1200, 238)

    def box(self, name):
        return {"merchantShopProductListRoot": (579, 463, 1213, 498), inv._CLOSE: (1196, 221, 1216, 241),
                inv._DETAIL: self.detail, inv._PURCHASE: (583, 425, 992, 458),
                inv._MAX: (1070, 425, 1170, 458),
                "merchantShopItem[1]": (579, 463, 706, 498)}.get(name)

    def setUp(self):
        self.view = Mock(window=Window("client", 0, 0, 3440, 1440))
        self.view.box.side_effect = self.box
        self.enterContext(patch("game.take_foreground", return_value=self.view.window))
        self.enterContext(patch("game.daily_state", return_value=None))
        self.name = "jester"
        self.cost = "10P"
        self.title = ["lucky potion"]
        self.panel = ["lucky potion"]
        self.button = ["purchase"]
        self.quantity = "1"
        self.stock = 5
        self.enterContext(patch.object(inv.merchant_offer, "stock", side_effect=lambda view, **kw: self.stock))
        self.receipt = []
        self.clicks = []
        self.closed = False
        self.visit = plan("Mari=Lucky Potion*1@50;Jester=Lucky Potion*2@10", buy_budget=50, jester_budget=10)
        self.enterContext(patch.object(inv.points, "merchant_panel", return_value=self.view))
        self.enterContext(patch.object(inv, "_field", side_effect=lambda view, key: self.read(key)))
        self.enterContext(patch.object(inv, "_shop_reply", side_effect=lambda: self.receipt))
        self.enterContext(patch.object(game, "move_to"))
        self.enterContext(patch.object(game, "held"))
        self.enterContext(patch.object(game.desktop, "click_at", side_effect=self.click))
        self.enterContext(patch.object(inv, "wait", side_effect=lambda check, *a, **k: check()))

    def read(self, area):
        if self.closed:
            return []
        if area == self.header:
            return [self.name]
        if area == inv._AMOUNT:
            return [self.quantity]
        if area == inv._PURCHASE:
            return self.button
        if area == "merchantShopSetToMaxButton":
            return ["max"]
        if area == self.detail:
            return self.panel + [self.cost]
        if isinstance(area, tuple) and area[:3] == self.detail[:3]:
            return self.title
        return ["lucky potion"]

    def click(self, x, y):
        self.clicks.append((x, y))
        if (x, y) == self.pay:
            self.receipt = ["purchased lucky potion for " + self.cost.lower()]
        if (x, y) == self.close:
            self.closed = True
        return True

    def max_payment(self, count="5", total="50P", *, budget=50, receipt=None, hover=None):
        self.cost, self.quantity, self.name = "10P", "1", "jester"
        self.receipt, self.clicks = [], []

        def clicked(x, y):
            self.clicks.append((x, y))
            if (x, y) == self.maximum:
                self.quantity, self.cost = count, total
            elif (x, y) == self.pay:
                self.receipt = [receipt or "purchased 5x lucky potion for 50p"]
            return True

        def move(x, y, **kwargs):
            if hover and (x, y) == self.pay:
                hover()

        order = actions.Order("Lucky Potion", 1, 10, set_to_max=True)
        with patch.object(game.desktop, "click_at", side_effect=clicked), patch.object(game, "move_to", side_effect=move):
            return inv._buy_one("Jester", order, budget, active)

    def test_max_pays_once_only_for_verified_batch(self):
        self.assertEqual(self.max_payment(), 50)
        self.assertEqual(self.clicks, [self.maximum, self.pay])
        self.stock = 15
        self.assertEqual(self.max_payment("15", "150P", budget=150, receipt="purchased x15 lucky potion for 150p"), 150)
        self.assertEqual(self.clicks, [self.maximum, self.pay])

    def test_max_does_not_pay_if_quantity_or_total_is_uncertain_or_over_budget(self):
        for count, total, budget in (("5", "50P", 49), ("5", "10P", 50), ("1", "10P", 50),
                                     ("5", "51P", 100), ("5", "50 Coins", 100), ("5", "50 Robux", 100),
                                     ("5", "50P + 5", 100), ("0", "0P", 100), ("5x", "50P", 50),
                                     ("+5", "50P", 50), ("05", "50P", 50), ("", "50P", 50)):
            with self.subTest(count=count, total=total, budget=budget):
                self.assertEqual(self.max_payment(count, total, budget=budget), 0)
                self.assertEqual(self.clicks, [] if budget < 50 else [self.maximum])
        self.assertEqual(self.max_payment(budget=9), 0)
        self.assertFalse(self.clicks)

    def test_max_revalidates_quantity_price_and_shop_after_moving(self):
        self.assertEqual(self.max_payment(hover=lambda: setattr(self, "stock", 4)), 0)
        self.assertEqual(self.clicks, [self.maximum])
        self.stock = 5
        for field, value in (("quantity", "1"), ("quantity", "6"), ("cost", "51P"), ("name", "mari")):
            with self.subTest(field=field):
                self.assertEqual(self.max_payment(hover=lambda: setattr(self, field, value)), 0)
                self.assertEqual(self.clicks, [self.maximum])

    def test_max_requires_batch_receipt_and_never_retries(self):
        for bad in ("purchased lucky potion", "purchased x4 lucky potion for 50p",
                    "purchased 5x lucky potion for 50 coins", "purchased x5 lucky potion l for 50p",
                    "purchased x5 lucky potion for 51p"):
            with self.subTest(bad=bad), self.assertRaises(game.DialogError):
                self.max_payment(receipt=bad)
            self.assertEqual(self.clicks, [self.maximum, self.pay])

    def test_same_item_uses_only_the_identified_shops_budget(self):
        report = Mock()
        self.visit.visit(active, report)
        self.assertEqual(self.clicks, [self.choose, self.pay, self.close])
        self.assertIn("Jester", report.call_args.args[0])
        self.assertIn("−10 Dark Points", report.call_args.args[0])
        self.assertFalse(self.visit.due())

    def test_hover_can_hide_a_shop_when_the_close_click_is_dropped(self):
        # The cursor covers a corner, making the shop invisible to the
        # detector until it moves off the header. A dropped click must stop.
        def uncover(w):
            self.assertEqual(w, self.view.window)
            self.assertEqual(self.clicks[-1], self.close)
            self.closed = False

        with patch.object(game, "park_pointer", side_effect=uncover) as park:
            with self.assertRaises(game.DialogError):
                self.visit.visit(active, Mock())
            park.assert_called_once()
        self.assertEqual(self.clicks, [self.choose, self.pay, self.close])

    def test_mari_uses_coins_only(self):
        self.name, self.cost = "mari's shop", "$50"
        report = Mock()
        self.visit.visit(active, report)
        self.assertEqual(self.clicks, [self.choose, self.pay, self.close])
        self.assertIn("−50 Coins", report.call_args.args[0])

    def test_no_input_for_other_or_unknown_merchant(self):
        for self.name in ("jester", "rin", "", "merchant"):
            visit = plan("Mari=Lucky Potion*1@1", buy_budget=1)
            with self.subTest(name=self.name), self.assertRaises(game.DialogError):
                visit.visit(active, Mock())
            self.assertFalse(visit.due())
            self.assertFalse(self.clicks)

    def test_changed_merchant_at_final_check_prevents_payment_and_close(self):
        def switch(x, y, **kwargs):
            if (x, y) == self.pay:
                self.name = "mari"

        with patch.object(game, "move_to", side_effect=switch), self.assertRaises(game.DialogError):
            self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose])
        self.assertFalse(self.visit.due())

    def test_wrong_currency_amount_or_price_blocks_payment(self):
        for self.cost, self.quantity in (("$10", "1"), ("10 Coins", "1"), ("10P", "2"), ("11P", "1")):
            with self.subTest(cost=self.cost, quantity=self.quantity):
                self.assertEqual(inv.quote("Lucky Potion", "Jester"), 11 if self.cost == "11P" else None)
                self.assertEqual(inv._buy_one("Jester", actions.Order("Lucky Potion", 1, 10), 10, active), 0)
                self.assertFalse(self.clicks)

    def test_currency_changed_during_pointer_move_cannot_spend(self):
        def switch(x, y, **kwargs):
            if (x, y) == self.pay:
                self.cost = "$10"

        with patch.object(game, "move_to", side_effect=switch):
            self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose, self.close])
        self.assertFalse(self.visit.due())

    def test_budget_does_not_transfer_from_mari_to_jester(self):
        visit = plan("Jester=Lucky Potion*1@20;Mari=Lucky Potion*1@50", buy_budget=50, jester_budget=9)
        visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose, self.close])

    def test_purchase_label_replaced_by_dialog_cannot_authorize_payment(self):
        def dialog(x, y, **kwargs):
            if (x, y) == self.pay:
                self.button = ["purchase", "confirm"]

        with patch.object(game, "move_to", side_effect=dialog), self.assertRaises(game.DialogError):
            self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose])

    def test_one_price_broken_into_two_ocr_lines_on_the_button(self):
        self.button = ["purchase", "(10P)"]
        self.cost = "A basic potion."
        self.assertEqual(inv.quote("Lucky Potion", "Jester"), 10)

    def test_conflicting_title_or_extra_currency_in_panel_prevents_payment(self):
        examples = [
            (["lucky potion", "xl"], ["lucky potion"]),
            (["lucky potion"], ["speed potion"]),
            (["lucky potion"], []),
            (["lucky potion"], ["lucky potion", "l"]),
            (["lucky potion"], ["lucky potion", "lucky potion xl"]),
            (["lucky potion"], ["lucky potion", "speed potion"]),
            (["lucky potion"], ["lucky potion", "lucky potion"]),
        ]
        examples.extend((["lucky potion"], ["lucky potion", extra]) for extra in
                        ("5Robux", "1VoidCoin", "5tokens", "90DP", "5DarkPoints", "100FP"))
        for self.title, self.panel in examples:
            with self.subTest(title=self.title, panel=self.panel):
                self.closed = False
                self.receipt = []
                self.clicks.clear()
                visit = plan("Jester=Lucky Potion*1@10", jester_budget=10)
                visit.visit(active, Mock())
                self.assertEqual(self.clicks, [self.choose, self.close])

    def test_receipt_from_previous_purchase_blocks_input(self):
        self.receipt = ["purchased lucky potion for 10p"]
        with self.assertRaises(game.DialogError):
            self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose])
        self.assertFalse(self.visit.due())

    def test_receipt_appears_during_pointer_move_prevents_payment(self):
        def delayed_receipt(x, y, **kwargs):
            if (x, y) == self.pay:
                self.receipt = ["purchased lucky potion for 10p"]

        with patch.object(game, "move_to", side_effect=delayed_receipt), self.assertRaises(game.DialogError):
            self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose])
        self.assertFalse(self.visit.due())

    def test_receipt_in_other_currency_does_not_authorize_another_purchase(self):
        with patch.object(inv, "_shop_reply", side_effect=[[], [], ["purchased lucky potion for 10 coins"]]):
            with self.assertRaises(game.DialogError):
                self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose, self.pay])
        self.assertFalse(self.visit.due())

    def test_wrapped_receipt_must_match_currency_quantity_and_tier(self):
        for tail in ("xl", "for 10 coins", "for 11p", "x2", "for 1 void coin"):
            visit = plan("Jester=Lucky Potion*2@10", jester_budget=20)
            self.clicks.clear()
            with (self.subTest(tail=tail), patch.object(inv, "_shop_reply", side_effect=[
                    [], [], ["purchased lucky potion", tail], [], [], [], ["purchased lucky potion"]]),
                  self.assertRaises(game.DialogError)):
                visit.visit(active, Mock())
            self.assertEqual(self.clicks, [self.choose, self.pay])
            self.assertFalse(visit.due())

    def test_valid_wrapped_receipt_allows_budgeted_purchase(self):
        with patch.object(inv, "_shop_reply", side_effect=[[], [], ["purchased lucky potion", "for 10p!"]]):
            self.visit.visit(active, Mock())
        self.assertEqual(self.clicks, [self.choose, self.pay, self.close])
