from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

import app
import desktop_config as config
import fishing
import game
from linux_desktop import Window
import questboard as qb


WINDOW = Window("0x1", 0, 0, 1920, 1080, "nightcap")
OFFER = qb.Paper("Minnow Rookie", "fishing", "accept")
ACTIVE = qb.Paper(OFFER.title, OFFER.kind, "active")
DONE = qb.Paper("Legendary Fisher", "fishing", "claim")
OTHER = qb.Paper("Resonance of Wind", "resonance", "accept")


def running():
    return False


class RecognitionTests(unittest.TestCase):
    def test_quests_title_rejects_aura_edges_and_nonmatching_text(self):
        window = Window("game", 81, 31, 1808, 1018)
        frame = np.full((28, 116, 3), (150, 100, 220), np.uint8)
        frame[5:22, 24:89] = 235
        with (patch.object(game, "grab", return_value=frame) as grab,
              patch.object(qb.ocr, "read_word", side_effect=["Quests", "Quests+", "Aether"]) as read):
            self.assertTrue(qb.quests_visible(window))
            grab.assert_called_once_with((927, 298, 1043, 326))
            mask = read.call_args.args[0]
            self.assertTrue((mask[0] == 0).all())
            self.assertTrue((mask[10, 30] == 255).all())
            self.assertFalse(qb.quests_visible(window))
            self.assertFalse(qb.quests_visible(window))
            frame.fill(0)
            self.assertFalse(qb.quests_visible(window))
            self.assertEqual(read.call_count, 3)

    def test_cli_and_profile_make_accept_and_claim_independent(self):
        for extra, overrides, picked, claim in (
            ([], {}, (), False),
            (["--quest-board"], {}, config.DEFAULT_QUESTS, False),
            (["--claim-quests"], {}, (), True),
            (["--quest-board", "fishing", "resonance"], {}, ("fishing", "resonance"), False),
            (["--quest-board", "clovers"], {}, ("clovers",), False),
            (["--quest-board", "jester"], {}, ("jester",), False),
            (["--quest-board", "other"], {}, ("clovers", "jester"), False),
            (["--desktop-config"], {"quest_claim": True}, (), True),
            (["--desktop-config"], {"quest_board": True, "quest_claim": True,
                                    "quest_aura": False}, ("biome", "meditation"), True),
        ):
            with (self.subTest(extra=extra, overrides=overrides),
                  patch.object(app.sys, "argv", ["mmacro", "run", "--no-fishing", "--no-items", *extra]),
                  patch.object(config, "load", return_value={**config.DEFAULTS, **overrides}),
                  patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
                  patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
                  patch.object(game, "ABORT", False), patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                args, _, log = run.call_args.args[:3]
                self.assertEqual(tuple(args.quest_board), picked)
                self.assertEqual(args.claim_quests, claim)
                self.assertEqual(log.track_session, bool(picked or claim))

    def test_title_and_number_not_objective_decide_category(self):
        for title, expected in (
            ("Legendory Fisher", "fishing"), ("Deep-Seo Hunter", "fishing"),
            ("RoinyBreokthrough", "biome"), ("Ployer Hunt #1", "player"),
            ("Delivery Il", "delivery"), ("Unique Hunt", "aura"),
            ("A symbol of luck #1", "clovers"), ("Finding a person #2", "jester"),
            ("Meditation II", "meditation"),
            ("Resononce of Wind", "resonance"), ("Catch 5 fish", None),
            ("Unknown Hunt", None), ("", None),
        ):
            with self.subTest(title=title):
                self.assertEqual(qb.identify(title)[0], expected)
        self.assertNotEqual(qb.identify("Player Hunt #1"), qb.identify("Player Hunt #2"))
        self.assertEqual(set(qb.TITLES), set(config.QUEST_KINDS))

    def test_panel_requires_both_markers_label_and_correct_colour(self):
        for header, right, left, rgb, action in (
            ("Objects", "Dismiss", "Accept", (65, 255, 75), "accept"),
            ("Objects", "Dismiss", "CloimRewords", (255, 220, 0), "claim"),
            ("Objects", "Dismiss", "Claim Rewards", (140, 115, 0), "active"),
            ("Objects", "Dismiss", "Accept", (255, 0, 0), None),
            ("Objects", "Dismiss", "Dismiss", (65, 255, 75), None),
            ("Rewards", "Dismiss", "Accept", (65, 255, 75), None),
            ("Objects", "", "Accept", (65, 255, 75), None),
        ):
            image = np.zeros((617, 384, 3), np.uint8)
            image[579:590, 45:105] = rgb
            with self.subTest(left=left, rgb=rgb), patch.object(
                qb.ocr, "read_word", side_effect=[header, right, OFFER.title, left],
            ):
                paper = qb.read_panel(image)
                self.assertEqual(paper and paper.action, action)

    def test_dismiss_requires_red_text_and_a_known_green_offer(self):
        image = np.zeros((617, 384, 3), np.uint8)
        image[579:590, 45:105] = 65, 255, 75
        image[579:590, 251:311] = 255, 75, 75
        for title, right, left, expected in (
            (OFFER.title, "Dismiss", "Accept", OFFER),
            ("Unknown quest", "Dismiss", "Accept", None),
            (OFFER.title, "Dismiss", "Claim Rewards", None),
            (OFFER.title, "Other", "Accept", None),
        ):
            with self.subTest(title=title, right=right, left=left), patch.object(
                    qb.ocr, "read_word", side_effect=["Objects", right, title, left]):
                self.assertEqual(qb.read_offer(image), expected)
        image[579:590, 251:311] = 130, 130, 130
        with patch.object(qb.ocr, "read_word", side_effect=["Objects", "Dismiss", OFFER.title, "Accept"]):
            self.assertIsNone(qb.read_offer(image))

    def test_dismiss_retries_red_lettering_and_missing_roman_numeral(self):
        image = np.zeros((617, 384, 3), np.uint8)
        image[579:590, 45:105] = 65, 255, 75
        image[579:590, 251:311] = 245, 60, 75
        words = ["Objects", "Dism", "Dismiss", "Meditation", "Meditation I", "Accept"]
        with patch.object(qb.ocr, "read_word", side_effect=words) as read:
            self.assertEqual(qb.read_offer(image), qb.Paper("Meditation I", "meditation", "accept"))
            self.assertEqual(set(np.unique(read.call_args_list[2].args[0])), {0, 255})
            self.assertGreater(read.call_args_list[4].args[0].shape[1], read.call_args_list[3].args[0].shape[1])

    def test_overlay_fallback_keeps_only_white_header_and_requires_the_other_markers(self):
        image = np.zeros((617, 384, 3), np.uint8)
        image[140:165, 100:188] = (230, 120, 25)
        image[145:153, 120:140] = 224
        image[579:590, 45:105] = (65, 255, 75)
        for header, right, action, result in (
                ("Objects", "Dismiss", "Accept", OTHER), ("Objects", "Other", "Accept", None),
                ("Rewards", "Dismiss", "Accept", None), ("Objects", "Dismiss", "Exit", None)):
            with patch.object(qb.ocr, "read_word",
                              side_effect=["ADbiects", header, right, OTHER.title, action]) as read:
                self.assertEqual(qb.read_panel(image), result)
                mask = read.call_args_list[1].args[0]
                self.assertEqual(np.count_nonzero(mask), 8 * 20 * 3)
                self.assertEqual(set(np.unique(mask)), {0, 255})

    def test_title_fragment_never_counts_as_an_extra_quest(self):
        image = np.zeros((617, 384, 3), np.uint8)
        image[40:60, 80:300] = 245
        with patch.object(qb.ocr, "read_word", side_effect=["Objects", "Dismiss", "ona Mythic Hunt", "Mythic Hunt"]):
            self.assertIsNone(qb.read_panel(image))

    def test_panel_is_anchored_to_client_not_desktop(self):
        self.assertEqual(qb.panel_box(WINDOW), (1497, 231, 1881, 848))
        window = Window("0x2", -1600, 25, 3440, 1440)
        left, top, right, bottom = qb.panel_box(window)
        self.assertAlmostEqual((right - left) / (bottom - top), .623, places=2)
        self.assertEqual((top, bottom), (313, 1177))
        self.assertEqual(right, 1771)

    def test_board_ocr_crop_is_identical_on_left_and_upper_monitors(self):
        baseline = qb.panel_box(Window("0x1", 0, 0, 1808, 1018))
        for x, y in ((-1900, 13), (11, -1100), (-1550, -430), (121, 57)):
            with self.subTest(x=x, y=y):
                box = qb.panel_box(Window("0x2", x, y, 1808, 1018))
                local = tuple(edge - offset for edge, offset in zip(box, (x, y, x, y)))
                self.assertEqual(local, baseline)

    def test_walk_moves_pointer_off_prompt_only_in_original_window(self):
        for end in (None, WINDOW):
            with (self.subTest(end=end),
                  patch.object(game.desktop, "foreground", side_effect=[WINDOW, end, end]),
                  patch.object(game, "align_camera", return_value=True),
                  patch.object(fishing, "nap", return_value=True),
                  patch.object(fishing, "walk", return_value=True),
                  patch.object(qb, "turn_to_board", return_value=True),
                  patch.object(game, "park_pointer") as park):
                self.assertEqual(qb.walk_to_board(False, running), end is not None)
                self.assertEqual(park.call_count, int(end is not None))

    def test_prompt_needs_quest_board_and_see_quests(self):
        with (patch.object(game, "grab"), patch.object(game, "client_box"),
              patch.object(qb.proximity, "labels", side_effect=[
                  ["Quest Board"], ["See Quests"], ["Quest Board", "SeeQuests"]]) as labels):
            self.assertFalse(qb.board_prompt())
            self.assertFalse(qb.board_prompt())
            self.assertTrue(qb.board_prompt())
            self.assertEqual(labels.call_args.args[1], "e")

    def test_single_dot_occluding_quest_board_word_gap_still_needs_both_labels(self):
        for rows, expected in ((["Quest.Board", "See", "Quests"], True),
                               (["Quest.Board See Quests"], False),
                               (["Quest.Board", "Talk"], False),
                               (["Quest..Board", "See Quests"], False),
                               (["Quest.Board", "See Quests", "Talk"], False)):
            with self.subTest(rows=rows), patch.object(qb.proximity, "labels", return_value=rows):
                self.assertIs(qb.proximity.prompt(None, "e", "Quest Board", "See Quests"), expected)
                self.assertFalse(qb.proximity.prompt(None, "f", "Quest Board", "See Quests"))

    def test_badge_ignores_red_scenery(self):
        red = np.full((20, 20, 3), (255, 40, 60), np.uint8)
        dot = np.zeros_like(red)
        dot[3:13, 7:17] = red[3:13, 7:17]
        with patch.object(qb, "quests_button", return_value=(10, 543, 58, 591)), patch.object(
            game, "grab", side_effect=[red, dot]
        ):
            self.assertFalse(qb.badge())
            self.assertTrue(qb.badge())

    def test_vip_and_free_walk_have_balanced_keys_and_one_jump(self):
        for vip, last in ((True, 8.35), (False, 10.3625)):
            route = qb.board_route(vip)
            self.assertAlmostEqual(route[-1][0], last)
            self.assertEqual([key for _, what, key in route if what == "down"], list("dsws "))
            self.assertEqual(sorted(key for _, what, key in route if what == "up"), sorted("dsws "))
            self.assertAlmostEqual(route[-2][0] - route[-3][0], .15)


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("game.take_foreground", return_value=Window("client", 0, 0, 3440, 1440)))
        self.enterContext(patch("game.daily_state", return_value=None))
        self.say = Mock()
        self.enterContext(patch.object(fishing, "nap", return_value=True))
        self.wait = self.enterContext(patch.object(fishing, "wait_seconds", return_value=True))
        self.enterContext(patch.object(game.desktop, "foreground", return_value=WINDOW))
        self.move = self.enterContext(patch.object(game, "move_to"))
        self.click = self.enterContext(patch.object(game.desktop, "click_at", return_value=True))

    def test_delivery_rescan_follows_only_a_confirmed_acceptance(self):
        offer = qb.Paper("Delivery IV #3", "delivery", "accept")
        for accepted in (False, True):
            refresh = Mock()
            board = qb.QuestBoard(False, {"delivery"}, False, on_delivery=refresh)
            with (self.subTest(accepted=accepted),
                  patch.object(game.desktop, "require_foreground", return_value=WINDOW),
                  patch.object(qb, "open_board", return_value=qb.BoardState.OPEN),
                  patch.object(qb, "close_board", return_value=True),
                  patch.object(qb, "next_page", return_value=True),
                  patch.object(qb, "after_turn", return_value=offer),
                  patch.object(qb, "press", return_value=accepted)):
                board.visit(running, self.say)
                self.assertEqual(refresh.call_count, int(accepted))

    def test_fast_setting_does_not_skip_the_paper_turn_or_claim_notice(self):
        with patch.object(game, "PACE", .6), patch.object(game, "LIMIT", 1), \
                patch.object(qb, "board_exit", return_value=True), \
                patch.object(qb, "read_paper", return_value=DONE), patch.object(qb, "wait_paper", return_value=OTHER):
            self.assertTrue(qb.next_page(WINDOW, running))
            self.wait.assert_called_with(1., running)
            self.assertTrue(qb.press(WINDOW, DONE, running, self.say))
            self.wait.assert_called_with(1.5, running)
            self.assertTrue(qb.next_page(WINDOW, running))

    def test_changed_title_showing_claim_or_stop_during_hover_blocks_click(self):
        for paper in (OTHER, ACTIVE, None):
            with patch.object(qb, "read_paper", return_value=paper):
                self.assertFalse(qb.press(WINDOW, OFFER, running, self.say))
        stop = Event()
        self.move.side_effect = lambda *a, **k: stop.set()
        self.assertFalse(qb.press(WINDOW, OFFER, stop.is_set, self.say))
        self.assertFalse(qb.press(WINDOW, ACTIVE, running, self.say))
        self.click.assert_not_called()

    def test_accept_requires_same_title_and_changed_button(self):
        for after in (ACTIVE, OTHER, OFFER, None):
            with patch.object(qb, "read_paper", return_value=OFFER), patch.object(qb, "wait_paper", return_value=after):
                self.assertEqual(qb.press(WINDOW, OFFER, running, self.say), after == ACTIVE)
            self.click.assert_called_once_with(1599, 814)
            self.click.reset_mock()

    def test_claim_needs_the_paper_to_leave(self):
        with patch.object(qb, "read_paper", return_value=DONE), patch.object(qb, "wait_paper", return_value=DONE):
            self.assertFalse(qb.press(WINDOW, DONE, running, self.say))
            left, top, right, bottom = qb.panel_box(WINDOW)
            x, y = self.click.call_args.args
            self.assertLess(x, (left + right) / 2)
            self.assertTrue(.965 < (y-top) / (bottom-top) < .98)

    def test_dismiss_clicks_inside_right_button_and_requires_new_title(self):
        with patch.object(qb, "read_offer", return_value=OTHER), patch.object(game, "grab"), \
                patch.object(qb, "wait_paper", side_effect=[OFFER, OTHER, None]) as wait:
            for expected in (True, False, None):
                self.assertEqual(qb.dismiss(WINDOW, OTHER, running, self.say), expected)
                self.click.assert_called_once_with(1843, 814)
                self.click.reset_mock()
                self.assertEqual(wait.call_args.kwargs["turned_from"], OTHER.title)

    def test_dismiss_never_clicks_after_change_stop_or_loss_of_focus(self):
        for invalid in (ACTIVE, DONE, qb.Paper("Unknown", None, "accept")):
            self.assertFalse(qb.dismiss(WINDOW, invalid, running, self.say))
        self.move.assert_not_called()
        with patch.object(game, "grab"):
            for changed in (ACTIVE, DONE, OFFER, None):
                with patch.object(qb, "read_offer", return_value=changed):
                    self.assertFalse(qb.dismiss(WINDOW, OTHER, running, self.say))
            with patch.object(qb, "read_offer", return_value=OTHER), patch.object(
                    game.desktop, "foreground", return_value=None):
                self.assertFalse(qb.dismiss(WINDOW, OTHER, running, self.say))
            stop = Event()
            self.move.side_effect = lambda *a, **k: stop.set()
            self.assertFalse(qb.dismiss(WINDOW, OTHER, stop.is_set, self.say))
        self.click.assert_not_called()

    def test_claim_then_dismiss_and_accept_without_skipping_next_offer(self):
        # A finished paper disappears immediately. No arrow click after a claim.
        pages = [DONE, OTHER, OFFER, OTHER, OTHER, OFFER]
        with patch.object(qb, "wait_paper", side_effect=pages), patch.object(
            qb, "next_page", return_value=True
        ) as arrow, patch.object(qb, "press", return_value=True) as press, \
                patch.object(qb, "dismiss", return_value=True) as dismiss:
            record = Mock()
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, True, record))
            self.assertEqual([call.args for call in record.call_args_list],
                             [("claimed", 1, "Legendary Fisher"), ("accepted", 1, "Minnow Rookie")])
            self.assertEqual([call.args[1] for call in press.call_args_list], [DONE, OFFER])
            dismiss.assert_called_once_with(WINDOW, OTHER, running, self.say)
            self.assertEqual(arrow.call_count, 2)

    def test_refused_claim_advances_once_and_keeps_slot(self):
        for invalid in (True, False):
            record, slots = Mock(), Mock()
            with (self.subTest(invalid=invalid), patch.object(game.desktop, "foreground", return_value=WINDOW),
                  patch.object(qb, "invalid_quest", return_value=invalid),
                  patch.object(qb, "wait_paper", side_effect=[DONE, DONE, OFFER, DONE, DONE, OFFER]),
                  patch.object(qb, "next_page", return_value=True),
                  patch.object(qb, "press", side_effect=[False, True]) as press):
                self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, True, record, on_slots=slots))
                self.assertEqual([c.args[1] for c in press.call_args_list], [DONE, OFFER])
                self.assertEqual([c.args[0] for c in record.call_args_list],
                                 ["invalid_quest" if invalid else "claim_failed", "accepted"])
                slots.assert_called_once_with(2)

    def test_unstable_claim_does_not_authorize_a_turn(self):
        with (patch.object(game.desktop, "foreground", return_value=WINDOW),
              patch.object(qb, "invalid_quest", return_value=True),
              patch.object(qb, "wait_paper", side_effect=[DONE, OFFER]),
              patch.object(qb, "press", return_value=False), patch.object(qb, "next_page") as arrow):
            self.assertFalse(qb.review(WINDOW, running, self.say, {"fishing"}, True))
            arrow.assert_not_called()

    def test_star_filter_applies_only_to_readable_new_offers(self):
        rejected = qb.Paper("Minnow Rookie", "fishing", "accept", 2)
        wanted = qb.Paper("Deep-Sea Hunter", "fishing", "accept", 3)
        cycle = [rejected, wanted, OTHER, DONE]
        with (patch.object(qb, "wait_paper", side_effect=[*cycle, rejected, rejected, wanted]),
              patch.object(qb, "next_page", return_value=True), patch.object(qb, "press") as press,
              patch.object(qb, "dismiss", return_value=True) as dismiss):
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, False, skip_stars={2, 4}))
            dismiss.assert_called_once_with(WINDOW, rejected, running, self.say)
            press.assert_called_once_with(WINDOW, wanted, running, self.say)

    def test_changed_difficulty_cancels_dismiss_before_click(self):
        original = qb.Paper("Minnow Rookie", "fishing", "accept", 2)
        changed = qb.Paper(original.title, original.kind, "accept", 3)
        with (patch.object(game, "move_to"), patch.object(game, "grab"),
              patch.object(game.desktop, "foreground", return_value=WINDOW),
              patch.object(qb, "read_offer", return_value=changed),
              patch.object(game.desktop, "click_at") as click):
            self.assertFalse(qb.dismiss(WINDOW, original, running, self.say))
            click.assert_not_called()

    def test_full_slots_keep_selected_offers_and_dismiss_only_unwanted_offers(self):
        unknown = qb.Paper("Unreadable", None, "accept")
        cycle = [ACTIVE, DONE, qb.Paper("Delivery I", "delivery", "active"),
                 qb.Paper("River Angler", "fishing", "accept"), unknown, OTHER]
        for selected in ({"fishing"}, set()):
            with (self.subTest(selected=selected), patch.object(qb, "wait_paper", side_effect=[*cycle, ACTIVE, *cycle]),
                  patch.object(qb, "next_page", return_value=True), patch.object(qb, "press") as press,
                  patch.object(qb, "dismiss", return_value=True) as dismiss):
                self.assertTrue(qb.review(WINDOW, running, self.say, selected, False))
                press.assert_not_called()
                self.assertEqual([call.args[1] for call in dismiss.call_args_list], [OTHER] if selected else [])

    def test_claim_only_never_dismisses_and_unconfirmed_dismiss_is_not_repeated(self):
        for selected in (set(), {"fishing"}):
            with (self.subTest(selected=selected), patch.object(qb, "wait_paper", side_effect=[DONE, OTHER, ACTIVE, OTHER, OTHER]),
                  patch.object(qb, "next_page", return_value=True), patch.object(qb, "press", return_value=True) as press,
                  patch.object(qb, "dismiss", return_value=False) as dismiss):
                self.assertEqual(qb.review(WINDOW, running, self.say, selected, True), not selected)
                press.assert_called_once_with(WINDOW, DONE, running, self.say)
                self.assertEqual(dismiss.call_count, int(bool(selected)))

    def test_wait_ignores_mixed_title_and_button_during_page_turn(self):
        samples = [ACTIVE, OFFER, OTHER, None, OTHER, OTHER]
        with patch.object(qb, "read_paper", side_effect=samples) as read, patch.object(fishing, "nap", return_value=True):
            self.assertEqual(qb.wait_paper(WINDOW, running, previous=ACTIVE), OTHER)
            self.assertEqual(read.call_count, len(samples))

    def test_arrow_waits_for_a_different_title_even_when_the_button_changes(self):
        samples = [OFFER, OFFER, ACTIVE, ACTIVE, None, OTHER, OTHER]
        with patch.object(qb, "read_paper", side_effect=samples) as read:
            self.assertEqual(qb.after_turn(WINDOW, running, OFFER.title), OTHER)
            self.assertEqual(read.call_count, len(samples))

    def test_lost_arrow_is_retried_only_once_while_same_quest_is_visible(self):
        for current in (OFFER, ACTIVE, OTHER, None):
            with patch.object(qb, "read_paper", return_value=current), \
                    patch.object(qb, "wait_paper", return_value=None), \
                    patch.object(qb, "next_page", return_value=True) as arrow:
                self.assertIsNone(qb.after_turn(WINDOW, running, OFFER.title))
                self.assertEqual(arrow.call_count, int(current in (OFFER, ACTIVE)))

    def test_repeat_in_the_middle_of_the_list_never_authorizes_acceptance(self):
        pages = [OFFER, OTHER, qb.Paper("Delivery I", "delivery", "accept"), OTHER]
        with patch.object(qb, "wait_paper", side_effect=pages), \
                patch.object(qb, "next_page", return_value=True), patch.object(qb, "press") as press, \
                patch.object(qb, "dismiss") as dismiss:
            self.assertFalse(qb.review(WINDOW, running, self.say, {"fishing"}, False))
            press.assert_not_called()
            dismiss.assert_not_called()

    def test_only_offer_can_be_taken_after_checking_both_arrows(self):
        record, slots = Mock(), Mock()
        with (patch.object(qb, "wait_paper", side_effect=[OFFER, None, None, OFFER, OFFER, OFFER]),
              patch.object(qb, "read_paper", return_value=OFFER),
              patch.object(qb, "board_exit", return_value=True),
              patch.object(qb, "next_page", return_value=True) as arrow,
              patch.object(qb, "press", return_value=True) as accept):
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, False, record, on_slots=slots))
        self.assertEqual(arrow.call_count, 3)
        self.assertTrue(arrow.call_args.kwargs["reverse"])
        accept.assert_called_once_with(WINDOW, OFFER, running, self.say)
        record.assert_called_once_with("accepted", 1, OFFER.title)
        slots.assert_called_once_with(1)

    def test_unchanged_title_with_different_stars_is_not_a_single_offer(self):
        changed = qb.Paper(OFFER.title, OFFER.kind, "accept", 5)
        with (patch.object(qb, "wait_paper", side_effect=[OFFER, None, None, changed]),
              patch.object(qb, "read_paper", return_value=OFFER),
              patch.object(qb, "board_exit", return_value=True),
              patch.object(qb, "next_page", return_value=True), patch.object(qb, "press") as accept):
            self.assertFalse(qb.review(WINDOW, running, self.say, {"fishing"}, False))
        accept.assert_not_called()

    def test_stale_first_offer_does_not_hide_the_remaining_card(self):
        with (patch.object(qb, "wait_paper", side_effect=[OTHER, OFFER, None, None, OFFER, OFFER, OFFER]),
              patch.object(qb, "read_paper", return_value=OFFER),
              patch.object(qb, "board_exit", return_value=True),
              patch.object(qb, "next_page", return_value=True),
              patch.object(qb, "press", return_value=True) as accept, patch.object(qb, "dismiss") as dismiss):
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, False))
        accept.assert_called_once_with(WINDOW, OFFER, running, self.say)
        dismiss.assert_not_called()

    def test_invalid_claim_followed_by_a_single_card_does_not_block_it(self):
        record, slots = Mock(), Mock()
        with (patch.object(qb, "after_turn", side_effect=[DONE, OFFER, OFFER, OFFER]),
              patch.object(qb, "invalid_quest", return_value=True),
              patch.object(qb, "wait_paper", return_value=DONE),
              patch.object(qb, "next_page", return_value=True),
              patch.object(qb, "press", side_effect=[None, True]) as press):
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, True, record, on_slots=slots))
        self.assertEqual([c.args[1] for c in press.call_args_list], [DONE, OFFER])
        self.assertEqual([c.args for c in record.call_args_list], [("invalid_quest",), ("accepted", 1, OFFER.title)])
        slots.assert_called_once_with(1)

    def test_single_offer_needs_opposite_arrow_to_confirm_no_other_page(self):
        with (patch.object(qb, "wait_paper", side_effect=[OFFER, None, None, OFFER, OTHER]),
              patch.object(qb, "read_paper", return_value=OFFER),
              patch.object(qb, "board_exit", return_value=True),
              patch.object(qb, "next_page", return_value=True),
              patch.object(qb, "press") as press, patch.object(qb, "dismiss") as dismiss):
            self.assertFalse(qb.review(WINDOW, running, self.say, {"fishing"}, False))
        press.assert_not_called()
        dismiss.assert_not_called()

    def test_temporarily_unreadable_exit_is_verified_before_click(self):
        with (patch.object(qb, "board_exit", side_effect=[False, True, True, False]),
              patch.object(qb, "read_paper", side_effect=[OTHER, None])):
            self.assertTrue(qb.close_board(WINDOW, running))
        self.click.assert_called_once()

    def test_focus_lost_during_exit_capture_does_not_repeat_the_click(self):
        with (patch.object(qb, "board_exit", side_effect=[True, game.NotFocused("focus"), False]),
              patch.object(qb, "read_paper", return_value=None)):
            self.assertTrue(qb.close_board(WINDOW, running))
        self.click.assert_called_once()

    def test_no_prompt_or_no_toast_never_means_empty(self):
        with (patch.object(qb, "board_prompt", return_value=True) as prompt,
              patch.object(qb, "board_exit", return_value=False),
              patch.object(qb, "no_quests", return_value=False) as toast,
              patch.object(qb, "wait_paper", return_value=None), patch.object(game, "tap") as tap):
            self.assertIsNone(qb.interact(WINDOW, running))
            tap.assert_called_once()
            toast.return_value = True
            prompt.side_effect = [True, True, False, False]
            self.assertIsNone(qb.interact(WINDOW, running))
            self.assertEqual(tap.call_count, 2)
            prompt.side_effect = [True, False]
            self.assertIs(qb.interact(WINDOW, running), False)
            self.assertEqual(tap.call_count, 2)

    def test_only_a_missed_route_can_respawn_after_approaching_the_board(self):
        with (patch.object(qb, "read_paper", return_value=None),
              patch.object(fishing, "dismiss_catch_result", return_value=True),
              patch.object(fishing, "close_aura_storage", return_value=True),
              patch.object(fishing, "respawn", return_value=True) as respawn,
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(qb, "walk_to_board", return_value=True),
              patch.object(qb, "interact", return_value=False) as interact):
            self.assertFalse(qb.open_board(WINDOW, running, True, self.say))
            self.assertEqual(respawn.call_count, 2)
            respawn.reset_mock()
            interact.return_value = None
            with self.assertRaises(game.DialogError):
                qb.open_board(WINDOW, running, True, self.say)
            respawn.assert_called_once()

    def test_title_and_star_exclusions_are_independent_vetoes(self):
        hard = qb.Paper("Hell Breakthrough", "biome", "accept", 4)
        skipped = qb.Paper("Rainy Breakthrough", "biome", "accept", 2)
        allowed = qb.Paper("Windy Breakthrough", "biome", "accept", 3)
        with (patch.object(qb, "wait_paper", side_effect=[hard, skipped, allowed, hard, hard, skipped, allowed]),
              patch.object(qb, "next_page", return_value=True),
              patch.object(qb, "press", return_value=True) as accept,
              patch.object(qb, "dismiss", return_value=True) as dismiss):
            self.assertTrue(qb.review(WINDOW, running, self.say, {"biome"}, False,
                                      skip={skipped.title}, skip_stars={4, 5}))
        self.assertEqual([call.args[1] for call in dismiss.call_args_list], [hard, skipped])
        accept.assert_called_once_with(WINDOW, allowed, running, self.say)

    def test_empty_toast_ends_the_visit_without_walking_again(self):
        record, slots = Mock(), Mock()
        board = qb.QuestBoard(True, {"fishing"}, True, record=record, on_slots=slots)
        with (patch.object(qb, "read_paper", return_value=None),
              patch.object(fishing, "dismiss_catch_result", return_value=True),
              patch.object(fishing, "close_aura_storage", return_value=True),
              patch.object(fishing, "respawn", return_value=True),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(qb, "walk_to_board", return_value=True) as walk,
              patch.object(qb, "board_prompt", return_value=True),
              patch.object(qb, "board_exit", return_value=False),
              patch.object(qb, "wait_paper", return_value=None), patch.object(game, "tap") as tap,
              patch.object(qb, "no_quests", return_value=True),
              patch.object(qb, "close_board") as close, patch.object(qb, "badge", return_value=False),
              patch.object(qb, "clear_badge") as clear, patch.object(qb.time, "monotonic", return_value=1)):
            board.visit(running, self.say)
        walk.assert_called_once()
        tap.assert_called_once()
        close.assert_not_called()
        clear.assert_not_called()
        record.assert_called_once_with("board")
        slots.assert_called_once_with(0)
        self.assertEqual(board.next_visit, 3601)

    def test_late_exit_during_focus_change_does_not_click_again(self):
        with (patch.object(game.desktop, "foreground", side_effect=[None, WINDOW, WINDOW, WINDOW, WINDOW]),
              patch.object(qb, "board_exit", return_value=False),
              patch.object(qb, "board_prompt", return_value=True), patch.object(qb, "read_paper", return_value=None)):
            self.assertTrue(qb.close_board(WINDOW, running))
        self.click.assert_not_called()

    def test_last_dismiss_reopens_at_the_board_instead_of_clicking_the_offer_again(self):
        for empty in (True, False):
            board = qb.QuestBoard(True, {"fishing"}, False, record=Mock(), on_slots=Mock())
            with (self.subTest(empty=empty), patch.object(qb, "open_board", return_value=True),
                  patch.object(qb, "after_turn", return_value=OTHER),
                  patch.object(qb, "next_page", return_value=True),
                  patch.object(qb, "_click_action", return_value=True) as action,
                  patch.object(qb, "wait_paper", side_effect=[None, None if empty else OTHER]),
                  patch.object(qb, "board_prompt", return_value=True), patch.object(game, "tap") as tap,
                  patch.object(qb, "board_exit", return_value=False),
                  patch.object(qb, "no_quests", return_value=empty),
                  patch.object(qb, "close_board", return_value=True) as close):
                board.visit(running, self.say)
            action.assert_called_once_with(WINDOW, OTHER, running, dismiss_offer=True)
            tap.assert_called_once_with("e", hold=.17)
            board.record.assert_called_once_with("board" if empty else "board_failed")
            self.assertEqual(close.call_count, 1 if empty else 2)
            if empty:
                board.on_slots.assert_called_once_with(0)
            else:
                board.on_slots.assert_not_called()

    def test_claim_on_last_card_only_counts_when_empty_is_confirmed(self):
        board = qb.QuestBoard(True, (), True, record=Mock(), on_slots=Mock())
        with (patch.object(qb, "open_board", return_value=True),
              patch.object(qb, "after_turn", return_value=DONE),
              patch.object(qb, "_click_action", return_value=True) as action,
              patch.object(qb, "invalid_quest", return_value=False),
              patch.object(qb, "wait_paper", side_effect=[None, None, None]),
              patch.object(qb, "board_prompt", return_value=True), patch.object(game, "tap") as tap,
              patch.object(qb, "board_exit", return_value=False), patch.object(qb, "badge", return_value=False),
              patch.object(qb, "no_quests", return_value=True),
              patch.object(qb, "close_board", return_value=True)):
            board.visit(running, self.say)
        action.assert_called_once()
        tap.assert_called_once()
        self.assertEqual([c.args for c in board.record.call_args_list], [("claimed", 1, DONE.title), ("board",)])
        board.on_slots.assert_called_once_with(0)

    def test_exit_delayed_past_first_wait_accepts_restored_prompt(self):
        with (patch.object(qb, "board_exit", side_effect=[True, False]),
              patch.object(qb, "board_prompt", return_value=True), patch.object(qb, "read_paper", return_value=None),
              patch.object(fishing, "_until", return_value=False)):
            self.assertTrue(qb.close_board(WINDOW, running))
        self.click.assert_called_once()

    def test_replacement_is_not_dismissed_in_the_same_visit(self):
        replacement = qb.Paper("Delivery III", "delivery", "accept")
        pages = [OTHER, OFFER, OTHER, OTHER, replacement, OFFER]
        with (patch.object(qb, "wait_paper", side_effect=pages),
              patch.object(qb, "next_page", return_value=True),
              patch.object(qb, "press", return_value=True) as press,
              patch.object(qb, "dismiss", return_value=True) as dismiss):
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, False))
            dismiss.assert_called_once_with(WINDOW, OTHER, running, self.say)
            press.assert_called_once_with(WINDOW, OFFER, running, self.say)

    def test_rejected_exit_click_retries_on_verified_board(self):
        self.click.side_effect = [False, True]
        with (patch.object(qb, "board_exit", side_effect=[True, True, False]),
              patch.object(qb, "read_paper", side_effect=[OFFER, None])):
            self.assertTrue(qb.close_board(WINDOW, running))
        self.assertEqual(self.click.call_count, 2)

    def test_exit_waits_for_animation_and_only_retries_on_a_verified_paper(self):
        with patch.object(qb, "board_exit", side_effect=[True, True, False]), \
                patch.object(qb, "read_paper", return_value=None):
            self.assertTrue(qb.close_board(WINDOW, running))
        self.click.assert_called_once()
        for current in (None, OTHER):
            self.click.reset_mock()
            with patch.object(qb, "board_exit", return_value=True), \
                    patch.object(qb, "read_paper", return_value=current), \
                    patch.object(fishing, "_until", return_value=False):
                self.assertFalse(qb.close_board(WINDOW, running))
                self.assertEqual(self.click.call_count, 2 if current else 1)

    def test_full_slots_include_unclaimed_and_unselected_quests(self):
        pages = [OFFER, DONE, qb.Paper("Delivery I", "delivery", "active"),
                 qb.Paper("Meditation I", "meditation", "active"), OFFER]
        with patch.object(qb, "wait_paper", side_effect=pages), patch.object(
            qb, "next_page", return_value=True
        ), patch.object(qb, "press") as press:
            self.assertTrue(qb.review(WINDOW, running, self.say, {"fishing"}, False))
            press.assert_not_called()

    def test_unreadable_or_refused_paper_never_loops(self):
        with patch.object(qb, "wait_paper", side_effect=[None, OFFER, OTHER, OFFER, OFFER]), patch.object(
            qb, "next_page", return_value=True
        ), patch.object(qb, "press", return_value=False) as press:
            record = Mock()
            self.assertFalse(qb.review(WINDOW, running, self.say, {"fishing"}, False, record))
            self.assertFalse(qb.review(WINDOW, running, self.say, {"fishing"}, False, record))
            record.assert_not_called()
            press.assert_called_once()

    def test_new_dot_only_triggers_when_collecting(self):
        board = qb.QuestBoard(True, (), True)
        board.next_visit = 3600
        board.had_badge = True
        with patch.object(qb, "badge", side_effect=[True, False, True]) as dot, patch.object(
            qb.time, "monotonic", side_effect=[1, 2, 31, 61, 62]
        ):
            self.assertEqual([board.due() for _ in range(4)], [False, False, False, True])
            board.claim, board.next_visit = False, 3600
            self.assertFalse(board.due())
            self.assertEqual(dot.call_count, 3)

    def test_incomplete_board_retries_later_and_unclosed_board_stops_input(self):
        board = qb.QuestBoard(True, {"fishing"}, True)
        with (patch.object(qb, "open_board", side_effect=[False, True]),
              patch.object(qb, "review", return_value=True),
              patch.object(qb, "close_board", return_value=False), patch.object(qb, "badge", return_value=True),
              patch.object(qb.time, "monotonic", return_value=5)):
            board.visit(running, self.say)
            self.assertEqual(board.next_visit, 905)
            self.assertFalse(board.due())
            with self.assertRaises(RuntimeError):
                board.visit(running, self.say)

    def test_result_appearing_during_walk_is_checked_before_interaction(self):
        with (patch.object(qb, "read_paper", return_value=None),
              patch.object(fishing, "dismiss_catch_result", side_effect=[True, False, True, True]) as dismiss,
              patch.object(fishing, "close_aura_storage", return_value=True),
              patch.object(fishing, "respawn", return_value=True),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(qb, "walk_to_board", return_value=True),
              patch.object(fishing, "_until", return_value=True),
              patch.object(qb, "board_prompt", return_value=True),
              patch.object(qb, "wait_paper", return_value=OFFER), patch.object(game, "tap") as tap):
            with self.assertRaises(RuntimeError):
                qb.open_board(WINDOW, running, True, self.say)
            tap.assert_not_called()
            self.assertTrue(qb.open_board(WINDOW, running, True, self.say))
            self.assertEqual(dismiss.call_count, 4)
            tap.assert_called_once_with("e", hold=.17)

    def test_deadline_crossed_while_landing_a_fish_prevents_another_cast(self):
        for task in (qb.QuestBoard(True, {"fishing"}, False), app.memory_match.MemoryMatch(True)):
            with self.subTest(activity=task.activity):
                task.next_visit = 10
                stop, anti_afk, record = Event(), Mock(), Mock()
                fisher = fishing.Fisher(say=self.say, record=record, sell_on_start=False)
                fisher.at_spot = fisher.line_out = True
                fisher.caught, fisher.since_sell = 10, 4

                def land(halt, wait):
                    self.assertFalse(fisher.pause)
                    clock.return_value = 11
                    return fisher.finish_catch(halt, "caught", 2)

                with (patch.object(app.time, "monotonic", return_value=9) as clock,
                      patch.object(game, "handle_daily_rewards", return_value=True),
                      patch.object(fisher, "step", side_effect=land),
                      patch.object(fishing, "cast") as cast,
                      patch.object(task, "visit", side_effect=lambda *_: stop.set()) as visit):
                    app.run_game_actions(stop, SimpleNamespace(current="NORMAL"), self.say, None, fisher, {}, 0,
                                         stop.is_set, anti_afk=anti_afk, visits=[task])
                cast.assert_not_called()
                anti_afk.jump_if_due.assert_not_called()
                visit.assert_called_once()
                self.assertFalse(fisher.at_spot or fisher.line_out or fisher.sell_pending)
                self.assertEqual((fisher.caught, fisher.since_sell), (11, 5))
                record.assert_called_once_with("caught")

    def test_recast_respects_controller_holds_and_stop_during_jump(self):
        for biome, stopping, expected in (("NORMAL", False, False), ("WINDY", False, True),
                                           ("WINDY", True, False)):
            with self.subTest(biome=biome, stopping=stopping):
                stop, anti_afk = Event(), Mock()
                due = {game.SC: 10}
                fisher = fishing.Fisher(say=self.say, sell_on_start=False)
                fisher.at_spot = fisher.line_out = True
                if stopping:
                    anti_afk.jump_if_due.side_effect = lambda _: stop.set()

                def land(halt, wait):
                    clock.return_value = 11
                    result = fisher.finish_catch(halt, "caught", 2)
                    stop.set()
                    return result

                with (patch.object(app.time, "monotonic", return_value=9) as clock,
                      patch.object(game, "handle_daily_rewards", return_value=True),
                      patch.object(fishing, "icon_level", return_value=0),
                      patch.object(fisher, "step", side_effect=land),
                      patch.object(fishing, "cast", return_value=True) as cast):
                    app.run_game_actions(stop, SimpleNamespace(current=biome), self.say, None, fisher, due, 0,
                                         stop.is_set, anti_afk=anti_afk, held=("WINDY",))
                self.assertEqual(anti_afk.jump_if_due.called, biome == "WINDY")
                self.assertEqual(cast.called, expected)
                self.assertEqual(fisher.line_out, expected)
                self.assertEqual((fisher.caught, fisher.since_sell), (1, 1))

    def test_finish_batch_defers_scheduled_actions_through_sale(self):
        stop = Event()
        fisher = fishing.Fisher(sell_every=250, sell_on_start=False, say=self.say)
        fisher.at_spot = fisher.line_out = True
        fisher.since_sell = fisher.caught = 248
        task = Mock(activity="board", next_visit=0)
        task.visit.side_effect = lambda *_: stop.set()
        due = {game.SC: 0}

        def step(halt, wait):
            self.assertFalse(fisher.pause)
            if fisher.sell_pending:
                self.assertEqual(fisher.since_sell, 250)
                fisher.since_sell = 0
                fisher.sell_pending = False
                self.assertFalse(fisher.before_cast())
                return True
            return fisher.finish_catch(halt, "caught", 1)

        with (patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(fisher, "prepare_spawn", return_value=True),
              patch.object(fisher, "step", side_effect=step),
              patch.object(fishing, "icon_level", return_value=0),
              patch.object(fishing, "cast", return_value=True) as cast):
            app.run_game_actions(stop, SimpleNamespace(current="NORMAL"), self.say, None,
                                 fisher, due, 0, stop.is_set, visits=[task], finish_batch=True)
        self.assertEqual(fisher.caught, 250)
        cast.assert_called_once()
        task.visit.assert_called_once()
        self.assertEqual(due, {game.SC: 0})

    def test_visit_waits_for_fish_and_keeps_counters(self):
        stop = Event()
        record = Mock()
        fisher = fishing.Fisher(say=self.say, record=record)
        fisher.at_spot = fisher.line_out = True
        fisher.sell_pending = False
        fisher.caught, fisher.since_sell = 10, 4
        board = Mock()

        def finish(*args, **kwargs):
            self.assertTrue(fisher.pause)
            return fisher.finish_catch(stop.is_set, "caught", 2)

        def visit(*args):
            self.assertFalse(fisher.line_out)
            stop.set()

        board.visit.side_effect = visit
        with patch.object(game, "handle_daily_rewards", return_value=True), patch.object(
            fisher, "step", side_effect=finish
        ):
            app.run_game_actions(stop, SimpleNamespace(current="NORMAL"), self.say, None, fisher, {}, 0,
                                 stop.is_set, visits=[board])
        self.assertFalse(fisher.at_spot or fisher.spawn_ready or fisher.sell_pending)
        self.assertEqual((fisher.caught, fisher.since_sell), (11, 5))
        record.assert_called_once_with("caught")
        board.visit.assert_called_once()
