"""Finite retries at Stella and Delivery, with no live window, input or OCR."""
from unittest import TestCase
from unittest.mock import Mock, patch

import event_crafting as craft
import fishing
import game
import npc_walk
import quest_actions as qa
import stella_portal


class WalkTests(TestCase):
    def fake(self, module, name, result=True):
        return self.enterContext(patch.object(module, name, return_value=result))

    def setUp(self):
        self.stopped = False
        self.halt = lambda: self.stopped
        self.window = object()
        self.report = Mock()
        self.focus = self.fake(game, "take_foreground", self.window)
        self.fake(game, "client_box", (0, 0, 10, 10))
        self.fake(game, "grab", object())
        self.fake(game, "collection_open", False)
        self.fake(game, "storage_title", None)
        self.fake(game, "daily_state", None)
        self.fake(npc_walk.points, "merchant_panel", None)
        self.fake(fishing, "skip_visible", False)
        self.hud = self.fake(npc_walk.ocr, "read_lines", ["Roll"])
        self.tap = self.fake(game, "tap")
        self.spawn = self.fake(fishing, "respawn")
        self.fake(game, "handle_daily_rewards")
        self.fake(game, "align_camera")
        self.fake(fishing, "nap")
        self.fake(fishing, "wait_seconds")
        self.fake(fishing, "walk")
        self.portal = self.fake(stella_portal, "cross")
        self.prompt = self.fake(craft.proximity, "prompt", False)
        self.screen = self.fake(craft, "_screen", False)
        self.fake(craft, "_modal", False)
        self.fake(craft, "wait").side_effect = lambda check, *_: check()
        self.fake(qa, "wait").side_effect = lambda check, *_: check()
        self.tasks = self.fake(qa, "_tasks")
        self.fake(qa, "_choice", (50, 50))
        self.click = self.fake(qa, "click")
        self.confirm = self.fake(qa, "_confirmed")

    def workshop(self):
        return craft._open({}, True, True, self.halt, self.report)

    def test_two_missing_prompts_end_the_walk(self):
        self.assertFalse(self.workshop())
        self.assertEqual(self.spawn.call_count, 2)
        self.tap.assert_not_called()

    def test_absent_portal_and_missed_cauldron_share_one_retry(self):
        self.portal.side_effect = [None, True]
        self.assertFalse(self.workshop())
        self.assertEqual(self.spawn.call_count, 2)
        self.prompt.assert_called_once()
        self.tap.assert_not_called()

    def test_unconfirmed_crossing_never_restarts(self):
        self.portal.return_value = False
        self.assertFalse(self.workshop())
        self.spawn.assert_called_once()
        self.tap.assert_not_called()

    def test_cauldron_can_open_on_second_walk(self):
        self.prompt.side_effect = [False, True, True]
        self.tap.side_effect = lambda *a, **k: setattr(self.screen, "return_value", True)
        self.assertTrue(self.workshop())
        self.assertEqual(self.spawn.call_count, 2)
        self.tap.assert_called_once_with("f", hold=.17)

    def test_unconfirmed_f_or_flickering_prompt_never_restarts(self):
        self.prompt.return_value = True
        self.assertFalse(self.workshop())
        self.spawn.assert_called_once()
        self.tap.assert_called_once_with("f", hold=.17)
        self.prompt.side_effect = [True, False]
        self.assertFalse(self.workshop())
        self.assertEqual(self.spawn.call_count, 2)
        self.tap.assert_called_once_with("f", hold=.17)

    def test_retry_needs_original_window_free_hud_and_no_interruption(self):
        for module, name, blocked in (
            (game, "collection_open", None), (game, "collection_open", True),
            (game, "storage_title", "Inventory"), (game, "daily_state", "claim"),
            (npc_walk.points, "merchant_panel", object()), (fishing, "skip_visible", True),
            (npc_walk.ocr, "read_lines", []), (game, "take_foreground", None),
            (game, "take_foreground", object()),
        ):
            with self.subTest(name=name), patch.object(module, name, return_value=blocked):
                self.assertFalse(npc_walk.can_retry(self.window, self.halt))
        self.hud.side_effect = lambda *_: setattr(self, "stopped", True) or ["Roll"]
        self.assertFalse(self.workshop())
        self.spawn.assert_called_once()
        self.tap.assert_not_called()

    def deliver(self, npc):
        task = {
            "Stella": qa.Task("delivery ii", "Eternal Flame", npc="Stella"),
            "Lime": qa.Task("delivery iv", "Potion of Bound", npc="Lime"),
            "Jake": qa.Task("delivery v", "Warp Potion", npc="Jake"),
        }[npc]
        self.tasks.return_value = {task}
        qa._visit_delivery(task, False, self.halt, self.report)

    def test_delivery_checks_quest_again_and_hands_over_only_once(self):
        self.prompt.side_effect = [False, True, True]
        self.deliver("Jake")
        self.assertEqual(self.spawn.call_count, 2)
        self.assertEqual(self.tasks.call_count, 2)
        self.tap.assert_called_once_with("e")
        self.click.assert_called_once()
        self.confirm.assert_called_once()

    def test_new_task_blocks_retry_at_destination(self):
        self.tasks.side_effect = [{qa.Task("delivery iv", "Potion of Bound", npc="Lime")}, set()]
        self.deliver("Lime")
        self.assertEqual(self.spawn.call_count, 2)
        self.tap.assert_not_called()
        self.click.assert_not_called()

    def test_stella_delivery_shares_retry_with_portal(self):
        self.portal.side_effect = [None, True]
        self.deliver("Stella")
        self.assertEqual(self.spawn.call_count, 2)
        self.prompt.assert_called_once()
        self.tap.assert_not_called()

    def test_lost_focus_during_retry_prompt_aborts_before_reset(self):
        self.report.side_effect = lambda *_: setattr(self.focus, "return_value", None)
        self.deliver("Jake")
        self.spawn.assert_called_once()
        self.tap.assert_not_called()

    def test_no_retry_after_interaction_or_uncertain_hand_over(self):
        self.prompt.return_value = True
        self.confirm.return_value = False
        with self.assertRaises(game.DialogError):
            self.deliver("Lime")
        self.spawn.assert_called_once()
        self.tap.assert_called_once_with("e")
        self.click.assert_called_once()
