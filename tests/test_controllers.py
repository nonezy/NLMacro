import unittest
from unittest.mock import Mock, patch

import numpy as np

import game
import ocr
import points


class ControllerUseTests(unittest.TestCase):
    def test_timer_still_applies_when_the_biome_expires_after_use(self):
        for term in (game.BR, game.SC):
            with self.subTest(term=term):
                self.assertEqual(self.run_reset(term, changes=["SNOWY"], cooldown=True), (False, 1))
                self.assertEqual(self.run_reset(term, changes=["STARFALL"], cooldown=False), (True, 1))

    def test_weak_spelling_needs_two_complete_clocks_and_cannot_overrule_digits(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        primary = "StronoeControllercooldown14·48left"
        native = "StrongeControllercooldown14·48left"
        isolated = "Stronge Controller cool down 14 · 48 left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines") as lines, patch.object(ocr, "read_word") as word):
            for alt, row, expected in ((native, isolated, {game.SC: 888}),
                                       (native.replace("48", "49"), isolated.replace("48", "49"), {}),
                                       (primary, primary, {}), (native, primary, {})):
                lines.side_effect = [[primary], [alt]]
                word.return_value = row
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)
            for alt, expected in (("7-29Ieft", {game.SC: 449}), ("7-28Ieft", {})):
                lines.side_effect = [["StrongeControllercooldown7·2gleft"], ["StrongeControllercooldown" + alt]]
                word.return_value = "Stronge Controller cool down 7 · 29 left"
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)

    def test_partial_controller_reads_cannot_override_a_conflicting_clock(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        text = "Stronge Controller cool down 2·35 left"
        first = text.replace("35", "3s")
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines") as lines, patch.object(ocr, "read_word", return_value=text)):
            for clock in ("2·4s", "2·o6", "3·3s", "2·65", "2·s", "o·os", "02·35", "21·35"):
                with self.subTest(clock=clock):
                    lines.side_effect = [[first], [text.replace("2·35", clock)]]
                    observed = {}
                    self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                    self.assertEqual(observed, {})

    def test_clock_can_be_clear_only_at_original_size_and_on_the_individual_row(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        text = "Stronge Controller cool down 2·35 left"
        first = text.replace("35", "3s")
        wrong = text.replace("35", "36")
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines") as lines, patch.object(ocr, "read_word") as caption):
            for native, isolated, expected in (([text], text, {game.SC: 155}), ([wrong], text, {}),
                                               ([text, text], text, {}), ([text], first, {}),
                                               ([text.replace("2·", "4·")], text.replace("2·", "4·"), {}),
                                               ([text.replace("35", "3")], text.replace("35", "3"), {})):
                lines.side_effect = [[first], native]
                caption.return_value = isolated
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)

    def test_enlarged_eight_looks_like_b_but_two_normal_reads_must_agree(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        text = "Stronge Controller cool down 16 · 8 left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines", return_value=[text.replace("8", "B")]),
              patch.object(ocr, "read_word") as read):
            for first, second, expected in ((text, text, {game.SC: 968}), (text, text.replace("8", "6"), {}),
                                             (text.replace("16", "17"), text.replace("16", "17"), {})):
                read.side_effect = [first, second]
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)

    def test_last_minute_with_two_different_unreadable_zeroes_needs_complete_reads(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        text = "Biome Rondomizer cool down 0 · 40 left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines", return_value=[text.replace("40", "4o")]),
              patch.object(ocr, "read_word") as read):
            for caption, red, larger, expected in (
                    ("O-40", "0·40", "0·40", {game.BR: 40}), ("O-40", "0·40", "0·4o", {}),
                    ("O-40", "0·41", "0·41", {}), ("O-40", "0·40", "1·40", {}),
                    ("O-40", "5·40", "5·40", {}), ("O-40", "0·40", "0·04", {}),
                    ("O-40", "0·40", "0·040", {}), ("O-4o", "0·40", "0·40", {})):
                read.side_effect = [text.replace("0 · 40", v) for v in (caption, red, larger)]
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.BR, observed))
                self.assertEqual(observed, expected)

    def test_native_letter_needs_complete_confirming_caption_and_no_conflicting_digits(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        text = "Biome Rondomizer cool down 13 · 20 left"
        broken = text.replace("20", "2o")
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines") as lines, patch.object(ocr, "read_word") as caption):
            for native, row, expected in ((broken, text, {game.BR: 800}),
                                          (broken, broken, {}),
                                          (broken, text.replace("20", "21"), {}),
                                          (text.replace("20", "21"), text, {}),
                                          (broken.replace("13", "12"), text, {}),
                                          (broken.replace("2o", "o"), text, {}),
                                          (broken.replace("Rondomizer", "other"), text, {})):
                lines.side_effect = [[text], [native]]
                caption.return_value = row
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.BR, observed))
                self.assertEqual(observed, expected)
            lines.side_effect = [[text], [broken, broken]]
            caption.return_value = text
            observed = {}
            self.assertTrue(game.controller_on_cooldown(game.BR, observed))
            self.assertEqual(observed, {})

    def test_unpadded_seconds_need_the_whole_clock_without_guessing_digits(self):
        # At 900p the UI prints "19 · 0 left". In the full line, OCR reads
        # "1g" while the isolated clock is legible on both channels.
        frame = np.zeros((216, 336, 3), np.uint8)
        for l, r in ((22, 166), (170, 173), (175, 181), (191, 197),
                     (201, 203), (205, 210), (212, 215), (216, 219)):
            frame[154:160, l:r, 0] = 221
        frame[156:158, 185:187, 0] = 221
        caption = "Stronge Controller cool down 1g · 0 left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines", return_value=[caption]),
              patch.object(ocr, "read_word") as read):
            for second, expected in (("19.0", {game.SC: 1140}), ("18.0", {}),
                                     ("1g.0", {}), ("9.0", {}), ("19.00", {})):
                read.side_effect = [caption, "19·0", second]
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)

    def test_joined_ft_in_left_still_requires_two_complete_matching_reads_of_the_clock(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        for left, right in ((20, 165), (170, 176), (187, 193), (194, 200),
                            (204, 206), (208, 213), (214, 222)):
            frame[154:161, left:right, 0] = 220
        frame[156:158, 181:182, 0] = 220
        caption = "Stronge Controller cool down 6 · 3g left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines", return_value=[caption]),
              patch.object(ocr, "read_word") as read):
            for first, second, expected in (("6·39", "6·39", {game.SC: 399}), ("6·39", "6·38", {}),
                                            ("8·39", "8·39", {}), ("6·3g", "6·39", {})):
                read.side_effect = [caption, first, second]
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)

    def test_trailing_o_can_only_be_resolved_with_the_same_verified_timer(self):
        frame = np.zeros((216, 336, 3), np.uint8)
        for left, right in ((20, 166), (170, 173), (184, 190), (191, 197),
                            (201, 203), (205, 210), (212, 215), (216, 219)):
            frame[154:161, left:right, 0] = 220
        frame[156:158, 178:179, 0] = 220
        text = "Stronge Controller cool down 1·30 left"
        partial = text.replace("30", "3o")
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines", return_value=[partial]),
              patch.object(ocr, "read_word") as read):
            for red, first, second, expected in ((partial, "1·30", "1·30", {game.SC: 90}),
                                                 (partial, "1·38", "1·38", {}),
                                                 (partial, "1·30", "1·39", {}),
                                                 (partial.replace("3o", "4o"), "1·30", "1·30", {}),
                                                 (text.replace("30", "31"), "1·30", "1·30", {})):
                read.side_effect = [text, red, first, second]
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)

    def test_warning_with_unreadable_digit_needs_two_complete_caption_reads(self):
        frame = np.zeros((216, 336, 3), dtype=np.uint8)
        frame[158:166, 28:242:3, 0] = 220
        frame[121:138, 134:201, 0] = 220
        text = "Stronge Controller cool down 7·29 left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=frame),
              patch.object(ocr, "read_lines", return_value=["StrongeControllercooldown7·2gleft"]),
              patch.object(ocr, "read_word") as read):
            for second, expected in ((text, {game.SC: 449}), (text.replace("29", "28"), {}),
                                     (text.replace("29", "2g"), {}), ("", {})):
                read.side_effect = [text, second]
                observed = {}
                self.assertTrue(game.controller_on_cooldown(game.SC, observed))
                self.assertEqual(observed, expected)
            frame[90:98, 28:242:3, 0] = 220
            read.reset_mock()
            self.assertTrue(game.controller_on_cooldown(game.SC, {}))
            read.assert_not_called()

    def test_cooldown_requires_matching_complete_clocks_and_item(self):
        toast = np.zeros((216, 336, 3), dtype=np.uint8)
        read = "StrongeControllercooldown12·24left"
        for term, enlarged, native, expected, warned in (
            (game.SC, read, "StrongeControllercooldown12-24left", 744, True),
            (game.BR, "Biome Randomizer cool down 27 : 21 left", "BiomeRandomizercooldown27:21left", 1641, True),
            (game.BR, "Biome Rondomizer cool down 7.17 left", "BiomeRandomizercooldown7·17left", 437, True),
            (game.SC, "Strange Controller cool down 19·0 left", "StrangeControllercooldown19:0left", 1140, True),
            (game.SC, read, read.replace("24", "34"), None, True),
            (game.BR, read, read, None, False),
            (game.SC, read.replace("12", "22"), read.replace("12", "22"), None, True),
            (game.SC, read.replace("24", "64"), read.replace("24", "64"), None, True),
            (game.SC, read[:-4], read[:-4], None, True),
            (game.SC, "Got " + read, "Got " + read, None, True),
        ):
            with (self.subTest(term=term, enlarged=enlarged, native=native),
                  patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
                  patch.object(game, "grab", return_value=toast),
                  patch.object(ocr, "read_lines", side_effect=[[enlarged], [native]])):
                observed = {}
                self.assertEqual(game.controller_on_cooldown(term, observed), warned)
                self.assertEqual(observed, {} if expected is None else {term: expected})

    def test_cooldown_does_not_trust_blank_or_duplicate_frames(self):
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=None)):
            self.assertFalse(game.controller_on_cooldown(game.SC, {}))
        text = "StrangeControllercooldown00:34left"
        with (patch.object(game, "client_box", return_value=(0, 0, 336, 216)),
              patch.object(game, "grab", return_value=np.zeros((216, 336, 3), dtype=np.uint8)),
              patch.object(ocr, "read_lines", return_value=[text, text])):
            observed = {}
            self.assertTrue(game.controller_on_cooldown(game.SC, observed))
            self.assertFalse(observed)

    def run_reset(self, term, *, amounts=(False, True), stack=True, cooldown=False,
                  changes=(None, "WINDY"), descriptions=None):
        desc = "somewhat flimsy according to" if term == game.SC else "fully functional regardless of"
        with (
            patch.object(game, "select_controller", return_value=True),
            patch.object(game, "controller_amount_one", side_effect=amounts),
            patch.object(game, "single_controller_available", return_value=stack),
            patch.object(game, "inventory_shown", return_value=True),
            patch.object(game, "use_lit", return_value=True),
            patch.object(game, "selected_description", side_effect=descriptions or [desc, desc]),
            patch.object(game, "inventory_click", return_value=True) as click,
            patch.object(game, "await_biome_change", side_effect=changes),
            patch.object(game, "controller_on_cooldown", return_value=cooldown),
            patch.object(game, "held"),
            patch.object(game, "tap") as key,
            patch.object(points, "box", side_effect={"inventoryUseButton": (10, 10, 30, 30),
                                                   "inventoryUseAmount": (1, 1, 9, 9)}.get),
        ):
            used = game.press_use(0, term, Mock(), lambda: "NORMAL", lambda: False)
        key.assert_not_called()
        self.assertTrue(all(call.args[0] == (13, 17) for call in click.call_args_list))
        return used, click.call_count

    def test_single_controller_resets_old_quantity_then_uses_exactly_once(self):
        for term in (game.BR, game.SC):
            with self.subTest(term=term):
                self.assertEqual(self.run_reset(term), (True, 2))
                self.assertEqual(self.run_reset(term, changes=["WINDY"]), (True, 1))
                self.assertEqual(self.run_reset(term, cooldown=True), (False, 1))
                self.assertEqual(self.run_reset(term, stack=False), (False, 0))
                self.assertEqual(self.run_reset(term, amounts=[False, False, False]), (False, 1))
                self.assertEqual(self.run_reset(term, amounts=[False, False, True]), (True, 2))
                self.assertEqual(self.run_reset(term, changes=[None, None, None]), (False, 2))
                self.assertEqual(self.run_reset(term, amounts=[True, True], changes=[None, None]), (False, 1))

    def test_reset_does_not_authorize_another_item(self):
        self.assertEqual(self.run_reset(game.BR, descriptions=["fully functional regardless of",
                                                              "somewhat flimsy according to"]), (False, 1))

    def test_description_includes_end_of_biome_effect_at_1808x1018(self):
        boxes = {'inventoryUseAmount': (483, 532, 585, 562),
                 'inventoryUseButton': (592, 532, 694, 562)}
        with (patch.object(points, 'box', side_effect=boxes.get),
              patch.object(game, 'grab', return_value=np.zeros((112, 265, 3), np.uint8)) as grab,
              patch.object(ocr, 'read_lines', return_value=['Fully Functional', 'Regardless of'])):
            description = game.selected_description()
        grab.assert_called_once_with((457, 577, 722, 689))
        self.assertTrue(game.controller_description_matches(description, game.BR))
        self.assertFalse(game.controller_description_matches(description, game.SC))

    def test_use_is_not_clicked_again_when_no_biome_change_is_seen(self):
        say = Mock()
        with (
            patch.object(game, "select_controller", return_value=True),
            patch.object(game, "use_one", return_value=True),
            patch.object(game, "controller_amount_one", return_value=True),
            patch.object(game, "inventory_shown", return_value=True),
            patch.object(game, "use_lit", return_value=True),
            patch.object(game, "selected_description", return_value="somewhat flimsy according to"),
            patch.object(game, "inventory_click", return_value=True) as click,
            patch.object(game, "await_biome_change", return_value=None),
            patch.object(game, "controller_on_cooldown", return_value=True),
            patch.object(points, "box", return_value=(10, 10, 30, 30)),
        ):
            self.assertFalse(game.press_use(0, game.SC, say, lambda: "NORMAL", lambda: False))
        click.assert_called_once()
        say.assert_any_call('WARN item_use_cooldown term="strange controller"')

    def test_use_requires_verification_after_amount_edit(self):
        say = Mock()
        with (
            patch.object(game, "select_controller", return_value=True),
            patch.object(game, "use_one", return_value=True),
            patch.object(game, "controller_amount_one", return_value=False),
            patch.object(game, "inventory_shown", return_value=True),
            patch.object(game, "use_lit", return_value=True),
            patch.object(game, "selected_description", return_value="somewhat flimsy according to"),
            patch.object(game, "inventory_click") as click,
            patch.object(points, "box", return_value=(10, 10, 30, 30)),
        ):
            self.assertFalse(game.press_use(0, game.SC, say, lambda: "NORMAL", lambda: False))
        click.assert_not_called()

    def test_dim_amount_needs_a_verified_single_item_stack(self):
        dim_field = np.full((31, 108, 3), 35, dtype=np.uint8)
        for count, expected in (("x1", True), ("x11", False), ("x2", False), ("", False)):
            with (
                self.subTest(count=count),
                patch.object(points, "box", return_value=(0, 0, 103, 103)),
                patch.object(points, "grab", return_value=dim_field),
                patch.object(game, "grab", return_value=dim_field),
                patch.object(game, "find_item", return_value=(0, [game.SC])),
                patch.object(ocr, "read_word", side_effect=["1", count]),
            ):
                self.assertEqual(game.controller_amount_one(0, game.SC), expected)

    def test_quantity_ignores_shifted_corner_and_requires_one(self):
        # 1920x1052, amount box shifted by the cached inventory tab scale.
        field = np.zeros((32, 109, 3), dtype=np.uint8)
        field[25, 4:13] = 255
        field[25, 103:] = 255
        self.assertFalse(game.amount_one(field))
        field[5:19, 56:59] = 255
        self.assertFalse(game.amount_one(field))  # insertion caret
        field[5, 54:59] = 255
        self.assertTrue(game.amount_one(field))
        field[5:19, 47:50] = 255
        field[5, 45:50] = 255
        self.assertFalse(game.amount_one(field))  # 11

    def test_quantity_rejects_other_digits_and_multiple_items(self):
        import cv2
        for text in ("0", "2", "7", "10", "11", "21", "100", "999"):
            with self.subTest(text=text):
                field = np.zeros((32, 109, 3), dtype=np.uint8)
                size = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, .6, 2)[0]
                cv2.putText(field, text, ((109 - size[0]) // 2, 22),
                            cv2.FONT_HERSHEY_SIMPLEX, .6, (255,)*3, 2)
                self.assertFalse(game.amount_one(field))

    def test_small_antialiased_one(self):
        field = np.zeros((22, 77, 3), dtype=np.uint8)
        field[6:16, 37:39] = 230
        field[6, 36] = 140
        self.assertTrue(game.amount_one(field))
