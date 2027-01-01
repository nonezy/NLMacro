"""Simulations only. No desktop, input events, network or real player data."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import numpy as np

import event_actions as actions
import event_crafting as crafting
from linux_desktop import Window
import event_inventory as inventory
import game
import points
import season


def running():
    return False


class Rules(unittest.TestCase):
    def test_dust_requires_an_explicit_jester_order_and_budget(self):
        config = dict(merchant_buy=True, buy_rules="Jester=Rune of Dust*1@50", jester_budget=50)
        visit, = actions.make_visits(config, Mock(), False)
        self.assertEqual(visit.buy, {"Jester": actions.ShoppingList((actions.Order("Rune of Dust", 1, 50),), 50)})
        with self.assertRaises(ValueError):
            actions.validate(dict(config, buy_rules="Mari=Rune of Dust*1@50", buy_budget=50))
        with self.assertRaises(ValueError):
            actions.validate(dict(config, jester_budget=0))

    def test_inactive_or_only_route_never_visits(self):
        for config in ({}, {"craft_route": True}, {"auto_pop": False, "pop_rules": "nonsense"}):
            self.assertEqual(actions.make_visits(config, Mock(), False), [])

    def test_monitor_ignores_saved_resource_flags(self):
        args = SimpleNamespace(mode="monitor")
        season.runner_options(args, dict(season.DEFAULTS, auto_heavenly_fp=True, merchant_buy=True))
        self.assertEqual(args.event_settings, {})

    def test_missing_bad_or_duplicate_rules_are_rejected_before_visiting(self):
        configs = [
            {"auto_pop": "true", "pop_rules": "GLITCHED=Lucky Potion*1"},
            {"auto_pop": True, "pop_rules": "GLITCHED=Lucky Potion*1;glitched=LUCKY Potion*1"},
            {"auto_pop": True, "pop_rules": "=Lucky Potion*1"},
            {"auto_pop": True, "pop_rules": "NORMAL=Godly Potion*1"},
            {"auto_pop": True, "pop_rules": "NORMAL=Lucky Potion*101"},
            {"auto_craft": True, "craft_rules": "Fortune Potion*1"},
            {"auto_craft": True, "craft_rules": "Heavenly Potion*0"},
            {"merchant_buy": True, "buy_rules": "Mari=Lucky Potion*1@100"},
            {"merchant_buy": True, "buy_rules": "Mari=Lucky Potion*1@100", "buy_budget": True},
            {"merchant_buy": True, "buy_rules": "Mari=Lucky Potion*1", "buy_budget": 500},
            {"merchant_buy": True, "buy_rules": "Mari=Lucky Potion*@99", "buy_budget": 500},
            {"merchant_buy": True, "buy_rules": "Mari=Lucky Potion*1@1.5", "buy_budget": 500},
            {"merchant_buy": True, "buy_rules": "Mari=Lucky Potion*1@1", "buy_budget": 500, "auto_heavenly_fp": True},
        ]
        for config in configs:
            with self.subTest(config=config), self.assertRaises(ValueError):
                actions.validate(config)

    def test_legacy_heavenly_never_authorizes_a_purchase_or_changes_manual_queue(self):
        config = dict(auto_heavenly=True)
        self.assertFalse(actions.make_visits(config, Mock(), False))
        config.update(auto_craft=True, craft_rules="Fortune Potion I*1; heavenly potion * 2")
        visit, = actions.make_visits(config, Mock(), True)
        self.assertFalse(visit.buy)
        self.assertEqual(visit.craft, [actions.Order("Fortune Potion I", 1), actions.Order("Heavenly Potion", 2)])

    def test_pop_requires_matching_biome_and_does_not_repeat_after_rejoin(self):
        config = dict(auto_pop=True, pop_rules="GLITCHED=Heavenly Potion*1;RAINY=Lucky Potion*2")
        current = Mock(return_value=None)
        visit, = actions.make_visits(config, current, False)
        self.assertFalse(visit.due())
        current.return_value = "[EVENT] Glitched"
        self.assertTrue(visit.due())
        with patch.object(inventory, "consume") as consume:
            visit.visit(lambda: True, Mock())
            consume.assert_not_called()
            visit.visit(running, Mock())
            self.assertTrue(consume.call_args.args[1]())
            self.assertEqual(consume.call_args.args[0], [actions.Order("Heavenly Potion", 1)])
            current.return_value = "RAINY"
            self.assertFalse(consume.call_args.args[1]())
            visit.visit(running, Mock())
            self.assertEqual(consume.call_args.args[0], [actions.Order("Lucky Potion", 2)])
        current.return_value = "GLITCHED"
        self.assertFalse(visit.due())

    def test_lost_purchase_is_never_replayed(self):
        config = dict(merchant_buy=True, buy_rules="Mari=Lucky Potion*1@20", buy_budget=20)
        visit, = actions.make_visits(config, Mock(), True)
        with patch.object(inventory, "purchase", side_effect=game.DialogError("timeout")):
            with self.assertRaises(game.DialogError):
                visit.visit(running, Mock())
        self.assertFalse(visit.due())


class Inventory(unittest.TestCase):
    def test_use_hover_keeps_the_word_visible_during_the_last_check(self):
        box = (522, 469, 613, 495)
        with (patch.object(points, "box", return_value=box),
              patch.object(inventory, "stack", return_value=3),
              patch.object(inventory, "selected_potion", return_value=True),
              patch.object(game, "move_to") as move,
              patch.object(game.desktop, "click_at", return_value=False) as click):
            self.assertFalse(inventory._consume_one(0, "Lucky Potion", running))
            click.assert_called_once_with(536, 479)
            self.assertEqual(move.call_args.args, click.call_args.args)

    def test_compact_effect_uses_only_two_complete_lines(self):
        amount, use = (426, 469, 516, 495), (522, 469, 613, 495)
        first = "Gives you 5 minutes of [Fortune I]"
        second = "[Fortune Il]: +75% Luck"
        with (patch.object(game, "grab", return_value=np.zeros((35, 234, 3), np.uint8)),
              patch.object(inventory, "_effect_tag", return_value=True) as tags,
              patch.object(inventory.ocr, "read_word") as read,
              patch.object(inventory.ocr, "read_lines", return_value=[])):
            for a, b, expected in ((first, second, True), (first, second.replace("75", "50"), False),
                                   (first.replace("5", "15"), second, False),
                                   (first, second.replace("Il", "III"), False),
                                   (first, second+" L", False)):
                read.side_effect = [a, b]
                self.assertEqual(inventory._ranked_effect(amount, use, "Fortune", "II"), expected)
            tags.return_value = False
            read.reset_mock()
            self.assertFalse(inventory._ranked_effect(amount, use, "Fortune", "II"))
            read.assert_not_called()

    def test_900p_lucky_uses_the_effect_without_part_of_the_next_heading(self):
        boxes = {"inventoryUseAmount": (426,469,516,495), "inventoryUseButton": (522,469,613,495)}
        with (patch.object(points, "box", side_effect=boxes.get),
              patch.object(game, "items_shown", return_value=True),
              patch.object(game, "use_lit", return_value=True),
              patch.object(game, "find_item", return_value=(1, [])),
              patch.object(inventory, "_preview_names", return_value=[]),
              patch.object(game, "grab", return_value=np.zeros((35,234,3), np.uint8)),
              patch.object(game, "selected_description", return_value="unreadable Tota"),
              patch.object(inventory.ocr, "read_word") as read):
            for duration in ("1 minute", "5 minutes", "10 minutes", "11 minutes"):
                read.side_effect = [f"Gives you {duration} of [Lucky]", "[Lucky]: +25% Luck"]
                self.assertEqual(inventory._potion_identity(1, "Lucky Potion"), duration == "1 minute")

    def test_lucky_potion_stars_need_a_full_independent_two_line_read(self):
        boxes = {"inventoryUseAmount": (426,469,516,495), "inventoryUseButton": (522,469,613,495)}
        text = ["Gives you 1 minute of [Lucky]", "[Lucky]: +25% Luck"]
        with (patch.object(points, "box", side_effect=boxes.get),
              patch.object(game, "items_shown", return_value=True),
              patch.object(game, "use_lit", return_value=True),
              patch.object(game, "find_item", return_value=(1, [])),
              patch.object(inventory, "_preview_names", return_value=[]),
              patch.object(game, "grab", return_value=np.full((35,234,3), 180, np.uint8)),
              patch.object(inventory.ocr, "read_word") as split,
              patch.object(inventory.ocr, "read_lines") as full):
            for words, expected in ((text, True), ([text[0].replace("1", "5"), text[1]], False),
                                    (text + ["XL"], False)):
                split.side_effect = [text[0], text[1] + "***"]
                full.return_value = words
                self.assertEqual(inventory._potion_identity(1, "Lucky Potion"), expected)
            split.side_effect = [text[0].replace("1", "10"), text[1] + "***"]
            full.return_value = text
            self.assertFalse(inventory._potion_identity(1, "Lucky Potion"))

    def test_measured_nine_pixel_rank_strokes_in_a_26_pixel_layout(self):
        row = np.zeros((16, 220), np.uint8)
        row[5:12, 162:194] = 155
        row[3:12, 199:201] = row[3:12, 203:205] = 155
        row[2:12, 208:209] = 155
        self.assertTrue(inventory._effect_tag(row, 26, 2))
        self.assertFalse(inventory._effect_tag(row, 26, 1))
        self.assertFalse(inventory._effect_tag(row, 26, 3))

    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))

    def test_stack_includes_prefix_on_wide_count_but_rejects_bare_digits(self):
        with (patch.object(game, "find_item", return_value=(0, [])),
              patch.object(points, "box", return_value=(100, 50, 169, 119)),
              patch.object(game, "grab", return_value=np.full((18, 58, 3), 205, np.uint8)) as grab,
              patch.object(inventory.ocr, "read_word", side_effect=["x19087", "9087", "x1,2"])):
            self.assertEqual(inventory.stack(0, "Lucky Potion"), 19087)
            grab.assert_called_once_with((106, 96, 164, 114))
            self.assertIsNone(inventory.stack(0, "Lucky Potion"))
            self.assertIsNone(inventory.stack(0, "Lucky Potion"))

    def test_short_count_removes_dim_background_but_keeps_prefix(self):
        image = np.full((14, 58, 3), 38, np.uint8)
        image[4:11, 34:50] = 220
        with (patch.object(game, "find_item", return_value=(0, [])),
              patch.object(points, "box", return_value=(100, 50, 169, 119)),
              patch.object(game, "grab", return_value=image) as grab,
              patch.object(inventory.ocr, "read_word", return_value="x527") as read):
            self.assertEqual(inventory.stack(0, "Haste Potion II"), 527)
            filtered = read.call_args.args[0]
            self.assertEqual(filtered.shape, (44, 80, 3))
            self.assertLess(filtered[:, :4].max(), 5)  # cubic interpolation at the padded edge
            self.assertGreater(filtered.max(), 200)
            self.assertEqual(image[0, 0, 0], 38)
            grab.return_value = np.zeros_like(image)
            self.assertIsNone(inventory.stack(0, "Haste Potion II"))
            grab.return_value = None
            self.assertIsNone(inventory.stack(0, "Haste Potion II"))

    def test_ranked_preview_requires_card_amount_duration_colour_and_bonus(self):
        pane = np.zeros((37, 266, 3), dtype=np.uint8)

        def tags(colour, first, second):
            pane.fill(0)
            for x, y, rank in ((144, 5, first), (8, 21, second)):
                pane[y:y + 7, x:x + 35] = colour
                start = x + 40
                for i in range(rank):
                    pane[y:y + 9, start + 4 * i:start + 4 * i + 2] = colour
                bracket = start + 4 * rank + 1
                pane[y - 1:y + 11, bracket:bracket + 2] = colour

        blue, green = (30, 100, 210), (31, 79, 35)
        tags(blue, 2, 2)
        with (patch.object(points, "box", return_value=(20, 200, 80, 230)),
              patch.object(game, "items_shown", return_value=True),
              patch.object(game, "use_lit", return_value=True),
              patch.object(game, "controller_amount_one", return_value=True) as one,
              patch.object(inventory, "_preview_names", return_value=[]) as title,
              patch.object(game, "find_item", return_value=(1, [])),
              patch.object(game, "grab", return_value=pane),
              patch.object(inventory.ocr, "read_lines") as read):
            item = "Haste Potion II"
            exact = ["Gives you 5 minutes of [Haste I]", "[Haste Il]: +25% Roll Speed"]
            for line in ("[Haste I]: +20% Roll Speed", "[Haste II]: +30% Roll Speed",
                         "[Haste III]: +25% Roll Speed", "[Fortune II]: +25% Roll Speed"):
                read.return_value = [exact[0], line]
                self.assertFalse(inventory.selected_potion(1, item))
            read.return_value = [exact[0].replace("5", "15"), exact[1]]
            self.assertFalse(inventory.selected_potion(1, item))
            read.return_value = exact
            self.assertFalse(inventory.selected_potion(0, item))
            self.assertTrue(inventory.selected_potion(1, item))
            for first, second in ((1, 1), (2, 1), (1, 2), (3, 3), (2, 3)):
                tags(blue, first, second)
                self.assertFalse(inventory.selected_potion(1, item))
            tags(blue, 2, 2)
            title.return_value = ["Haste Potion III"]
            self.assertFalse(inventory.selected_potion(1, item))
            title.return_value = []
            one.return_value = False
            self.assertFalse(inventory.selected_potion(1, item))
            one.return_value = True
            read.return_value = ["Gives you 5 minutes of [Fortune Ill]", "[Fortune III]:+100% Luck"]
            tags(blue, 3, 3)
            self.assertFalse(inventory.selected_potion(1, "Fortune Potion III"))
            tags(green, 3, 3)
            self.assertTrue(inventory.selected_potion(1, "Fortune Potion III"))
            correct = read.return_value
            read.side_effect = [["Gives you 5 minutes of [Fortune ]", "[Fortune I]: +100% Luck"], correct]
            self.assertTrue(inventory.selected_potion(1, "Fortune Potion III"))
            read.reset_mock()
            read.side_effect = [["Gives you 5 minutes of [Fortune ]", "[Haste I]: +100% Luck"], correct]
            self.assertFalse(inventory.selected_potion(1, "Fortune Potion III"))
            read.assert_called_once()
            read.side_effect = None
            pane[20:] = 0
            self.assertFalse(inventory.selected_potion(1, "Fortune Potion III"))

    def test_icon_only_900p_potion_needs_card_colour_and_both_exact_effect_reads(self):
        amount, use = (426, 469, 516, 495), (522, 469, 613, 495)
        frame = np.zeros((900, 1600, 3), np.uint8)
        bottle = frame[331:397, 495:545]
        bottle[:] = 255
        frame[510:555, 408:615] = 220
        text = ["Gives you [Heavenly]", "[Heavenly]: +150,000 Luck for Next 1", "Roll"]
        item = "Heavenly Potion"
        with (patch.object(points, "box", side_effect={"inventoryUseAmount": amount,
                                                      "inventoryUseButton": use}.get),
              patch.object(game, "items_shown", return_value=True),
              patch.object(game, "use_lit", return_value=True),
              patch.object(game, "controller_amount_one", return_value=True) as one,
              patch.object(inventory, "_preview_names", return_value=["?"]) as title,
              patch.object(game, "grab", side_effect=lambda b: frame[b[1]:b[3], b[0]:b[2]].copy()),
              patch.object(game, "find_item", return_value=(1, [])),
              patch.object(inventory.ocr, "read_lines", return_value=text) as read):
            self.assertTrue(inventory.selected_potion(1, item))
            self.assertEqual(read.call_count, 2)
            self.assertFalse(inventory.selected_potion(0, item))
            one.return_value = False
            self.assertFalse(inventory.selected_potion(1, item))
            one.return_value = True
            title.return_value = ["Godlike Potion"]
            self.assertFalse(inventory.selected_potion(1, item))
            title.return_value = []
            for bad in (text[:-1], [*text, "x2"], [text[0], text[1].replace("1", "2"), text[2]]):
                read.side_effect = [text, bad]
                self.assertFalse(inventory.selected_potion(1, item))
            read.side_effect = None
            bottle[:] = (255, 30, 30)
            self.assertFalse(inventory.selected_potion(1, item))
            bottle[:] = 0
            self.assertFalse(inventory.selected_potion(1, item))

    def test_heavenly_merged_word_still_needs_all_three_effect_rows(self):
        panel = np.zeros((274, 234, 3), np.uint8)
        panel[44:110, 92:142] = 255
        exact = ["Gives you [Heavenly]", "[Heavenly]: +150,000 Luck for Next 1", "Roll"]
        with (patch.object(game, "grab", return_value=panel),
              patch.object(inventory.ocr, "read_lines") as read,
              patch.object(inventory.ocr, "read_word") as word):
            for end in ("Roll", "Rolls", "Roll x2", ""):
                read.side_effect = [exact, ["Givesy you [Heavenly]", *exact[1:]]]
                word.side_effect = [*exact[:2], end]
                self.assertEqual(inventory._icon_effect((426,469,516,495), (522,469,613,495),
                                                        "Heavenly Potion"), end == "Roll")

    def test_only_a_matching_bottle_can_skip_ranked_title_ocr(self):
        image = np.zeros((210, 260, 3), np.uint8)
        y, x = np.indices(image.shape[:2])
        image[(x - 130)**2 + (y - 101)**2 <= 28**2] = (12, 244, 244)
        image[55:80, 119:141] = (145, 105, 78)
        with (patch.object(game, "grab", return_value=image),
              patch.object(inventory, "read_pixels", return_value=["Haste Potion I"]) as read):
            self.assertEqual(inventory._preview_names(None, "Haste Potion II"), [])
            self.assertIsNone(inventory._preview_names(None, "Fortune Potion I"))
            read.assert_not_called()
            image[152:165, 72:187] = 200
            self.assertEqual(inventory._preview_names(None, "Haste Potion II"), ["Haste Potion I"])
            read.assert_called_once()

    def test_ordinary_preview_suppresses_dim_scenery_but_preserves_label(self):
        image = np.full((210, 260, 3), 36, np.uint8)
        image[36:60, 25:120] = (32, 63, 76)
        image[65:91, 62:138] = (93, 185, 87)
        with (patch.object(game, "grab", return_value=image) as grab,
              patch.object(inventory, "read_pixels", return_value=["Lucky Potion XL"]) as read):
            box = (457, 320, 717, 530)
            self.assertEqual(inventory._preview_names(box, "Lucky Potion"), ["Lucky Potion XL"])
            filtered = read.call_args.args[0]
            self.assertEqual(filtered[0, 0].tolist(), [0, 0, 0])
            self.assertEqual((filtered[:, :, 1] == 185).sum(), 26 * 76)
            self.assertFalse((filtered[:, :, 1] == 63).any())
            self.assertEqual(image[0, 0, 0], 36)
            grab.return_value = None
            self.assertIsNone(inventory._preview_names(box, "Speed Potion"))

    def test_icon_only_pane_requires_matching_card_duration_and_amount(self):
        with (patch.object(points, "box", return_value=(20, 200, 80, 220)),
              patch.object(game, "items_shown", return_value=True),
              patch.object(game, "use_lit", return_value=True),
              patch.object(game, "controller_amount_one", return_value=True) as one,
              patch.object(inventory, "_preview_names", return_value=[]) as title,
              patch.object(game, "find_item", return_value=(0, [])),
              patch.object(game, "selected_description") as description):
            ordinary = "Gives you 1 minute of [Lucky]  [Lucky]: +25% Luck"
            for other in ("5 minutes", "10 minutes", "11 minutes", "1O minutes", ""):
                description.return_value = ordinary.replace("1 minute", other)
                self.assertFalse(inventory.selected_potion(0, "Lucky Potion"))
            description.return_value = ordinary
            self.assertTrue(inventory.selected_potion(0, "Lucky Potion"))
            self.assertFalse(inventory.selected_potion(0, "Speed Potion"))
            description.return_value = ordinary + " TotalLuck"
            self.assertTrue(inventory.selected_potion(0, "Lucky Potion"))
            for other in (ordinary + " Total Luck XL", ordinary + " Extra",
                          ordinary.replace("1 minute", "5 minutes") + " Total Luck"):
                description.return_value = other
                self.assertFalse(inventory.selected_potion(0, "Lucky Potion"))
            speed = "Givesy you 1 minute of [Quick Roll] [QuickRoll]:+10%RollSpeed"
            for text in (speed, speed.replace("Givesy", "Gives")):
                description.return_value = text
                self.assertTrue(inventory.selected_potion(0, "Speed Potion"))
                self.assertFalse(inventory.selected_potion(0, "Lucky Potion"))
                description.return_value = text.replace("1 minute", "5 minutes")
                self.assertFalse(inventory.selected_potion(0, "Speed Potion"))
            description.return_value = ordinary
            self.assertFalse(inventory.selected_potion(1, "Lucky Potion"))
            title.return_value = ["Lucky Potion XL"]
            self.assertFalse(inventory.selected_potion(0, "Lucky Potion"))
            title.return_value = ["Lucky Potion"]
            self.assertTrue(inventory.selected_potion(0, "Lucky Potion"))
            description.return_value = ordinary.replace("1 minute", "10 minutes")
            self.assertFalse(inventory.selected_potion(0, "Lucky Potion"))
            description.return_value = ordinary
            title.return_value = []
            one.return_value = False
            self.assertFalse(inventory.selected_potion(0, "Lucky Potion"))

    def test_pointer_avoids_name_then_parks_before_reading_count(self):
        order = actions.Order("Lucky Potion", 1)
        with (patch.object(game, "open_by_click", return_value=True),
              patch.object(game, "select_items", return_value=True),
              patch.object(game, "search_item", return_value=0),
              patch.object(game, "inventory_shown", return_value=False),
              patch.object(game, "find_item", return_value=(0, [])) as find,
              patch.object(game, "desktop") as desktop,
              patch.object(game, "held"), patch.object(game, "park_pointer") as park,
              patch.object(points, "box", return_value=(642, 431, 711, 500)),
              patch.object(inventory, "click", side_effect=lambda box, halt, check: check()) as click,
              patch.object(inventory, "prepare_amount", return_value=True) as prepare,
              patch.object(inventory, "_consume_one", return_value=True) as use):
            inventory.consume([order], lambda: True, running, Mock())
            l, t, r, b = click.call_args.args[0]
            self.assertTrue(650 < (l+r)//2 < 703 and 479 < (t+b)//2 < 492)
            park.assert_called_once_with(desktop.require_foreground.return_value)
            prepare.assert_called_once()
            use.assert_called_once()
            find.return_value = (1, [])
            inventory.consume([order], lambda: True, running, Mock())
            prepare.assert_called_once()
            use.assert_called_once()

    def test_pop_large_order_stops_on_change_or_unverified_use(self):
        order = actions.Order("Lucky Potion", 100)
        with (patch.object(game, "open_by_click", return_value=True),
              patch.object(game, "select_items", return_value=True),
              patch.object(game, "search_item", return_value=0),
              patch.object(game, "inventory_shown", return_value=False),
              patch.object(game, "desktop"), patch.object(game, "held"), patch.object(game, "park_pointer"),
              patch.object(points, "box", return_value=(642, 431, 711, 500)),
              patch.object(inventory, "click", return_value=True),
              patch.object(inventory, "prepare_amount", return_value=True) as prepare,
              patch.object(inventory, "_consume_one", return_value=True) as use):
            inventory.consume([order], lambda: True, running, Mock())
            self.assertEqual(use.call_count, 100)
            prepare.assert_called_once()
            use.reset_mock()
            inventory.consume([order], lambda: use.call_count < 12, running, Mock())
            self.assertEqual(use.call_count, 12)
            use.reset_mock()
            use.side_effect = [True] * 8 + [False]
            inventory.consume([order, order], lambda: True, running, Mock())
            self.assertEqual(use.call_count, 9)
            prepare.reset_mock()
            prepare.return_value = False
            use.reset_mock()
            inventory.consume([order, order], lambda: True, running, Mock())
            prepare.assert_called_once()
            use.assert_not_called()

    def test_exact_names_only(self):
        self.assertTrue(inventory.matches("Lucky Potion | Common", "Lucky Potion"))
        self.assertFalse(inventory.matches("Lucky Potion XL | Rare", "Lucky Potion"))
        self.assertFalse(inventory.matches("Haste Potion II", "Haste Potion I"))

    def test_click_cancelled_on_last_moment_change(self):
        with patch.object(game, "move_to"), patch.object(game.desktop, "click_at") as click:
            self.assertFalse(inventory.click((1, 2, 3, 4), running, lambda: False))
            self.assertFalse(inventory.click((1, 2, 3, 4), Mock(side_effect=[False, False, True])))
            click.assert_not_called()

    def test_wrong_item_or_quantity_refuses_spend(self):
        with (patch.object(inventory, "stack", return_value=3),
              patch.object(inventory, "selected_potion", return_value=False),
              patch.object(inventory, "click") as click):
            self.assertFalse(inventory._consume_one(0, "Lucky Potion", running))
            click.assert_not_called()

    def test_ranked_stock_retries_only_observation_not_use(self):
        with (patch.object(game, "held") as held,
              patch.object(inventory, "stack", side_effect=[None, 4, 4]),
              patch.object(inventory, "selected_potion", return_value=True),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(game, "move_to"),
              patch.object(game.desktop, "click_at", return_value=False) as click):
            self.assertFalse(inventory._consume_one(0, "Haste Potion III", running))
            held.assert_called_once()
            click.assert_called_once()

    def test_ranked_recheck_stops_on_changed_stock_or_unverified_preview(self):
        for counts in ([4, 5], [4, None], [None, None], [4, 4]):
            with (patch.object(game, "held"),
                  patch.object(inventory, "stack", side_effect=counts),
                  patch.object(inventory, "selected_potion", return_value=False),
                  patch.object(inventory, "click") as click):
                self.assertFalse(inventory._consume_one(0, "Fortune Potion I", running))
                click.assert_not_called()

    def test_stop_during_ranked_recheck_does_not_read_or_use_again(self):
        stopped = Mock(return_value=False)
        def cancel(_):
            stopped.return_value = True
        with (patch.object(game, "held", side_effect=cancel),
              patch.object(inventory, "stack", return_value=None) as stack,
              patch.object(inventory, "click") as click):
            self.assertFalse(inventory._consume_one(0, "Fortune Potion II", stopped))
            stack.assert_called_once()
            click.assert_not_called()

    def test_change_during_use_guard_aborts(self):
        with (patch.object(inventory, "stack", side_effect=[3, 2]),
              patch.object(inventory, "selected_potion", return_value=True),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(game, "move_to"), patch.object(game.desktop, "click_at") as click):
            self.assertFalse(inventory._consume_one(0, "Lucky Potion", running))
            click.assert_not_called()

    def test_temporary_preview_loss_after_hover_rechecks_before_one_click(self):
        for amount, counts, recovered, clicks in (
                (True, [12, 12, 12, 11], True, 1),
                (True, [12, 12, 11], True, 0),
                (True, [12, 11], True, 0),
                (True, [12, 12], False, 0),
                (False, [12], True, 0)):
            with (self.subTest(amount=amount, counts=counts, recovered=recovered),
                  patch.object(inventory, "stack", side_effect=counts),
                  patch.object(inventory, "selected_potion", side_effect=[True, False, recovered]),
                  patch.object(game, "controller_amount_one", return_value=amount),
                  patch.object(points, "box", return_value=(0, 0, 20, 20)),
                  patch.object(game, "held"), patch.object(game, "move_to"),
                  patch.object(game.desktop, "click_at", return_value=True) as click,
                  patch.object(game, "items_shown", return_value=True)):
                self.assertIs(inventory._consume_one(0, "Lucky Potion", running), bool(clicks))
                self.assertEqual(click.call_count, clicks)

    def test_missing_response_never_retries(self):
        with (patch.object(inventory, "stack", return_value=3),
              patch.object(inventory, "selected_potion", return_value=True),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(inventory, "click", return_value=True) as click,
              patch.object(game, "items_shown", return_value=True),
              patch.object(inventory, "wait", side_effect=lambda check, halt: check())):
            self.assertIsNone(inventory._consume_one(0, "Lucky Potion", running))
            click.assert_called_once()

    def test_confirmed_one_unit_decrease(self):
        with (patch.object(inventory, "stack", side_effect=[3, 3, 2]),
              patch.object(inventory, "selected_potion", return_value=True),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(game, "move_to"), patch.object(game.desktop, "click_at", return_value=True) as click,
              patch.object(game, "items_shown", return_value=True)):
            self.assertTrue(inventory._consume_one(0, "Lucky Potion", running))
            click.assert_called_once_with(3, 7)


class Merchant(unittest.TestCase):
    def setUp(self):
        view = Mock(window=Window("client", 0, 0, 3440, 1440))
        view.box.return_value = (0, 0, 20, 20)
        self.enterContext(patch.object(points, "merchant_panel", return_value=view))
        self.enterContext(patch("game.take_foreground", return_value=view.window))
        self.enterContext(patch("game.daily_state", return_value=None))

    def test_one_unambiguous_coin_price_required(self):
        self.assertEqual(inventory.price(["price: 1,000 coins"], "Mari"), 1000)
        self.assertEqual(inventory.price(["Purchase (55 Coins)"], "Mari"), 55)
        for lines in ([], ["-5 coins"], ["10.0 Coins"], ["5 tokens"], ["5"], ["5 Robux"],
                      ["20,00 coins"], ["0 coins"], ["1 coins", "2 coins"], ["2 coins", "1 token"]):
            self.assertIsNone(inventory.price(lines, "Mari"))

    def test_purchase_rejected_if_price_exceeds_either_limit(self):
        order = actions.Order("Lucky Potion", 1, 10)
        with patch.object(inventory, "click") as click:
            for price, budget in ((None, 10), (11, 12), (9, 8)):
                with patch.object(inventory, "quote", return_value=price):
                    self.assertFalse(inventory._buy_one("Mari", order, budget, running))
            click.assert_not_called()

    def test_changed_price_fails_second_read(self):
        with (patch.object(inventory, "quote", side_effect=[9, 8]),
              patch.object(inventory, "_shop_reply", return_value=[]),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(game, "move_to"), patch.object(game.desktop, "click_at") as click):
            self.assertFalse(inventory._buy_one("Mari", actions.Order("Lucky Potion", 1, 10), 10, running))
            click.assert_not_called()

    def test_one_confirmed_buy_per_budget(self):
        order = actions.Order("Lucky Potion", 2, 10)
        with (patch.object(inventory, "shop_open", side_effect=[True] * 5 + [False]),
              patch.object(inventory, "merchant_name", return_value="Mari"),
              patch.object(inventory, "_field", return_value=["lucky potion"]),
              patch.object(inventory, "quote", return_value=10) as quote,
              patch.object(inventory, "_shop_reply", side_effect=[[], [], ["purchased lucky potion"]]),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(game, "held"), patch.object(game, "move_to"),
              patch.object(game.desktop, "click_at", return_value=True) as click):
            inventory.purchase({"Mari": actions.ShoppingList((order,), 10)}, running, Mock())
            self.assertEqual(click.call_count, 3)  # select, purchase, close
            self.assertEqual(quote.call_count, 2)

    def test_stale_success_does_not_confirm_purchase(self):
        with (patch.object(inventory, "quote", return_value=10),
              patch.object(inventory, "_shop_reply", return_value=["purchased lucky potion"]),
              patch.object(points, "box", return_value=(0, 0, 20, 20)),
              patch.object(inventory, "click", return_value=True) as click,
              patch.object(inventory, "wait", side_effect=lambda check, halt, seconds: check())):
            with self.assertRaises(game.DialogError):
                inventory._buy_one("Mari", actions.Order("Lucky Potion", 1, 10), 10, running)
            click.assert_not_called()


class Crafting(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))

    def test_timing_and_balanced_movement_keys(self):
        for vip in (True, False):
            held = set()
            for seconds, event, key in crafting.route(vip):
                if event == "down":
                    self.assertNotIn(key, held)
                    held.add(key)
                else:
                    held.remove(key)
            self.assertFalse(held)
            self.assertAlmostEqual(seconds, 29.63 if vip else 36.75)

    def test_no_route_by_default(self):
        with (patch.object(crafting, "_screen", return_value=False),
              patch.object(crafting.fishing, "respawn") as respawn):
            self.assertFalse(crafting._open({}, False, False, running, Mock()))
            respawn.assert_not_called()

    def test_cauldron_failure_explains_the_selected_mode(self):
        with (patch.object(crafting, "layout", return_value={}),
              patch.object(crafting, "_open", return_value=False),
              patch.object(crafting, "_craft_one") as craft_one):
            for lang, manual, route in (("ru", "перед запуском", "портал"),
                                        ("en", "before starting", "portal")):
                with self.subTest(lang=lang), patch.object(actions, "language", return_value=lang):
                    with self.assertRaisesRegex(game.DialogError, manual):
                        crafting.craft([], False, False, running, Mock())
                    with self.assertRaisesRegex(game.DialogError, route) as caught:
                        crafting.craft([], True, False, running, Mock())
                    self.assertNotIn(manual, str(caught.exception))
            craft_one.assert_not_called()

    def test_stopped_walk_does_not_report_a_missing_cauldron(self):
        with (patch.object(crafting, "layout", return_value={}),
              patch.object(crafting, "_open", return_value=False),
              patch.object(crafting, "_craft_one") as craft_one):
            crafting.craft([], True, False, lambda: True, Mock())
            craft_one.assert_not_called()

    def test_read_the_whole_stella_title_including_the_tier(self):
        image = np.full((28, 284, 3), 34, dtype=np.uint8)
        image[8:21, 60:-60, 0] = 220
        image[:, :, 2] = 125
        with (patch.object(game, "grab", return_value=image),
              patch.object(crafting.ocr, "read_word") as word):
            word.return_value = "Heovenly Potion"
            self.assertTrue(crafting._recipe_label("box", "Heavenly Potion"))
            self.assertFalse(crafting._recipe_label("box", "Haste Potion I"))
            image[:, :, 2] = 34
            word.return_value = "Fortune Potion II"
            self.assertFalse(crafting._recipe_label("box", "Fortune Potion I"))
            self.assertTrue(crafting._recipe_label("box", "Fortune Potion II"))
            image[10, -1, 1] = 220
            self.assertFalse(crafting._recipe_label("box", "Fortune Potion II"))

    def test_fortune_ranks_cannot_share_a_misread_roman_numeral(self):
        for n in (1, 2, 3):
            image = np.full((39, 402, 3), 28, np.uint8)
            green = (11, (244, 133, 95)[n - 1], 29)
            image[14:26, 110:225] = green
            for i in range(n):
                image[11:26, 235+i*9:239+i*9] = green
            with (patch.object(game, "grab", return_value=image),
                  patch.object(crafting.ocr, "read_word", return_value="Fortune Potion") as read):
                for rank in (1, 2, 3):
                    self.assertEqual(crafting._recipe_label("box", "Fortune Potion " + "I"*rank), n == rank)
                read.return_value = "Haste Potion"
                self.assertFalse(crafting._recipe_label("box", "Fortune Potion " + "I"*n))
                read.return_value = "Fortune Potion"
                image[11:26, -1] = green
                self.assertFalse(crafting._recipe_label("box", "Fortune Potion " + "I"*n))

    def test_haste_ranks_use_blue_strokes_instead_of_an_ocr_roman_numeral(self):
        for n in (1, 2, 3):
            rgb = np.full((35, 356, 3), 17, np.uint8)
            blue = (119, 184, 210)
            rgb[13:24, 100:244] = blue
            for i in range(n):
                rgb[10:24, 254+i*7:257+i*7] = blue
            with (patch.object(game, "grab", return_value=rgb) as grab,
                  patch.object(crafting.ocr, "read_word", return_value="Hoste Potion") as read):
                for rank in (1, 2, 3):
                    self.assertEqual(crafting._recipe_label("box", "Haste Potion " + "I"*rank), n == rank)
                read.return_value = "Fortune Potion"
                self.assertFalse(crafting._recipe_label("box", "Haste Potion " + "I"*n))
                grab.return_value = None
                self.assertFalse(crafting._recipe_label("box", "Haste Potion I"))

    def test_forbidden_white_rank_and_red_rage_label(self):
        rgb = np.full((35, 356, 3), 17, np.uint8)
        with (patch.object(game, "grab", return_value=rgb),
              patch.object(crafting.ocr, "read_word", return_value="Forbidden Potion") as read):
            rgb[13:24, 100:244] = 238
            rgb[10:24, 254:257] = rgb[10:24, 261:264] = 238
            self.assertTrue(crafting._recipe_label("box", "Forbidden Potion II"))
            self.assertFalse(crafting._recipe_label("box", "Forbidden Potion I"))
            read.return_value = "Void Heort"
            self.assertTrue(crafting._recipe_label("box", "Void Heart"))
            read.return_value = "Roge Potion"
            self.assertFalse(crafting._recipe_label("box", "Rage Potion"))
            rgb[:] = 17
            rgb[13:24, 100:244] = (230, 55, 42)
            self.assertTrue(crafting._recipe_label("box", "Rage Potion"))
            self.assertFalse(crafting._recipe_label("box", "Warp Potion"))
            read.return_value = "Void Heort"
            self.assertFalse(crafting._recipe_label("box", "Void Heart"))

    def test_arrival_does_not_close_an_already_open_cauldron(self):
        for opened in (True, False):
            with (patch.object(crafting, "_screen", side_effect=[False, opened, False, True]),
                  patch.object(crafting, "_modal", return_value=False),
                  patch.object(crafting.fishing, "respawn", return_value=True),
                  patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(game, "align_camera", return_value=True),
                  patch.object(game, "take_foreground", return_value=object()),
                  patch.object(crafting, "walk_to_stella", return_value=True),
                  patch.object(crafting.fishing, "nap", return_value=True),
                  patch.object(game, "client_box"), patch.object(game, "tap") as tap,
                  patch.object(game, "grab"), patch.object(crafting.proximity, "prompt", return_value=True) as prompt):
                self.assertTrue(crafting._open({}, True, True, running, Mock()))
                if opened:
                    prompt.assert_not_called()
                    tap.assert_not_called()
                else:
                    self.assertEqual(prompt.call_count, 2)
                    self.assertEqual(prompt.call_args.args[1:], ("f", "Cauldron", "Craft Potion"))
                    tap.assert_called_once_with("f", hold=.17)

    def test_partial_or_malformed_ingredient_counts(self):
        self.assertEqual(crafting.amounts(["Lucky Potion (1,000 / 1,000)", "0/1"]), ((1000, 1000), (0, 1)))
        stella = ["recipe", "luckypotion", "（250/250）", "celestial", "(2/2)", "exotic", "(1/1)",
                  "powered", "(0/2)", "quartz", "(o/5)"]
        self.assertEqual(crafting.amounts(stella), ((250, 250), (2, 2), (1, 1), (0, 2), (0, 5)))
        self.assertEqual(crafting.amounts(["Quartz (O / 5)"]), ((0, 5),))
        for lines in ([], ["3/2"], ["0/0"], ["1/??"], ["1/2/3"], ["1/2", "2/??"],
                      ["o/5"], ["(o/5"], ["o/5)"], ["(o/0)"], ["(o/??)"], ["(o/5O)"],
                      ["(O/1,00)"], ["(O/+5)"], ["(o/5.0)"], ["(oo/5)"], ["(x/5)"],
                      ["(1O/5)"], ["(O1/5)"], ["(1/O)"], ["(1/5o)"], ["(o/5)", "(1/?)"]):
            with self.subTest(lines=lines):
                self.assertFalse(crafting.amounts(lines))

    def test_shortage_blocks_craft(self):
        with (patch.object(crafting, "_select", return_value=True),
              patch.object(crafting, "_crafted", return_value=False),
              patch.object(crafting, "_counts", return_value=((1, 2),)),
              patch.object(crafting, "_ready", return_value=True),
              patch.object(crafting, "click", return_value=True) as click,
              patch.object(crafting, "wait", side_effect=lambda check, *args: check())):
            self.assertFalse(crafting._craft_one({"add": (680, 632, 899, 659)}, "Heavenly Potion", running))
            click.assert_called_once()  # add, no craft, no auto-confirm
            self.assertEqual(click.call_args.args[0], (680, 632, 759, 659))

    def test_craft_ocr_variant_still_needs_a_matching_recipe_and_no_warning(self):
        boxes = {k: k for k in ("name", "warning", "craft", "title")}
        fields = {"title": ["add ingredients"], "warning": [], "craft": ["croft"]}
        with (patch.object(crafting, "_recipe_label", return_value=True) as recipe,
              patch.object(crafting, "read", side_effect=fields.get)):
            self.assertTrue(crafting._ready(boxes, "Fortune Potion I"))
            recipe.return_value = False
            self.assertFalse(crafting._ready(boxes, "Fortune Potion I"))
            recipe.return_value = True
            fields["warning"] = ["confirm"]
            self.assertFalse(crafting._ready(boxes, "Fortune Potion I"))
            fields["warning"] = []
            fields["craft"] = ["auto craft"]
            self.assertFalse(crafting._ready(boxes, "Fortune Potion I"))

    def test_warning_never_accepted(self):
        boxes = {k: k for k in ("name", "warning", "craft", "title")}
        with patch.object(crafting, "_recipe_label", return_value=True), \
                patch.object(crafting, "read", side_effect={"warning": ["warning"],
                                                         "title": ["add ingredients"], "craft": ["craft"]}.get):
            self.assertFalse(crafting._ready(boxes, "Heavenly Potion"))

    def test_crafted_toast_requires_the_requested_item(self):
        for lines, result in ((["heavenly potion crafted!"], True),
                              (["potion crafted", "heavenly potion"], True),
                              (["haste potion i crafted!"], False), (["not crafted", "heavenly potion"], False)):
            with patch.object(crafting, "read", side_effect=[lines, []]):
                self.assertEqual(crafting._crafted({"toast": 1, "answer": 2}, "Heavenly Potion"), result)

    def test_auto_craft_in_the_lower_banner_requires_the_entire_recipe(self):
        boxes = {"toast": 1, "answer": 2}
        message = "yourfortunepotioniwosoutomoticollycrofted!"
        for item, text, ok in (("Fortune Potion I", message, True),
                               ("Fortune Potion II", message, False),
                               ("Heavenly Potion", message, False),
                               ("Fortune Potion I", message.replace("iwos", "iiwos"), False),
                               ("Fortune Potion I", "not" + message, False),
                               ("Fortune Potion I", message.replace("iwos", "1wos"), False)):
            with self.subTest(item=item, text=text), patch.object(crafting, "read", side_effect=[[text], []]):
                self.assertIs(crafting._crafted(boxes, item), ok)

    def test_automatic_receipt_after_add_skips_craft_and_never_refills(self):
        boxes = {"add": (1, 2, 200, 30)}
        with (patch.object(crafting, "_select", return_value=True),
              patch.object(crafting, "_crafted", side_effect=[False, True]),
              patch.object(crafting, "_counts", return_value=((0, 10),)) as count,
              patch.object(crafting, "click", return_value=True) as click):
            self.assertTrue(crafting._craft_one(boxes, "Fortune Potion I", running))
        click.assert_called_once()
        count.assert_called_once_with(boxes)

    def test_success_must_follow_verified_full_recipe(self):
        with (patch.object(crafting, "_select", return_value=True),
              patch.object(crafting, "_counts", return_value=((2, 2),)),
              patch.object(crafting, "_ready", return_value=True),
              patch.object(crafting, "_crafted", side_effect=[False, False, True]),
              patch.object(game, "move_to"), patch.object(game.desktop, "click_at", return_value=True) as click):
            self.assertTrue(crafting._craft_one({"craft": (0, 0, 10, 10)}, "Heavenly Potion", running))
            click.assert_called_once_with(2, 5)
