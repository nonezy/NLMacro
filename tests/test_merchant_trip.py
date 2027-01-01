"""Simulate system messages, inventory, dialogue and an isolated shop. No desktop input."""
from datetime import datetime, timedelta, timezone
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

import app
import event_actions
import event_inventory as inventory
import fishing
import game
from linux_desktop import Window
import merchant_trip as trip
from merchant_watch import MerchantWatch
import points
from tests.test_merchant_layout import fixture, CARDS, PURCHASE, CLOSE


RULES = dict(merchant_auto=True, merchant_buy=True, buy_budget=70, jester_budget=10,
             buy_rules="Jester=Lucky Potion*2@10;Mari=Lucky Potion*1@70")
LINE = "[Merchant]: Jester has arrived on the island!"


def active():
    return False


class Dispatch(TestCase):
    def setUp(self):
        self.server = "one"
        self.signals = trip.Arrivals(lambda: self.server)
        self.visit, = event_actions.make_visits(RULES, Mock(), False, arrivals=self.signals)
        self.alerts = []
        self.watch = MerchantWatch({"Jester", "Mari"}, self.alerts.append,
                                   job=lambda: self.server, arrivals=self.signals)

    def test_auto_and_existing_merchant_toggle_required(self):
        with self.assertRaises(ValueError):
            event_actions.validate(dict(RULES, merchant_auto=1))
        self.assertFalse(event_actions.make_visits(dict(RULES, merchant_buy=False), Mock(), False))
        manual, = event_actions.make_visits(dict(RULES, merchant_auto=False), Mock(), False)
        with patch.object(inventory, "purchase") as buy, patch.object(trip, "visit") as auto:
            manual.visit(active, Mock())
            buy.assert_called_once()
            auto.assert_not_called()
        no_source, = event_actions.make_visits(RULES, Mock(), False)
        self.assertFalse(no_source.due())
        self.assertFalse(self.visit.due())

    def line(self, name="Jester", offset=.1):
        stamp = self.watch.started_at + timedelta(seconds=offset)
        return stamp.isoformat().replace("+00:00", "Z") + ",1.45230,af35,6 [FLog::Output] " + LINE.replace("Jester", name)

    def expchat(self, name="Mari", offset=.01):
        stamp = self.watch.started_at + timedelta(seconds=offset)
        return (stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")
                + ",248.568878,abc123,6,Info [FLog::CreatorOutput] [ExpChat/mountClientApp (Debug)]"
                  f" - Incoming MessageReceived Status: Success Text: [Merchant]: {name} has arrived on the island...")

    def test_strict_player_prefix_with_info_and_android_wrapper(self):
        offset = 0
        for wrapper in ("", "[I/Roblox] "):
            for info in ("", ",Info"):
                with self.subTest(wrapper=wrapper, info=info):
                    offset += .1
                    self.server = str(offset)
                    line = wrapper + self.line("<b>Mari</b>", offset).replace(",6 ", ",6" + info + " ")
                    with patch.object(self.signals, "offer") as offer:
                        self.watch.read_log(line + "\r\n", allow_undated=False)
                        stamp = self.watch.started_at + timedelta(seconds=offset)
                        offer.assert_called_once_with("Mari", self.server, stamp)

    def test_bad_prefix_or_quoted_merchant_never_hides_a_real_arrival(self):
        line = "[I/Roblox] " + self.line().replace(",6 ", ",6,Info ")
        for record in ("Player: " + line, line.replace("Info", "Debug"),
                       line.replace("1.45230", ".."), line.replace(",af35", ""),
                       line.replace("[FLog::Output]", "[FLog::ExpChat]"),
                       line.replace("[FLog::Output] ", ""), line.replace(LINE, "<John> " + LINE),
                       line.replace(LINE, "Player: " + LINE), line + " quoted"):
            with self.subTest(record=record):
                self.watch.read_log(record, allow_undated=True)
                self.assertFalse(self.visit.due())
        self.assertEqual(self.alerts, [])
        self.watch.read_log(line, allow_undated=True)
        self.assertEqual(self.alerts, ["Jester"])

    def test_ellipsis_is_valid_only_at_the_end_of_a_system_announcement(self):
        prefix = self.line("Mari").removesuffix("!")
        for suffix in ("..", "....", "... quoted"):
            self.watch.read_log(prefix + suffix, allow_undated=False)
            self.assertFalse(self.visit.due())
        self.watch.read_log(prefix + "...", allow_undated=False)
        self.assertTrue(self.visit.due())

    def test_expchat_mari_message_notifies_without_authorizing_teleport(self):
        self.watch.read_log(self.expchat(), allow_undated=True)
        self.assertEqual(self.alerts, ["Mari"])
        self.assertFalse(self.visit.due())

    def expchat_watch(self, enabled=True):
        self.watch = MerchantWatch({"Jester", "Mari", "Rin"}, self.alerts.append,
                                   job=lambda: self.server, arrivals=self.signals, expchat_trips=enabled)

    def test_live_expchat_dispatches_once_without_ocr_and_does_not_refresh_on_duplicate_logs(self):
        self.expchat_watch()
        self.watch.read_log(self.expchat() + "\r\n", allow_undated=True)
        event = self.signals.current(self.visit.buy)
        self.assertEqual((event.name, event.server), ("Mari", "one"))
        self.watch.read_log(self.line("Mari"), allow_undated=True)
        self.watch.read_log(self.expchat(offset=.2), allow_undated=True)
        self.assertIs(self.signals.current(self.visit.buy), event)
        self.assertEqual(self.alerts, ["Mari"])
        self.watch.read_log(self.expchat("Jester", offset=.3), allow_undated=True)
        self.assertEqual(self.signals.current(self.visit.buy).name, "Jester")

    def test_expchat_rejects_modified_headers_quoted_messages_and_bad_dates(self):
        self.expchat_watch()
        line = self.expchat()
        for text in ("Player: " + line, line + " quoted", line.replace("Status: Success", "Status: Sending"),
                     line.replace("Info", "Debug"), line.replace("abc123", "XYZ"),
                     line.replace("mountClientApp", "client"), line.replace("Debug", "Info"),
                     line.replace("Text: ", "Text: John: "), line.replace("Text: ", "Text: <John> "),
                     line.replace("[Merchant]", '"[Merchant]') + '"', line.rstrip("."), line + ".",
                     line.split("Text: ")[1], line.split("Z,")[1], self.expchat("Rin"),
                     self.expchat(offset=-1), self.expchat(offset=90)):
            with self.subTest(text=text):
                self.watch.read_log(text, allow_undated=True)
                self.assertFalse(self.visit.due())
        self.watch.read_log(line, allow_undated=True)
        self.assertTrue(self.visit.due())

    def test_expchat_requires_explicit_opt_in_live_append_and_current_server(self):
        for enabled in (False, 1, "true"):
            self.expchat_watch(enabled)
            self.watch.read_log(self.expchat(), allow_undated=True)
            self.assertFalse(self.visit.due())
        self.expchat_watch()
        line = self.expchat()
        self.watch.read_log(line, allow_undated=False)
        self.assertFalse(self.visit.due())
        self.watch.read_log(line, allow_undated=True)
        self.assertFalse(self.visit.due())
        self.server = None
        self.watch.read_log(self.expchat(offset=.1), allow_undated=True)
        self.server = "two"
        self.watch.read_log(self.expchat(offset=.1), allow_undated=True)
        self.assertFalse(self.visit.due())
        self.watch.read_log(self.expchat(offset=.2), allow_undated=True)
        self.assertTrue(self.visit.due())
        self.server = "three"
        self.assertFalse(self.visit.due())

    def test_only_requested_shops_on_current_server_can_replace_a_ticket(self):
        for shops in ({"Mari"}, {"Mari", "Rin"}):
            signals = trip.Arrivals(lambda: self.server, shops=shops)
            self.assertTrue(signals.offer("Mari", self.server))
            event = signals.current(shops)
            for name, server in (("Rin", self.server), ("Jester", self.server), ("Mari", "old")):
                self.assertFalse(signals.offer(name, server))
                self.assertIs(signals.current(shops), event)
        self.assertFalse(self.signals.offer("Rin", self.server))
        self.assertFalse(trip.Arrivals(lambda: self.server, shops=[]).offer("Mari", self.server))

    def test_each_npc_only_once_even_after_error(self):
        self.watch.read_log(self.line(), allow_undated=True)
        self.assertTrue(self.visit.due())
        with patch.object(trip, "visit", side_effect=[game.DialogError(), True]) as handler:
            with self.assertRaises(game.DialogError):
                self.visit.visit(active, Mock())
            self.watch.read_log(self.line(offset=.2), allow_undated=True)
            self.assertFalse(self.visit.due())
            self.watch.read_log(self.line("Mari", .3), allow_undated=True)
            self.assertTrue(self.visit.due())
            self.assertTrue(self.visit.visit(active, Mock()))
            self.assertFalse(self.visit.due())
            self.assertEqual([(call.args[0].name, call.args[2].budget) for call in handler.call_args_list],
                             [("Jester", 10), ("Mari", 70)])

    def test_spent_list_cannot_replace_other_npc_after_cooldown(self):
        messages = []
        self.watch.report = messages.append
        self.watch.read_log(self.line("Mari"), allow_undated=True)
        with patch.object(trip, "visit", return_value=True):
            self.assertTrue(self.visit.visit(active, Mock()))
        with patch("merchant_watch.time.time", return_value=self.watch.started_at.timestamp() + 301):
            self.watch.read_log(self.line("Jester", 300), allow_undated=True)
            event = self.signals.current(self.visit.buy)
            self.watch.read_log(self.line("Mari", 301), allow_undated=True)
            self.assertEqual(event.name, "Jester")
            self.assertIs(self.signals.current(self.visit.buy), event)
            self.assertTrue(self.visit.due())
        self.assertEqual(messages.count("merchant_queued name=Mari source=Output"), 1)

    def test_replaced_ticket_cannot_consume_its_shopping_list(self):
        self.signals.offer("Mari", self.server)
        event = self.signals.current(self.visit.buy)
        self.signals.offer("Jester", self.server)
        self.assertFalse(self.signals.claim(event))
        self.assertTrue(self.signals.offer("Mari", self.server))
        event = self.signals.current(self.visit.buy)
        self.assertTrue(self.signals.claim(event))
        self.assertFalse(self.signals.claim(event))
        self.assertIs(self.signals.current(self.visit.buy), event)

    def test_exact_stats_do_not_depend_on_notification_or_spending_permissions(self):
        alerts, records = [], []
        self.watch = MerchantWatch({"Mari", "Jester", "Rin"}, alerts.append,
                                   job=lambda: self.server, record=lambda *event: records.append(event))
        self.watch.read_log(self.expchat(), allow_undated=False)
        self.watch.read_log(self.expchat(), allow_undated=True)
        self.watch.read_log(self.line(offset=90), allow_undated=True)
        self.watch.read_log(LINE, allow_undated=True)
        self.assertEqual(records, [])
        self.watch.read_log(self.expchat("Rin", .1), allow_undated=True)
        self.watch.read_log(self.expchat("Mari", .1), allow_undated=True)
        self.watch.read_log(self.line("Mari", .2), allow_undated=True)
        self.watch.read_log(self.line("Jester", .3), allow_undated=True)
        self.assertEqual(records, [("merchant", 1, n) for n in ("Rin", "Mari", "Jester")])
        self.assertCountEqual(alerts, ["Mari", "Jester", "Rin"])

    def test_reject_replayed_stale_future_or_unknown_server(self):
        self.watch.read_log(LINE, allow_undated=True)
        self.watch.read_log("2020-01-01T10:00:00Z, " + LINE, allow_undated=True)
        self.assertFalse(self.visit.due())
        for seconds in (-180, 90):
            self.signals.offer("Jester", self.server, datetime.now(timezone.utc) + timedelta(seconds=seconds))
            self.assertFalse(self.visit.due())
        self.server = None
        self.watch.read_log(self.line(), allow_undated=True)
        self.assertFalse(self.visit.due())

    def test_no_visit_after_delay_or_server_change(self):
        with patch("merchant_trip.time.monotonic", return_value=30) as now:
            self.signals.offer("Jester", self.server)
            self.assertTrue(self.visit.due())
            now.return_value += trip.MAX_AGE
            self.assertFalse(self.visit.due())
            self.signals.offer("Mari", self.server)
            self.server = "other"
            self.assertFalse(self.visit.due())
            self.server = "one"
            self.assertFalse(self.visit.due())

    def test_first_chat_frame_gap_and_player_quote_do_not_authorize_use(self):
        self.watch.read_log(self.line().replace(LINE, "John: " + LINE), allow_undated=True)
        self.watch.observe_chat({"Jester"})
        self.watch.last_frame -= 10
        self.watch.observe_chat({"Mari"})
        self.assertFalse(self.visit.due())

    def test_opening_old_chat_notifies_but_only_dated_log_allows_a_trip(self):
        self.watch.observe_chat(set())
        self.watch.observe_chat({"Jester"})
        self.assertEqual(self.alerts, ["Jester"])
        self.assertFalse(self.visit.due())
        self.watch.read_log(LINE, allow_undated=True)
        self.assertFalse(self.visit.due())
        self.watch.read_log(self.line(), allow_undated=True)
        self.assertTrue(self.visit.due())
        self.assertEqual(self.alerts, ["Jester"])

    def test_log_first_replays_and_chat_do_not_replace_current_ticket(self):
        self.watch.observe_chat(set())
        self.watch.read_log(self.line(), allow_undated=True)
        event = self.signals.current(self.visit.buy)
        self.assertIsNotNone(event)
        self.watch.observe_chat({"Jester"})
        self.watch.read_log(self.line(), allow_undated=True)
        self.watch.read_log(self.line("Mari", .05), allow_undated=True)
        self.assertIs(self.signals.current(self.visit.buy), event)
        self.assertEqual(self.alerts.count("Jester"), 1)

    def test_untrusted_or_future_record_cannot_suppress_a_valid_trip(self):
        self.watch.read_log(self.line(offset=90), allow_undated=True)
        self.watch.read_log(self.line().replace(LINE, "Player: " + LINE), allow_undated=True)
        self.assertFalse(self.visit.due())
        self.watch.read_log(self.line(), allow_undated=True)
        self.assertTrue(self.visit.due())

    def test_auto_buy_does_not_block_independent_crafting_or_consume_it_early(self):
        settings = dict(RULES, auto_craft=True, craft_single="Warp Potion", craft_route=True)
        task, = event_actions.make_visits(settings, Mock(), False, arrivals=self.signals)
        self.assertTrue(task.due())
        with patch("event_crafting.craft") as craft:
            task.visit(active, Mock())
            craft.assert_called_once()
        self.assertFalse(task.due())
        self.watch.read_log("[FLog::Output] " + LINE, allow_undated=True)
        self.assertFalse(task.due())
        self.watch.read_log(self.line(), allow_undated=True)
        self.assertTrue(task.due())


