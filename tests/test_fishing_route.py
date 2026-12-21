from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

import fishing
import desktop_ui


class AuraSessionTests(unittest.TestCase):
    def test_respawn_and_new_session(self):
        with (patch.object(fishing, "result_state", return_value=None),
              patch.object(fishing, "respawn", return_value=True),
              patch.object(fishing.game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "unequip_first_aura", return_value=True) as remove):
            for enabled, count in [(True, 1), (False, 1), (True, 2)]:
                fisher = fishing.Fisher(unequip_on_spawn=enabled, say=Mock())
                for _ in range(3):
                    fisher.spawn_ready = False
                    self.assertTrue(fisher.prepare_spawn(lambda: False))
                self.assertEqual(remove.call_count, count)

    def test_interruption_during_toggle_consumes_attempt(self):
        with (patch.object(fishing, "result_state", return_value=None),
              patch.object(fishing, "respawn", return_value=True),
              patch.object(fishing.game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "unequip_first_aura", return_value=False) as remove):
            fisher = fishing.Fisher(say=Mock())
            self.assertFalse(fisher.prepare_spawn(lambda: remove.called))
            self.assertFalse(fisher.unequip_on_spawn)


class BiteTests(unittest.TestCase):
    def test_light_at_icon_does_not_count_when_fish_button_is_back(self):
        with patch.object(fishing, "fcentre", return_value=(10, 10)), patch.object(
            fishing, "read_bite", return_value=(None, False, 251)
        ), patch.object(fishing, "dipped", True), patch.object(
            fishing, "_button_state", return_value="fish"
        ):
            self.assertFalse(fishing.bitten(0.1, lambda: False))


def keep_running():
    return False


