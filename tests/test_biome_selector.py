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

    def test_winter_source_is_explicit_and_cannot_be_a_target_or_held(self):
        winter = config("0=Sandstorm;60=HELL", selector_snowy=True, hold_normal=True)
        self.assertEqual(bs.schedule(winter), [(0, "SAND STORM"), (60, "HELL")])
        entry, = bs.make_visits(winter, self.current, False)
        for name in ("NORMAL", "[EVENT] SNOWY", "AURORA", "EVENTNORMAL", "LOST FOREST", None):
            self.current.return_value = name
            self.assertFalse(entry.due(), name)
        self.current.return_value = ("SNOWY", 9)
        self.assertTrue(entry.due())
        self.assertFalse(self.entry.due())
        for settings in (dict(winter, hold_snowy=True), config(selector_snowy=True),
                         config("0=WINDY", selector_snowy=1), config("0=LOST FOREST"),
                         config("0=EVENT SNOWY")):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                bs.validate(settings)

    def test_winter_waits_for_a_change_from_snowy_and_verifies_stack(self):
        entry, = bs.make_visits(config("0=HELL", selector_snowy=True), self.current, False)
        self.current.return_value = ("SNOWY", 9)

        def switch(before, read, halt, timeout):
            self.assertEqual(before, "SNOWY")
            self.assertEqual(read(), before)
            self.current.return_value = ("HELL", 10)
            return read()

        with patch.object(bs, "_open", return_value=3), patch.object(bs, "_press", return_value=True), \
                patch.object(bs, "_drive_count", return_value=2) as count, \
                patch.object(bs.game, "await_biome_change", side_effect=switch):
            entry.visit(active, self.report)
            count.assert_called_once_with("Infernal Flame Drive", active, self.report)
        self.assertIn("×3 → ×2 · HELL", self.report.call_args.args[0])

    def test_return_to_same_source_before_confirm_invalidates_the_visit(self):
        self.current.return_value = ("NORMAL", 3)

        def pick(*args):
            self.current.return_value = ("NORMAL", 5)
            return True

        with patch.object(bs, "_open", return_value=3), patch.object(bs, "_press", side_effect=pick) as press:
            with self.assertRaises(bs.game.DialogError):
                self.entry.visit(active, self.report)
            press.assert_called_once()
            self.assertFalse(press.call_args.args[1])
            self.report.assert_not_called()

    def test_only_documented_replacements_with_one_verified_debit_succeed(self):
        for target, outcome, after, success in (
            ("STARFALL", "SINGULARITY", 2, True), ("STARFALL", "GLITCHED", 2, True),
            ("HELL", "GLITCHED", 2, True), ("HELL", "SINGULARITY", 2, False),
            ("HELL", "DREAMSPACE", 2, False), ("HELL", "CYBERSPACE", 2, False),
            ("STARFALL", "SINGULARITY", 3, False), ("HELL", "GLITCHED", 1, False),
            ("HELL", "GLITCHED", None, False),
        ):
            entry, = bs.make_visits(config("0=" + target), self.current, False)
            report = Mock()
            with (self.subTest(target=target, outcome=outcome, after=after),
                  patch.object(bs, "_open", return_value=3), patch.object(bs, "_press", return_value=True),
                  patch.object(bs, "_drive_count", return_value=after),
                  patch.object(bs.game, "await_biome_change", return_value=outcome)):
                if success:
                    entry.visit(active, report)
                    self.assertTrue(report.call_args.args[0].endswith("×3 → ×2 · " + outcome))
                else:
                    with self.assertRaises(bs.game.DialogError):
                        entry.visit(active, report)
                    report.assert_not_called()
                self.assertFalse(entry.pending)

    def test_ignores_old_entries_after_long_absence(self):
        self.now.return_value += 7200
        with patch.object(bs, "_open", return_value=3) as pick, patch.object(bs, "_press", return_value=True), \
                patch.object(bs, "_drive_count", return_value=2), \
                patch.object(bs.game, "await_biome_change", return_value="RAINY"):
            self.entry.visit(active, self.report)
            self.assertEqual(pick.call_args[0][0], "Abyss Curse Drive")
        self.assertFalse(self.entry.pending)

    def test_unopened_selector_skips_only_that_entry(self):
        entry, = bs.make_visits(config("0=HELL;60=RAINY", selector_snowy=True), self.current, False)
        self.current.return_value = ("SNOWY", 1)
        self.now.return_value += 3590
        with patch.object(bs, "_open", return_value=False) as attempt:
            entry.visit(active, self.report)
            self.assertFalse(entry.due())
            self.now.return_value += 10
            self.assertTrue(entry.due())
            entry.visit(active, self.report)
            self.assertEqual([c.args[0] for c in attempt.call_args_list],
                             ["Infernal Flame Drive", "Abyss Curse Drive"])
            self.assertFalse(entry.pending)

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

    def test_cooldown_estimates_can_only_postpone_a_fresh_check(self):
        for text, expected in (("recharging... 99%", (False, 60)), ("recharging 50%", (False, 1800)),
                               ("cooldown 05:30", (False, 330)), ("connection unstable", (True, 60)),
                               ("connection unstable 42:00", (True, 1200)), ("code=403", None),
                               ("recharging 50% cancel", None), ("recharging... [biome] unchanged", None),
                               ("recharging connection unstable", None)):
            with self.subTest(text=text):
                self.assertEqual(bs._cooldown(text), expected)

    def test_external_cooldown_resumes_only_after_two_clear_frames_and_expiry(self):
        entry = self.entry
        notice = bs._Cooling(False, 1800, (500, 200, 533, 233))
        with (patch.object(bs, "_open", return_value=3), patch.object(bs, "_press", side_effect=notice) as press,
              patch.object(bs.game, "held"), patch.object(bs, "_screen", side_effect=notice),
              patch.object(bs, "click", side_effect=lambda box, halt, aligned: aligned()) as close):
            entry.visit(active, self.report)
            close.assert_called_once()
            press.assert_called_once()
            self.assertFalse(press.call_args.args[1])
        self.assertEqual(len(entry.pending), 2)
        self.assertEqual(entry.next_visit, 2800)
        self.now.return_value = 2799
        with (patch.object(bs, "_screen", side_effect=[False, True, False, False]),
              patch.object(bs.game, "items_shown", return_value=True)):
            for _ in range(3):
                entry.check_dialog(active)
                self.assertTrue(entry.dialog)
            entry.check_dialog(active)
        self.assertFalse(entry.dialog)
        self.assertFalse(entry.due())
        self.now.return_value += 1
        self.assertTrue(entry.due())
        with (patch.object(bs, "_open", return_value=3), patch.object(bs, "_press", return_value=True) as press,
              patch.object(bs, "_drive_count", return_value=2),
              patch.object(bs.game, "await_biome_change", return_value="SNOWY")):
            entry.visit(active, self.report)
        self.assertEqual(press.call_count, 2)
        self.assertEqual(entry.next_visit, 6400)

    def test_missing_inventory_only_has_one_early_retry(self):
        with patch.object(bs, "_open", return_value=None) as open_item:
            for now in (1000, 1059, 1060, 1120):
                self.now.return_value = now
                self.entry.visit(active, self.report)
        self.assertEqual(open_item.call_count, 2)
        self.assertEqual(self.entry.pending, [(4600, "RAINY")])

    def test_inventory_search_text_does_not_keep_a_closed_cooldown_modal_open(self):
        drive = bs.DRIVES["HELL"]
        with (patch.object(bs.game, "client_box", return_value=(0, 0, 1600, 900)),
              patch.object(bs.game, "grab", return_value=np.zeros((700, 900, 3), np.uint8)),
              patch.object(bs.labels, "selector", return_value=[]),
              patch.object(bs.game, "items_shown", return_value=True) as items,
              patch.object(bs.ocr, "read_lines", return_value=["Inventory", "Biome Selector", "Use"]) as read):
            self.assertFalse(bs._screen(drive, False, visible_only=True))
            for marker in ("RECHARGING", "Connection Unstable", "Are you sure?", "Confirm", "Infernal Flame Drive"):
                read.return_value = ["Inventory", "Biome Selector", marker]
                self.assertTrue(bs._screen(drive, False, visible_only=True))
            items.return_value = False
            read.return_value = ["Biome Selector"]
            self.assertTrue(bs._screen(drive, False, visible_only=True))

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
        for readings, expected in (([4, 4], 4), ([4, 3], None), ([4, None], None)):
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