class Recognition(TestCase):
    def test_description_label_reads_the_entire_cyan_phrase_relative_to_the_controls(self):
        boxes = {"inventoryUseAmount": (-774, 509, -684, 535),
                 "inventoryUseButton": (-678, 509, -587, 535)}
        with (patch.object(points, "box", side_effect=boxes.get),
              patch.object(game, "grab") as grab):
            for label in ("Suspicious Merchant", "Suspicious N Merchant", "Suspicious Tracker",
                          "Suspicious Merchants", "Suspicious Merchant I"):
                with self.subTest(label=label):
                    image = np.zeros((65, 229, 3), np.uint8)
                    cv2.putText(image, label, (5, 47), cv2.FONT_HERSHEY_SIMPLEX,
                                .40, (15, 248, 225), 1, cv2.LINE_AA)
                    grab.return_value = image
                    self.assertEqual(trip._merchant_label(), label == "Suspicious Merchant")
                    grab.assert_called_with((-795, 548, -566, 613))
            for image in (None, np.zeros((64, 229, 3), np.uint8), np.zeros((65, 229, 3), np.uint8)):
                grab.return_value = image
                self.assertFalse(trip._merchant_label())

    def test_only_exact_card_or_confirmed_nightcap_font_variant(self):
        with (patch.object(game, "inventory_open", return_value=True),
              patch.object(game, "items_shown", return_value=True),
              patch.object(game, "point_at", return_value=(799, 449)),
              patch.object(points, "box", return_value=(757, 407, 841, 491)),
              patch.object(game, "find_item", return_value=(None, ["Merchont Teleporter"])) as find,
              patch.object(game, "grab", return_value=np.zeros((35, 76, 3), np.uint8)) as grab,
              patch("ocr.read_word", side_effect=["Merchont", "Teleporter", "Merchant", "Tracker"])):
            self.assertTrue(trip._card())
            grab.assert_called_once_with((761, 432, 837, 467))
            self.assertFalse(trip._card())
            find.return_value = None, ["Biome Randomizer"]
            self.assertFalse(trip._card())

    def test_open_only_in_a_menu_with_leave_even_on_negative_monitor(self):
        box = (-900, 380, -100, 434)
        for word, leave, expected in (("Open", "Leave", True), ("Exchange", "Leave", False),
                                      ("Open Shop", "Leave", False), ("Open", "Trade", False)):
            image = np.zeros((54, 800, 3), np.uint8)
            for x, label in ((46, word), (262, "Exchange"), (445, "Who are you?"), (666, leave)):
                cv2.putText(image, label, (x, 35), cv2.FONT_HERSHEY_SIMPLEX, .74,
                            (245, 245, 245), 2, cv2.LINE_AA)
            with (self.subTest(word=word, leave=leave), patch.object(points, "box", return_value=box),
                  patch.object(game, "grab", return_value=image)):
                at = trip._open_choice()
                self.assertEqual(bool(at), expected)
                if expected:
                    self.assertTrue(-870 < at[0] < -760 and 410 < at[1] < 434)


