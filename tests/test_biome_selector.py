"""Selector simulations. Never read a live desktop, player log or user settings."""
import unittest
from threading import Event
from unittest.mock import Mock, patch

import numpy as np

from linux_desktop import Window
import biome_selector as bs


def active():
    return False


def config(plan="0=SNOWY;60=RAINY", **changes):
    return dict(auto_selector=True, selector_schedule=plan, **changes)


class SelectorTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))
        self.inventory = self.enterContext(patch.object(bs.game, "inventory_shown", return_value=False))
        self.now = self.enterContext(patch.object(bs.time, "monotonic", return_value=1000))
        self.current = Mock(return_value="NORMAL")
        self.report = Mock()
        self.entry = bs.make_visits(config(), self.current, False)[0]

    def test_schedule_is_explicit_and_bounded(self):
        self.assertEqual(bs.make_visits({}, self.current, False), [])
        self.assertEqual(bs.schedule(config("0=sand storm;1440=NULL")), [(0, "SAND STORM"), (1440, "NULL")])
        invalid = ["", "0=", "1=GLITCHED", "123=HEAVEN;", "-1=NULL", "1441=RAINY", "1.5=HELL",
                   "90=SNOWY;1=HELL", "0=WINDY;59=RAINY", "0=HELL;60=NULL;120=HELL;180=NULL;240=HELL;300=NULL;360=HELL"]
        for plan in invalid:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                bs.validate(config(plan))
        for bad in (config(hold_normal=True), {"auto_selector": 1}, config(None)):
            with self.assertRaises(ValueError):
                bs.validate(bad)

    def test_waits_for_normal_not_event_aliases_or_unknowns(self):
        with patch.object(bs, "_open") as pick:
            for name in ("GLITCHED", "EVENT NORMAL", "SNOWY", "FUTURE EVENT", None):
                self.current.return_value = name
                self.assertFalse(self.entry.due())
                self.entry.visit(active, self.report)
            pick.assert_not_called()
        self.current.return_value = "NORMAL"
        self.assertTrue(self.entry.due())

    def test_ignores_old_entries_after_long_absence(self):
        self.now.return_value += 7200
        with patch.object(bs, "_open", return_value=3) as pick, patch.object(bs, "_press", return_value=True), \
                patch.object(bs, "_drive_count", return_value=2), \
                patch.object(bs.game, "await_biome_change", return_value="RAINY"):
            self.entry.visit(active, self.report)
            self.assertEqual(pick.call_args[0][0], "Abyss Curse Drive")
        self.assertFalse(self.entry.pending)

    def test_waits_full_hour_after_delayed_spend(self):
        self.now.return_value += 700
        with patch.object(bs, "_open", return_value=2), patch.object(bs, "_press", return_value=True) as press, \
                patch.object(bs, "_drive_count", return_value=1), \
                patch.object(bs.game, "await_biome_change", return_value="SNOWY"):
            self.entry.visit(active, self.report)
            self.assertEqual([call.args[:2] for call in press.call_args_list],
                             [("Chilling Frost Drive", False), ("Chilling Frost Drive", True)])
        self.assertIn("SNOWY", self.report.call_args[0][0])
        self.now.return_value += 3599
        self.assertFalse(self.entry.due())
        self.now.return_value += 1
        self.assertTrue(self.entry.due())

    def test_no_retry_after_wrong_biome(self):
        with patch.object(bs, "_open", return_value=3), patch.object(bs, "_press", return_value=True) as press, \
                patch.object(bs.game, "await_biome_change", return_value="HELL"):
            with self.assertRaises(bs.game.DialogError):
                self.entry.visit(active, self.report)
            self.entry.visit(active, self.report)
            self.assertEqual(press.call_count, 2)
            self.report.assert_not_called()

    def test_no_use_without_drive_stack(self):
        with patch.object(bs.game, "open_by_click", return_value=True), patch.object(bs.game, "select_items", return_value=True), \
                patch.object(bs.game, "search_item", return_value=0) as search, patch.object(bs, "stack", return_value=None), \
                patch.object(bs.game, "inventory_shown", return_value=False), patch.object(bs, "click") as click:
            self.entry.visit(active, self.report)
            self.assertEqual(search.call_count, 1)
            click.assert_not_called()
        self.assertFalse(self.entry.due())

    def test_no_drive_click_if_biome_changes(self):
        self.current.side_effect = ("NORMAL", "RAINY")
        with patch.object(bs, "_open", return_value=2), patch.object(bs, "wait", return_value=False), \
                patch.object(bs, "click") as click:
            with self.assertRaises(bs.game.DialogError):
                self.entry.visit(active, self.report)
            click.assert_not_called()

    def test_open_returns_only_a_stable_drive_count_before_use(self):
        drive = "Chilling Frost Drive"
        for readings, expected in (([4, 4], 4), ([4, 3], False), ([4, None], False)):
            with (self.subTest(readings=readings), patch.object(bs.game, "open_by_click", return_value=True),
                  patch.object(bs.game, "select_items", return_value=True),
                  patch.object(bs.game, "search_item", side_effect=[1, 0]) as search,
                  patch.object(bs, "stack", side_effect=readings) as count,
                  patch.object(bs.points, "box", return_value=(4, 5, 9, 20)),
                  patch.object(bs, "selected_potion", return_value=True),
                  patch.object(bs, "click", return_value=True) as click):
                self.assertEqual(bs._open(drive, active, self.report), expected)
                self.assertEqual(search.call_args_list[0].args[0], drive.lower())
                self.assertEqual([c.args for c in count.call_args_list], [(1, drive)] * 2)
                self.assertEqual(click.call_count, 2 if expected else 0)

    def test_matching_biome_alone_never_proves_a_debit_or_authorizes_a_retry(self):
        self.inventory.return_value = True
        for after in (None, 3, 4, 1):
            entry = bs.make_visits(config(), self.current, False)[0]
            with (self.subTest(after=after), patch.object(bs, "_open", return_value=3),
                  patch.object(bs, "_press", return_value=True) as press,
                  patch.object(bs.game, "await_biome_change", return_value="SNOWY"),
                  patch.object(bs, "_drive_count", return_value=after) as recount,
                  patch.object(bs.game, "close_inventory", return_value=True) as close):
                with self.assertRaisesRegex(bs.game.DialogError, "Chilling Frost Drive"):
                    entry.visit(active, self.report)
                entry.visit(active, self.report)
                self.assertEqual(press.call_count, 2)
                recount.assert_called_once_with("Chilling Frost Drive", active, self.report)
                close.assert_called_once()
                self.report.assert_not_called()

    def test_last_drive_needs_an_exact_new_receipt_before_the_log_catches_up(self):
        for lines, success in ((["used 1x chilling frost drive!"], True),
                               (["consumed x1 chilling frost drive"], True), ([], False),
                               (["used 2 chilling frost drive"], False),
                               (["used 1x raging gale drive"], False), (["chilling frost drive"], False)):
            entry = bs.make_visits(config(), self.current, False)[0]
            report = Mock()
            with (self.subTest(lines=lines), patch.object(bs, "_open", return_value=1),
                  patch.object(bs, "_press", return_value=True) as press,
                  patch.object(bs.game, "client_box"),
                  patch.object(bs, "read", return_value=lines) as read,
                  patch.object(bs, "wait", side_effect=lambda check, *_: check()),
                  patch.object(bs.game, "await_biome_change", return_value="SNOWY"),
                  patch.object(bs, "_drive_count") as recount):
                if success:
                    entry.visit(active, report)
                    self.assertIn("×1 → ×0", report.call_args.args[0])
                else:
                    with self.assertRaisesRegex(bs.game.DialogError, "Chilling Frost Drive"):
                        entry.visit(active, report)
                    report.assert_not_called()
                read.assert_called_once()
                recount.assert_not_called()
                self.assertTrue(press.call_args.kwargs["last"])

    def test_stale_drive_receipt_prevents_last_confirm(self):
        drive = "Chilling Frost Drive"
        with (patch.object(bs, "_screen", return_value={"Confirm": (5, 6, 60, 25)}),
              patch.object(bs.game, "move_to"), patch.object(bs.game, "client_box"),
              patch.object(bs, "read", return_value=["used 1x chilling frost drive"]),
              patch.object(bs.game.desktop, "click_at") as click):
            self.assertFalse(bs._press(drive, True, active, last=True))
            click.assert_not_called()

    def test_stop_during_recount_never_closes_inventory_or_reports_success(self):
        stop = Event()
        self.inventory.return_value = True
        with (patch.object(bs, "_open", return_value=3),
              patch.object(bs, "_press", return_value=True),
              patch.object(bs.game, "await_biome_change", return_value="SNOWY"),
              patch.object(bs, "_drive_count", side_effect=lambda *_: stop.set() or 2),
              patch.object(bs.game, "close_inventory") as close):
            self.entry.visit(stop.is_set, self.report)
            close.assert_not_called()
            self.report.assert_not_called()

    def test_stale_coordinates_abort_mouse_click(self):
        drive = "Chilling Frost Drive"
        with patch.object(bs, "_screen", side_effect=[{drive: (3, 5, 63, 23)}, {drive: (3, 62, 63, 80)}]), \
                patch.object(bs.game, "move_to"), patch.object(bs.game.desktop, "click_at") as click:
            self.assertFalse(bs._press(drive, False, active))
            click.assert_not_called()

    def test_dialog_confirms_exact_drive_without_competing_names(self):
        drive = "Chilling Frost Drive"
        found = [("BIOME SELECTOR", (4, 5, 9, 20)), ("Confirm", (20, 30, 50, 70))]
        with patch.object(bs.game, "client_box", return_value=(200, 300, 610, 700)), \
                patch.object(bs.game, "grab", return_value=np.zeros((400, 410, 3), dtype=np.uint8)), \
                patch.object(bs.labels, "selector", return_value=found), patch.object(bs.ocr, "read_lines") as text:
            for bad in ("Are you sure? Raging Gale Drive Cancel", "Are you sure? Cancel",
                        "Are you sure? Chilling Frost Drive Raging Gale Drive Cancel",
                        "Are you sure? Chilling Frost Drive Cancel RECHARGING"):
                text.return_value = [bad]
                self.assertEqual(bs._screen(drive, True), {})
            text.return_value = ["Are you sure?", drive, "Confirm", "Cancel"]
            self.assertEqual(bs._screen(drive, True), {"Confirm": (220, 330, 250, 370)})

    def test_ready_label_is_required(self):
        drive = "Chilling Frost Drive"
        found = [("BIOME SELECTOR", (4, 5, 9, 20)), (drive, (20, 30, 50, 70))]
        with patch.object(bs.game, "client_box", return_value=(0, 0, 410, 400)), \
                patch.object(bs.game, "grab", return_value=np.zeros((400, 410, 3), dtype=np.uint8)), \
                patch.object(bs.labels, "selector", return_value=found), patch.object(bs.ocr, "read_lines") as text:
            text.return_value = ["BIOME SELECTOR", drive]
            self.assertEqual(bs._screen(drive, False), {})
            text.return_value.append("BIOME SELECTOR IS READY TO BE USED")
            self.assertEqual(bs._screen(drive, False), {drive: (20, 30, 50, 70)})
