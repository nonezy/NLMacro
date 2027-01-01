"""No game input. Failing a route must not dispatch its interaction."""
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

import event_crafting as craft
import fishing
import game
import quest_actions as qa
import quest_routes as routes


def running():
    return False


class RouteChecks(TestCase):
    def setUp(self):
        self.enterContext(patch.object(game, "daily_state", return_value=None))

    def test_checkered_wall_or_blank_frame_cannot_pass_as_diamond_plate(self):
        y, x = np.indices((508, 904))
        def image(a, b):
            v = np.where((a % 48 < 4) | (b % 48 < 4), 35, 91).astype(np.uint8)
            return cv2.cvtColor(v, cv2.COLOR_GRAY2RGB)

        plate = image(x + y, x - y)
        self.assertTrue(qa._grail_ledge(plate))
        self.assertTrue(qa._grail_ledge(cv2.resize(plate, (1808, 1018))))
        # A sand storm raises the black level and washes out the ridges.
        self.assertTrue(qa._grail_ledge(plate // 9 + 25))
        self.assertFalse(qa._grail_ledge(image(x, y) // 9 + 25))
        self.assertFalse(qa._grail_ledge(image(x, y)))
        self.assertFalse(qa._grail_ledge(image(x + y, x + y)))
        self.assertFalse(qa._grail_ledge(np.zeros_like(plate)))
        self.assertFalse(qa._grail_ledge(None))

    def test_dark_blue_landing_needs_both_ridge_directions(self):
        y, x = np.indices((508, 904))
        for a, b, expected in [(x+y, x-y, True), (x, y, False), (x-y, x-y, False)]:
            # In CORRUPTION the metal can be invisible in grayscale.
            rgb = np.full((508, 904, 3), 2, np.uint8)
            rgb[..., 2] = np.where((a % 36 < 4) | (b % 36 < 4), 4, 8)
            for second in (False, True):
                self.assertEqual(qa._grail_ledge(rgb, second=second), expected)
        rgb[..., 2] = 8
        self.assertFalse(qa._grail_ledge(rgb))

    def test_dim_ledge_waits_at_rest_for_visible_tread(self):
        # The blue night fog in CORRUPTION masks the entire platform.
        dim = np.full((508, 904, 3), (2, 2, 4), np.uint8)
        dim[:, ::4, 2] += 1
        self.assertIsNone(qa._grail_ledge(dim))
        self.assertIs(qa._grail_ledge(np.zeros_like(dim)), False)
        with (patch.object(game, "client_box"), patch.object(game, "grab"),
              patch.object(fishing, "wait_seconds", return_value=True) as wait,
              patch.object(fishing, "walk") as walk):
            report = Mock()
            check = Mock(side_effect=[None] * 5 + [True])
            self.assertTrue(qa._landing_visible(check, running, report=report))
            self.assertEqual(wait.call_count, 5)
            report.assert_called_once()
            walk.assert_not_called()
            check = Mock(side_effect=[None, None, None, False])
            self.assertFalse(qa._landing_visible(check, running, report=report))
            self.assertEqual(check.call_count, 4)
            wait.side_effect = [True, True, False]
            check = Mock(return_value=None)
            self.assertFalse(qa._landing_visible(check, running, report=report))
            self.assertEqual(check.call_count, 3)
            walk.assert_not_called()

    def test_persistent_darkness_cannot_trigger_respawn_or_blind_walk(self):
        with (patch.object(qa, "_grail_view", return_value=True),
              patch.object(qa, "_grail_ledge", return_value=None),
              patch.object(qa, "_restart_grail", return_value=True) as restart,
              patch.object(game, "client_box"), patch.object(game, "grab"),
              patch.object(fishing, "walk", return_value=True) as walk,
              patch.object(fishing, "wait_seconds", return_value=True) as wait):
            self.assertFalse(qa._walk_grail_backup(running, Mock()))
            restart.assert_not_called()
            self.assertEqual(walk.call_count, 1)
            elapsed = sum(call.args[0] for call in wait.call_args_list)
            self.assertGreaterEqual(elapsed, 90)
            self.assertLessEqual(elapsed, 121)

    def test_backup_grail_checks_both_landings_before_bench(self):
        route = routes.grail_backup_route()
        for result, count in [([False]*3, 1), ([True] + [False]*3, 2), ([True, True], 7)]:
            walks = []
            with (patch.object(qa, "_grail_view", return_value=True),
                  patch.object(qa, "_grail_ledge", side_effect=result),
                  patch.object(qa, "_restart_grail", return_value=False),
                  patch.object(qa, "_beam_landing", return_value=True) as landing,
                  patch.object(qa, "missed_left_ledge", return_value=False),
                  patch.object(qa, "upper_ledge", return_value=True),
                  patch.object(qa, "upper_stairs", return_value=True),
                  patch.object(qa, "_finish_grail", return_value=True),
                  patch.object(game, "client_box"), patch.object(game, "grab"),
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(fishing, "walk", side_effect=lambda part, _: walks.append(part) or True)):
                self.assertEqual(qa._walk_grail_backup(running, Mock()), all(result))
            self.assertEqual(len(walks), count)
            self.assertEqual(landing.call_count, int(all(result)))
            for part in walks:
                self.assertEqual(part[0][1], "down")
                self.assertEqual(part[-1][1], "up")
                self.assertEqual(sum(1 if op == "down" else -1 for _, op, _ in part), 0)
            expected = route if all(result) else [e for e in route if e[0] < (55 if count == 1 else 57)]
            self.assertEqual([(op, k) for part in walks for _, op, k in part],
                             [(op, k) for _, op, k in expected])

    def test_beam_needs_two_agreeing_views_and_only_one_correction(self):
        for views, step, result in [
                ([(-3, 0), (-3, 0)], None, True),
                ([None, None], None, False),
                ([(1, 82), None, None], None, False),
                ([(5, 0), None, (5, 0), (5, 0)], None, True),
                ([None, (5, 0), (5, 0)], None, True),
                ([(5, 0), None, (5, 0), None], None, False),
                ([(1, 82), (6, 82)], None, False),
                ([(3, 82), (3, 70)], None, False),
                ([(3, 82), (3, 82), (-5, 0), (-5, 0)], 62/220, True),
                ([(7, 136)] * 4, .405, False),
                ([(1, 82), (1, 82), None, None], 62/220, False)]:
            with (self.subTest(views=views), patch.object(game, "client_box"),
                  patch.object(game, "grab"), patch.object(qa, "beam_position", side_effect=views),
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True)):
                self.assertEqual(qa._beam_landing(running), result)
                if step is None:
                    walk.assert_not_called()
                else:
                    walk.assert_called_once_with([(0., "down", "s"), (step, "up", "s")], running)

    def test_stop_after_beam_capture_cancels_the_step(self):
        with (patch.object(game, "client_box"), patch.object(game, "grab"),
              patch.object(qa, "beam_position", return_value=(3, 82)),
              patch.object(fishing, "walk") as walk):
            self.assertFalse(qa._beam_landing(Mock(side_effect=[False, True])))
        walk.assert_not_called()

    def test_missing_upper_landings_stop_before_next_turn(self):
        for ledge, walks in [(False, 5), (True, 6)]:
            with (patch.object(qa, "_grail_view", return_value=True),
                  patch.object(qa, "_grail_ledge", return_value=True),
                  patch.object(qa, "_restart_grail", return_value=False),
                  patch.object(qa, "_beam_landing", return_value=True),
                  patch.object(qa, "missed_left_ledge", return_value=False),
                  patch.object(qa, "upper_ledge", return_value=ledge),
                  patch.object(qa, "upper_stairs", return_value=False),
                  patch.object(qa, "_finish_grail") as finish,
                  patch.object(game, "client_box"), patch.object(game, "grab"),
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(fishing, "walk", return_value=True) as walk):
                self.assertFalse(qa._walk_grail_backup(running, Mock()))
                self.assertEqual(walk.call_count, walks)
                finish.assert_not_called()

    def test_backup_cannot_request_another_restart_after_missing_a_landing(self):
        events = routes.grail_route(False)
        for missed, proceed, beam, expected, resets in [
                (0, True, True, True, 1), (3, True, True, False, 1),
                (0, False, True, False, 0), (0, True, False, False, 1)]:
            with (patch.object(qa, "_grail_view", return_value=True),
                  patch.object(qa, "_restart_grail", return_value=True) as restart,
                  patch.object(qa, "_grail_ledge", side_effect=[False]*missed + [True, True]),
                  patch.object(qa, "_beam_landing", return_value=beam),
                  patch.object(qa, "missed_left_ledge", return_value=False),
                  patch.object(qa, "upper_ledge", return_value=True),
                  patch.object(qa, "upper_stairs", return_value=True),
                  patch.object(qa, "_finish_grail", side_effect=[None, True]) as finish,
                  patch.object(game, "client_box"), patch.object(game, "grab"),
                  patch.object(fishing, "walk", return_value=proceed),
                  patch.object(fishing, "wait_seconds", return_value=True)):
                self.assertEqual(qa._walk_grail(events, running, Mock()), expected)
                self.assertEqual(restart.call_count, resets)
                self.assertEqual(finish.call_count, resets + int(expected))

    def test_restart_needs_game_hud_no_menu_and_active_task(self):
        with (patch.object(game.desktop, "require_foreground"),
              patch.object(game, "collection_open", return_value=False),
              patch.object(game, "inventory_shown", return_value=False) as inventory,
              patch.object(game, "client_box"), patch.object(game, "grab"),
              patch.object(qa.ocr, "read_lines", return_value=[]) as hud,
              patch.object(fishing, "respawn", return_value=True) as spawn,
              patch.object(game, "align_camera", return_value=True),
              patch.object(fishing, "wait_seconds", return_value=True)):
            self.assertFalse(qa._restart_grail(running, Mock()))
            hud.return_value = ["Roll"]
            inventory.return_value = True
            self.assertFalse(qa._restart_grail(running, Mock()))
            inventory.return_value = False
            self.assertFalse(qa._restart_grail(Mock(side_effect=[False, False, True]), Mock()))
            spawn.assert_not_called()
            self.assertTrue(qa._restart_grail(running, Mock()))
            spawn.assert_called_once_with(running)

    def test_pending_roll_retry_requires_all_three_labels_and_clear_hud(self):
        labels = ["Equip", "Delete", "Auto roll : ON"]
        with (patch.object(game.desktop, "require_foreground"),
              patch.object(game, "collection_open", return_value=False),
              patch.object(game, "inventory_shown", return_value=False),
              patch.object(game, "daily_state", return_value=None) as panel,
              patch.object(game, "client_box"), patch.object(game, "grab"),
              patch.object(qa.ocr, "read_lines") as read,
              patch.object(qa, "_prepare_walk", return_value=True) as prepare,
              patch.object(game, "tap") as tap, patch.object(game, "button") as click):
            read.side_effect = [[], labels]
            self.assertFalse(qa._restart_grail(running, Mock(), vip=False))
            for subset in (labels[:2], labels[1:], labels[::2],
                           ["Unequip", "Delete", "Auto roll : ON"],
                           ["Equip", "Delete", "Auto roll : OFF"]):
                read.side_effect = [[], subset]
                self.assertFalse(qa._restart_grail(running, Mock(), vip=True))
            panel.return_value = "unreadable"
            read.side_effect = [[], labels]
            self.assertFalse(qa._restart_grail(running, Mock(), vip=True))
            panel.return_value = None
            read.side_effect = [[], labels]
            stop = Mock(side_effect=[False, False, False, True])
            self.assertFalse(qa._restart_grail(stop, Mock(), vip=True))
            prepare.assert_not_called()
            read.side_effect = [[], labels]
            self.assertTrue(qa._restart_grail(running, Mock(), vip=True))
            prepare.assert_called_once_with(running, None)
            click.assert_not_called()
            tap.assert_not_called()

    def test_no_blind_correction_or_restart_in_an_unavailable_biome_after_the_last_step(self):
        for vip in (False, True):
            for name in ("NORMAL", "AURORA", "GLITCHED", "DREAMSPACE", "CYBERSPACE", "LOST FOREST",
                         "THE RADIANT FOREST", "RADIANT FOREST", "SNOWY", "UNKNOWN", None):
                current = "WINDY"
                visit = qa.QuestActions(dict(auto_chalice=True, chalice_biomes="WINDY, SNOWY"),
                                        lambda: current, vip)
                visit.grail.confirm("SNOWY", Mock())

                def walk(events, halt):
                    nonlocal current
                    self.assertEqual(events, routes.grail_route(vip))
                    current = name
                    self.assertFalse(halt())
                    return True

                with (self.subTest(vip=vip, name=name), patch.object(qa, "_prepare_walk", return_value=True),
                      patch.object(qa, "_grail_view", return_value=True),
                      patch.object(fishing, "walk", side_effect=walk) as movement,
                      patch.object(fishing, "wait_seconds", return_value=True),
                      patch.object(qa, "_finish_grail", return_value=None) as finish,
                      patch.object(qa, "_restart_grail", return_value=False) as restart,
                      patch.object(qa, "_offer") as offer):
                    report = Mock()
                    visit.visit(running, report)
                    movement.assert_called_once()
                    finish.assert_not_called()
                    restart.assert_not_called()
                    offer.assert_not_called()
                    self.assertFalse(visit.due())
                    self.assertEqual(visit.boosts, {"SNOWY"})
                    self.assertIn(name or "—", report.call_args.args[0])
                    current = "WINDY"
                    self.assertTrue(visit.due())

    def test_weather_changes_during_the_two_empty_views_do_not_trigger_a_blind_retry(self):
        current = "WINDY"
        visit = qa.QuestActions(dict(auto_chalice=True, chalice_biomes="WINDY"), lambda: current, True)

        def finish(*args):
            nonlocal current
            current = "AURORA"
            return None

        with (patch.object(qa, "_prepare_walk", return_value=True),
              patch.object(qa, "_grail_view", return_value=True),
              patch.object(fishing, "walk", return_value=True),
              patch.object(fishing, "wait_seconds", return_value=True),
              patch.object(qa, "_finish_grail", side_effect=finish) as observed,
              patch.object(qa, "_restart_grail", return_value=False) as restart,
              patch.object(qa, "_offer") as offer):
            visit.visit(running, Mock())
            observed.assert_called_once()
            restart.assert_not_called()
            offer.assert_not_called()

    def test_only_one_reset_when_the_final_ladder_was_missed_before_any_step(self):
        for results, ok, repeats in (([None, True], True, 1), ([None, None], False, 1),
                                     ([False], False, 0), ([True], True, 0)):
            with (self.subTest(results=results), patch.object(qa, "_grail_view", return_value=True),
                  patch.object(qa, "_landing_visible", return_value=True),
                  patch.object(qa, "_beam_landing", return_value=True),
                  patch.object(qa, "_clear_left_ledge", return_value=True),
                  patch.object(qa, "_finish_grail", side_effect=results),
                  patch.object(qa, "_restart_grail", return_value=True) as restart,
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(game, "tap") as tap):
                self.assertEqual(qa._walk_grail(routes.grail_route(False), running, Mock()), ok)
                self.assertEqual(restart.call_count, repeats)
                self.assertEqual(walk.call_count, 1 + 7 * repeats)
                tap.assert_not_called()

    def test_only_repeat_wall_jump_once_if_two_views_agree_we_are_still_below(self):
        events = routes.grail_backup_route()
        for below, result, repeat in [
                ([False], True, False), ([True, False], None, False),
                ([True, True, True], False, True), ([True, True, False], True, True)]:
            with (self.subTest(below=below), patch.object(game, "client_box"),
                  patch.object(game, "grab"), patch.object(qa, "missed_left_ledge", side_effect=below),
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True)):
                self.assertEqual(qa._clear_left_ledge(events, running), result)
                self.assertEqual(walk.call_count, int(repeat))
                if repeat:
                    section = walk.call_args.args[0]
                    self.assertLess(section[-1][0], 3.)
                    self.assertEqual([k for _, op, k in section if op == "down"],
                                     ["w", " ", "s", "a", " "])
                    self.assertEqual(section[-1][1:], ("up", "a"))

    def test_backup_never_starts_a_third_walk_after_a_missed_wall(self):
        events = routes.grail_route(False)
        for observations, jump, repeats, success in [
                ([True, True, False], True, 1, True),
                ([True] * 3, True, 1, False),
                ([True, False], True, 1, False),
                ([True, True], False, 1, False)]:
            with (self.subTest(views=observations, jump=jump),
                  patch.object(qa, "_grail_view", return_value=True),
                  patch.object(qa, "_landing_visible", return_value=True),
                  patch.object(qa, "_beam_landing", return_value=True),
                  patch.object(qa, "_finish_grail", side_effect=[None, True]),
                  patch.object(qa, "missed_left_ledge", side_effect=observations),
                  patch.object(qa, "_walk_section", side_effect=lambda _, a, b, stop: a != 69.64 or jump),
                  patch.object(qa, "_restart_grail", return_value=True) as restart,
                  patch.object(game, "client_box"), patch.object(game, "grab"),
                  patch.object(fishing, "walk", return_value=True),
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(game, "tap") as tap):
                self.assertEqual(qa._walk_grail(events, running, Mock()), success)
                self.assertEqual(restart.call_count, repeats)
                tap.assert_not_called()

    def test_backup_grail_faces_the_wall_before_takeoff_and_backs_off_before_climbing(self):
        steps = [(round(t, 3), op, k) for t, op, k in routes.grail_backup_route() if 69 < t < 71.2]
        self.assertEqual(steps, [(69.026, "down", "a"), (69.026, "down", "w"),
                                 (69.376, "up", "a"), (69.502, "up", "w"),
                                 (69.782, "down", "w"), (69.782, "down", " "),
                                 (69.982, "up", " "), (70.202, "up", "w"),
                                 (70.692, "down", "s"), (70.824, "up", "s"),
                                 (71.11, "down", "a"), (71.11, "down", " ")])

    def test_backup_holds_towards_the_wall_then_release_before_the_next_jump(self):
        steps = [(round(t, 3), op, k) for t, op, k in routes.grail_backup_route() if 72.56 < t < 75.7]
        self.assertEqual(steps, [(72.73, "down", "a"), (72.73, "down", "w"),
                                 (72.91, "up", "w"), (73.29, "up", "a"),
                                 (73.64, "down", "w"), (73.64, "down", " "),
                                 (73.84, "up", " "), (73.969, "up", "w"),
                                 (74.598, "down", "d"), (75.538, "up", "d")])

    def test_daily_reward_at_the_bowl_must_clear_before_checking_the_position(self):
        for vip in (False, True):
            for cleared, cancelled in ((True, False), (False, False), (True, True)):
                calls = []
                stopped = False

                def reward(halt, report):
                    nonlocal stopped
                    calls.append("daily")
                    stopped = cancelled
                    return cleared

                with (self.subTest(vip=vip, cleared=cleared, cancelled=cancelled),
                      patch.object(qa, "_grail_view", return_value=True),
                      patch.object(fishing, "walk", return_value=True) as walk,
                      patch.object(fishing, "wait_seconds", return_value=True),
                      patch.object(game, "handle_daily_rewards", side_effect=reward),
                      patch.object(qa, "_finish_grail", side_effect=lambda *a: calls.append("bowl") or True),
                      patch.object(qa, "_restart_grail") as restart, patch.object(game, "tap") as tap):
                    result = qa._walk_grail(routes.grail_route(vip), lambda: stopped, Mock(), vip=vip)
                    ok = cleared and not cancelled
                    self.assertEqual(calls, ["daily", "bowl"] if ok else ["daily"])
                    self.assertIs(result, ok)
                    walk.assert_called_once()
                    restart.assert_not_called()
                    tap.assert_not_called()

    def test_bowl_steps_require_stable_position_and_confirm_arrival(self):
        near, far, diagonal = (-.19, .06), (-.58, -.05), (-.35, -.16)
        for positions, result, moves in [
                ([None, None], None, []), ([far, None, None], False, []), ([far, diagonal], False, []),
                ([None, near, near], True, []),
                ([(.32, .03)] * 2, False, []), ([(-.32, .01), (-.30, .01)], False, []),
                ([near] * 2, True, []), ([far, far, None], False, [" a"]),
                ([far] * 6, False, [" a", " a"]), ([diagonal, diagonal, near, near], True, [" aw"]),
                ([far, far, diagonal, diagonal, near, near], True, [" a", " aw"])]:
            with (self.subTest(positions=positions), patch.object(game, "client_box"),
                  patch.object(game, "grab"), patch.object(qa, "grail_position", side_effect=positions),
                  patch.object(qa.proximity, "keys", return_value=()),
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True)):
                self.assertEqual(qa._finish_grail(running), result)
                self.assertEqual(walk.call_count, len(moves))
                for call, keys in zip(walk.call_args_list, moves):
                    route, halt = call.args
                    self.assertIs(halt, running)
                    for action in ("down", "up"):
                        self.assertEqual("".join(sorted(k for _, op, k in route if op == action)), keys)
                    self.assertLessEqual(route[-1][0], .66)

    def test_level_vip_cup_just_outside_normal_range_permits_one_bounded_jump(self):
        far, near = (-.685, .015), (-.18, .01)
        for pair, ok in [([far, far], True), ([far, None], False),
                         ([far, (-.635, .01)], False), ([(-.685, .06)] * 2, False),
                         ([(-.73, .0)] * 2, False)]:
            with (self.subTest(pair=pair), patch.object(game, "client_box"),
                  patch.object(game, "grab"), patch.object(qa.proximity, "keys", return_value=()),
                  patch.object(qa, "grail_position", side_effect=pair + [near, near]) as locate,
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(game, "tap") as tap):
                self.assertIs(qa._finish_grail(running, qa.GRAIL_VIP_FACTOR), ok)
                self.assertTrue(all(c.kwargs["vip"] for c in locate.call_args_list))
                tap.assert_not_called()
                self.assertEqual(walk.call_count, int(ok))
                if ok:
                    steps = walk.call_args.args[0]
                    self.assertEqual([(op, k) for t, op, k in steps],
                                     [("down", " "), ("down", "a"), ("up", " "), ("up", "a")])
                    self.assertAlmostEqual(steps[-1][0], .528)

    def test_vip_landing_takes_at_most_one_alignment_step_then_checks_both_views_again(self):
        low, level, near = (-.69, -.091), (-.697, -.006), (-.18, -.01)
        for positions, ok, count in [
                ([low, low, level, level, near, near], True, 2),
                ([low, low, None], False, 1),
                ([low, low, low, low], False, 1),
                ([low, (-.69, -.11)], False, 0),
                ([(-.69, -.04), (-.69, -.06)], False, 0)]:
            with (self.subTest(positions=positions), patch.object(game, "client_box"),
                  patch.object(game, "grab"), patch.object(qa.proximity, "keys", return_value=()),
                  patch.object(qa, "grail_position", side_effect=positions),
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(game, "tap") as tap):
                self.assertIs(qa._finish_grail(running, qa.GRAIL_VIP_FACTOR), ok)
                self.assertEqual(walk.call_count, count)
                if count:
                    first = walk.call_args_list[0].args[0]
                    self.assertEqual([(op, k) for t, op, k in first], [("down", "w"), ("up", "w")])
                    self.assertAlmostEqual(first[-1][0], .104)
                tap.assert_not_called()

    def test_only_a_pickup_prompt_can_be_ignored_at_a_missed_ladder(self):
        for labels, result in ((["x1 Icicle required", "Offer"], True), ([], False),
                               (["x2 Icicle required", "Offer"], False),
                               (["x1 Icicle required", "Offer all"], False),
                               (["x1 Unknown required", "Offer"], False),
                               (["Pickup"], None), (["Pick up"], None), (["Pick up", "Offer"], False)):
            with (self.subTest(labels=labels), patch.object(game, "client_box"),
                  patch.object(game, "grab"), patch.object(qa, "grail_position", return_value=None),
                  patch.object(qa.proximity, "keys", return_value=[(40, 35, 18)]),
                  patch.object(qa.proximity, "labels_at", return_value=labels),
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(fishing, "walk") as walk):
                self.assertIs(qa._finish_grail(running), result)
                walk.assert_not_called()

    def test_offer_at_the_bowl_stops_movement_before_measuring_more_distance(self):
        # WINDY in Nightcap. The panel obscured the outline after one step.
        for appeared in (0, 1, 2):
            with (self.subTest(appeared=appeared),
                  patch.object(game, "client_box"), patch.object(game, "grab"),
                  patch.object(qa.proximity, "keys", side_effect=[[]] * appeared + [[(40, 35, 30)]]),
                  patch.object(qa.proximity, "labels_at", return_value=["x1 Wind essence required", "Offer"]),
                  patch.object(qa, "grail_position", return_value=(-.38, .015)) as measure,
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(game, "tap") as tap):
                self.assertIs(qa._finish_grail(running), True)
                self.assertEqual(measure.call_count, appeared)
                self.assertEqual(walk.call_count, int(appeared == 2))
                tap.assert_not_called()

    def test_unknown_or_multiple_prompts_cannot_trigger_a_step(self):
        for caps in ([(40, 35, 30)], [(40, 35, 30), (80, 120, 25)]):
            with (self.subTest(caps=caps), patch.object(game, "client_box"), patch.object(game, "grab"),
                  patch.object(qa.proximity, "keys", return_value=caps),
                  patch.object(qa.proximity, "labels_at", return_value=["Talk"]),
                  patch.object(qa, "grail_position", return_value=(-.46, 0)),
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(fishing, "walk") as walk):
                self.assertIs(qa._finish_grail(running), False)
                walk.assert_not_called()

    def test_stop_after_bowl_capture_blocks_movement(self):
        cancelled = False

        def locate(_, *, vip):
            self.assertFalse(vip)
            nonlocal cancelled
            cancelled = True
            return (-.5, 0)

        with (patch.object(game, "client_box"), patch.object(game, "grab"),
              patch.object(qa.proximity, "keys", return_value=[]),
              patch.object(qa, "grail_position", side_effect=locate),
              patch.object(fishing, "walk") as walk):
            self.assertFalse(qa._finish_grail(lambda: cancelled))
            walk.assert_not_called()

    def test_backup_grail_approaches_the_stairs_before_two_separate_jumps(self):
        events = routes.grail_backup_route()
        steps = [(round(t, 3), k) for t, op, k in events if 77.8 < t < 81.5 and op == "down"]
        self.assertEqual(steps, [(77.96, "w"), (78.96, "w"), (78.96, " "),
                                 (79.79, "d"), (80.311, "w"), (80.311, " ")])

    def test_backup_grail_releases_jump_on_the_block_before_crossing_the_gap(self):
        events = routes.grail_backup_route()
        first = [(round(t, 3), op, k) for t, op, k in events if 82.8 < t < 83.7]
        self.assertEqual(first, [(82.925, "down", " "), (82.965, "down", "d"),
                                 (83.075, "up", " "), (83.385, "up", "d")])
        edge = [(round(t, 3), op, k) for t, op, k in events if 83.7 < t < 84.6]
        self.assertEqual(edge, [(83.775, "down", "w"), (84.17, "up", "w"),
                                (84.505, "down", "d"), (84.505, "down", " ")])
        jumps = [(round(t, 3), op) for t, op, k in events if 87 < t < 89 and k == " "]
        self.assertEqual(jumps, [(87.292, "down"), (87.482, "up"),
                                 (88.252, "down"), (88.442, "up")])
        right = [(round(t, 3), op) for t, op, k in events if 86.8 < t < 89 and k == "d"]
        self.assertEqual(right, [(86.902, "down"), (87.884, "up"),
                                 (88.252, "down"), (88.795, "up")])
        # Stop just inside the notch before starting the diagonal.
        self.assertEqual([(round(t, 3), op) for t, op, k in events if 89 < t < 90 and k == "s"],
                         [(89.462, "down"), (89.822, "up")])

    def test_fast_menus_do_not_shorten_grail_landing(self):
        waits = []
        with (patch.object(game, "PACE", .6),
              patch.object(fishing, "respawn", return_value=True),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(game, "align_camera", return_value=True),
              patch.object(fishing, "walk", return_value=True),
              patch.object(fishing, "wait_seconds", side_effect=lambda t, _: waits.append(t) or True)):
            self.assertTrue(qa._approach(routes.grail_route(False), running, Mock()))
        self.assertEqual(waits, [.5, .8])

    def test_changing_biome_finishes_the_open_menu_but_cancels_the_walk(self):
        events = routes.grail_route(False)
        for action in ("respawn", "align"):
            cancelled = False

            def change(stop):
                nonlocal cancelled
                cancelled = True
                self.assertFalse(stop())
                return True

            with (self.subTest(action=action), patch.object(fishing, "respawn", return_value=True) as respawn,
                  patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(game, "align_camera", return_value=True) as align,
                  patch.object(qa, "_walk_grail") as walk):
                (respawn if action == "respawn" else align).side_effect = change
                self.assertFalse(qa._approach(events, lambda: cancelled, Mock(),
                                              grail_vip=False, ui_halt=running))
                self.assertEqual(align.call_count, int(action == "align"))
                walk.assert_not_called()

    def test_regular_overhead_offer_waits_for_the_label_without_another_drag(self):
        with (patch.object(qa, "_offer_prompt", return_value=False) as read,
              patch.object(qa, "wait", side_effect=lambda check, _: check()),
              patch.object(game, "grab"), patch.object(game, "client_box"),
              patch.object(game, "button") as mouse, patch.object(game, "tap") as tap):
            self.assertFalse(qa._offer("Icicle", running, overhead=True))
            read.assert_called_once()
            mouse.assert_not_called()
            tap.assert_not_called()

    def test_regular_overhead_still_rechecks_offer_before_interaction(self):
        for confirmed in (True, False):
            with (patch.object(qa, "_offer_prompt", side_effect=[True, confirmed]) as read,
                  patch.object(qa, "_offer_receipt", return_value=False),
                  patch.object(qa, "wait", side_effect=lambda check, _: check()),
                  patch.object(game, "grab"), patch.object(game, "client_box"),
                  patch.object(game, "tap") as tap):
                self.assertEqual(qa._offer("Icicle", running, overhead=True), confirmed)
                self.assertEqual(read.call_count, 2)
                self.assertEqual(tap.call_count, int(confirmed))

    def test_stella_bridge_jumps_and_turn_into_the_arch(self):
        # End the first jump before the next step. A held Space can trigger
        # a second jump early, leaving two different starting points for S.
        def approach(vip):
            events = craft.route(vip)[:-2]  # no movement inside the sanctuary
            start = max(t for t, op, key in events if op == "down" and key == "a")
            return [(round(t - start, 3), op, k) for t, op, k in events if t >= start]

        self.assertEqual(approach(False), [
            (0., "down", " "), (0., "down", "a"), (.22, "up", " "),
            (1.90, "down", " "), (2.20, "up", " "), (5.65, "up", "a"),
            (5.70, "down", "s"), (8.20, "up", "s"),
        ])
        self.assertEqual(approach(True), [
            (0., "down", " "), (0., "down", "a"), (.22, "up", " "),
            (1.52, "down", " "), (1.82, "up", " "), (4.43, "up", "a"),
            (4.48, "down", "s"), (6.48, "up", "s"),
        ])

    def test_workshop_route_contains_only_movement(self):
        for vip in (True, False):
            events = craft.route(vip)
            self.assertTrue(all(k in "wasd " for _, _, k in events))
            end = max(t for t, action, k in events if action == "up" and k == "s")
            self.assertAlmostEqual(events[-2][0] - end, 1.)

    def test_workshop_or_cauldron_text_alone_does_not_authorize_f(self):
        with (patch.object(craft, "_screen", return_value=False),
              patch.object(craft, "_modal", return_value=False),
              patch.object(craft.npc_walk, "can_retry", return_value=True) as retry,
              patch.object(fishing, "respawn", return_value=True),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(game, "align_camera", return_value=True),
              patch.object(game, "take_foreground", return_value=object()),
              patch.object(craft, "walk_to_stella", return_value=True),
              patch.object(fishing, "nap", return_value=True),
              patch.object(game, "client_box"), patch.object(game, "tap") as tap,
              patch.object(game, "grab", return_value=np.zeros((80, 320, 3), np.uint8)),
              patch.object(craft, "wait", side_effect=lambda check, *args: check()),
              patch.object(craft, "read", return_value=["cauldron"])):
            self.assertFalse(craft._open({}, True, True, running, Mock()))
            retry.assert_called_once()
            tap.assert_not_called()

    def test_grail_keeps_stationary_jumps_on_the_route_clock(self):
        legs = (("s", 1., ()), ("", .5, (.1,)), ("a", 1., ()))
        with (patch.object(routes, "_grail_approach", return_value=legs),
              patch.object(routes, "GRAIL_BACKUP_CLIMB", ()),
              patch.object(routes, "_GRAIL_VIP_FIRST_STEP", ()),
              patch.object(routes, "_GRAIL_FROM_SECOND_JUMP", legs),
              patch.object(routes, "_GRAIL_BENCH_LANDING", ())):
            for vip, factor in [(True, 1.), (False, 1.25)]:
                if vip:
                    _, events = routes._grail_events(legs=routes._vip_bench_legs())
                    events.sort()
                else:
                    events = routes.grail_route(False)
                self.assertAlmostEqual(events[-1][0], 2 * factor + .625)
                jump, release = [t for t, _, k in events if k == " "]
                self.assertAlmostEqual(jump, factor + .125)
                self.assertAlmostEqual(release - jump, .05)

    def test_regular_grail_faces_ladder_for_a_second_before_strafing(self):
        events = routes.grail_route(False)
        start = next(t for t, op, k in events if 31 < t < 32 and op == "down" and k == "a")
        turn = next(t for t, op, k in events if start < t and op == "down" and k == "s")
        self.assertAlmostEqual(start, 31.6125)
        self.assertAlmostEqual(turn - start, 1.0625)

    def test_regular_grail_jump_and_direction_after_first_ladder(self):
        events = routes.grail_route(False)
        ladder = [(round(t, 4), op, k) for t, op, k in events if 36.3 < t < 37.]
        self.assertIn((36.6125, "down", " "), ladder)
        self.assertIn((36.775, "down", "d"), ladder)

    def test_regular_grail_leaves_room_for_first_diagonal_before_the_bench(self):
        events = routes.grail_route(False)
        side = [(round(t, 4), op) for t, op, k in events if 46 < t < 47 and k == "d"]
        self.assertEqual(side, [(46.1325, "down"), (46.6875, "up")])
        self.assertIn((47.0625, "down", " "), [(round(t, 4), op, k) for t, op, k in events])

    def test_backup_grail_clears_the_bench_and_walks_the_beam_in_one_go(self):
        events = routes.grail_backup_route()
        beam = [(round(t, 3), op, k) for t, op, k in events if 58.77 < t < 62.3]
        self.assertEqual(beam, [(58.805, "down", "d"), (59.08, "up", "d"),
                                (59.43, "down", "s"), (60.705, "down", "a"),
                                (60.788, "up", "a"), (61.903, "up", "s"),
                                (62.283, "down", "a")])

    def test_vip_recording_rests_after_the_second_bridge_and_holds_space_on_the_lip(self):
        events = routes.grail_route(True)
        self.assertEqual(events[:4], [(0., "down", "s"), (0., "down", "a"),
                                      (3.2, "up", "a"), (6.23, "up", "s")])
        self.assertEqual([e for e in events if 20 < e[0] < 27], [
            (20.441, "up", "s"), (21.186, "down", " "), (21.205, "down", "a"),
            (21.208, "down", "s"), (21.856, "up", " "), (21.905, "up", "a"),
            (22.106, "down", " "), (25.686, "up", " "), (26.736, "down", "a"),
            (26.768, "up", "s")])
        self.assertEqual(routes.GRAIL_VIP_BRIDGE_REST, 20.441)
        self.assertAlmostEqual(routes.grail_route(False)[3][0], 7.0625)

    def test_vip_uses_native_ladder_timing_and_only_scales_movement_after_the_wall(self):
        events = routes.grail_route(True)
        self.assertEqual(len(events), 220)
        self.assertEqual([e for e in events if 39.8 < e[0] < 40.3],
                         [(39.853, "down", "d"), (40.116, "up", "d")])
        self.assertEqual([e for e in events if 31.2 <= e[0] < 33.25], [
            (31.215, "down", "s"), (31.983, "down", " "), (32.093, "up", " "),
            (32.805, "up", "s"), (33.235, "down", " ")])
        self.assertEqual([(round(t, 3), op, k) for t, op, k in events[79:86]], [
            (46.975, "down", "s"), (47.275, "up", "s"), (48.240, "up", "a"),
            (48.595, "down", "s"), (50.145, "up", "s"),
            (50.405, "down", "d"), (50.849, "up", "d")])
        self.assertEqual([(round(t, 3), op, k) for t, op, k in events[86:95]], [
            (50.849, "down", "s"), (51.149, "up", "s"),
            (51.329, "down", " "), (51.379, "up", " "),
            (51.554, "down", "a"), (51.554, "down", "s"),
            (51.854, "up", "a"), (51.854, "up", "s"),
            (52.594, "down", " ")])
        regular = routes.grail_route(False)[76:122]
        vip = events[94:140]
        # Both routes share the climb from the second takeoff.
        held = set()
        previous = regular[0][0]
        elapsed = vip[0][0]
        for (t, op, k), (actual, action, key) in zip(regular, vip, strict=True):
            elapsed += (t - previous) * (.8 if held else 1.)
            previous = t
            self.assertEqual((action, key), (op, k))
            if k != " " or op == "down":
                self.assertAlmostEqual(actual, elapsed)
            if k != " ":
                (held.add if op == "down" else held.remove)(k)
        self.assertFalse(held)

    def test_regular_recording_retains_the_original_jumps_and_stops(self):
        climb = sorted((round(t * 1000), op, k)
                       for t, op, k in routes._recorded(routes.GRAIL_REGULAR_CLIMB))
        self.assertEqual(len(climb), 82)
        self.assertEqual([t for t, op, k in climb if op == "down" and k == " "],
                         [4325, 14299, 21011, 21933, 24593, 27232, 29014, 32709, 41735])
        self.assertEqual(climb[:4], [(0, "down", "s"), (2349, "up", "s"),
                                    (3191, "down", "a"), (3530, "up", "a")])
        self.assertEqual(climb[26:34], [(14299, "down", " "), (14397, "down", "a"),
                                        (14430, "up", " "), (14878, "up", "a"),
                                        (16331, "down", "a"), (17270, "up", "a"),
                                        (18343, "down", "w"), (19856, "up", "w")])
        self.assertEqual(climb[58:66], [(30901, "down", "d"), (31010, "up", "d"),
                                        (31683, "down", "s"), (32023, "up", "s"),
                                        (32492, "down", "d"), (32709, "down", " "),
                                        (32949, "up", " "), (33521, "up", "d")])
        self.assertEqual(climb[-4:], [(41735, "down", " "), (41868, "up", " "),
                                      (41871, "down", "a"), (44139, "up", "a")])
    def test_regular_climb_shortens_only_long_stops_after_the_bench(self):
        events = routes.grail_route(False)
        self.assertEqual(events[:122], routes.grail_backup_route()[:122])
        start = routes.GRAIL_BENCH + routes.GRAIL_BENCH_SETTLE
        self.assertAlmostEqual(start, 59.97)
        recorded = sorted(routes._recorded(routes.GRAIL_REGULAR_CLIMB))
        self.assertEqual(len(events[122:]), len(recorded))
        held = set()
        last = 0
        elapsed = start
        shortened = 0
        for (t, op, k), (actual, action, key) in zip(recorded, events[122:]):
            self.assertEqual((op, k), (action, key))
            gap = t - last
            if gap > .6 and not held:
                gap = .4
                shortened += 1
            elapsed += gap
            self.assertAlmostEqual(actual, elapsed)
            (held.add if op == "down" else held.remove)(k)
            last = t
        self.assertFalse(held)
        self.assertEqual(shortened, 10)
        self.assertAlmostEqual(events[-1][0] - events[-2][0], 2.268)
        self.assertAlmostEqual(events[-1][0], 96.881)

    def test_regular_camera_is_one_step_lower_only_on_the_primary_route(self):
        window = Mock()
        with (patch.object(game, "tilt_up", return_value=True) as tilt,
              patch.object(game.desktop, "require_foreground", return_value=window),
              patch.object(game, "client_rect", return_value=(0, 0, 1808, 1018)),
              patch.object(game, "move_to"), patch.object(game, "park_pointer"),
              patch.object(game.desktop, "scroll") as wheel,
              patch.object(fishing, "wait_seconds", return_value=True),
              patch.object(fishing, "walk", return_value=True),
              patch.object(qa, "_walk_grail_backup", return_value=True),
              patch.object(qa, "_restart_grail", return_value=True),
              patch.object(qa, "_finish_grail", side_effect=[None, True, True])):
            for vip in (False, True):
                self.assertTrue(qa._walk_grail(routes.grail_route(vip), running, Mock(), vip=vip))
        self.assertEqual([c.kwargs["steps"] for c in tilt.call_args_list], [19, 20, 20])
        self.assertEqual([c.args for c in wheel.call_args_list], [(1,)] * 12)

    def test_regular_walk_is_uninterrupted_until_the_bowl(self):
        events = routes.grail_route(False)
        with (patch.object(qa, "_grail_view", return_value=True),
              patch.object(game, "grab", side_effect=AssertionError("mid-route capture")),
              patch.object(qa, "_finish_grail", return_value=True) as finish,
              patch.object(fishing, "walk", return_value=True) as walk,
              patch.object(fishing, "wait_seconds", return_value=True) as wait,
              patch.object(qa, "_walk_grail_backup") as backup):
            self.assertTrue(qa._walk_grail(events, running, Mock()))
            walk.assert_called_once_with(events, running)
            wait.assert_called_once_with(.8, running)
            finish.assert_called_once_with(running, 1.)
            backup.assert_not_called()

    def test_regular_abort_never_plays_a_backup_or_tries_to_offer(self):
        events = routes.grail_route(False)
        for walk_ok in (True, False):
            with (self.subTest(walk_ok=walk_ok),
                  patch.object(qa, "_grail_view", return_value=True),
                  patch.object(fishing, "walk", return_value=walk_ok),
                  patch.object(fishing, "wait_seconds", return_value=False),
                  patch.object(qa, "_finish_grail") as finish,
                  patch.object(qa, "_restart_grail") as reset,
                  patch.object(qa, "_walk_grail_backup") as backup):
                self.assertFalse(qa._walk_grail(events, running, Mock()))
                finish.assert_not_called()
                reset.assert_not_called()
                backup.assert_not_called()


    def test_vip_climb_keeps_the_two_recordings_at_native_speed(self):
        start = routes.vip_climb_start()
        events = routes.grail_route(True)
        self.assertAlmostEqual(start, 63.4675)
        climb = [(round(1000*(t-start)), op, k) for t, op, k in events if t >= start]
        self.assertEqual(len(climb), 80)
        self.assertEqual([t for t, op, k in climb if op == "down" and k == " "],
                         [3066, 15435, 17926, 19500, 20581, 22238, 24023, 26098, 31167, 34595])
        self.assertEqual(climb[:4], [(0, "down", "s"), (2032, "up", "s"),
                                    (2479, "down", "a"), (2661, "up", "a")])
        self.assertEqual(climb[8:12], [(4350, "down", "s"), (4490, "up", "s"),
                                      (4862, "down", "a"), (5284, "up", "a")])
        self.assertEqual(climb[14:18], [(6895, "down", "w"), (7586, "up", "w"),
                                       (7845, "down", "s"), (8119, "up", "s")])
        # Both left turns stay grounded. Only the leap after S remains.
        self.assertEqual(climb[24:36], [
            (10732, "down", "a"), (11157, "up", "a"),
            (11989, "down", "a"), (12689, "up", "a"),
            (14187, "down", "s"), (14476, "up", "s"),
            (14924, "down", "a"), (15435, "down", " "),
            (15550, "up", " "), (15780, "up", "a"),
            (17098, "down", "w"), (17581, "up", "w")])
        self.assertEqual(climb[-10:], [
            (30648, "down", "s"), (31167, "down", " "), (31300, "up", " "),
            (31590, "up", "s"), (32375, "down", "a"), (34375, "up", "a"),
            (34595, "down", " "), (34650, "down", "a"),
            (34735, "up", " "), (35150, "up", "a")])
        self.assertAlmostEqual(events[-1][0] - events[-3][0], .500)
        self.assertAlmostEqual(events[-1][0], 98.6175)
        self.assertEqual(set(k for _, _, k in climb), set("wasd "))

    def test_vip_plays_one_unmodified_walk_until_the_bowl(self):
        events = routes.grail_route(True)
        with (patch.object(qa, "_grail_view", return_value=True) as view,
              patch.object(game, "grab", side_effect=AssertionError("mid-route capture")),
              patch.object(game, "client_box"),
              patch.object(qa, "_finish_grail", return_value=True) as finish,
              patch.object(fishing, "walk", return_value=True) as walk,
              patch.object(fishing, "wait_seconds", return_value=True) as wait,
              patch.object(game, "tap") as tap):
            self.assertTrue(qa._walk_grail(events, running, Mock(), vip=True))
            view.assert_called_once_with(running, steps=20)
            walk.assert_called_once_with(events, running)
            wait.assert_called_once_with(.8, running)
            finish.assert_called_once_with(running, routes.GRAIL_VIP_FACTOR)
            tap.assert_not_called()

    def test_vip_interruption_never_triggers_a_finish_or_restart(self):
        events = routes.grail_route(True)
        for walk_ok in (False, True):
            with (self.subTest(walk_ok=walk_ok), patch.object(qa, "_grail_view", return_value=True),
                  patch.object(fishing, "walk", return_value=walk_ok) as walk,
                  patch.object(fishing, "wait_seconds", return_value=False),
                  patch.object(qa, "_finish_grail") as finish,
                  patch.object(qa, "_restart_grail") as reset):
                self.assertFalse(qa._walk_grail(events, running, Mock(), vip=True))
                walk.assert_called_once_with(events, running)
                finish.assert_not_called()
                reset.assert_not_called()

    def test_vip_only_retries_after_two_empty_views_at_the_end(self):
        events = routes.grail_route(True)
        for arrival, success, runs in (([None, True], True, 2), ([None, None], False, 2),
                                       ([False], False, 1)):
            with (self.subTest(arrival=arrival), patch.object(qa, "_grail_view", return_value=True),
                  patch.object(fishing, "walk", return_value=True) as walk,
                  patch.object(fishing, "wait_seconds", return_value=True),
                  patch.object(qa, "_finish_grail", side_effect=arrival) as finish,
                  patch.object(qa, "_restart_grail", return_value=True) as reset):
                self.assertIs(qa._walk_grail(events, running, Mock(), vip=True), success)
                self.assertEqual([call.args[0] for call in walk.call_args_list], [events] * runs)
                self.assertEqual(finish.call_count, runs)
                self.assertEqual(reset.call_count, runs - 1)

    def test_backup_grail_steps_onto_ladder_before_climbing(self):
        events = routes.grail_backup_route()
        finish = [(round(t, 3), op, k) for t, op, k in events if t > 92.5]
        self.assertEqual(finish, [(92.658, "down", "d"), (92.658, "down", " "),
                                  (92.808, "up", " "), (93.541, "up", "d"),
                                  (93.973, "down", "s"), (94.833, "up", "s"),
                                  (95.162, "down", " "), (95.223, "down", "s"),
                                  (95.312, "up", " "), (95.714, "up", "s"),
                                  (96.199, "down", "a"), (98.051, "down", "s"),
                                  (98.161, "up", "s"), (99.028, "up", "a")])

    def test_delivery_cannot_combine_a_name_and_a_remote_talk_label(self):
        task = qa.Task("delivery ii", "Eternal Flame", npc="Stella")
        with (patch.object(qa, "read", return_value=["stella", "talk"]),
              patch.object(game, "grab", return_value=np.zeros((80, 320, 3), np.uint8)),
              patch.object(qa, "wait", side_effect=lambda check, *args: check()),
              patch.object(game, "client_box"), patch.object(game, "tap") as tap,
              patch.object(qa, "_choice", return_value=(40, 50)), patch.object(qa, "click") as click):
            self.assertFalse(qa._deliver(task, running, object()))
            tap.assert_not_called()
            click.assert_not_called()

    def test_delivery_requires_identical_scans_with_no_conflicting_completion(self):
        from linux_desktop import Window
        task = ["Delivery IV", "Give Potion of Bound to Lime", "0/1"]
        other = ["Delivery V", "Give Warp Potion to Jake", "0/1"]
        done = ["Delivery IV", "Give Potion of Bound to Lime", "1/1"]
        for first, second, authorized in ((task, task, True), (task + other, task, False),
                                         (task, task + done, False), (task + done, task + done, False)):
            with (self.subTest(first=first, second=second),
                  patch.object(qa.questboard, "quests_button", return_value=(0, 0, 5, 5)),
                  patch.object(game.desktop, "require_foreground", return_value=Window("fake", 0, 0, 1280, 720)),
                  patch.object(game, "grab", return_value=np.zeros((360, 448, 3), np.uint8)),
                  patch.object(game, "client_box"),
                  patch.object(qa.questboard, "quests_visible", side_effect=[True, False]),
                  patch.object(qa, "click", return_value=True),
                  patch.object(qa, "_task_lines", side_effect=[first, second]) as scans):
                self.assertEqual(bool(qa._tasks(running)), authorized)
                self.assertEqual([c.kwargs["separate_lines"] for c in scans.call_args_list], [False, True])

    def test_grail_camera_release_even_if_focus_lost_during_pan(self):
        with (patch.object(game, "client_box", return_value=(0, 0, 1280, 720)),
              patch.object(game, "grab"), patch.object(qa.proximity, "keys", return_value=[]),
              patch.object(game, "move_to"), patch.object(game, "button") as button,
              patch.object(game.desktop, "relative", side_effect=game.NotFocused("lost")),
              patch.object(game, "tap") as tap):
            with self.assertRaises(game.NotFocused):
                qa._offer("Icicle", running)
            self.assertEqual([call.args for call in button.call_args_list], [("right", True), ("right", False)])
            tap.assert_not_called()


class PromptRecognition(TestCase):
    def setUp(self):
        self.rgb = np.zeros((90, 400, 3), np.uint8)
        cv2.rectangle(self.rgb, (30, 30), (55, 57), (255, 255, 255), 2)
        self.key = self.enterContext(patch.object(qa.ocr, "read_word", return_value="E"))
        self.lines = self.enterContext(patch.object(qa.ocr, "read_lines", return_value=["Captain Flarg", "Talk"]))

    def test_key_and_caption_must_match_the_same_target(self):
        self.assertTrue(qa.proximity.prompt(self.rgb, "e", "Captain Flarg", "Talk"))
        self.assertFalse(qa.proximity.prompt(self.rgb, "e", "Jake", "Talk"))
        self.assertFalse(qa.proximity.prompt(self.rgb, "f", "Captain Flarg", "Talk"))
        self.lines.return_value = ["Cauldron", "Craft Potion"]
        self.assertFalse(qa.proximity.prompt(self.rgb, "f", "Cauldron", "Craft Potion"))
        self.key.return_value = "F"
        self.assertTrue(qa.proximity.prompt(self.rgb, "f", "Cauldron", "Craft Potion"))
        self.lines.return_value = ["Cauldron", "Craft Potion", "unavailable"]
        self.assertFalse(qa.proximity.prompt(self.rgb, "f", "Cauldron", "Craft Potion"))

    def test_talk_with_a_soft_right_edge_keeps_other_prompts_strict(self):
        image = self.rgb.copy()
        image[34:54, 56] = 174
        self.lines.return_value = ["Lime", "Talk"]
        self.assertTrue(qa.proximity.prompt(image, "e", "Lime", "Talk"))
        self.assertFalse(qa.proximity.prompt(image, "e", "Jake", "Talk"))
        self.assertFalse(qa.proximity.prompt(image, "f", "Lime", "Talk"))
        self.assertFalse(qa.proximity.prompt(np.hstack((image, self.rgb)), "e", "Lime", "Talk"))
        self.assertFalse(list(qa.proximity.keys(image, "e")))
        self.lines.return_value = ["x1 Icicle required", "Offer"]
        self.assertFalse(qa._offer_prompt(image, "Icicle"))
        self.lines.return_value = ["Lime", "Talk"]
        image[34:54, 56] = 0
        self.assertFalse(qa.proximity.prompt(image, "e", "Lime", "Talk"))

    def test_missing_dim_and_duplicate_key_block_ocr(self):
        duplicate = np.hstack((self.rgb, self.rgb))
        for frame in (None, self.rgb[:0], np.zeros_like(self.rgb), self.rgb // 2, duplicate):
            self.assertFalse(qa.proximity.prompt(frame, "e", "Captain Flarg", "Talk"))
        self.lines.assert_not_called()

    def test_grail_requires_exact_x1_item_and_offer(self):
        for lines, ok in ((["x1 Hour", "Glass required", "Offer"], True),
                          (["×1HourGlassrequired", "Offer"], True),
                          (["x1 Hour Glass required", "Offer all"], False),
                          (["x10 Hour Glass required", "Offer"], False),
                          (["x1 Hour Glass required", "x1 Icicle required", "Offer"], False)):
            self.lines.return_value = lines
            labels = qa.proximity.labels(self.rgb, "e", scale=1)
            self.assertEqual(qa.prompt_matches(labels, "Hour Glass"), ok)

    def test_partially_covered_required_can_stop_vip_movement_but_never_offer(self):
        labels = ["x1 Wind essence requir", "Offer"]
        self.lines.return_value = labels
        with patch.object(qa, "grail_position", return_value=(-.21, 0.)) as position:
            self.assertTrue(qa._offer_prompt(self.rgb, vip=True))
            self.assertFalse(qa._offer_prompt(self.rgb))
            self.assertFalse(qa._offer_prompt(self.rgb, "Wind Essence", vip=True))
            position.assert_called_once()
            for top in ("x10 Wind essence requir", "x1 Wind requir",
                        "x1 Wind essence", "x1 Wind essence request"):
                self.lines.return_value = [top, "Offer"]
                self.assertFalse(qa._offer_prompt(self.rgb, vip=True))
            self.lines.return_value = [labels[0], "Offer all"]
            self.assertFalse(qa._offer_prompt(self.rgb, vip=True))
            self.lines.return_value = labels
            for point in (None, (-.41, 0.)):
                position.return_value = point
                self.assertFalse(qa._offer_prompt(self.rgb, vip=True))

    def test_icicle_misread_requires_independent_exact_quantity_title_and_action(self):
        self.lines.return_value = ["x1 lcicle required", "Offer"]
        self.assertFalse(qa.prompt_matches(self.lines.return_value, "Icicle"))
        for fields, expected in [
                (["X1", "Icicle required", "Offer"], True),
                (["x1", "lciclerequired", "Offer"], False),
                (["x2", "Icicle required", "Offer"], False),
                (["x1", "Icicle", "Offer"], False),
                (["x1", "Icicle required", "Offer all"], False)]:
            self.key.side_effect = ["E", *fields]
            self.assertEqual(qa._offer_prompt(self.rgb, "Icicle"), expected)
        self.key.side_effect = ["E"]
        self.assertFalse(qa._offer_prompt(self.rgb, "Wind Essence"))
        self.key.side_effect = ["E"]
        self.assertFalse(qa._offer_prompt(self.rgb[:, :176], "Icicle"))
        self.key.side_effect = ["E"]
        self.lines.return_value = ["x1 lcicle required", "Offer", "Buy"]
        self.assertFalse(qa._offer_prompt(self.rgb, "Icicle"))

    def test_arrival_reads_the_icicle_panel_only_once_if_no_extra_text(self):
        self.lines.return_value = ["x1 lcicle required", "Offer"]
        self.key.side_effect = ["E", "x1", "Icicle required", "Offer"]
        self.assertTrue(qa._offer_prompt(self.rgb))
        self.lines.assert_called_once()

    def test_arrival_can_exclude_the_avatar_name_beside_the_icicle_panel(self):
        self.lines.side_effect = [["x1 Icicle required", "Offer", "Player"],
                                  ["x1 Icicle required", "Offer"]]
        self.key.side_effect = ["E"]
        self.assertTrue(qa._offer_prompt(self.rgb))
        wide, narrow = self.lines.call_args_list
        self.assertLess(narrow.args[0].shape[1], wide.args[0].shape[1])

    def test_wind_prompt_excludes_aura_beside_panel_but_reads_the_full_offer(self):
        label = ["x1 Wind essence required", "Offer"]
        with patch.object(qa.proximity, "keys", return_value=[(40, 44, 30)]):
            # The nameplate sticks out past the right edge of the Wind panel.
            self.rgb[:, 245:268] = (105, 125, 240)
            self.lines.side_effect = lambda crop: label + (["us"] if crop.any() else [])
            self.assertTrue(qa._offer_prompt(self.rgb, vip=True))
            self.assertTrue(qa._offer_prompt(self.rgb, "Wind Essence", vip=True))
            self.assertFalse(qa._offer_prompt(self.rgb, "Icicle", vip=True))
            self.lines.side_effect = None
            for invalid in (["x2 Wind essence required", "Offer"],
                            ["x1 Wind essence requir", "Offer"],
                            ["x1 Wind essence required", "Offer all"],
                            [*label, "Buy"]):
                self.lines.return_value = invalid
                self.assertFalse(qa._offer_prompt(self.rgb, "Wind Essence", vip=True))
                self.assertFalse(qa._offer_prompt(self.rgb))

    def test_rainy_prompt_rereads_all_rows_when_nameplate_overlaps_the_side(self):
        label = ["x1 Rainy", "Bottle required", "Offer"]
        with patch.object(qa.proximity, "keys", return_value=[(40, 44, 30)]):
            self.rgb[:, 232:268] = (105, 125, 240)
            self.lines.side_effect = lambda crop: ["x1 RainyE", "Bottle required", "name", "Offer"] if (
                crop.any()) else label
            self.assertTrue(qa._offer_prompt(self.rgb, vip=True))
            self.assertTrue(qa._offer_prompt(self.rgb, "Rainy Bottle", vip=True))
            self.assertFalse(qa._offer_prompt(self.rgb, "Wind Essence", vip=True))
            for tail in ("Offer all", "Off", "Exit"):
                label[2] = tail
                self.assertFalse(qa._offer_prompt(self.rgb, "Rainy Bottle", vip=True))
                self.assertFalse(qa._offer_prompt(self.rgb, vip=True))

    def test_hell_offer_needs_an_exact_reread_without_the_overlapping_rarity(self):
        with patch.object(qa.proximity, "keys", return_value=[(40, 44, 30)]):
            self.rgb[:, 244:268] = 255
            label = ["x1 Eternal Flame required", "Offer"]
            self.lines.side_effect = lambda crop: [*label, "70,000"] if crop.any() else label
            self.assertTrue(qa._offer_prompt(self.rgb, vip=True))
            self.assertTrue(qa._offer_prompt(self.rgb, "Eternal Flame", vip=True))
            label[0] = "x2 Eternal Flame required"
            self.assertFalse(qa._offer_prompt(self.rgb, "Eternal Flame", vip=True))

    def test_icicle_recheck_excludes_rim_behind_the_title_only(self):
        # The dark edge behind the rightmost five pixels of the top row
        # can turn into an extra period. Still read the entire action row.
        self.lines.return_value = ["x1 lcicle required", "Offer"]
        self.rgb[28:60, 193:197] = (120, 122, 128)
        self.key.side_effect = ["x1", "Icicle required", "Offer"]
        with patch.object(qa.proximity, "keys", return_value=[(40, 44, 32)]):
            self.assertTrue(qa._offer_prompt(self.rgb, "Icicle"))
        _, title, action = self.key.call_args_list
        self.assertFalse(title.args[0].any())
        self.assertTrue(action.args[0].any())

    def test_icicle_title_and_action_exclude_scenery_past_the_prompt(self):
        self.lines.return_value = ["x1 lcicle required", "Offer"]
        self.rgb[27:63, 209:229] = (230, 120, 25)
        self.key.side_effect = ["E", "x1", "Icicle required", "Offer"]
        self.assertTrue(qa._offer_prompt(self.rgb, "Icicle"))
        self.assertFalse(self.lines.call_args.args[0].any())
        for read in self.key.call_args_list[-2:]:
            self.assertGreater(read.args[0].shape[1], 90)
            self.assertFalse(read.args[0].any())


class GrailReceipt(TestCase):
    def setUp(self):
        self.enterContext(patch.object(game, "client_box"))
        self.read = self.enterContext(patch.object(qa, "read"))
        self.title = "itemoffered"
        self.body = 'your *resononce of elements" buff hos been enhonced.'

    def test_generic_success_needs_both_lines_twice_or_a_named_receipt(self):
        toast = [self.title, self.body]
        for first, second, ok in ((toast, toast, True), (toast, [], False),
                                  ([self.title], [self.body], False),
                                  ([self.title, "buff expired"], toast, False),
                                  (["you offered rainy bottle!"], [], True),
                                  (["you offered wind essence!"], [], False)):
            self.read.side_effect = [first, second]
            self.assertEqual(qa._offered("Rainy Bottle"), ok)

    def test_wrapped_icicle_receipt_needs_the_entire_adjacent_message_twice(self):
        body = ['your"resononce ofelements"buff hos', 'beenenhonced.']
        toast = [self.title, *body]
        self.read.side_effect = [toast, ["item offered", *body]]
        self.assertTrue(qa._offered("Icicle"))
        self.read.side_effect = [toast, toast[:-1]]
        self.assertFalse(qa._offered("Icicle"))
        self.read.side_effect = None
        for stale in (body, toast[:-1], [self.title, body[0], "expired", body[1]],
                      toast + body, toast + [self.title], [*body, self.title]):
            with self.subTest(stale=stale):
                self.read.return_value = stale
                self.assertEqual(qa._offer_receipt("Icicle"), "unclear")

    def test_missing_item_requires_a_matching_title_and_adjacent_body(self):
        missing = ["itemrequired", 'you don\'t hove "hour gloss"']
        self.read.return_value = missing
        self.assertEqual(qa._offer_receipt("Hour Glass"), "missing")
        self.assertEqual(qa._offer_receipt("Wind Essence"), "unclear")
        for partial in (missing[:1], missing[1:], missing + missing, missing[::-1],
                        [missing[0], "expired", missing[1]], missing + [self.title, self.body],
                        missing + ["you offered hour glass!"], [missing[0], missing[1] + " II"]):
            with self.subTest(partial=partial):
                self.read.return_value = partial
                self.assertEqual(qa._offer_receipt("Hour Glass"), "unclear")

    def test_missing_item_cannot_confirm_a_spend_or_trigger_another_tap(self):
        missing = ["item required", 'you don\'t have "Hour Glass"']
        self.read.side_effect = [missing, []]
        self.assertFalse(qa._offered("Hour Glass"))
        with patch.object(qa, "_offer_prompt", return_value=True), patch.object(game, "grab"), \
                patch.object(game, "tap") as tap:
            for lines in (missing, missing[:1], missing[1:]):
                self.read.side_effect = [lines]
                self.assertFalse(qa._offer("Hour Glass", running, overhead=True))
            tap.assert_not_called()

    def test_missing_item_after_e_skips_only_that_biome(self):
        task = qa.Task("resonance of sand", "Hour Glass", biome="SAND STORM")
        for resonance in (False, True):
            with self.subTest(resonance=resonance):
                current = "SAND STORM"
                visit = qa.QuestActions(dict(auto_chalice=True, chalice_biomes="SAND STORM,SNOWY",
                                             auto_resonance=resonance), lambda: current, False)
                report = Mock()
                missing = ["itemrequired", 'you don\'t hove "Hour Gloss"']
                self.read.side_effect = [[], missing, missing]
                with (patch.object(qa, "_tasks", return_value={task}),
                      patch.object(qa, "_approach", return_value=True),
                      patch.object(qa, "_has_item") as inventory,
                      patch.object(qa, "_offer_prompt", return_value=True),
                      patch.object(game, "grab"), patch.object(fishing, "nap", return_value=True),
                      patch.object(game, "tap") as tap):
                    visit.visit(running, report)
                    self.assertFalse(visit.due())
                    visit.visit(running, report)
                    tap.assert_called_once_with("e")
                    inventory.assert_not_called()
                self.assertFalse(visit.boosts)
                self.assertIn("Hour Glass", report.call_args.args[0])
                self.assertIn("Item Required", report.call_args.args[0])
                current = "SNOWY"
                self.assertTrue(visit.due())

    def test_old_or_partial_buff_toast_blocks_e(self):
        with (patch.object(game, "grab"), patch.object(qa.proximity, "keys", return_value=[(40, 35, 18)]),
              patch.object(qa.proximity, "labels_at", return_value=["x1 Hour Glass required", "Offer"]), patch.object(game, "tap") as tap):
            for old in ([self.title, self.body], [self.title], [self.body]):
                self.read.return_value = old
                self.assertFalse(qa._offer("Hour Glass", running))
            tap.assert_not_called()
