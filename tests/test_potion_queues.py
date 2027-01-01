"""Exercise ordered Stella and Auto Pop queues without sending any game input."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import app
from biome import BiomeLog
import event_actions as actions
import event_crafting as craft
from linux_desktop import Window
import event_inventory as inv
import fishing
import game
from plan_catalog import catalog


def running():
    return False


class PotionQueues(TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))

    def test_unlisted_biome_cannot_run_a_hidden_order(self):
        for label in ("UNKNOWN", "GLITCHED2", "N0RMAL", "GRAVEYARD", "Blood Rain", "PUMPKIN MOON"):
            settings = dict(auto_pop=True, pop_rules=f"{label}=Heavenly Potion*1")
            with self.subTest(biome=label), self.assertRaisesRegex(ValueError, "pop_rules"):
                actions.make_visits(settings, lambda: label, False)

    def test_every_picker_entry_roundtrips_to_the_runner(self):
        opts = catalog()
        for biome in opts["biomes"]:
            for item in opts["potions"]:
                rules = dict(auto_pop=True, pop_rules=f"{biome}={item}*{opts['maxPop']}")
                visit, = actions.make_visits(rules, lambda: biome, False)
                self.assertEqual(visit.pop, {biome: [actions.Order(item, opts["maxPop"])]})
                self.assertTrue(visit.due())
        for recipe in opts["recipes"]:
            rules = dict(auto_craft=True, craft_rules=f"{recipe}*{opts['maxCount']}")
            visit, = actions.make_visits(rules, Mock(), False)
            self.assertEqual(visit.craft, [actions.Order(recipe, opts["maxCount"])])

    def test_developer_biomes_are_distinct_and_recognized_from_presence(self):
        for name, actual in (("THE HYPERSPACE REALM", "[ THE HYPERSPACE REALM ]"),
                             ("THE CITADEL OF ORDERS", "[EVENT] The Citadel of Orders"),
                             ("THE NULL'S EXISTENCE", "The Null’s Existence")):
            self.assertIn(name, catalog()["developerBiomes"])
            visit, = actions.make_visits(dict(auto_pop=True, pop_rules=name+"=Speed Potion*1"),
                                         lambda: actual, False)
            self.assertTrue(visit.due())
            visit.biome_now = lambda: "NULL"
            self.assertFalse(visit.due())

    def test_single_does_not_run_the_queue_and_disabled_means_no_crafting(self):
        settings = dict(auto_craft=True, craft_single="Fortune Potion I", craft_rules="Speed Potion*999")
        visit, = actions.make_visits(settings, Mock(), False)
        self.assertEqual(visit.craft, [actions.Order("Fortune Potion I", 1)])
        with patch.object(craft, "craft") as make:
            visit.visit(running, Mock())
            visit.visit(running, Mock())
            make.assert_called_once()
            self.assertFalse(visit.due())
        self.assertEqual(actions.make_visits(dict(settings, auto_craft=False), Mock(), False), [])
        for bad in (None, False, "Unknown", "Fortune Potion I*5"):
            with self.assertRaises(ValueError):
                actions.validate(dict(settings, craft_single=bad))
        with self.assertRaises(ValueError):
            actions.validate(dict(settings, craft_single="Heavenly Potion", auto_heavenly_fp=True, craft_route=True))

    def test_interleaved_legacy_rules_preserve_each_biome_order_and_quantity(self):
        rules = ("[EVENT] Sand Storm = speed potion * 2;RAINY=Lucky Potion*1\n"
                 "SAND_STORM=Lucky Potion*3; rainy=Speed Potion*2")
        current = Mock(return_value="SAND STORM")
        visit, = actions.make_visits(dict(auto_pop=True, pop_rules=rules), current, False)
        with patch.object(inv, "consume") as consume:
            visit.visit(running, Mock())
            self.assertEqual(consume.call_args.args[0],
                             [actions.Order("Speed Potion", 2), actions.Order("Lucky Potion", 3)])
            self.assertFalse(visit.due())
            current.return_value = "RAINY"
            self.assertTrue(visit.due())
            visit.visit(running, Mock())
            self.assertEqual(consume.call_args.args[0],
                             [actions.Order("Lucky Potion", 1), actions.Order("Speed Potion", 2)])
            self.assertFalse(visit.due())
            current.return_value = "[EVENT] SAND STORM"
            visit.visit(running, Mock())
            self.assertEqual(consume.call_count, 2)

    def test_rule_limits_checked_before_first_action(self):
        for switch, key, names, prefix in (
            ("auto_pop", "pop_rules", actions.POTIONS, "NORMAL="),
            ("auto_craft", "craft_rules", actions.RECIPES, ""),
        ):
            with self.subTest(key=key):
                limit = actions.POP_LIMIT if switch == "auto_pop" else actions.COUNT_LIMIT
                rows = [f"{prefix}{name}*{limit}" for name in names]
                actions.validate({switch: True, key: ";".join(rows[:12])})
                for invalid in (";".join(rows[:13]), ";".join(rows[:1] * 2),
                                rows[0] + "0", rows[0] + " " * 1024):
                    with self.assertRaisesRegex(ValueError, key):
                        actions.make_visits({switch: True, key: invalid}, Mock(), False)

    def test_one_queue_per_biome_even_on_disconnect(self):
        visit, = actions.make_visits(dict(auto_pop=True, pop_rules="NORMAL=Speed Potion*5;RAINY=Lucky Potion*1"),
                                     lambda: "NORMAL", False)
        with patch.object(inv, "consume", side_effect=TimeoutError) as consume:
            with self.assertRaises(TimeoutError):
                visit.visit(running, Mock())
            visit.visit(running, Mock())
            consume.assert_called_once()
            self.assertEqual(list(visit.pop), ["RAINY"])

    def test_recipe_steps_repeat_in_order_and_stop_at_first_missing_confirmation(self):
        for ok, expected in ((True, ["Fortune Potion I"] * 2 + ["Haste Potion II"] * 3),
                             (False, ["Fortune Potion I"] * 2)):
            with self.subTest(ok=ok):
                visit, = actions.make_visits(dict(auto_craft=True, craft_rules="Fortune Potion I*2;Haste Potion II*3"),
                                             Mock(), False)
                with (patch.object(craft, "layout", return_value={"close": "close"}),
                      patch.object(craft, "_open", return_value=True),
                      patch.object(craft, "_modal", return_value=False),
                      patch.object(craft, "click", return_value=True),
                      patch.object(craft, "wait", return_value=True),
                      patch.object(craft, "_craft_one", side_effect=[True, ok, True, True, True]) as make):
                    if ok:
                        visit.visit(running, Mock())
                    else:
                        with self.assertRaises(game.DialogError):
                            visit.visit(running, Mock())
                    self.assertFalse(visit.due())
                    visit.visit(running, Mock())
                    self.assertEqual([call.args[1] for call in make.call_args_list], expected)

    def test_recipe_minutes_and_legacy_format(self):
        data = dict(auto_craft=True, craft_rules="Fortune Potion I*3~5;Haste Potion II*1~0;Warp Potion*2")
        task, = actions.make_visits(data, Mock(), False)
        self.assertEqual(task.craft, [actions.Order("Fortune Potion I", 3, minutes=5),
                                     actions.Order("Haste Potion II", 1), actions.Order("Warp Potion", 2)])
        actions.validate(dict(data, craft_rules="Warp Potion*10~1440"))
        for duration in ["", "-1", "1.5", "00", "1~2", "1441", "1@10"]:
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                actions.validate(dict(data, craft_rules="Warp Potion*1~" + duration))
        with self.assertRaises(ValueError):
            actions.validate(dict(auto_pop=True, pop_rules="NORMAL=Speed Potion*1~2"))
        with self.assertRaises(ValueError):
            actions.validate(dict(merchant_buy=True, buy_rules="Jester=Lucky Potion*1~5@10", jester_budget=10))

    def test_each_row_has_one_clock_after_route_and_skips_only_its_remainder(self):
        rows = [actions.Order("Fortune Potion I", 3, minutes=1),
                actions.Order("Haste Potion II", 1, minutes=2), actions.Order("Warp Potion", 1)]
        clock, report = Mock(return_value=100), Mock()
        calls = []

        def opened(*_):
            clock.return_value += 95
            return True

        def made(boxes, item, halt, *, deadline):
            calls.append((item, deadline))
            clock.return_value += 30
            return True

        with (patch.object(craft.time, "monotonic", clock),
              patch.object(craft, "layout", return_value={"close": "close"}),
              patch.object(craft, "_open", side_effect=opened), patch.object(craft, "_modal", return_value=False),
              patch.object(craft, "click", return_value=True), patch.object(craft, "wait", return_value=True),
              patch.object(craft, "_craft_one", side_effect=made)):
            craft.craft(rows, True, False, running, report)
        self.assertEqual(calls, [("Fortune Potion I", 255)] * 2 + [("Haste Potion II", 375), ("Warp Potion", None)])
        self.assertIn("2/3", report.call_args_list[2].args[0])

    def test_expiry_during_a_hover_prevents_spend_and_does_not_repeat(self):
        data = dict(auto_craft=True, craft_rules="Fortune Potion I*2~1;Warp Potion*1")
        for field, counts in [("add", (0, 1)), ("craft", (1, 1))]:
            task, = actions.make_visits(data, Mock(), False)
            clock = Mock(return_value=0)

            def hover(*args, **kwargs):
                clock.return_value = 60

            with (self.subTest(field=field), patch.object(craft.time, "monotonic", clock),
                  patch.object(craft, "layout", return_value={field: (400, 40, 550, 80)}),
                  patch.object(craft, "_open", return_value=True), patch.object(craft, "_select", return_value=True),
                  patch.object(craft, "_counts", return_value=(counts,)), patch.object(craft, "_crafted", return_value=False),
                  patch.object(craft, "_ready", return_value=True), patch.object(craft, "_label", return_value=True),
                  patch.object(game, "move_to", side_effect=hover), patch.object(game.desktop, "click_at") as spend):
                with self.assertRaisesRegex(game.DialogError, "Fortune Potion I"):
                    task.visit(running, Mock())
                self.assertFalse(task.due())
                task.visit(running, Mock())
                spend.assert_not_called()

    def test_submitted_craft_can_still_confirm_after_the_row_expires(self):
        clock = Mock(return_value=59)

        def clicked(*_):
            clock.return_value = 60
            return True

        with (patch.object(craft.time, "monotonic", clock), patch.object(craft, "_select", return_value=True),
              patch.object(craft, "_ready", return_value=True), patch.object(craft, "_counts", return_value=((1, 1),)),
              patch.object(craft, "_crafted", side_effect=[False, False, True]),
              patch.object(game, "move_to"), patch.object(game.desktop, "click_at", side_effect=clicked) as pay):
            self.assertTrue(craft._craft_one({"craft": (400, 40, 550, 80)}, "Warp Potion", running, deadline=60))
            pay.assert_called_once()

    def test_stalled_stella_receipt_blocks_add_everything(self):
        with (patch.object(craft, "_select", return_value=True),
              patch.object(craft, "_crafted", return_value=True),
              patch.object(craft, "wait", side_effect=lambda check, *args: check()),
              patch.object(craft, "_fill") as fill):
            self.assertFalse(craft._craft_one({}, "Haste Potion II", running))
            fill.assert_not_called()

    def test_late_stella_receipt_prevents_another_craft_click(self):
        for control, deposited in (("add", 0), ("craft", 1)):
            with (self.subTest(control=control), patch.object(craft, "_select", return_value=True),
                  patch.object(craft, "_ready", return_value=True),
                  patch.object(craft, "_label", return_value=True),
                  patch.object(craft, "_counts", return_value=((deposited, 1),)),
                  patch.object(craft, "_crafted", side_effect=[False, True]),
                  patch.object(game, "move_to"), patch.object(game.desktop, "click_at") as click):
                self.assertFalse(craft._craft_one({control: (0, 0, 12, 12)}, "Fortune Potion I", running))
                click.assert_not_called()

    def test_conflicting_or_malformed_counters_block_both_add_and_craft(self):
        boxes = {"counts": "left", "ingredients": "middle", "add": "add", "craft": "craft"}
        for panel, modal in ((["10/10"], ["9/10"]), (["?/10"], ["10/10"]),
                             (["1/10"], ["?/10"]), (["10/10", "0/1"], ["10/10"])):
            with (self.subTest(panel=panel, modal=modal), patch.object(craft, "_select", return_value=True),
                  patch.object(craft, "_ready", return_value=True), patch.object(craft, "_crafted", return_value=False),
                  patch.object(craft, "read", side_effect={"left": panel, "middle": modal}.get),
                  patch.object(craft, "click", return_value=False) as click):
                self.assertFalse(craft._craft_one(boxes, "Fortune Potion I", running))
                click.assert_not_called()

    def test_one_unambiguous_panel_or_matching_panels_can_confirm_counts(self):
        boxes = {"counts": "left", "ingredients": "middle"}
        for panel, modal in (([], ["10/10"]), (["10/10"], []), (["10/10"], ["10/10"])):
            with patch.object(craft, "read", side_effect={"left": panel, "middle": modal}.get):
                self.assertEqual(craft._counts(boxes), ((10, 10),))

    def test_compact_heavenly_needs_all_five_counters_and_four_visible_matches(self):
        panel = np.zeros((212, 376, 3), np.uint8)
        for y in (54, 75, 96, 117, 138):
            panel[y-4:y+4, 303:346] = 225
        modal = np.zeros((213, 396, 3), np.uint8)
        counters = ["(250/250)", "(2/2)", "(0/1)", "(0/2)", "(0/5)"]
        with (patch.object(craft.ocr, "read_lines") as lines,
              patch.object(craft, "_ingredient_matches", return_value=True) as match):
            lines.side_effect = [counters, counters]
            self.assertEqual(craft._compact_counts(panel, modal),
                             ((250, 250), (2, 2), (0, 1), (0, 2), (0, 5)))
            self.assertEqual(match.call_count, 4)
            for other in (counters[:-1], counters[:-1]+["(1/5)"], counters[:-1]+["(/5)"]):
                lines.side_effect = [counters, other]
                self.assertFalse(craft._compact_counts(panel, modal))
            lines.side_effect = [counters, counters]
            match.side_effect = [True, True, False, True]
            self.assertFalse(craft._compact_counts(panel, modal))

    def test_900p_requires_the_counter_for_every_visible_row(self):
        panel = np.zeros((212, 376, 3), np.uint8)
        modal = np.zeros((213, 396, 3), np.uint8)
        panel[50:60, 310:346] = 225
        with (patch.object(craft.ocr, "read_lines", return_value=["(0 / 10)"]),
              patch.object(craft, "_ingredient_matches", return_value=True)):
            self.assertEqual(craft._compact_counts(panel, modal), ((0, 10),))
            panel[71:81, 310:346] = 225
            self.assertFalse(craft._compact_counts(panel, modal))
            panel[50:60, 310:346] = 0
            self.assertFalse(craft._compact_counts(panel, modal))

    def test_compact_counter_requires_a_visible_zero_and_the_right_denominator(self):
        image = np.zeros((213, 396, 3), np.uint8)
        image[119:125, 190:195] = 255
        image[120:124, 191:193] = 0
        image[118:126, 198:202] = np.eye(4, dtype=np.uint8)[::-1].repeat(2, axis=0)[:, :, None]*255
        image[119:125, 205:208] = 255
        with patch.object(craft.ocr, "read_word", return_value="□/1"):
            self.assertTrue(craft._ingredient_matches(image, 2, 0, 1))
            self.assertFalse(craft._ingredient_matches(image, 2, 0, 2))
            self.assertFalse(craft._ingredient_matches(image, 2, 1, 1))
            image[119, 192] = 0
            self.assertFalse(craft._ingredient_matches(image, 2, 0, 1))

    def test_900p_partly_filled_counter_ignores_an_unreadable_rule(self):
        image = np.zeros((213, 396, 3), np.uint8)
        image[119:125, 190:193] = 255
        image[118:126, 197:201] = np.eye(4, dtype=np.uint8)[::-1].repeat(2, axis=0)[:, :, None]*255
        image[119:125, 204:209] = 255
        with patch.object(craft.ocr, "read_word", side_effect=["17.7", "1/7"]):
            self.assertTrue(craft._ingredient_matches(image, 2, 1, 7))
        with patch.object(craft.ocr, "read_word", side_effect=["2/7", "1/7"]):
            self.assertFalse(craft._ingredient_matches(image, 2, 1, 7))

    def test_full_counters_require_a_tick_instead_of_a_green_patch(self):
        image = np.zeros((213, 396, 3), np.uint8)
        image[15:31, 187:208, 1] = 255
        with patch.object(craft.ocr, "read_word", return_value="20/20"):
            self.assertFalse(craft._ingredient_matches(image, 0, 20, 20))

    def test_two_digit_requirement_must_match_at_both_scales(self):
        image = np.zeros((213, 396, 3), np.uint8)
        image[119:125, 186:191] = 255
        image[120:124, 187:189] = 0
        image[118:126, 194:198] = np.eye(4, dtype=np.uint8)[::-1].repeat(2, axis=0)[:, :, None]*255
        image[119:125, 201:204] = image[119:125, 207:212] = 255
        with patch.object(craft.ocr, "read_word") as read:
            for other in ("10", "100", "1", "面"):
                read.side_effect = ["0.7-10", "10", other]
                self.assertEqual(craft._ingredient_matches(image, 2, 0, 10), other == "10")
            self.assertEqual(read.call_args_list[-1].args[0].shape[:2], (22, 26))

    def test_detached_tier_does_not_authorize_another_craft(self):
        for lines in (["potion crafted", "fortune potion i", "i"],
                      ["crafted fortune potion i", "ii"], ["potion crafted", "heavenly potion", "i"]):
            item = "Heavenly Potion" if "heavenly potion" in lines else "Fortune Potion I"
            with self.subTest(lines=lines), patch.object(craft, "read", side_effect=[lines, []]):
                self.assertFalse(craft._crafted({"toast": "toast", "answer": "answer"}, item))


class OrderedDoses(TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))

    def test_runner_sees_every_transition_in_one_log_poll(self):
        args = SimpleNamespace(event_settings=dict(auto_pop=True, pop_rules="RAINY=Lucky Potion*2"),
                               fishing=False, vip=False, wait=0, anti_afk=False, quest_board=(),
                               claim_quests=False, memory_match=False, biome_randomizer=False,
                               strange_controller=False, unequip_once=False)
        path = Path(self.enterContext(TemporaryDirectory())) / "latest.log"

        def line(name):
            data = {"largeImage": {"hoverText": name}}
            return "[BloxstrapRPC] " + json.dumps({"command": "SetRichPresence", "data": data}) + "\n"

        for change, expected in (("WINDY", 1), ("malformed", 1), ("replace", 1), ("join", 1),
                                 ("RAINY", 2), ("[EVENT] RAINY", 2)):
            path.write_text(line("RAINY"))
            log = BiomeLog([path])
            self.assertEqual(log.poll(), "RAINY")

            def use(slot, item, halt):
                if change == "replace":
                    other = path.with_suffix(".tmp")
                    other.write_text(line("RAINY"))
                    other.replace(path)
                else:
                    mid = {"malformed": "[BloxstrapRPC] {\n", "join": "! Joining game\n"}.get(change, line(change))
                    with path.open("a") as out:
                        out.write(mid + line("RAINY"))
                self.assertEqual(log.poll(), "RAINY")
                return True

            with (self.subTest(change=change), patch.object(app, "wait_for_game", return_value=True),
                  patch.object(app, "wait_for_initial_biome", return_value=True), patch.object(app.ocr, "reader"),
                  patch.object(app, "run_game_session") as run, patch.object(game, "desktop", background=False),
                  patch.object(game, "open_by_click", return_value=True), patch.object(game, "select_items", return_value=True),
                  patch.object(game, "search_item", return_value=0), patch.object(game, "inventory_shown", return_value=True),
                  patch.object(game, "close_inventory", return_value=True), patch.object(game, "held"),
                  patch.object(game, "park_pointer"), patch.object(inv.points, "box", return_value=(0, 0, 50, 50)),
                  patch.object(inv, "prepare_amount", return_value=True),
                  patch.object(inv, "click", return_value=True), patch.object(inv, "_consume_one", side_effect=use) as dose):
                app.run_macro(args, Event(), log, Mock())
                visit, = run.call_args.kwargs["visits"]
                visit.visit(running, Mock())
                self.assertEqual(dose.call_count, expected)
                self.assertFalse(visit.due())

    def test_last_item_needs_a_new_matching_receipt(self):
        receipt = ["used lucky potion!"]
        for frames, clicks, ok in (([receipt], 0, False), ([[], receipt], 0, False),
                                   ([[], [], ["used lucky potion xl!"]], 1, None), ([[], [], receipt], 1, True)):
            with (self.subTest(frames=frames), patch.object(inv, "stack", return_value=1),
                  patch.object(inv, "selected_potion", return_value=True),
                  patch.object(inv, "read", side_effect=frames),
                  patch.object(inv, "wait", side_effect=lambda check, *args: check()),
                  patch.object(inv.points, "box", return_value=(0, 0, 50, 50)),
                  patch.object(game, "items_shown", return_value=True), patch.object(game, "client_box"),
                  patch.object(game, "move_to"), patch.object(game.desktop, "click_at", return_value=True) as click):
                self.assertIs(inv._consume_one(0, "Lucky Potion", running), ok)
                self.assertEqual(click.call_count, clicks)

    def test_only_two_clear_fish_frames_preserve_the_route_after_auto_pop(self):
        for frames, title, confirmed, respawns in (
                (["fish", "fish"], None, True, 0),
                (["fish", None], None, True, 1),
                (["fish", "line"], None, True, 1),
                ([], "Inventory", True, 1),
                ([], None, False, 1)):
            stop = Event()
            fisher = fishing.Fisher(say=Mock(), sell_on_start=False, sell_every=25)
            fisher.at_spot, fisher.caught, fisher.since_sell = True, 7, 7
            visit, = actions.make_visits(dict(auto_pop=True, pop_rules="RAINY=Lucky Potion*1"),
                                         lambda: "RAINY", False, fishing=True)

            def step(halt, wait):
                self.assertEqual(fisher.at_spot, not respawns)
                self.assertTrue(fisher.before_cast())
                stop.set()
                return True

            with (self.subTest(frames=frames, title=title, dose=confirmed),
                  patch.object(game, "desktop"), patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(game, "open_by_click", return_value=True), patch.object(game, "select_items", return_value=True),
                  patch.object(game, "search_item", return_value=0), patch.object(game, "inventory_shown", return_value=True),
                  patch.object(game, "close_inventory", return_value=True) as close,
                  patch.object(game, "held"), patch.object(game, "park_pointer"),
                  patch.object(inv.points, "box", return_value=(0, 0, 50, 50)), patch.object(inv, "click", return_value=True),
                  patch.object(inv, "prepare_amount", return_value=True),
                  patch.object(inv, "_consume_one", return_value=confirmed) as dose,
                  patch.object(game, "storage_title", return_value=title),
                  patch.object(inv.points, "merchant_panel", return_value=None),
                  patch.object(fishing, "window_state", side_effect=frames) as panel,
                  patch.object(fisher, "prepare_spawn", return_value=True) as respawn,
                  patch.object(fisher, "step", side_effect=step)):
                app.run_game_actions(stop, Mock(), Mock(), None, fisher, {}, 0, stop.is_set, visits=[visit])
                self.assertEqual(respawn.call_count, respawns)
                self.assertEqual(panel.call_count, len(frames))
                self.assertEqual((fisher.caught, fisher.since_sell), (7, 7))
                dose.assert_called_once()
                close.assert_called_once()

    def test_spot_confirmation_refuses_modal_or_changed_window(self):
        window = game.take_foreground()
        with (patch.object(game, "storage_title", return_value=None), patch.object(game, "held"),
              patch.object(fishing, "window_state", return_value="fish"),
              patch.object(inv.points, "merchant_panel", return_value=object()) as panel):
            self.assertFalse(inv._still_at_water(window, running))
            panel.return_value = None
            with patch.object(game, "daily_state", return_value="claim"):
                self.assertFalse(inv._still_at_water(window, running))
            with patch.object(game, "take_foreground", return_value=Window("other", 0, 0, 3440, 1440)):
                self.assertFalse(inv._still_at_water(window, running))

    def test_short_biome_change_cancels_the_queue_while_opening_inventory(self):
        same = Mock(side_effect=[True, False, True])

        def opening(name, halt):
            self.assertTrue(halt())
            self.assertTrue(halt())
            return False

        with (patch.object(game, "open_by_click", side_effect=opening),
              patch.object(game, "inventory_shown", return_value=False), patch.object(inv, "_consume_one") as use):
            inv.consume([actions.Order("Speed Potion", 2)], same, running, Mock())
            use.assert_not_called()

    def test_no_more_doses_after_lost_confirmation_or_biome_change(self):
        for mode, expected in (("normal", ["Speed Potion", "Speed Potion", "Lucky Potion"]),
                               ("changed", ["Speed Potion"]), ("unconfirmed", ["Speed Potion"])):
            same = Mock(return_value=True)

            def use(slot, item, halt):
                if mode == "changed":
                    same.return_value = False
                return mode != "unconfirmed"

            with (self.subTest(mode=mode), patch.object(game, "open_by_click", return_value=True),
                  patch.object(game, "select_items", return_value=True), patch.object(game, "search_item", return_value=0),
                  patch.object(game, "inventory_shown", return_value=True),
                  patch.object(game, "close_inventory", return_value=True) as close,
                  patch.object(game, "held"), patch.object(game, "park_pointer"), patch.object(game, "desktop"),
                  patch.object(inv.points, "box", return_value=(0, 0, 50, 50)), patch.object(inv, "click", return_value=True),
                  patch.object(inv, "prepare_amount", return_value=True),
                  patch.object(inv, "_consume_one", side_effect=use) as consume):
                inv.consume([actions.Order("Speed Potion", 2), actions.Order("Lucky Potion", 1)], same, running, Mock())
                self.assertEqual([call.args[1] for call in consume.call_args_list], expected)
                close.assert_called_once()
