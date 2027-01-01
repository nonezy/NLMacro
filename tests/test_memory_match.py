from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

import fishing
import game
from linux_desktop import Window
import memory_match as mm


W = Window("game", 0, 0, 1920, 1080, "nightcap")


def running():
    return False


def picture(value=0, amount=1, shift=0):
    raw = np.full((92, 86, 3), 15, np.uint8)
    x = 43 + shift
    cv2.circle(raw, (x, 39), 19, (50 + value * 18, 110, 150), -1)
    cv2.putText(raw, str(amount), (32, 85), cv2.FONT_HERSHEY_SIMPLEX, .5, (230, 230, 230))
    return raw


def face(value=0, amount=1, shift=0):
    with patch.object(mm, "quantity", return_value=amount):
        return mm.Face.read(picture(value, amount or 1, shift))


class DetectionTests(TestCase):
    def test_free_and_vip_walking_events(self):
        for vip, last in ((False, 13.54), (True, 12.9)):
            held = set()
            previous = 0
            for t, action, key in mm.route(vip):
                self.assertGreaterEqual(t, previous)
                if action == "down":
                    self.assertNotIn(key, held)
                    held.add(key)
                else:
                    held.remove(key)
                previous = t
            self.assertFalse(held)
            self.assertAlmostEqual(previous, last)

    def test_scaled_geometry_with_client_offsets(self):
        cards, close, dialog = mm.layout(W)
        self.assertEqual(len(cards), 20)
        self.assertEqual(dialog, (672, 444, 1248, 636))
        self.assertEqual(mm.middle(close), (960, 840))
        for window in (W, Window("g", -1600, 15, 1600, 900), Window("g", 80, 60, 900, 930)):
            cards, close, dialog = mm.layout(window)
            self.assertEqual(len({mm.middle(box) for box in cards}), 20)
            for x, y, r, b in [*cards, close, dialog]:
                self.assertTrue(window.contains(x, y) and window.contains(r, b))
                self.assertLess(x, r)
                self.assertLess(y, b)
            self.assertLess(cards[-1][-1], close[1])

    def test_remaining_time_and_ocr_zero(self):
        for text, expected in (("Available after O5h 12m Left", 18720), ("10m 15s", 615),
                               ("Avoilobleofter1ih58mLeft", 43080), ("1lh 5Om", 42600),
                               ("Ready!", None), ("12h", 43200), ("90h 07m", None), ("70m left", None)):
            self.assertEqual(mm.wait_left(text), expected)

    def test_timer_reads_tight_crop_and_rejects_partial_hours(self):
        image = np.zeros((160, 480, 3), np.uint8)
        with patch.object(mm.ocr, "read_word", return_value="O8h O3m") as digits:
            self.assertEqual(mm.cooldown_text(image, "Available after 08h 00m Left"), 28980)
            self.assertEqual(digits.call_args.args[0].shape, (16, 64, 3))
            digits.return_value = "iih Sbm"
            self.assertEqual(mm.cooldown_text(image, "Available after"), 43080)
            digits.return_value = "?"
            for text in ("11h ?8m Left", "15h 03m Left", "??h 58m Left", "01h 81m Left"):
                self.assertIsNone(mm.cooldown_text(image, text))
            self.assertEqual(mm.cooldown_text(image, "02h 27m Left"), 8820)
            self.assertEqual(mm.cooldown_text(image, "45m 10s Left"), 2710)

    def test_whole_hours_with_seconds_instead_of_zero_minutes(self):
        image = np.zeros((160, 480, 3), np.uint8)
        # At 09:00:06 Sol's RNG omits the minute field. The small crop
        # sometimes confuses the final s with 5, but the full bar shows s.
        with patch.object(mm.ocr, "read_word", return_value="09h065") as word:
            self.assertEqual(mm.cooldown_text(image, "AvoilobleofterO9h06sLeft"), 32406)
            self.assertEqual(mm.cooldown_text(image, "Available after O9h O5s Left"), 32405)
            word.return_value = "09h02s"
            self.assertEqual(mm.cooldown_text(image, "Available after"), 32402)
            word.return_value = "?"
            for text in ("09h 60s Left", "12h 01s Left", "09h 05stuff", "09h 025", "09h ?2s Left"):
                with self.subTest(text=text):
                    self.assertIsNone(mm.cooldown_text(image, text))

    def test_title_alone_never_confirms_the_e_prompt(self):
        sign = ("memorymotch", 836, 245)
        label = ("memorymatch", 860, 511)
        with (patch.object(game, "client_box", return_value=(400, 153, 1248, 684)),
              patch.object(game, "grab"), patch.object(fishing, "located_text") as read,
              patch.object(mm.proximity, "keys", return_value=[(370, 347, 30)]) as keys):
            for extra in (("e", 770, 500), ("08h03mleft", 844, 491), ("ready", 843, 492)):
                read.return_value = [sign, label, extra]
                self.assertEqual(mm.stand_state(), "prompt")
            for detected in ([], [(370, 347, 30), (300, 330, 30)], [(210, 347, 30)]):
                keys.return_value = detected
                self.assertEqual(mm.stand_state(), "sign")
            for extra in (("e", 465, 245), ("left", 850, 615), ("ready", 420, 226)):
                read.return_value = [sign, extra]
                self.assertEqual(mm.stand_state(), "sign")
            for words in ([], [label], [("memorymatch", 450, 231)], [("e", 770, 500)]):
                read.return_value = words
                self.assertIsNone(mm.stand_state())

    def test_nearby_sign_allows_only_short_verified_steps(self):
        with patch.object(game.desktop, "foreground", return_value=W), \
                patch.object(mm, "stand_state", side_effect=["sign", "sign", "prompt"]), \
                patch.object(fishing, "walk", return_value=True) as walk, \
                patch.object(fishing, "nap", return_value=True):
            self.assertTrue(mm.approach(W, running))
            self.assertEqual(walk.call_count, 2)
            for call in walk.call_args_list:
                self.assertEqual(call.args[0], [(0., "down", "w"), (.22, "up", "w")])

    def test_lost_prompt_after_approach_never_presses_e(self):
        board = mm.Board(W, running, Mock())
        with (patch.object(board, "state", return_value=None),
              patch.object(board, "title_visible", return_value=False),
              patch.object(game.desktop, "foreground", return_value=W),
              patch.object(fishing, "dismiss_catch_result", return_value=True),
              patch.object(fishing, "close_aura_storage", return_value=True),
              patch.object(fishing, "respawn", return_value=True) as respawn,
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(game, "align_camera", return_value=True),
              patch.object(fishing, "walk", return_value=True),
              patch.object(fishing, "nap", return_value=True),
              patch.object(mm, "approach", return_value=True),
              patch.object(mm, "stand_state", return_value="sign"),
              patch.object(game, "tap") as tap):
            self.assertFalse(mm.MemoryMatch(True).open(board, running, Mock()))
            self.assertEqual(respawn.call_count, 2)
            tap.assert_not_called()

    def test_pickup_obscures_stand_until_camera_tilts(self):
        with (patch.object(game.desktop, "foreground", return_value=W),
              patch.object(mm, "stand_state", return_value=None) as state,
              patch.object(fishing, "_until", side_effect=lambda check, *_: check()),
              patch.object(game, "tilt_up", return_value=True) as tilt,
              patch.object(game, "park_pointer"),
              patch.object(fishing, "walk") as walk,
              patch.object(game, "tap") as tap):
            self.assertFalse(mm.approach(W, running))
            tilt.assert_called_once()
            state.side_effect = [None, None, "prompt"]
            self.assertTrue(mm.approach(W, running))
            walk.assert_not_called()
            tap.assert_not_called()

    def test_approach_is_bounded_and_stops_before_walking_on_loss_of_focus(self):
        with patch.object(game.desktop, "foreground", return_value=W) as focus, \
                patch.object(mm, "stand_state", return_value=None) as state, \
                patch.object(fishing, "walk", return_value=True) as walk, \
                patch.object(fishing, "_until", return_value=False), \
                patch.object(game, "tilt_up", return_value=False), \
                patch.object(fishing, "nap", return_value=True):
            self.assertFalse(mm.approach(W, running))
            state.return_value = "sign"
            self.assertFalse(mm.approach(W, Mock(side_effect=[False, True])))
            focus.side_effect = [W, None]
            self.assertFalse(mm.approach(W, running))
            walk.assert_not_called()
            focus.side_effect = None
            self.assertFalse(mm.approach(W, running))
            self.assertEqual(walk.call_count, 3)

    def test_start_requires_title_button_and_color_together(self):
        rgb = np.zeros((192, 576, 3), np.uint8)
        with patch.object(mm.ocr, "read_word", return_value="StortMemoryMotch?") as header, patch.object(
            mm.ocr, "read_lines", return_value=["Start Memory Match"]
        ) as lines:
            self.assertIsNone(mm.dialog_state(rgb))
            rgb[164:171, 230:315, 1] = 220
            self.assertEqual(mm.dialog_state(rgb), 0)
            header.return_value = "Confirm Purchase"
            self.assertIsNone(mm.dialog_state(rgb))
            header.return_value = "Start Memory Match?"
            for label in ("Available after Ready!", "AvoilobleofterReody!", "Available after Ready"):
                lines.return_value = [label]
                self.assertEqual(mm.dialog_state(rgb), 0)
            for label in ("Available after Not Ready!", "Available after 03h 10m Ready", "Ready!"):
                lines.return_value = [label]
                self.assertNotEqual(mm.dialog_state(rgb), 0)
            lines.return_value = ["Available after Ready!"]
            rgb[:, :, 1] = 0
            self.assertNotEqual(mm.dialog_state(rgb), 0)
            rgb[164:171, 230:315, 1] = 220
            lines.return_value = ["Buy now"]
            self.assertIsNone(mm.dialog_state(rgb))
            lines.return_value = ["Available after", "03h 10m Left"]
            self.assertEqual(mm.dialog_state(rgb), 11400)
            lines.return_value = ["Available after ???"]
            self.assertIs(mm.dialog_state(rgb), mm.UNREADABLE_TIMER)

    def test_close_with_pointer_over_the_o(self):
        # 3440x1440 capture after the last turn. Full-button OCR read "Clnse".
        bar = cv2.cvtColor(cv2.imread(str(Path(__file__).parent / "fixtures/memory_close_hover.png")),
                           cv2.COLOR_BGR2RGB)
        board = mm.Board(Window("game", 0, 0, 3440, 1440), running, Mock())
        with patch.object(game, "grab", return_value=bar) as grab:
            self.assertTrue(board.finished())
            grab.assert_called_once_with(board.close)
            grab.return_value = bar[..., ::-1]
            self.assertFalse(board.finished())
            grab.return_value = np.full_like(bar, (190, 0, 0))
            self.assertFalse(board.finished())
            grab.return_value = bar[:0]
            self.assertFalse(board.finished())

    def test_same_item_compares_tint_amount_and_shape(self):
        first = face(1, 23)
        self.assertTrue(first.same(face(1, 23, 1)))
        self.assertFalse(first.same(face(1, 24)))
        self.assertFalse(first.same(face(2, 23)))
        other = face(1, 23)
        other.look[7:22] = 255
        self.assertFalse(first.same(other))
        self.assertTrue(face(2, None).same(face(2, None)))
        self.assertIsNone(mm.Face.read(np.full((92, 86, 3), 255, np.uint8)))
        self.assertIsNone(mm.Face.read(np.zeros((92, 86, 3), np.uint8)))
        green = picture()
        green[:10, :, 1] = 255
        self.assertIsNone(mm.Face.read(green))

    def test_coins_with_a_shifted_white_edge_and_matching_amount(self):
        raw = np.full((92, 86, 3), 15, np.uint8)
        cv2.circle(raw, (43, 42), 26, (255, 255, 255), 3)
        raw[33:57, 43:55] = 255
        shifted = np.roll(raw, 1, axis=1)
        with patch.object(mm, "quantity", return_value=5000):
            self.assertTrue(mm.Face.read(raw).same(mm.Face.read(shifted)))

    def test_one_capture_contains_twenty_cards(self):
        board = mm.Board(W, running, print)
        with patch.object(game, "grab", side_effect=lambda box: np.zeros(
            (box[3]-box[1], box[2]-box[0], 3), np.uint8)) as grab:
            self.assertEqual(len(board.grid()), 20)
        grab.assert_called_once()

    def test_start_pointer_is_parked_before_checking_closed_cards(self):
        fixture = cv2.cvtColor(cv2.imread(str(Path(__file__).parent / "fixtures/memory_card_back_hover.png")),
                               cv2.COLOR_BGR2RGB)
        back, hover = fixture[:, :64], fixture[:, 64:]
        board = mm.Board(W, running, print)
        board.back = back
        self.assertFalse(board.down(hover))
        clock = [0.0]
        parked = [False]

        def nap(*args):
            clock[0] += .35
            return True

        def park(x, y, **kwargs):
            self.assertEqual((x, y), board.dialog[:2])
            parked[0] = True

        with (patch.object(game.desktop, "foreground", return_value=W),
              patch.object(game, "move_to", side_effect=park),
              patch.object(board, "grid", side_effect=lambda: [back] * 19 + [back if parked[0] else hover]),
              patch.object(board, "title_visible", return_value=True),
              patch.object(mm.time, "monotonic", side_effect=lambda: clock[0]),
              patch.object(fishing, "nap", side_effect=nap)):
            self.assertTrue(board.ready())
            self.assertTrue(parked[0])

    def test_never_accepts_blank_grid_as_card_backs(self):
        board = mm.Board(W, running, print)
        with (patch.object(game.desktop, "foreground", return_value=W),
              patch.object(game, "move_to"),
              patch.object(board, "grid", return_value=[np.zeros((64, 64, 3), np.uint8)] * 20),
              patch.object(mm.time, "monotonic", side_effect=range(30)), patch.object(fishing, "nap", return_value=True)):
            self.assertFalse(board.ready())


