"""Model checks for route timing, lost focus and ambiguous landing or sale."""
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

import fishing
import game
import points
import quest_actions
import quest_routes
from linux_desktop import Window


def running():
    return False


class RouteSafety(unittest.TestCase):
    def setUp(self):
        self.now = 0.
        self.events = []
        self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.enterContext(patch.object(fishing.time, "perf_counter", side_effect=lambda: self.now))
        self.enterContext(patch.object(fishing.time, "sleep", side_effect=self.advance))
        self.focus = self.enterContext(patch.object(game.desktop, "require_foreground"))
        self.down = self.enterContext(patch.object(game, "down", side_effect=lambda k: self.event(k, True)))
        self.up = self.enterContext(patch.object(game, "up", side_effect=lambda k: self.event(k, False)))

    def advance(self, delay):
        self.now += delay

    def event(self, key, pressed):
        self.events.append((self.now, key, pressed))
        self.advance(.012)  # backend latency must not accumulate with each step

    def test_vip_and_regular_jump_keep_the_original_schedule(self):
        for route in (fishing.TO_SHOP, fishing.TO_SHOP_FREE):
            with self.subTest(duration=route[-1][0]):
                self.now = 0.
                self.events.clear()
                self.assertTrue(fishing.walk(route, running))
                for expected, actual in zip(route, self.events, strict=True):
                    self.assertAlmostEqual(expected[0], actual[0], delta=.015)
                    self.assertEqual((expected[2], expected[1] == "down"), actual[1:])

    def test_vip_grail_first_capture_follows_the_entire_recording(self):
        events = quest_routes.grail_route(True)
        captures = []

        def capture(_):
            captures.append((self.now, len(self.events)))
            return object()

        with (patch.object(quest_actions, "_grail_view", return_value=True),
              patch.object(game, "client_box"), patch.object(game, "grab", side_effect=capture),
              patch.object(quest_actions, "_offer_prompt", return_value=True)):
            self.assertTrue(quest_actions._walk_grail(events, running, Mock(), vip=True))
        self.assertEqual(len(captures), 1)
        self.assertGreaterEqual(captures[0][0], events[-1][0] + .8)
        self.assertEqual(captures[0][1], len(events))
        for (t, op, key), (actual, k, pressed) in zip(events, self.events, strict=True):
            self.assertEqual((key, op == "down"), (k, pressed))
            self.assertAlmostEqual(t, actual, delta=.04)

    def checked_route(self, *, vip=True):
        self.enterContext(patch.object(quest_actions, "_grail_view", return_value=True))
        self.restart = self.enterContext(patch.object(quest_actions, "_restart_grail", return_value=True))
        self.finish = self.enterContext(patch.object(quest_actions, "_finish_grail", return_value=True))
        self.ladder = self.enterContext(patch.object(quest_actions, "below_vip_ladder", return_value=False))
        self.bench = self.enterContext(patch.object(quest_actions, "falling_at_bench", return_value=False))
        self.ledge = self.enterContext(patch.object(quest_actions, "missed_left_ledge", return_value=False))
        self.enterContext(patch.object(game, "client_box"))
        self.corner = self.enterContext(patch.object(quest_actions, "missed_vip_corner", return_value=False))
        self.captures = []

        def capture(_):
            held = {key: down for _, key, down in self.events}
            self.assertFalse(any(held.values()))
            self.captures.append(self.now)
            self.advance(.055)
            return object()

        self.grab = self.enterContext(patch.object(game, "grab", side_effect=capture))
        self.report = Mock()
        self.route = quest_routes.grail_route(vip)
        return lambda halt=running: quest_actions._walk_grail(
            self.route, halt, self.report, vip=vip, vip_checks=True)

    def test_vip_checks_use_only_released_gaps_and_keep_all_jump_times(self):
        walk = self.checked_route()
        self.ladder.side_effect = [True, False, True, False]
        self.assertTrue(walk())
        self.restart.assert_not_called()
        self.finish.assert_called_once()
        for t, actual in zip((20.621, 20.761, 43.125, 43.325, 52.2475, 52.3675, 62.8375, 63.0075,
                              63.1775, 67.4375, 67.5775, 76.6675, 76.9175),
                             self.captures, strict=True):
            self.assertAlmostEqual(t, actual, delta=.015)
        expected = self.route
        for (t, op, k), (actual, key, down) in zip(expected, self.events, strict=True):
            self.assertEqual((op == "down", k), (down, key))
            self.assertAlmostEqual(t, actual, delta=.04)

    def test_vip_keeps_the_long_space_hold_and_walks_around_the_wall(self):
        walk = self.checked_route()
        self.assertTrue(walk())
        pulses = [round(t, 4) for t, k, _ in self.events if k == " "]
        self.assertEqual(pulses[:6], [9.1, 9.23, 21.186, 21.856, 22.106, 25.686])
        self.assertEqual([t for t in pulses if 74.0 < t < 81.3], [78.9025, 79.0175])
        self.assertAlmostEqual(self.events[-1][0], 98.6175, delta=.01)

    def test_lower_wall_is_the_correct_approach_and_never_triggers_a_jump(self):
        walk = self.checked_route()
        self.ledge.return_value = True
        self.assertTrue(walk())
        self.ledge.assert_not_called()
        self.corner.assert_called_once()
        self.restart.assert_not_called()
        self.finish.assert_called_once()
        self.assertEqual(len(self.events), len(self.route))
        self.assertEqual([e[1:] for e in self.events if 74.0 < e[0] < 80.3],
                         [("a", True), ("a", False), ("a", True), ("a", False),
                          ("s", True), ("s", False), ("a", True), (" ", True),
                          (" ", False), ("a", False)])

    def test_stop_during_left_turn_releases_a_before_the_detour(self):
        walk = self.checked_route()
        self.assertFalse(walk(lambda: self.now > 75.8))
        self.assertEqual([e[1:] for e in self.events if e[0] > 75.4], [("a", True), ("a", False)])
        self.restart.assert_not_called()
        self.finish.assert_not_called()

    def test_stop_during_step_around_wall_releases_s_before_takeoff(self):
        walk = self.checked_route()
        self.assertFalse(walk(lambda: self.now > 77.8))
        self.assertEqual([e[1:] for e in self.events if e[0] > 77], [("s", True), ("s", False)])
        self.restart.assert_not_called()
        self.finish.assert_not_called()

    def test_stop_during_first_detour_jump_releases_a_and_space(self):
        walk = self.checked_route()
        self.assertFalse(walk(lambda: self.now > 78.97))
        post = [e[1:] for e in self.events if e[0] > 78.32]
        self.assertEqual(post[:2], [("a", True), (" ", True)])
        self.assertCountEqual(post[2:], [("a", False), (" ", False)])
        self.finish.assert_not_called()
        self.restart.assert_not_called()

    def test_corrections_last_only_one_attempt_and_do_not_shift_later_events(self):
        walk = self.checked_route()
        original = self.route.copy()
        with (patch.object(quest_actions, "vip_bridge_right", side_effect=[True, False]),
              patch.object(quest_actions, "vip_stair_shorter", side_effect=[True, False]),
              patch.object(quest_actions, "vip_turn_extension", side_effect=[.074, 0.]),
              patch.object(quest_actions, "missed_vip_corner", side_effect=[True, False])):
            self.assertTrue(walk())
        self.restart.assert_called_once()
        self.finish.assert_called_once()
        self.assertEqual(original, self.route)
        # Both attempts must start from the same spawn diagonal.
        starts = [i for i in range(len(self.events)-3)
                  if [e[1:] for e in self.events[i:i+4]] ==
                  [("s", True), ("a", True), ("a", False), ("s", False)]
                  and abs(self.events[i+2][0]-self.events[i][0]-3.2) < .02]
        self.assertEqual(len(starts), 2)
        for index, first in enumerate(starts):
            seq = self.events[first:starts[1] if not index else None]
            local = [(t - seq[0][0], k, down) for t, k, down in seq]
            step = [t for t, k, _ in local if 20.58 < t < 21.15 and k == "a"]
            if not index:
                self.assertEqual(len(step), 2)
                self.assertAlmostEqual(step[-1] - step[0], .067, delta=.002)
            else:
                self.assertFalse(step)
            steps = [t for t, k, _ in local if 43.5 < t < 44.0 and k == "w"]
            self.assertEqual(len(steps), 2)
            self.assertAlmostEqual(steps[1]-steps[0], .242 if not index else .280, delta=.002)
            self.assertAlmostEqual(next(t for t, k, d in local if t > 44. and k == " " and d),
                                   44.413, delta=.004)
            turn = [t for t, k, _ in local if 67.72 < t < 68.17 and k == "s"]
            self.assertEqual(len(turn), 2)
            self.assertAlmostEqual(turn[1]-turn[0], .140 + (.074 if not index else 0.), delta=.002)
            self.assertAlmostEqual(next(t for t, k, d in local if t > 67.92 and k == "a" and d),
                                   68.3295, delta=.004)

    def test_stop_during_diagonal_at_wall_releases_both_keys(self):
        walk = self.checked_route()
        self.assertFalse(walk(lambda: self.now > 47.15))
        self.assertCountEqual([e[1:] for e in self.events[-2:]], [("s", False), ("a", False)])
        self.restart.assert_not_called()
        self.finish.assert_not_called()

    def test_stop_during_bridge_adjustment_releases_key_and_skips_retry(self):
        walk = self.checked_route()
        with patch.object(quest_actions, "vip_bridge_right", return_value=True):
            self.assertFalse(walk(lambda: self.now > 20.85))
        self.assertEqual([x[1:] for x in self.events[-2:]], [("a", True), ("a", False)])
        self.restart.assert_not_called()
        self.finish.assert_not_called()

    def test_failed_first_ladder_stops_early_and_retry_can_finish(self):
        walk = self.checked_route()
        self.ladder.side_effect = [True, True, False, False]
        self.assertTrue(walk())
        self.restart.assert_called_once()
        self.finish.assert_called_once()
        self.bench.assert_called_once()
        self.assertLess(self.now, 152)

    def test_ladder_base_seen_late_stops_before_the_last_jump(self):
        walk = self.checked_route()
        self.ladder.side_effect = [False, True, True, False, False]
        self.assertTrue(walk())
        self.restart.assert_called_once()
        self.finish.assert_called_once()
        before_s = sum(t < 76.6675 for t, _, _ in self.route)
        self.assertEqual(len(self.events), before_s + len(self.route))
        self.assertLess(self.events[before_s][0], 77.6)
        self.assertEqual(self.events[before_s][1:], ("s", True))

    def test_bench_and_final_cup_share_one_retry(self):
        walk = self.checked_route()
        self.bench.side_effect = [True, False]
        self.finish.return_value = None
        self.assertFalse(walk())
        self.finish.assert_called_once()
        self.restart.assert_called_once()

    def test_two_missed_turns_skip_finish_and_forbid_a_third_walk(self):
        walk = self.checked_route()
        self.corner.return_value = True
        self.assertFalse(walk())
        self.restart.assert_called_once()
        self.finish.assert_not_called()
        self.assertEqual(self.corner.call_count, 2)
        self.assertEqual(len(self.captures), 26)
        self.ledge.assert_not_called()

    def test_vip_checks_do_not_apply_to_regular_route(self):
        walk = self.checked_route(vip=False)
        self.assertTrue(walk())
        self.grab.assert_not_called()

    def test_interrupt_during_observation_prevents_restart(self):
        walk = self.checked_route()
        self.ladder.return_value = True
        self.assertFalse(walk(lambda: len(self.captures) == 2))
        self.restart.assert_not_called()
        self.finish.assert_not_called()
        self.assertLess(self.now, 40.)

    def test_changed_window_during_observation_aborts_without_retry(self):
        walk = self.checked_route()
        self.focus.side_effect = lambda: len(self.captures)
        self.assertFalse(walk())
        self.restart.assert_not_called()
        self.finish.assert_not_called()

    def test_late_capture_cannot_confirm_miss_or_delay_a_step(self):
        walk = self.checked_route()
        self.ladder.return_value = True
        self.grab.side_effect = lambda _: self.advance(.21)
        self.assertTrue(walk())
        self.ladder.assert_not_called()
        self.restart.assert_not_called()
        self.assertAlmostEqual(self.events[-1][0], self.route[-1][0], delta=.04)

    def test_capture_blocked_past_next_press_aborts_without_retry(self):
        walk = self.checked_route()
        self.grab.side_effect = lambda _: self.advance(.5)
        self.assertFalse(walk())
        self.ladder.assert_not_called()
        self.restart.assert_not_called()
        self.assertLess(self.events[-1][0], 51.2)

    def test_slow_ledge_read_cannot_trigger_a_restart(self):
        walk = self.checked_route()
        capture = self.grab.side_effect

        def delayed(box):
            image = capture(box)
            if len(self.captures) == 13:
                self.advance(.15)
            return image

        self.grab.side_effect = delayed
        self.corner.return_value = True
        self.assertTrue(walk())
        self.assertEqual(len(self.captures), 13)
        self.corner.assert_not_called()
        self.restart.assert_not_called()
        self.finish.assert_called_once()

    def test_last_jump_follows_a_separate_ladder_hold(self):
        walk = self.checked_route()
        self.assertTrue(walk())
        after = [e for e in self.events if e[0] > 95.67]
        self.assertEqual([e[1:] for e in after], [("a", True), ("a", False),
                         (" ", True), ("a", True), (" ", False), ("a", False)])
        self.assertAlmostEqual(after[1][0]-after[0][0], 2., delta=.003)
        self.assertAlmostEqual(after[-1][0]-after[-3][0], .500, delta=.003)

    def test_stop_during_last_jump_releases_a_and_space(self):
        walk = self.checked_route()
        self.assertFalse(walk(lambda: self.now > 98.16))
        self.assertCountEqual([e[1:] for e in self.events[-2:]], [(" ", False), ("a", False)])
        self.restart.assert_not_called()
        self.finish.assert_not_called()

    def test_vip_grail_stop_on_the_beam_releases_s_without_scanning(self):
        events = quest_routes.grail_route(True)
        stop_at = quest_routes.vip_climb_start() + .5
        with (patch.object(quest_actions, "_grail_view", return_value=True),
              patch.object(game, "grab") as grab, patch.object(quest_actions, "_restart_grail") as reset):
            self.assertFalse(quest_actions._walk_grail(events, lambda: self.now >= stop_at, Mock(), vip=True))
        self.assertEqual([event[1:] for event in self.events[-2:]], [("s", True), ("s", False)])
        self.assertAlmostEqual(self.events[-1][0], stop_at, delta=.01)
        grab.assert_not_called()
        reset.assert_not_called()

    def test_process_stall_aborts_instead_of_replaying_missed_inputs(self):
        with patch.object(fishing.time, "sleep", side_effect=lambda _: self.advance(1.)):
            self.assertFalse(fishing.walk(fishing.TO_SHOP, running))
        self.down.assert_called_once_with("w")
        self.up.assert_called_once_with("w")

    def test_stop_before_first_step_never_starts_walking(self):
        self.assertFalse(fishing.walk(fishing.TO_SHOP, lambda: True))
        self.down.assert_not_called()

    def test_focus_loss_releases_diagonal_without_waiting_for_its_end(self):
        def focus():
            if self.now >= 1:
                raise game.NotFocused("lost")
        self.focus.side_effect = focus
        with self.assertRaises(game.NotFocused):
            fishing.walk(fishing.TO_SHOP, running)
        self.assertLess(self.now, 1.25)
        self.up.assert_has_calls([call("a"), call("w")], any_order=True)

    def test_stop_and_release_failure_still_attempt_every_release(self):
        self.up.side_effect = OSError("release failed")
        with self.assertRaises(OSError):
            fishing.walk(fishing.TO_SHOP, lambda: self.now >= 1)
        self.up.assert_has_calls([call("a"), call("w")], any_order=True)

    def test_failed_down_and_interrupted_interaction_release_the_key(self):
        self.down.side_effect = OSError("sync failed")
        with self.assertRaises(OSError):
            fishing.walk(fishing.TO_SHOP, running)
        self.up.assert_called_once_with("w")
        self.down.side_effect = None
        with patch.object(fishing.time, "sleep", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                fishing.press("e", hold=.3)
        self.up.assert_called_with("e")


class CollectionChecks(unittest.TestCase):
    def setUp(self):
        self.window = Window("window", 0, 0, 1280, 720)
        self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.enterContext(patch.object(game, "move_to"))
        self.enterContext(patch.object(game, "press_point", return_value=True))
        self.scroll = self.enterContext(patch.object(game.desktop, "scroll"))
        self.enterContext(patch.object(game, "_sleep"))
        self.enterContext(patch.object(game, "align_fails", 0))

    def test_unknown_collection_state_never_allows_the_route(self):
        for first in (True, False, None):
            with (self.subTest(first=first),
                  patch.object(game, "collection_open", side_effect=[first] + [None] * 8)):
                self.assertFalse(game.align_camera())
                self.scroll.assert_not_called()

    def test_late_collection_overlay_or_blank_read_cannot_authorize_movement(self):
        for state in (True, None):
            with (self.subTest(state=state), patch.object(game, "zoom_out_camera", return_value=True),
                  patch.object(game, "collection_open", side_effect=[True, False, state])):
                self.assertFalse(game.align_camera())
        with (patch.object(points, "box", return_value=(0, 0, 100, 100)),
              patch.object(game, "grab", return_value=np.zeros((60, 90, 3), np.uint8))):
            self.assertIsNone(game.collection_open())

    def test_leaderboard_rules_do_not_prove_collection(self):
        # Recorded 07-22-30 at 196 s: two rules occupy three bright rows.
        image = np.zeros((694, 616, 3), np.uint8)
        image[[8, 9, 121]] = 128
        with (patch.object(points, "box", return_value=(69, 188, 753, 1344)),
              patch.object(game, "grab", return_value=image)):
            self.assertIs(game.collection_open(), False)
            image[50::58] = 128
            self.assertIs(game.collection_open(), True)

    def test_stella_recipe_borders_are_not_collection_rows(self):
        image = np.zeros((488, 312, 3), np.uint8)
        image[[34, 42, 56, 88, 254, 324, 333]] = 210
        with (patch.object(points, "box", return_value=(43, 154, 391, 967)),
              patch.object(game, "grab", return_value=image)):
            self.assertIs(game.collection_open(), False)
            image[:] = 0
            image[30::41] = image[36::41] = 210
            self.assertIs(game.collection_open(), True)

    def test_camera_waits_for_stable_scene_and_uninterrupted_focus(self):
        scene = np.indices((48, 120), dtype=np.uint8)[1]
        first = np.repeat(scene[..., None], 3, axis=2)
        second = 255 - first
        with patch.object(game, "grab", side_effect=[first, second, first, second, first]):
            self.assertFalse(game.zoom_out_camera(running))
        with patch.object(game, "grab", side_effect=[first, second, second]) as grab:
            self.assertTrue(game.zoom_out_camera(running))
            self.assertEqual(grab.call_count, 3)
        with (patch.object(game, "grab", return_value=first),
              patch.object(game, "take_foreground", side_effect=[self.window, self.window, None])):
            self.assertFalse(game.zoom_out_camera(running))

    def test_black_frame_after_scroll_does_not_confirm_alignment(self):
        with patch.object(game, "grab", return_value=np.zeros((300, 600, 3), np.uint8)):
            self.assertFalse(game.zoom_out_camera(running))


class FlargSafety(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))

    def test_name_and_talk_without_key_do_not_prove_landing(self):
        with (patch.object(game, "client_box", return_value=(0, 0, 300, 120)),
              patch.object(game, "grab", return_value=np.zeros((120, 300, 3), np.uint8)),
              patch.object(fishing.ocr, "read_lines", return_value=["Captain Flarg", "Talk"])):
            self.assertFalse(fishing.flarg_prompt_visible())

    def test_no_interaction_via_stale_shop_or_dialogue_after_jump(self):
        with (patch.object(fishing, "sell_fish_option", return_value=(14, 58)),
              patch.object(fishing, "fishing_shop_open", return_value=True),
              patch.object(fishing, "wait_flarg_prompt", return_value=False),
              patch.object(fishing, "press") as press):
            self.assertFalse(fishing.talked(running, Mock()))
            press.assert_not_called()

    def test_unrelated_exit_label_and_wrong_button_colour_are_not_a_fishing_panel(self):
        for label, colour in (("line", (255, 255, 255)), ("fish", (245, 0, 0))):
            tile = np.full((30, 120, 3), colour, np.uint8)
            with (self.subTest(label=label), patch.object(fishing, "fbox", return_value=(0, 0, 120, 30)),
                  patch.object(game, "grab", return_value=tile),
                  patch.object(fishing.fishing_hud, "button_word", return_value=label),
                  patch.object(fishing.fishing_hud, "panel_heading", return_value=False)):
                self.assertIsNone(fishing._button_state(False))

    def test_deferring_the_cast_after_a_walk_is_not_a_confirmed_fishing_spot(self):
        fisher = fishing.Fisher(say=Mock(), sell_on_start=False)
        fisher.before_cast = lambda: False
        with (patch.object(fisher, "prepare_spawn", return_value=True),
              patch.object(game, "align_camera", return_value=True),
              patch.object(fishing, "walk", return_value=True),
              patch.object(fishing, "nap", return_value=True),
              patch.object(fishing, "wait_flarg_prompt", return_value=True)):
            self.assertTrue(fisher.to_spot(running, selling=False))
            self.assertFalse(fisher.at_spot or fisher.line_out)

    def test_partial_sale_cannot_immediately_rearm_on_full_bag(self):
        fisher = fishing.Fisher(say=Mock(), sell_on_start=False)
        fisher.incomplete_sales = 1
        fisher.full_bag()
        self.assertFalse(fisher.sell_pending)
        self.assertIsNotNone(fisher.failure)

    def test_empty_or_unreadable_selection_after_hover_cannot_start_a_sale(self):
        for price in (0, None):
            with (self.subTest(price=price),
                  patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(fishing, "sell_confirmation", return_value=None),
                  patch.object(fishing, "sell_page", return_value=True),
                  patch.object(fishing, "sells_for", return_value=price) as read,
                  patch.object(fishing, "confirm_up") as dialog,
                  patch.object(points, "centre", return_value=(120, 115)),
                  patch.object(game, "move_to") as move,
                  patch.object(game.desktop, "click_at") as click):
                self.assertFalse(fishing.sell_all(running, Mock()))
                move.assert_called_once()
                read.assert_called_once()
                click.assert_not_called()
                dialog.assert_not_called()

    def test_missing_or_changed_sell_dialog_after_hover_does_not_confirm(self):
        sell = (98, 91)
        for existing, after, clicks in ((None, None, 1), (None, ((109, 111), None), 1),
                                        ((sell, None), (sell, None), 0)):
            with (self.subTest(existing=existing, after=after),
                  patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(fishing, "sell_confirmation", side_effect=[existing, after]),
                  patch.object(fishing, "sell_page", return_value=True),
                  patch.object(fishing, "sells_for", return_value=25),
                  patch.object(fishing, "product_selected", return_value=True),
                  patch.object(fishing, "confirm_up", return_value=(sell, None)),
                  patch.object(points, "centre", return_value=(120, 115)),
                  patch.object(game, "move_to"),
                  patch.object(game.desktop, "click_at", return_value=True) as click,
                  patch.object(fishing, "answer") as answer):
                self.assertFalse(fishing.sell_all(running, Mock()))
                self.assertEqual(click.call_count, clicks)
                answer.assert_not_called()

    def test_lagging_confirmation_does_not_authorize_another_sale(self):
        with (patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "sell_confirmation", return_value=((98, 91), None)),
              patch.object(fishing, "nap", return_value=True),
              patch.object(points, "box", return_value=(20, 70, 180, 110)),
              patch.object(game, "move_to"),
              patch.object(fishing, "click_with_hover", return_value=True) as click):
            self.assertFalse(fishing.answer(running, Mock()))
            click.assert_not_called()