class FishingRouteTests(unittest.TestCase):
    def setUp(self):
        # Route simulations must never move a real desktop pointer.
        self.enterContext(patch.object(fishing.game, 'move_to'))

    def test_flarg_prompt_can_appear_on_either_side_of_the_character(self):
        window = SimpleNamespace(x=90, y=30, width=1920, height=1080)
        for x in (530, 960, 1390):
            def grab(box):
                left, top, right, bottom = box
                return left <= window.x + x < right and top <= window.y + 620 < bottom

            with (self.subTest(x=x),
                  patch.object(fishing.game, 'roblox_window', return_value=window),
                  patch.object(fishing.game, 'grab', side_effect=grab),
                  patch.object(fishing.ocr, 'read_lines', side_effect=lambda visible:
                               ['CaptainFlarg', 'E', 'Talk'] if visible else [])):
                self.assertTrue(fishing.flarg_prompt_visible())

    def test_talk_or_name_alone_is_not_flarg(self):
        for words in (['Talk'], ['CaptainFlarg'], ['Another merchant', 'Talk']):
            with (self.subTest(words=words),
                  patch.object(fishing.game, 'client_box', return_value=(0, 0, 100, 100)),
                  patch.object(fishing.game, 'grab'),
                  patch.object(fishing.ocr, 'read_lines', return_value=words)):
                self.assertFalse(fishing.flarg_prompt_visible())

    def test_lost_panel_restarts_from_spawn_without_another_sale(self):
        self.enterContext(patch.object(fishing.game, "roblox_window", return_value=None))
        fisher = fishing.Fisher(vip=True, unequip_on_spawn=False, say=Mock())
        fisher.at_spot = True
        fisher.sell_pending = False
        fisher.since_sell = 7
        fisher.dry = fisher.stage = 2
        fisher.pending_result = (0, 0)
        with (patch.object(fishing.game, 'take_foreground', return_value=object()),
              patch.object(fishing, 'wait_cast_ready', side_effect=[None, 'line']),
              patch.object(fishing, 'bag_full', return_value=False),
              patch.object(fishing, 'flarg_prompt_visible', side_effect=[False, True]),
              patch.object(fishing, 'result_state', return_value=None),
              patch.object(fishing, 'respawn', return_value=True) as respawn,
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing.game, 'align_camera', return_value=True),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing, 'walk', return_value=True) as walk,
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'talked') as talk,
              patch.object(fishing, 'sell') as sell,
              patch.object(fishing, 'close_flarg_dialogue') as close_dialogue,
              patch.object(fishing, 'icon_level', return_value=0)):
            self.assertTrue(fisher.cast(keep_running))
            self.assertFalse(fisher.at_spot or fisher.line_out or fisher.spawn_ready)
            self.assertIsNone(fisher.pending_result)
            self.assertEqual((fisher.dry, fisher.stage), (0, 0))
            self.assertTrue(fisher.step(keep_running))
            respawn.assert_called_once_with(keep_running)
            self.assertEqual(walk.call_args_list, [call(fishing.TO_SHOP, keep_running),
                                                   call(fishing.TO_SPOT, keep_running)])
            talk.assert_not_called()
            close_dialogue.assert_not_called()
            sell.assert_not_called()
            self.assertEqual(fisher.since_sell, 7)
            self.assertTrue(fisher.at_spot and fisher.line_out)
            self.assertEqual(fisher.route_retries, 1)
            fisher.pause = True
            fisher.finish_catch(keep_running, 'caught', 3)
            self.assertEqual(fisher.route_retries, 0)

    def test_brief_line_before_each_displacement_does_not_reset_retry_limit(self):
        fisher = fishing.Fisher(say=Mock())
        attempts = fishing.CAST_ROUTE_RETRIES + 1
        with (patch.object(fishing.game, 'take_foreground', return_value=object()),
              patch.object(fishing, 'wait_cast_ready', side_effect=['line', None] * attempts),
              patch.object(fishing, 'flarg_prompt_visible', return_value=False),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'icon_level', return_value=0),
              patch.object(fishing, 'bag_full', return_value=False)):
            for i in range(attempts):
                fisher.at_spot = True
                self.assertTrue(fisher.cast(keep_running, approach=True))
                self.assertEqual(fisher.finish_catch(keep_running, 'pending', 0), i < attempts - 1)
            self.assertEqual(fisher.route_retries, fishing.CAST_ROUTE_RETRIES)
            self.assertIsNotNone(fisher.failure)

    def test_lost_button_during_hover_waits_before_retrying_route(self):
        fisher = fishing.Fisher(say=Mock())
        fisher.at_spot = True
        with (patch.object(fishing.game, 'take_foreground', return_value=object()),
              patch.object(fishing, 'wait_cast_ready', side_effect=['fish', None]) as ready,
              patch.object(fishing, 'window_state', return_value=None),
              patch.object(fishing, 'fbox', return_value=(767, 821, 935, 848)),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing, '_button_state', return_value=None),
              patch.object(fishing.game.desktop, 'click_at') as click,
              patch.object(fishing, 'flarg_prompt_visible', return_value=False),
              patch.object(fishing, 'bag_full', return_value=False)):
            self.assertTrue(fisher.cast(keep_running, approach=True))
            self.assertFalse(fisher.at_spot)
            self.assertEqual(ready.call_count, 2)
            click.assert_not_called()

    def test_last_hover_loss_checks_for_a_late_line_without_clicking(self):
        for final_state, expected in ((None, 'missing_panel'), ('line', True), ('fish', False)):
            with (self.subTest(final_state=final_state),
                  patch.object(fishing.game, 'take_foreground', return_value=object()),
                  patch.object(fishing, 'wait_cast_ready', side_effect=['fish'] * fishing.TRIES + [final_state]),
                  patch.object(fishing, 'cast_click', return_value=None) as click,
                  patch.object(fishing, 'bag_full', return_value=False)):
                self.assertEqual(fishing.cast(keep_running, say=Mock()), expected)
                self.assertEqual(click.call_count, fishing.TRIES)

    def test_displacement_during_exit_uses_the_normal_panel_timeout(self):
        fisher = fishing.Fisher(say=Mock())
        fisher.at_spot = fisher.line_out = True
        with (patch.object(fishing.game, 'take_foreground', return_value=object()),
              patch.object(fishing, 'bag_full', return_value=False),
              patch.object(fishing, 'window_state', return_value='line'),
              patch.object(fishing, 'cast_click', return_value=None),
              patch.object(fishing, 'wait_state', return_value=None),
              patch.object(fishing, 'flarg_prompt_visible', return_value=False),
              patch.object(fishing, 'wait_cast_ready', return_value=None) as ready):
            self.assertTrue(fisher.no_bite(keep_running))
            self.assertEqual(ready.call_args.kwargs['timeout'], fishing.CAST_RETURN_S)
            self.assertFalse(fisher.at_spot)
            self.assertEqual(fisher.route_retries, 1)

    def test_blocked_reward_is_not_a_lost_spot(self):
        fisher = fishing.Fisher(say=Mock())
        with (patch.object(fishing.game, 'take_foreground', return_value=object()),
              patch.object(fishing.game, 'handle_daily_rewards', return_value=False),
              patch.object(fishing, 'flarg_prompt_visible', return_value=True),
              patch.object(fishing, 'walk') as walk):
            self.assertFalse(fisher.cast(keep_running, approach=True))
            self.assertEqual(fisher.route_retries, 0)
            walk.assert_not_called()

    def test_stop_during_flarg_check_does_not_schedule_a_respawn(self):
        fisher = fishing.Fisher(say=Mock())
        stopped = False

        def stop():
            nonlocal stopped
            stopped = True
            return True

        with (patch.object(fishing, 'cast', return_value='missing_panel'),
              patch.object(fishing, 'flarg_prompt_visible', side_effect=stop)):
            self.assertFalse(fisher.cast(lambda: stopped))
            self.assertEqual(fisher.route_retries, 0)
            self.assertIsNone(fisher.failure)

    def test_late_cast_during_hover_does_not_click_exit(self):
        with (patch.object(fishing, 'fbox', return_value=(762, 820, 934, 848)),
              patch.object(fishing.game, 'move_to'),
              patch.object(fishing, '_button_state', return_value='line'),
              patch.object(fishing.game.desktop, 'click_at') as click):
            self.assertTrue(fishing.cast_click(keep_running))
            click.assert_not_called()

    def test_full_bag_does_not_click_a_shop_button_at_the_water(self):
        fisher = fishing.Fisher(say=lambda _: None)
        with patch.object(fishing.points, 'click') as click:
            self.assertTrue(fisher.full_bag())
            self.assertTrue(fisher.sell_pending)
            click.assert_not_called()

    def test_walk_past_flarg_after_daily_rewards(self):
        self.enterContext(patch.object(fishing.game, "roblox_window", return_value=None))
        for vip in (True, False):
            fisher = fishing.Fisher(vip=vip, say=Mock())
            with (self.subTest(vip=vip),
                  patch.object(fisher, 'prepare_spawn', return_value=True),
                  patch.object(fishing.game, 'align_camera', return_value=True),
                  patch.object(fishing, 'walk', return_value=True) as walk,
                  patch.object(fishing, 'nap', return_value=True),
                  patch.object(fishing, '_until', side_effect=[False, True]),
                  patch.object(fishing.game, 'daily_state', return_value='claim'),
                  patch.object(fishing.game, 'handle_daily_rewards', return_value=True) as rewards,
                  patch.object(fishing, 'press') as press,
                  patch.object(fishing, 'close_fishing_shop') as close,
                  patch.object(fisher, 'cast', return_value=True) as cast):
                self.assertTrue(fisher.to_spot(keep_running, selling=False))
                rewards.assert_called_once_with(keep_running, fisher.say)
                press.assert_not_called()
                close.assert_not_called()
                self.assertEqual(walk.call_args_list, [call(fisher.shop_route, keep_running),
                                                       call(fisher.spot_route, keep_running)])
                cast.assert_called_once_with(keep_running, approach=True)

    def test_cursor_obscured_leave_requires_adjacent_sell_choice(self):
        for label, sell, expected in (('[ Lenve ]', (985, 920), (1277, 920)),
                                      ('[ Letve ]', (985, 920), (1277, 920)),
                                      ('[ Lenve ]', None, None),
                                      ('Cancel', (985, 920), None)):
            with (self.subTest(label=label, sell=sell),
                  patch.object(fishing.points, 'box', return_value=(568, 897, 1402, 944)),
                  patch.object(fishing.game, 'grab', return_value=np.zeros((69, 856, 3), np.uint8)),
                  patch.object(fishing.ocr, 'read_word', side_effect=['Tlepve l', label]),
                  patch.object(fishing, 'sell_fish_option', return_value=sell),
                  patch.object(fishing, 'located_text', return_value=[])):
                self.assertEqual(fishing.dialogue_option(('leave', 'leove'), red=True), expected)

    def test_partial_sale_counts_confirmed_groups_in_the_ui(self):
        window = Mock()
        window.log.index.return_value = '2.0'
        window.sold.get.return_value = '3'
        desktop_ui.Window.log_line(window, '12:00:00 WARN sell_incomplete sell_alls=2 caught_since=20')
        window.sold.set.assert_called_once_with('5')

    def test_waits_through_cutscene_and_delayed_cast_without_extra_clicks(self):
        for hidden_until, line_after in ((24, 1), (0, 20)):
            clock = SimpleNamespace(now=0)
            clicks = []

            def nap(seconds, halt):
                clock.now += seconds
                return not halt()

            def state():
                if clock.now < hidden_until:
                    return None
                return 'line' if clicks and clock.now >= clicks[0] + line_after else 'fish'

            with (self.subTest(hidden_until=hidden_until),
                  patch.object(fishing.game, 'take_foreground', return_value=object()),
                  patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
                  patch.object(fishing.time, 'monotonic', side_effect=lambda: clock.now),
                  patch.object(fishing, 'nap', side_effect=nap),
                  patch.object(fishing, 'window_state', side_effect=state),
                  patch.object(fishing, 'bag_full', return_value=False),
                  patch.object(fishing, 'cast_click', side_effect=lambda halt: clicks.append(clock.now) or True)):
                self.assertIs(fishing.cast(keep_running, say=lambda _: None), True)
                self.assertLessEqual(len(clicks), fishing.TRIES)
                self.assertGreaterEqual(clicks[0], hidden_until)

    def test_empty_sell_grid_stops_before_clicking(self):
        heading = np.zeros((54, 292, 3), dtype=np.uint8)
        for left in (130, 141, 152):
            heading[34:40, left:left + 7] = 255
        slot = np.zeros((143, 143, 3), dtype=np.uint8)

        with (patch.object(fishing.points, 'grab', side_effect=[heading, slot] * 3),
              patch.object(fishing.ocr, 'read_lines', return_value=[]),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'click_with_hover') as click):
            self.assertIs(fishing.to_sell(keep_running), False)
            click.assert_not_called()

            # The same unselected product placeholder can coexist with fish.
            slot[10:12, 8:137] = 255
            self.assertFalse(fishing.sell_grid_empty())

    def test_partial_sale_is_not_reported_complete(self):
        with (patch.object(fishing, 'result_state', return_value=None),
              patch.object(fishing, 'open_sell_dialogue', return_value=True),
              patch.object(fishing, 'enter_sell_tab', return_value=True),
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'to_sell', side_effect=[True, True]),
              patch.object(fishing, 'sell_all', side_effect=[True, False])):
            self.assertEqual(fishing.sell(keep_running), (1, False))

    def test_late_sell_confirmation_is_used_without_second_sell_all(self):
        sell_all = (668, 805)
        confirm_sell = (801, 624)
        with (patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing, 'sell_page', return_value=True),
              patch.object(fishing, 'sell_confirmation', side_effect=[None, (confirm_sell, None)]),
              patch.object(fishing, 'confirm_up', return_value=None),
              patch.object(fishing.points, 'centre', return_value=sell_all),
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, 'answer', return_value=True)):
            self.assertTrue(fishing.sell_all(keep_running))
        self.assertEqual([entry.args[0] for entry in click.call_args_list], [sell_all, confirm_sell])

    def test_missed_flarg_restarts_stage_with_reset_and_preserves_sale(self):
        fisher = fishing.Fisher(say=Mock(), unequip_on_spawn=False)
        fisher.sell_pending = True
        fisher.since_sell = 22
        with (patch.object(fishing, 'result_state', return_value=None),
              patch.object(fishing, 'respawn', return_value=True) as reset,
              patch.object(fishing.game, 'handle_daily_rewards', return_value=True),
              patch.object(fishing.game, 'align_camera', return_value=True),
              patch.object(fishing, 'walk', return_value=True),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'talked', return_value=False),
              patch.object(fishing, 'sell') as sell):
            for _ in range(2):
                self.assertTrue(fisher.step(keep_running))
                self.assertFalse(fisher.failure)
                self.assertFalse(fisher.spawn_ready)
                self.assertFalse(fisher.at_spot)
                self.assertTrue(fisher.sell_pending)
                self.assertEqual(fisher.since_sell, 22)
            self.assertEqual(reset.call_count, 2 * fishing.SHOP_TRIPS)
            sell.assert_not_called()

    def test_partial_sale_preserves_fish_count_and_closes_shop(self):
        record = Mock()
        fisher = fishing.Fisher(say=lambda message: None, record=record)
        fisher.since_sell = 21
        with (patch.object(fisher, 'prepare_spawn', return_value=True),
              patch.object(fishing.game, 'align_camera', return_value=True),
              patch.object(fishing, 'walk', return_value=True),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(fishing, 'talked', return_value=True),
              patch.object(fishing, 'sell', return_value=(1, False)),
              patch.object(fishing, 'close_fishing_shop', return_value=True) as close,
              patch.object(fishing, 'close_flarg_dialogue', return_value=True) as dialogue,
              patch.object(fisher, 'cast', return_value=True)):
            self.assertTrue(fisher.to_spot(keep_running))
            self.assertEqual(fisher.since_sell, 21)
            self.assertEqual(fisher.incomplete_sales, 1)
            record.assert_called_once_with("sold", 1)
            close.assert_called_once()
            dialogue.assert_called_once_with(keep_running, fisher.say)

    def test_visible_flarg_after_failed_cast_retries_route_up_to_limit(self):
        fisher = fishing.Fisher(say=lambda message: None)
        with (patch.object(fishing, 'cast', return_value=False),
              patch.object(fishing, 'flarg_prompt_visible', return_value=True)):
            for attempt in range(1, fishing.CAST_ROUTE_RETRIES + 1):
                fisher.at_spot = True
                self.assertTrue(fisher.cast(keep_running))
                self.assertFalse(fisher.at_spot)
                self.assertIsNone(fisher.failure)
                self.assertEqual(fisher.route_retries, attempt)
            self.assertFalse(fisher.cast(keep_running))
            self.assertIsNotNone(fisher.failure)

    def test_flarg_moves_pointer_clear_before_reading(self):
        with (patch.object(fishing.game, 'roblox_window', return_value=object()),
              patch.object(fishing.game, 'client_rect', return_value=(8, 8, 3424, 1424)),
              patch.object(fishing.game, 'move_to') as move,
              patch.object(fishing, 'flarg_prompt_visible', side_effect=lambda: move.called)):
            self.assertTrue(fishing.wait_flarg_prompt(keep_running, print))
            move.assert_called_once()
            x, y = move.call_args.args
            self.assertLess(x, 8 + 3424 * .24)  # left of Talk and player profiles
            self.assertGreater(x, 8 + 3424 * .06)  # clear of the sidebar
            self.assertGreater(y, 8 + 1424 * .1)
            self.assertLess(y, 8 + 1424 * .34)

    @patch.object(fishing.game, 'roblox_window', return_value=None)
    def test_no_flarg_prompt_does_not_press_interact(self, window):
        with (patch.object(fishing, 'sell_fish_option', return_value=None),
              patch.object(fishing, 'fishing_shop_open', return_value=False),
              patch.object(fishing, '_until', return_value=False),
              patch.object(fishing.game, 'daily_state', return_value=None),
              patch.object(fishing.game, 'handle_daily_rewards') as rewards,
              patch.object(fishing, 'press') as press):
            self.assertFalse(fishing.talked(keep_running))
            press.assert_not_called()
            rewards.assert_not_called()

    @patch.object(fishing.game, 'roblox_window', return_value=None)
    def test_daily_rewards_covering_flarg_requires_a_fresh_prompt(self, window):
        for cleared, visible in ((True, True), (True, False), (False, False)):
            say = Mock()
            with (self.subTest(cleared=cleared, visible=visible),
                  patch.object(fishing, 'sell_fish_option', return_value=None),
                  patch.object(fishing, 'fishing_shop_open', return_value=False),
                  patch.object(fishing, '_until', side_effect=[False, visible]) as wait,
                  patch.object(fishing.game, 'daily_state', return_value='claim'),
                  patch.object(fishing.game, 'handle_daily_rewards', return_value=cleared) as rewards,
                  patch.object(fishing, 'press') as press,
                  patch.object(fishing, 'flarg_choices_visible', return_value=True)):
                self.assertEqual(fishing.talked(keep_running, say), visible)
                rewards.assert_called_once_with(keep_running, say)
                check_prompt = call(fishing.flarg_prompt_visible, fishing.TALK_WAIT_S, keep_running)
                self.assertEqual(wait.call_args_list, [check_prompt] * (2 if cleared else 1))
                if visible:
                    press.assert_called_once_with('e', hold=0.3)
                else:
                    press.assert_not_called()

    def test_stop_while_waiting_for_flarg_skips_daily_rewards_and_interaction(self):
        with (patch.object(fishing, 'sell_fish_option', return_value=None),
              patch.object(fishing, 'fishing_shop_open', return_value=False),
              patch.object(fishing, '_until', return_value=None),
              patch.object(fishing.game, 'daily_state') as state,
              patch.object(fishing, 'press') as press):
            self.assertFalse(fishing.talked(lambda: True))
            state.assert_not_called()
            press.assert_not_called()


if __name__ == '__main__':
    unittest.main()