class SolverTests(TestCase):
    def test_priority_known_pair_and_mismatches(self):
        memory = mm.Memory()
        memory.faces = {0: face(1), 1: face(2, 5), 2: face(2, 5), 3: face(1)}
        self.assertEqual((memory.choose(), memory.choose(1)), (1, 2))
        memory.record(1, 2, False)
        self.assertEqual((memory.choose(), memory.choose(0)), (0, 3))
        memory.record(0, 3, True)
        self.assertEqual(memory.choose(), 4)
        self.assertEqual(memory.choose(2), 4)

    def test_replays_rounds_without_repeat_clicks_or_exceeding_chances(self):
        faces = [face(i, 2) for i in range(10)]
        rng = np.random.default_rng(42)
        for turn in range(32):
            cards = list(range(10)) * 2 if turn else sorted(list(range(10)) * 2)
            if turn:
                rng.shuffle(cards)
            memory = mm.Memory()
            for _ in range(mm.CHANCES):
                a = memory.choose()
                self.assertNotIn(a, memory.done)
                memory.faces[a] = faces[cards[a]]
                b = memory.choose(a)
                self.assertNotEqual(a, b)
                self.assertNotIn(b, memory.done)
                if b in memory.faces:
                    self.assertEqual(cards[a], cards[b])
                memory.faces[b] = faces[cards[b]]
                self.assertNotIn(frozenset((a, b)), memory.misses)
                memory.record(a, b, cards[a] == cards[b])
            if not turn:
                self.assertEqual(len(memory.done), 20)
            self.assertEqual(len(memory.done) // 2 + len(memory.misses), 10)

    def test_stop_focus_changed_and_new_dialog_cancel_the_click(self):
        stopped = Event()
        board = mm.Board(W, stopped.is_set, print)
        with (patch.object(game.desktop, "click_at") as click, patch.object(game.desktop, "foreground", return_value=W) as fg,
              patch.object(game, "move_to") as move):
            self.assertFalse(board.click((1, 2), lambda: False))
            fg.return_value = Window("b", 50, 0, 1920, 1080)
            self.assertFalse(board.click((1, 2), lambda: True))
            fg.return_value = W
            move.side_effect = lambda *a, **k: stopped.set()
            self.assertFalse(board.click((1, 2), lambda: True))
            click.assert_not_called()

    def test_timer_skips_round_and_delays_next_walk(self):
        task = mm.MemoryMatch(True)
        with (patch.object(game.desktop, "require_foreground", return_value=W), patch.object(fishing, "nap", return_value=True),
              patch.object(mm.time, "monotonic", return_value=10),
              patch.object(mm.Board, "state", side_effect=[180, 180, 180, None, 180, None, None]),
              patch.object(mm.Board, "click", return_value=True) as click, patch.object(mm.Board, "play") as play):
            task.visit(running, Mock())
            play.assert_not_called()
            click.assert_called_once()
            self.assertEqual(click.call_args.args[0], (1233, 456))
            self.assertEqual(task.next_visit, 250)
            self.assertFalse(task.due())

    def test_hourly_fallback_respects_a_confirmed_long_timer(self):
        for state, delay in ((mm.UNREADABLE_TIMER, 3600), (3600, 3660), (32406, 32466), (43200, 43260)):
            task = mm.MemoryMatch(True)
            with (self.subTest(state=state), patch.object(game.desktop, "require_foreground", return_value=W),
                  patch.object(fishing, "nap", return_value=True),
                  patch.object(mm.time, "monotonic", return_value=10) as clock,
                  patch.object(mm.Board, "state", return_value=state),
                  patch.object(mm.Board, "click", return_value=True),
                  patch.object(mm.Board, "wait_closed", return_value=True),
                  patch.object(mm.Board, "play") as play):
                task.visit(running, Mock())
                play.assert_not_called()
                self.assertEqual(task.outcome, "skip")
                clock.return_value = 10 + delay - 1
                self.assertFalse(task.due())
                clock.return_value += 1
                self.assertTrue(task.due())

    def test_failed_approach_rechecks_in_one_hour(self):
        task = mm.MemoryMatch(True)
        with (patch.object(game.desktop, "require_foreground", return_value=W),
              patch.object(mm.time, "monotonic", return_value=10),
              patch.object(task, "open", return_value=False)):
            task.visit(running, Mock())
            self.assertIsNone(task.outcome)
            self.assertEqual(task.next_visit, 3610)

    def test_close_rechecks_until_stable_and_does_not_click_again(self):
        board = mm.Board(W, running, Mock())
        visible = Mock(side_effect=[True, False, True, False, False])
        with patch.object(fishing, "nap", return_value=True), patch.object(board, "click") as click:
            self.assertTrue(board.wait_closed(visible))
            self.assertEqual(visible.call_count, 5)
            click.assert_not_called()

    def test_close_stops_during_delay_or_when_the_dialog_stays_on_screen(self):
        board = mm.Board(W, running, Mock())
        visible = Mock(return_value=True)
        with patch.object(fishing, "nap", return_value=False):
            self.assertFalse(board.wait_closed(visible))
            visible.assert_not_called()
        with patch.object(fishing, "nap", return_value=True), patch.object(fishing.time, "perf_counter",
                                                                          side_effect=[0, .1, 200]):
            self.assertFalse(board.wait_closed(visible))

    def test_existing_round_must_not_respawn(self):
        board = Mock()
        board.state.return_value = None
        board.title_visible.return_value = True
        board.finished.return_value = False
        with patch.object(fishing, "respawn") as spawn, self.assertRaises(RuntimeError):
            mm.MemoryMatch(True).open(board, running, print)
        spawn.assert_not_called()
        board.close_result.assert_not_called()

    def test_restart_closes_only_a_finished_board_and_checks_the_actual_timer(self):
        task = mm.MemoryMatch(True, record=Mock())
        with (patch.object(game.desktop, "require_foreground", return_value=W),
              patch.object(game.desktop, "foreground", return_value=W),
              patch.object(game, "move_to") as move,
              patch.object(mm.Board, "state", side_effect=[None, 180, 180, 180]),
              patch.object(mm.Board, "title_visible", return_value=True),
              patch.object(mm.Board, "finished", side_effect=lambda: move.called),
              patch.object(mm.Board, "close_result", return_value=True) as close,
              patch.object(mm.Board, "click", return_value=True),
              patch.object(mm.Board, "wait_closed", return_value=True),
              patch.object(fishing, "nap", return_value=True),
              patch.object(fishing, "respawn") as spawn,
              patch.object(mm.time, "monotonic", return_value=10)):
            task.visit(running, Mock())
            close.assert_called_once()
            spawn.assert_not_called()
            task.record.assert_not_called()
            self.assertEqual(task.next_visit, 250)

    def test_persistent_result_never_allows_a_respawn_or_duplicate_click(self):
        task = mm.MemoryMatch(True, record=Mock())
        with (patch.object(game.desktop, "require_foreground", return_value=W),
              patch.object(game.desktop, "foreground", return_value=W),
              patch.object(game, "move_to"),
              patch.object(game.desktop, "click_at", return_value=True) as click,
              patch.object(mm.Board, "state", return_value=None),
              patch.object(mm.Board, "title_visible", return_value=True),
              patch.object(mm.Board, "finished", return_value=True),
              patch.object(fishing, "nap", return_value=True),
              patch.object(fishing.time, "perf_counter", side_effect=[0, .1, 200]),
              patch.object(fishing, "respawn") as spawn,
              self.assertRaises(game.DialogError)):
            task.visit(running, Mock())
        click.assert_called_once()
        spawn.assert_not_called()
        task.record.assert_not_called()

    def test_only_confirmed_green_pairs_are_counted(self):
        board = mm.Board(W, running, Mock())
        faces = [face(i) for i in range(10)]

        def flip(i):
            board.memory.faces[i] = faces[i // 2]
            return True

        with (patch.object(board, "ready", return_value=True),
              patch.object(board, "flip", side_effect=flip) as flip_card,
              patch.object(board, "verdict", side_effect=[True] * 9 + [False]),
              patch.object(board, "finished", side_effect=[False] * 10 + [True]),
              patch.object(game.desktop, "foreground", return_value=W),
              patch.object(game, "move_to"),
              patch.object(board, "close_result", return_value=True) as close,
              patch.object(fishing, "nap", return_value=True)):
            self.assertTrue(board.play())
            self.assertEqual(len(board.memory.done), 18)
            self.assertEqual(flip_card.call_count, 20)
            close.assert_called_once()

    def test_hourly_check_runs_from_confirmed_finish(self):
        record = Mock()
        task = mm.MemoryMatch(False, record=record)
        with (patch.object(game.desktop, "require_foreground", return_value=W), patch.object(fishing, "nap", return_value=True),
              patch.object(mm.time, "monotonic", side_effect=[20, 40, 100]), patch.object(mm.Board, "state", return_value=0),
              patch.object(mm.Board, "click", return_value=True),
              patch.object(mm.Board, "play", side_effect=[False, True])):
            with self.assertRaises(RuntimeError):
                task.visit(running, Mock())
            self.assertEqual(task.next_visit, 3620)
            record.assert_not_called()
            task.visit(running, Mock())
            record.assert_called_once_with("memory", 0)
            self.assertEqual(task.next_visit, 3700)


class PointerRecoveryTests(TestCase):
    def test_flip_keeps_the_720p_star_clear_and_rechecks_after_hover(self):
        window = Window("game", 80, 60, 1280, 720, "nightcap")
        board = mm.Board(window, running, Mock())
        fixture = cv2.cvtColor(cv2.imread(str(Path(__file__).parent / "fixtures/memory_card_back_hover.png")),
                               cv2.COLOR_BGR2RGB)
        back, hover = fixture[:, :64], fixture[:, 64:]
        board.back = mm.small(back)
        matched = np.full_like(back, (0, 255, 0))
        index = 19
        left, top, right, bottom = board.cards[index]

        def capture(box):
            self.assertEqual(box, board.cards[index])
            if click.called:
                return matched
            return hover if move.called and obscured else back

        for visible, obscured in ((True, False), (False, False), (True, True)):
            with (self.subTest(visible=visible, obscured=obscured),
                  patch.object(game.desktop, "foreground", return_value=window),
                  patch.object(game, "move_to") as move,
                  patch.object(game.desktop, "click_at", return_value=True) as click,
                  patch.object(board, "title_visible", side_effect=lambda: not move.called or visible),
                  patch.object(game, "grab", side_effect=capture),
                  patch.object(fishing, "wait_seconds", return_value=True)):
                self.assertEqual(board.flip(index), visible and not obscured)
                x, y = move.call_args_list[0].args
                self.assertTrue(.8 < (x - left) / (right - left) < 1)
                self.assertTrue(.8 < (y - top) / (bottom - top) < 1)
                if visible and not obscured:
                    click.assert_called_once_with(x, y)
                else:
                    click.assert_not_called()

    def test_result_parking_stops_on_focus_change_or_interruption(self):
        stopped = Event()
        board = mm.Board(W, stopped.is_set, Mock())
        with (patch.object(game.desktop, "foreground", return_value=None) as focus,
              patch.object(game, "move_to") as move):
            self.assertFalse(board.park_pointer())
            move.assert_not_called()
            focus.side_effect = [W, None]
            self.assertFalse(board.park_pointer())
            move.assert_called_once()
            focus.side_effect = None
            focus.return_value = W
            move.side_effect = lambda *a, **k: stopped.set()
            self.assertFalse(board.park_pointer())
            self.assertFalse(board.park_pointer())
            self.assertEqual(move.call_count, 2)

    def test_end_parks_like_flarg_before_ocr_and_after_the_click(self):
        for w in (W, Window("g", -3440, 9, 3440, 1440), Window("g", 80, 60, 1280, 720)):
            board = mm.Board(w, running, Mock())
            board.memory.done.update(range(mm.CARDS))
            left, top, right, bottom = board.close
            park = w.x + round(.18 * w.width), w.y + round(.28 * w.height)
            reads = []

            def read_button():
                reads.append(move.call_args.args if move.called else None)
                return len(reads) in (2, 3)

            with (self.subTest(window=w), patch.object(game.desktop, "foreground", return_value=w),
                  patch.object(game, "move_to") as move,
                  patch.object(game.desktop, "click_at", return_value=True) as click,
                  patch.object(board, "ready", return_value=True),
                  patch.object(board, "title_visible", side_effect=[True, True, True, False, False]) as title,
                  patch.object(board, "finished", side_effect=read_button),
                  patch.object(fishing, "nap", return_value=True)):
                self.assertTrue(board.play())
                click.assert_called_once()
                x, y = click.call_args.args
                self.assertEqual([m.args for m in move.call_args_list], [park, (x, y), park])
                self.assertTrue(all(m.kwargs["device_motion"] for m in move.call_args_list))
                self.assertEqual(reads, [None, park, (x, y), park, park])
                self.assertTrue(.70 < (x - left) / (right - left) < .90)
                self.assertEqual(y, (top + bottom) // 2)
                self.assertEqual(title.call_count, 5)

    def test_result_recheck_refuses_a_different_dialog_or_missing_button(self):
        board = mm.Board(W, running, Mock())
        for title, close in ((False, True), (True, False)):
            with (self.subTest(title=title), patch.object(game.desktop, "foreground", return_value=W),
                  patch.object(game, "move_to"), patch.object(game.desktop, "click_at") as click,
                  patch.object(board, "title_visible", return_value=title),
                  patch.object(board, "finished", return_value=close),
                  patch.object(fishing, "nap", return_value=True)):
                self.assertFalse(board.close_result())
                click.assert_not_called()

    def test_result_retries_only_an_unsent_click_on_the_same_board(self):
        board = mm.Board(W, running, Mock())
        for still_open in (True, False):
            with (self.subTest(still_open=still_open), patch.object(game.desktop, "foreground", return_value=W),
                  patch.object(game, "move_to"),
                  patch.object(game.desktop, "click_at", side_effect=[False, True]) as click,
                  patch.object(board, "title_visible", side_effect=[True, still_open, True]),
                  patch.object(board, "finished", return_value=True),
                  patch.object(board, "wait_closed", return_value=True),
                  patch.object(fishing, "nap", return_value=True)):
                self.assertEqual(board.close_result(), still_open)
                self.assertEqual(click.call_count, 2 if still_open else 1)

    def test_correct_scaled_motion_and_reject_remaining_miss(self):
        from linux_desktop import Desktop
        desktop = Desktop()
        with (patch.object(desktop, 'require_foreground', return_value=W),
              patch.object(desktop, 'move') as move, patch.object(desktop, 'relative'),
              patch.object(desktop, 'cursor', return_value=(1226, 455)),
              patch.object(desktop, 'button') as button, patch('linux_desktop.time.sleep')):
            desktop.move_for_click(1232, 455)
            self.assertEqual(move.call_args.args, (1232, 455))
            self.assertFalse(desktop.click_at(1232, 455))
            button.assert_not_called()

    def test_cross_and_flat_background(self):
        box = (672, 444, 1248, 636)
        frame = np.zeros((25, 25, 3), np.uint8)
        with patch.object(game, 'grab', return_value=frame):
            self.assertEqual(mm.close_target(box), (1233, 456))
            cv2.line(frame, (5, 6), (13, 14), (255,)*3)
            cv2.line(frame, (5, 14), (13, 6), (255,)*3)
            self.assertEqual(mm.close_target(box), (1230, 454))

    def test_transient_ocr_miss_and_rejected_click(self):
        with (patch.object(game.desktop, 'require_foreground', return_value=W),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(mm.Board, 'state', side_effect=[180, None, 180, 180]),
              patch.object(mm.Board, 'click', side_effect=[False, True]) as click,
              patch.object(mm, 'close_target', return_value=(1232, 454)),
              patch.object(mm.Board, 'wait_closed', return_value=True)):
            mm.MemoryMatch(True).visit(running, Mock())
            self.assertEqual(click.call_args.args[0], (1232, 454))

    def test_no_retry_click_when_dialog_changes_to_ready(self):
        with (patch.object(game.desktop, 'require_foreground', return_value=W),
              patch.object(fishing, 'nap', return_value=True),
              patch.object(mm.Board, 'state', side_effect=[180, 180, 0, 0]),
              patch.object(mm.Board, 'click', return_value=False) as click,
              self.assertRaises(game.DialogError)):
            mm.MemoryMatch(True).visit(running, Mock())
        click.assert_called_once()