class MerchantTrip(TestCase):
    """Use a synthetic shop with the production card, price, budget and receipt checks."""
    def setUp(self):
        self.window = Window("sample", 0, 0, 1600, 900, "nightcap")
        self.arrivals = trip.Arrivals(lambda: "one")
        self.visit, = event_actions.make_visits(RULES, Mock(), False, arrivals=self.arrivals)
        self.arrivals.offer("Jester", "one")
        self.events = []
        self.inventory = False
        self.panel = None
        self.receipt = []
        self.npc = "Jester"
        self.shop = "Jester"
        self.dialogue = False

        def mock(module, attr, **kwargs):
            return self.enterContext(patch.object(module, attr, **kwargs))

        self.focus = mock(game, "take_foreground", return_value=self.window)
        mock(game, "daily_state", return_value=None)
        mock(game, "storage_title", return_value=None)
        mock(game, "held")
        self.move = mock(game, "move_to")
        mock(game, "client_box", return_value=(0, 0, 20, 20))
        mock(game, "grab", return_value=np.zeros((20, 20, 3), np.uint8))
        mock(fishing, "dismiss_catch_result", return_value=True)
        mock(fishing, "wait_seconds", return_value=True)
        mock(fishing, "skip_visible", return_value=False)
        mock(game, "open_by_click", side_effect=self.open)
        mock(game, "select_items", return_value=True)
        mock(game, "items_shown", return_value=True)
        mock(game, "inventory_open", side_effect=lambda: self.inventory)
        mock(game, "close_inventory", side_effect=self.close)
        self.search = mock(game, "search_item", return_value=0)
        self.find = mock(game, "find_item", return_value=(0, ["Merchant Teleporter"]))
        mock(game, "point_at", return_value=(800, 410))
        mock(game, "use_lit", return_value=True)
        self.one = mock(game, "amount_one", return_value=True)
        self.desc = mock(game, "selected_description",
                         return_value="Mechanical device. Teleports you to the location of a suspicious merchant.")
        mock(points, "box", side_effect=lambda key: ((610, 520, 670, 560) if key == "inventoryUseButton"
                                                   else (750, 360, 850, 460)))
        mock(points, "grab", return_value=np.zeros((10, 10, 3), np.uint8))
        self.caps = mock(trip.proximity, "keys", return_value=[(14, 10, 2)])
        mock(trip.proximity, "labels_at", side_effect=lambda *a, **k: [self.npc, "Talk"])
        self.choices = mock(points, "dialogue_choices", return_value=False)
        mock(game, "tap", side_effect=self.tap)
        self.choice = mock(trip, "_open_choice", side_effect=lambda: (408, 802) if self.dialogue else None)
        mock(points, "merchant_panel", side_effect=lambda: self.panel)
        mock(inventory, "_shop_reply", side_effect=lambda: self.receipt)
        mock(inventory, "wait", side_effect=lambda check, halt, *a, **k: not halt() and check())
        mock(game.desktop, "click_at", side_effect=self.click)

    def open(self, name, halt):
        self.events.append(name)
        self.inventory = True
        return True

    def close(self):
        self.events.append("X")
        self.inventory = False
        return True

    def tap(self, key, **kw):
        self.events.append(key)
        self.dialogue = True

    def click(self, x, y):
        if self.panel:
            for key in (CARDS[0], PURCHASE, CLOSE):
                a, b, c, d = self.panel.box(key)
                if a <= x <= c and b <= y <= d:
                    self.events.append(key)
                    if key == PURCHASE:
                        self.receipt = ["purchased lucky potion for 10p"]
                    if key == CLOSE:
                        self.panel = None
                    return True
            self.fail(f"unexpected shop input {(x, y)}")
        action = {(800, 440): "card", (619, 535): "Use", (408, 802): "Open"}[x, y]
        self.events.append(action)
        if action == "Open":
            self.dialogue = False
            self.panel = points.Panel(self.window, *fixture(self.shop))
        return True

    def test_receipt_and_close_after_one_unit_at_budget(self):
        self.assertTrue(self.visit.visit(active, Mock()))
        self.assertEqual(self.search.call_args.args[0], "merchant teleporter")
        self.assertEqual(self.events, ["inventory", "card", "Use", "X", "e", "Open", CARDS[0], PURCHASE, CLOSE])
        self.assertFalse(self.visit.due())
        self.arrivals.offer("Jester", "one")
        self.assertFalse(self.visit.due())
        self.arrivals.offer("Mari", "one")
        self.assertTrue(self.visit.due())

    def test_wait_for_landing_and_resume_route_after_closing_shop(self):
        stop, report = Event(), Mock()
        fisher = fishing.Fisher(say=report, sell_on_start=False, sell_every=25)
        fisher.at_spot = fisher.line_out = True
        fisher.caught, fisher.since_sell = 20, 7

        def step(halt, wait):
            if fisher.line_out:
                self.assertTrue(fisher.pause)
                self.assertEqual(self.events, [])
                return fisher.finish_catch(halt, "caught", 1)
            self.assertEqual(self.events[-1], CLOSE)
            self.assertFalse(fisher.at_spot or fisher.pause or fisher.sell_pending)
            self.assertTrue(fisher.before_cast())
            stop.set()
            return True

        with (patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(fisher, "step", side_effect=step),
              patch.object(fisher, "prepare_spawn", return_value=True) as respawn):
            result = app.run_game_actions(stop, Mock(), report, None, fisher, {}, 0, stop.is_set,
                                          visits=[self.visit])
        self.assertIsNone(result)
        respawn.assert_called_once()
        self.assertEqual((fisher.caught, fisher.since_sell), (21, 8))

    def test_hover_below_card_title_still_requires_a_readable_teleporter(self):
        def obscure_card(x, y, **kwargs):
            self.assertEqual((x, y), (800, 440))
            self.find.return_value = None, []

        self.move.side_effect = obscure_card
        self.visit.visit(active, Mock())
        self.move.assert_called_once()
        self.assertEqual(self.events, ["inventory", "X"])
        self.assertFalse(self.visit.due())

    def test_unreadable_card_while_hovering_use_cancels_teleport(self):
        def obscure_on_use(x, y, **kwargs):
            if (x, y) == (619, 535):
                self.find.return_value = None, []

        self.move.side_effect = obscure_on_use
        self.visit.visit(active, Mock())
        self.assertEqual(self.move.call_args.args, (619, 535))
        self.assertEqual(self.events, ["inventory", "card", "X"])
        self.assertFalse(self.visit.due())

    def test_wrong_description_no_use(self):
        self.desc.return_value = "Fully functional biome randomizer"
        self.visit.visit(active, Mock())
        self.assertEqual(self.events, ["inventory", "card", "X"])

    def test_overlapping_description_boxes_require_a_fresh_exact_label_even_on_use_hover(self):
        self.desc.return_value = ("AI Mysterious mechanicaldevice that Teleports you to the location "
                                  "of a SuspiciousN Merchant wandering the world")
        with patch.object(trip, "_merchant_label", side_effect=[True, False]) as label:
            self.visit.visit(active, Mock())
        self.assertEqual(label.call_count, 2)
        self.assertEqual(self.events, ["inventory", "card", "X"])
        self.assertFalse(self.visit.due())

    def test_corrected_description_still_requires_quantity_one(self):
        self.desc.return_value = "Mechanical device that Teleports you to the location of a SuspiciousN Merchant"
        self.one.return_value = False
        with patch.object(trip, "_merchant_label", return_value=True) as label:
            self.visit.visit(active, Mock())
        label.assert_called_once()
        self.one.assert_called_once()
        self.assertEqual(self.events, ["inventory", "card", "X"])

    def test_quantity_changed_on_hover_no_use(self):
        self.one.side_effect = [True, False]
        self.visit.visit(active, Mock())
        self.assertEqual(self.events, ["inventory", "card", "X"])

    def test_new_announcement_during_hover_invalidates_use(self):
        def change(_image):
            if self.one.call_count == 2:
                self.arrivals.offer("Mari", "one")
            return True

        self.one.side_effect = change
        self.visit.visit(active, Mock())
        self.assertEqual(self.events, ["inventory", "card", "X"])
        self.assertTrue(self.visit.due())

    def test_wrong_npc_no_interaction_or_retry(self):
        self.npc = "Mari"
        self.assertTrue(self.visit.visit(active, Mock()))
        self.assertEqual(self.events, ["inventory", "card", "Use", "X"])
        self.assertFalse(self.visit.due())

    def test_lost_camera_requires_two_matching_prompts(self):
        for pair in (([(14, 10, 2)], []), ([(14, 10, 2)], [(4, 10, 2)]),
                     ([(14, 10, 2), (10, 10, 2)], [])):
            with self.subTest(pair=pair):
                self.caps.side_effect = pair
                self.assertIsNone(trip._stable_prompt("Jester", active))

    def test_recover_talk_once_without_retrying_use_or_payment(self):
        def tap(key, **kwargs):
            self.events.append(key)
            self.dialogue = self.events.count("e") == 2
        with patch.object(game, "tap", side_effect=tap):
            self.assertTrue(self.visit.visit(active, Mock()))
        self.assertEqual(self.events, ["inventory", "card", "Use", "X", "e", "a", "e", "Open",
                                       CARDS[0], PURCHASE, CLOSE])

    def test_no_recovery_move_in_open_dialog_or_for_a_different_npc(self):
        for menu in (True, False):
            def tap(key, **kwargs):
                self.npc = "Jester" if menu else "Mari"
                self.choices.return_value = menu
            self.npc = "Jester"
            with self.subTest(menu=menu), patch.object(game, "tap", side_effect=tap) as keys:
                with self.assertRaises(game.DialogError):
                    trip._enter("Jester", self.window, active)
                self.assertEqual([x.args[0] for x in keys.call_args_list], ["e"])

    def test_stop_after_step_prevents_second_interaction(self):
        with patch.object(game, "tap", side_effect=lambda key, **kw: self.events.append(key)):
            self.assertFalse(trip._enter("Jester", self.window, lambda: "a" in self.events))
        self.assertEqual(self.events, ["e", "a"])

    def test_persistent_missed_talk_stops_after_the_second_interaction(self):
        self.caps.return_value = [(6, 10, 2)]
        with patch.object(game, "tap", side_effect=lambda key, **kw: self.events.append(key)):
            with self.assertRaises(game.DialogError):
                trip._enter("Jester", self.window, active)
        self.assertEqual(self.events, ["e", "d", "e"])

    def test_wrong_shop_no_purchase(self):
        self.shop = "Mari"
        with self.assertRaises(game.DialogError):
            self.visit.visit(active, Mock())
        self.assertEqual(self.events[-1], "Open")
        self.assertFalse(self.visit.due())

    def test_uncertain_receipt_no_retry(self):
        with patch.object(inventory, "_shop_reply", return_value=[]), self.assertRaises(game.DialogError):
            self.visit.visit(active, Mock())
        self.assertEqual(self.events.count(PURCHASE), 1)
        self.assertFalse(self.visit.due())

    def test_stop_after_use_no_more_input(self):
        self.visit.visit(lambda: "Use" in self.events, Mock())
        self.assertEqual(self.events, ["inventory", "card", "Use"])
        self.assertFalse(self.visit.due())
