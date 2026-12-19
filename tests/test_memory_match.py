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

    def test_title_alone_never_confirms_the_e_prompt(self):
        sign = ("memorymotch", 836, 245)
        label = ("memorymatch", 860, 511)
        with patch.object(game, "client_box", return_value=(400, 153, 1248, 684)), \
                patch.object(game, "grab"), patch.object(fishing, "located_text") as read:
            for extra in (("e", 770, 500), ("08h03mleft", 844, 491), ("ready", 843, 492)):
                read.return_value = [sign, label, extra]
                self.assertEqual(mm.stand_state(), "prompt")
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

    def test_approach_is_bounded_and_stops_before_walking_on_loss_of_focus(self):
        with patch.object(game.desktop, "foreground", return_value=W) as focus, \
                patch.object(mm, "stand_state", return_value=None) as state, \
                patch.object(fishing, "walk", return_value=True) as walk, \
                patch.object(fishing, "_until", return_value=False), \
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
            lines.return_value = ["Buy now"]
            self.assertIsNone(mm.dialog_state(rgb))
            lines.return_value = ["Available after", "03h 10m Left"]
            self.assertEqual(mm.dialog_state(rgb), 11400)
            lines.return_value = ["Available after ???"]
            self.assertEqual(mm.dialog_state(rgb), mm.RETRY)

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
        with patch.object(fishing, "respawn") as spawn, self.assertRaises(RuntimeError):
            mm.MemoryMatch(True).open(board, running, print)
        spawn.assert_not_called()

    def test_only_confirmed_green_pairs_are_counted(self):
        board = mm.Board(W, running, Mock())
        faces = [face(i) for i in range(10)]

        def flip(i):
            board.memory.faces[i] = faces[i // 2]
            return True

        with (patch.object(board, "ready", return_value=True),
              patch.object(board, "flip", side_effect=flip) as flip_card,
              patch.object(board, "verdict", side_effect=[True] * 9 + [False]),
              patch.object(board, "finished", side_effect=[False] * 10 + [True, False, False]),
              patch.object(board, "click", return_value=True) as click,
              patch.object(fishing, "nap", return_value=True)):
            self.assertTrue(board.play())
            self.assertEqual(len(board.memory.done), 18)
            self.assertEqual(flip_card.call_count, 20)
            self.assertEqual(click.call_args.args[0], mm.middle(board.close))

    def test_cooldown_only_after_confirmed_finish(self):
        record = Mock()
        task = mm.MemoryMatch(False, record=record)
        with (patch.object(game.desktop, "require_foreground", return_value=W), patch.object(fishing, "nap", return_value=True),
              patch.object(mm.time, "monotonic", return_value=20), patch.object(mm.Board, "state", return_value=0),
              patch.object(mm.Board, "click", return_value=True),
              patch.object(mm.Board, "play", side_effect=[False, True])):
            with self.assertRaises(RuntimeError):
                task.visit(running, Mock())
            self.assertEqual(task.next_visit, mm.RETRY + 20)
            record.assert_not_called()
            task.visit(running, Mock())
            record.assert_called_once_with("memory", 0)
            self.assertEqual(task.next_visit, mm.COOLDOWN + 20)


class PointerRecoveryTests(TestCase):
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
