from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import app
import aura_cutscene
import event_crafting
import event_inventory
import fishing
import game
import memory_match
from linux_desktop import Window


class CutsceneTests(TestCase):
    def setUp(self):
        self.window = Window("game", -1600, 20, 1600, 900, "nightcap")
        self.frame = np.full((900, 1600, 3), 22, np.uint8)
        self.report = Mock()
        self.clock = 0.
        self.guard = aura_cutscene.Guard(self.window, self.report)
        self.enterContext(patch.object(game, "cutscene", self.guard))
        self.front = self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.enterContext(patch.object(game, "daily_state", return_value=None))
        self.enterContext(patch.object(game, "grab", side_effect=self.crop))
        self.enterContext(patch.object(game, "collection_open", return_value=False))
        self.enterContext(patch.object(aura_cutscene.time, "monotonic", side_effect=lambda: self.clock))
        self.enterContext(patch.object(fishing.time, "perf_counter", side_effect=lambda: self.clock))
        self.sleep = self.enterContext(patch.object(aura_cutscene.time, "sleep", side_effect=self.advance))

    def crop(self, box):
        l, t, r, b = box
        self.assertTrue(self.window.x <= l < r <= 0 and 20 <= t < b <= 920)
        return self.frame[t-20:b-20, l+1600:r+1600]

    def advance(self, elapsed):
        self.clock += elapsed

    def sidebar(self):
        self.frame[300:600, :62] = 30
        for start in range(317, 580, 45):
            self.frame[start:start+2, 10:51] = 220
            self.frame[start+38:start+40, 10:51] = 220
            self.frame[start:start+40, 10:12] = 255
            self.frame[start:start+40, 49:51] = 255

    def star(self):
        self.frame[:] = (24, 9, 10)
        self.frame[429:471, 779:821] = (243, 50, 50)

    def test_star_with_visible_controls_is_not_an_interruption(self):
        self.star()
        self.sidebar()
        self.assertFalse(self.guard.blocked())
        self.assertTrue(self.guard.wait(lambda: False))
        self.sleep.assert_not_called()

    def test_single_partially_drawn_sidebar_over_bright_avatar_does_not_abort_a_route(self):
        self.star()
        self.sidebar()
        full = self.frame[288:612, :83].copy()
        partial = full.copy()
        partial[:264] = 20
        self.assertFalse(aura_cutscene.sidebar(partial))
        self.assertTrue(aura_cutscene.sidebar(full))
        calls = []

        def grab(box):
            if box[2] - box[0] == 83:
                calls.append(box)
                return partial if len(calls) == 1 else full
            return self.crop(box)

        with patch.object(game, "grab", side_effect=grab):
            self.assertFalse(self.guard.blocked())
        self.assertEqual(len(calls), 2)
        self.assertIsNone(self.guard.deadline)
        self.report.assert_not_called()
        self.sleep.assert_not_called()

    def test_bright_star_and_glass_shards_cannot_pass_for_returned_buttons(self):
        self.frame[:] = (90, 95, 115)
        self.frame[429:471, 779:821] = 249
        for y in range(320, 570, 32):
            self.frame[y:y+2, :28] = 245
        self.assertTrue(self.guard.blocked())
        self.assertFalse(self.guard.wait(lambda: self.clock >= 1))
        self.assertEqual(self.report.call_count, 1)

    def test_bright_finale_and_a_single_clear_frame_cannot_resume_input(self):
        self.star()
        self.assertTrue(self.guard.blocked())

        def fade(delay):
            self.advance(delay)
            self.frame[:] = 235
            if self.sleep.call_count == 1 or self.clock >= 1.3:
                self.sidebar()

        self.sleep.side_effect = fade
        self.assertTrue(self.guard.wait(lambda: False))
        self.assertGreater(self.clock, 1.4)
        self.assertEqual(self.report.call_count, 2)

    def test_stop_loss_of_window_and_timeout_do_not_authorise_input(self):
        self.frame[:] = 0
        self.assertTrue(self.guard.blocked())
        self.assertFalse(self.guard.wait(lambda: self.clock > .3))
        self.front.return_value = None
        with self.assertRaises(game.NotFocused):
            self.guard.wait(lambda: False)
        self.front.return_value = self.window
        self.clock += 100
        with self.assertRaises(RuntimeError):
            self.guard.wait(lambda: False)

    def test_cutscene_after_validation_discards_the_click(self):
        self.sidebar()

        def confirm():
            self.star()
            return True

        with (patch.object(game, "move_to"), patch.object(game.desktop, "click_at") as click):
            self.assertFalse(event_inventory.click((-900, 120, -750, 175), lambda: False, confirm))
            click.assert_not_called()

    def test_cast_rechecks_after_animation_during_hover_or_label_read(self):
        def fade(delay):
            self.advance(delay)
            if self.clock >= .5:
                self.sidebar()

        def read():
            self.star()
            return "fish"

        self.sleep.side_effect = fade
        for during_hover in (True, False):
            self.clock = 0.
            self.sidebar()
            with (self.subTest(hover=during_hover),
                  patch.object(fishing, "fbox", return_value=(-810, 200, -720, 245)),
                  patch.object(fishing.calibration, "point", return_value=None),
                  patch.object(fishing, "wait_cast_ready", side_effect=["fish", "line"]) as panel,
                  patch.object(fishing, "_button_state", side_effect=lambda _: read()),
                  patch.object(game, "move_to", side_effect=lambda *a, **k: self.star() if during_hover else None),
                  patch.object(game.desktop, "click_at") as click):
                self.assertIs(fishing.cast(lambda: False, say=self.report), True)
                self.assertEqual(panel.call_count, 2)
                self.assertGreaterEqual(self.clock, .5)
                click.assert_not_called()

    def test_jump_keeps_its_deadline_while_a_cutscene_covers_the_hud(self):
        self.star()
        with patch.object(app.time, "monotonic_ns", return_value=10), patch.object(game, "tap") as jump:
            timer = app.AntiAfk(15)
            timer.deadline = 5
            timer.jump_if_due(lambda: False)
            jump.assert_not_called()
            self.assertEqual(timer.deadline, 5)
            self.sidebar()
            self.assertTrue(self.guard.wait(lambda: False))
            timer.jump_if_due(lambda: False)
            jump.assert_called_once()

    def test_result_hidden_during_hover_is_relocated_after_a_long_animation(self):
        old, new = (-700, 300), (-700, 340)
        self.sidebar()

        def hover(*args, **kwargs):
            if self.clock < 1:
                self.star()

        def wait(delay):
            self.advance(delay)
            if self.clock >= 11:
                self.sidebar()

        def read():
            if click.called or (move.called and self.clock < 11):
                return None
            return 'catch', new if self.clock >= 11 else old

        self.sleep.side_effect = wait
        with (patch.object(game, 'move_to', side_effect=hover) as move,
              patch.object(fishing, 'result_overlay', side_effect=read),
              patch.object(game.desktop, 'click_at', return_value=True) as click):
            self.assertTrue(fishing.dismiss_catch_result(lambda: False))
            click.assert_called_once_with(*new)
            self.assertGreater(self.clock, 11)
            self.assertIsNone(self.guard.deadline)

    def test_animation_between_result_read_and_press_rechecks_the_cross(self):
        self.sidebar()
        old, new = (-700, 300), (-700, 380)

        def wait(delay):
            self.advance(delay)
            if self.clock >= 9:
                self.sidebar()

        def read():
            if click.called:
                return None
            if move.called and self.clock < 9:
                self.star()
            return 'failed', new if self.clock >= 9 else old

        self.sleep.side_effect = wait
        with (patch.object(game, 'move_to') as move,
              patch.object(fishing, 'result_overlay', side_effect=read),
              patch.object(game.desktop, 'click_at', return_value=True) as click):
            self.assertTrue(fishing.dismiss_catch_result(lambda: False))
            click.assert_called_once_with(*new)

    def test_precast_result_disappearing_during_animation_does_not_stop_fishing(self):
        self.sidebar()
        at = (-700, 350)

        def wait(delay):
            self.advance(delay)
            if self.clock >= 14:
                self.sidebar()

        def read():
            if move.called:
                self.star()
            return 'catch', at

        self.sleep.side_effect = wait
        with (patch.object(game, 'move_to') as move,
              patch.object(fishing, 'result_overlay', side_effect=read),
              patch.object(fishing, 'window_state', side_effect=lambda: 'fish' if self.clock >= 14 else 'catch'),
              patch.object(game, 'handle_daily_rewards', return_value=True),
              patch.object(game.desktop, 'click_at') as click):
            self.assertEqual(fishing.wait_cast_ready(lambda: False, self.report, timeout=3), 'fish')
            click.assert_not_called()

    def test_stop_while_a_result_is_hidden_is_not_a_successful_dismissal(self):
        self.star()
        with (patch.object(fishing, 'result_overlay', return_value=None),
              patch.object(game.desktop, 'click_at') as click):
            self.assertFalse(fishing.dismiss_catch_result(lambda: self.clock >= .6))
            click.assert_not_called()

    def test_real_input_failure_after_result_hover_stays_a_failure(self):
        self.sidebar()
        at = (-700, 320)
        with (patch.object(fishing, 'result_overlay', return_value=('catch', at)),
              patch.object(game, 'move_to'),
              patch.object(game.desktop, 'click_at', return_value=False) as click):
            self.assertFalse(fishing.dismiss_catch_result(lambda: False))
            click.assert_called_once_with(*at)

    def test_interruption_after_result_click_does_not_double_count_a_catch(self):
        self.sidebar()
        at = (-700, 300)
        record = Mock()
        fisher = fishing.Fisher(record=record, say=self.report, sell_on_start=False)
        fisher.at_spot = fisher.line_out = fisher.pause = True
        fisher.pending_result = (2., 4)

        def click_once(*_):
            self.star()
            return True

        def wait(delay):
            self.advance(delay)
            if self.clock >= 10:
                self.sidebar()

        self.sleep.side_effect = wait
        with (patch.object(fishing, 'wait_state', return_value='catch'),
              patch.object(fishing, 'result_overlay', side_effect=lambda: None if click.called else ('catch', at)),
              patch.object(game, 'move_to'),
              patch.object(game, 'handle_daily_rewards', return_value=True),
              patch.object(game.desktop, 'click_at', side_effect=click_once) as click):
            self.assertTrue(fisher.step(lambda: False))
            self.assertGreater(self.clock, 10)
            self.assertTrue(fisher.step(lambda: False))
            click.assert_called_once_with(*at)
            record.assert_called_once_with('caught')
            self.assertEqual((fisher.caught, fisher.since_sell), (1, 1))
            self.assertIsNone(fisher.pending_result)
            self.assertIsNone(fisher.failure)

    def test_cutscene_during_search_releases_the_key_and_cancels_the_rest_of_the_text(self):
        self.sidebar()
        events = []

        def key(name, down):
            events.append((name, down))
            if name == "s" and down:
                self.star()

        with patch.object(game.desktop, "key", side_effect=key):
            self.assertIs(game.type_term("strange controller", clear=False), False)
            self.assertEqual(events, [("s", True), ("s", False)])
            self.assertIs(game.tap("e"), False)
            self.assertIs(game.type_term("1"), False)
            self.assertEqual(len(events), 2)

    def test_cutscene_during_select_all_releases_control_and_never_confirms_a_recipe(self):
        self.sidebar()
        events = []

        def key(name, down):
            events.append((name, down))
            if name == "ctrl" and down:
                self.star()

        with (patch.object(game.desktop, "key", side_effect=key),
              patch.object(event_crafting, "_screen", return_value=True),
              patch.object(event_crafting, "_modal", return_value=False),
              patch.object(event_crafting, "_recipe_label", return_value=False),
              patch.object(event_crafting, "click", return_value=True),
              patch.object(event_crafting, "wait", return_value=False) as wait):
            boxes = {"name": (), "search": ()}
            self.assertFalse(event_crafting._choose_recipe(boxes, "Heavenly Potion", lambda: False))
            self.assertEqual(events, [("ctrl", True), ("ctrl", False)])
            wait.assert_not_called()

    def test_animation_during_card_read_or_ordinary_click_never_sends_mouse_down(self):
        def verify():
            self.star()
            return True

        self.sidebar()
        with (patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game, "move_to"), patch.object(game, "glide"),
              patch.object(game, "button") as button, patch.object(game.desktop, "click_at") as click):
            board = memory_match.Board(self.window, lambda: False, self.report)
            self.assertFalse(board.click((-300, 125), verify))
            click.assert_not_called()
            self.sidebar()
            self.assertTrue(self.guard.wait(lambda: False))
            self.assertFalse(game.click(-300, 125, park=False, verify=verify))
            button.assert_not_called()

    def test_diagonal_is_released_before_wait_and_the_old_route_is_discarded(self):
        self.sidebar()
        events = []

        def advance(delay):
            self.advance(delay)
            if .06 < self.clock < .7:
                self.star()
            if self.clock >= .7:
                self.sidebar()

        self.sleep.side_effect = advance
        self.report.side_effect = lambda msg: events.append("message")
        with (patch.object(game.desktop, "require_foreground", return_value=self.window),
              patch.object(game, "down", side_effect=lambda k: events.append("+"+k)),
              patch.object(game, "up", side_effect=lambda k: events.append("-"+k))):
            route = [(0., "down", "w"), (.02, "down", "a"), (2., "up", "a"),
                     (2., "up", "w"), (2.5, "down", "e"), (2.6, "up", "e")]
            self.assertFalse(fishing.walk(route, lambda: False))
        self.assertEqual(events[:2], ["+w", "+a"])
        self.assertCountEqual(events[2:4], ["-a", "-w"])
        self.assertEqual(events[4:], ["message", "message"])
