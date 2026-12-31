"""Fallback editor, temporary profile and fake worker on an isolated display."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import desktop_config as config
import scenarios as sc


@unittest.skipUnless(os.environ.get("DISPLAY"), "Tk needs an isolated display")
class RouteEditorTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", folder / "test.json"))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        self.owner = Mock(root=root, child=None, closing=False)
        self.owner.background.busy = False
        self.owner._launch_worker.side_effect = lambda: setattr(self.owner, "child", SimpleNamespace(returncode=None))
        self.e = e = sc.Editor(self.owner)
        e.template()
        e.update()

    def branch(self, success="step:4", timeout="step:3"):
        e = self.e
        e.condition.current(e.keys.index("caught"))
        e.change_target()
        e.target.set("5")
        e.success.current(e.links.index(success))
        e.timeout.current(e.links.index(timeout))
        e.apply.invoke()
        e.update()
        self.assertEqual(self.routes(), (success, timeout))

    def routes(self):
        first = self.e.steps[0]
        return first.on_success, first.on_timeout

    def test_overnight_notice_visible_before_start(self):
        from tkinter import ttk
        labels = [w.cget("text") for w in self.e.winfo_children()[0].winfo_children()
                  if isinstance(w, ttk.Label) and w.winfo_ismapped()]
        self.assertTrue(any(sc.text("В разработке", "In development") in s and "Daily Rewards" in s
                            for s in labels))

    def test_overnight_skips_only_the_board_with_no_quest_categories(self):
        config.save(config.DEFAULTS | {"quest_" + kind: False for kind in config.QUEST_KINDS})
        self.e.template()
        recipe = self.e.recipe()
        self.assertEqual(recipe.stop_time, "08:00")
        self.assertEqual([s.action for s in recipe.steps], ["timed", "sell", "memory", "timed"])
        self.assertTrue(recipe.steps[0].profile["fishing"] and recipe.steps[-1].profile["anti_afk"])

    def test_links_and_daily_rewards_survive_reload_but_clear_with_new_recipe(self):
        e = self.e
        self.assertFalse(e.daily_rewards.get())
        self.branch("stop", "step:5")
        e.daily_rewards.set(True)
        recipe = e.recipe()
        e.save()
        e.clear()
        e.update()
        self.assertFalse(e.daily_rewards.get())
        e.name.current(0)
        e.load()
        e.update()
        self.assertEqual(e.recipe(), recipe)
        self.assertEqual(e.success.get(), e.link_label("stop"))
        self.assertEqual(e.timeout.get(), e.link_label("step:5"))
        self.assertEqual(e.listing.set("0", "timeout"), e.timeout.get())
        e.focus_row(4)
        self.assertEqual(e.links, ["next", "stop"])
        self.assertTrue(e.timeout.instate(["disabled"]))

    def test_reorder_tracks_both_destinations_by_position_even_for_duplicate_actions(self):
        e = self.e
        e.focus_row(2)
        e.add.invoke()
        e.update()
        self.assertEqual(e.steps[2], e.steps[5])
        e.focus_row(0)
        self.branch("step:6", "step:3")
        e.focus_row(5)
        e.move(-1)
        self.assertEqual(self.routes(), ("step:5", "step:3"))
        e.focus_row(1)
        e.drop()
        self.assertEqual(self.routes(), ("step:4", "step:2"))
        e.recipe()

    def test_illegal_move_or_deletion_leaves_steps_and_selection_in_place(self):
        e = self.e
        self.branch()
        saved = e.recipe()
        for index in (2, 3):
            e.focus_row(index)
            e.drop()
            self.assertIn(f"1 → {index + 1}", e.details.get())
            self.assertEqual(e.recipe(), saved)
            self.assertEqual(e.selection(), index)
        e.focus_row(2)
        e.move(-1)
        self.assertEqual(self.routes(), ("step:4", "step:2"))
        e.move(-1)
        self.assertIn("1 → 2", e.details.get())
        self.assertEqual(e.selection(), 1)
        self.assertEqual(self.routes(), ("step:4", "step:2"))

    def test_no_explicit_destination_for_new_last_step(self):
        e = self.e
        self.branch()
        saved = e.recipe()
        e.add.invoke()
        self.assertTrue(e.details.get())
        self.assertEqual(e.recipe(), saved)

    def test_launch_daily_option_and_show_all_bypassed_steps(self):
        e = self.e
        self.branch()
        e.daily_rewards.set(True)
        e.stop_time.delete(0, tk.END)
        with patch.object(e, "after"):
            e.start.invoke()
            self.assertTrue(e.queue.plan.config["daily_rewards"])
            self.assertTrue(e.success.instate(["disabled"]))
            self.assertTrue(e.timeout.instate(["disabled"]))
            self.owner.child.returncode = 0
            self.owner.child = None
            e.queue.plan.result = "done"
            e.poll_queue(e.queue)
            self.assertEqual(e.queue.index, 3)
            self.assertEqual(e.selection(), 3)
            self.assertTrue(e.queue.plan.config["daily_rewards"])
            self.assertIn("✓", e.listing.set("0", "end"))
            for key in ("1", "2"):
                self.assertEqual(e.listing.set(key, "end"), sc.text("Пропущено по переходу", "Bypassed"))
            e.stop.invoke()
