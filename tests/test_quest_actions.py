"""Quest and offering tests use only synthetic OCR rows and fake input."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch, Mock
from threading import Event

import numpy as np

import app
import fishing
import game
import quest_actions as qa
import quest_routes as routes

WIND = qa.Task("resonance of wind", "Wind Essence", biome="WINDY")
LIME = qa.Task("delivery iv", "Potion of Bound", npc="Lime")


class QuestRecognition(TestCase):
    def test_quoted_resonance_objectives_still_require_their_own_bar(self):
        examples = (
            ("NULL", "Darkness", '- Offer "Null?" to the Grail of Resonance.'),
            ("SNOWY", "Frost", 'Offer "Icicle" to the Grail of Resonance'),
            ("HELL", "Flame", '-Offer"EternalFlame"totheGrailof Resonance'),
            ("SAND STORM", "Sand", 'Offer "Hour Glass" to the Grail of Resonance'),
            ("STARFALL", "Star", '- Offer "Piece of Star" to the Grail of Resonance'),
            ("CORRUPTION", "Corruption", 'Offer "Curruptaine" to the Grail of Resonance'),
        )
        for biome, name, line in examples:
            title = "Resonance of " + name
            expected = qa.Task(title.casefold(), qa.OFFERINGS[biome][1], biome=biome)
            for block in ([title, line], [title, *line.rsplit(" ", 1)]):
                with self.subTest(block=block):
                    self.assertFalse(qa.parse_tasks(block))
                    self.assertFalse(qa.parse_tasks([*block, "1/1"]))
                    self.assertEqual(qa.parse_tasks([*block, "0/1"]), {expected})
                    self.assertEqual(qa.parse_tasks([*block, "1/1"], completed=True), {expected})

    def test_font_variants_match_only_a_complete_corresponding_objective(self):
        for biome, suffix, name in (("NULL", "Oorkness", "Null?"), ("SNOWY", "Frost", "Icicle"),
                                    ("SAND STORM", "Sond", "HourGloss"), ("HELL", "Flome", "EternolFlome"),
                                    ("STARFALL", "Stor", "PieceofStor"), ("CORRUPTION", "Corruption", "Curruptoine")):
            title = "Resononceof" + suffix
            objective = [f'-Offer"{name}"totheGroilof', "Resononce"]
            real, item, *_ = qa.OFFERINGS[biome]
            task = qa.Task("resonance of " + real.casefold(), item, biome=biome)
            with self.subTest(biome=biome):
                self.assertEqual(qa.parse_tasks([title, *objective, "0/1"]), {task})
                self.assertFalse(qa.parse_tasks(["ResononceofWind", *objective, "0/1"]))
                self.assertFalse(qa.parse_tasks([title, *objective, "O/1"]))
                self.assertFalse(qa.parse_tasks([title, *objective, "0/1", "1/1"]))

    def test_ambiguous_bars_or_partial_quoted_items_fail_closed(self):
        title = "Resonance of Wind"
        line = '-Offer "Wind Essence" to the Grail of Resonance'
        for bad in (line.replace('"', '', 1), line.replace('Essence', 'Essence?'),
                    line.replace('Offer', 'Dffer'), line.replace('Offer', 'Offer x2'),
                    line + ' extra', line.replace('Wind', 'Win'), line.replace('Wind', 'Warp'),
                    line.replace('Wind', 'WindO'), line.replace('Wind Essence', 'Hour Glass')):
            with self.subTest(bad=bad):
                self.assertFalse(qa.parse_tasks([title, bad, "0/1"]))
        for progress in (["0/1", "1/1"], ["0/1", "0/1"], ["0/1", "1/2"], ["0/1", "1/10"]):
            self.assertFalse(qa.parse_tasks([title, line, *progress]))
            self.assertFalse(qa.parse_tasks([title, line, *progress], completed=True))

    def test_quoted_words_need_an_exact_read_of_their_own_crop(self):
        image = np.zeros((175, 300, 3), dtype=np.uint8)
        for i in range(7):
            image[72:86, 20 + i*40:48 + i*40] = 220
        image[78:81, 5:11] = 220
        box = [[2, 64], [300, 64], [300, 92], [2, 92]]
        frost = qa.Task("resonance of frost", "Icicle", biome="SNOWY")
        for line, word in (('-Offer"lcicle"totheGroilofResononce', '"Icicle"'),
                           ('-Dffer"Icicle"totheGroilofResononce', 'Offer')):
            for value, conf in ((word, .99), (word, .7), ('Icicle', .99), ('Unknown', .99)):
                rows = [(box, "ResononceofFrost", .99), (box, line, conf), (box, "0/1", .99)]
                with (self.subTest(line=line, word=value, conf=conf),
                      patch.object(qa.ocr, "read_regions", return_value=rows),
                      patch.object(qa.ocr, "read_word", return_value=value) as read):
                    tasks = qa.parse_tasks(qa._task_lines(image))
                    self.assertEqual(tasks, {frost} if conf > .85 and value == word else set())
                    if tasks:
                        read.assert_called_once()
                        self.assertLess(read.call_args.args[0].shape[1], 48)
        self.assertEqual(qa._isolated_word(image, np.full((4, 2), np.nan), 0), "")
        self.assertEqual(qa._isolated_word(image, box, 9), "")

    def test_question_mark_belongs_only_to_null(self):
        self.assertTrue(qa.prompt_matches(["x1 Null? required", "Offer"], "NULL"))
        self.assertTrue(qa.prompt_matches(["x1 NULL required", "Offer"], "NULL"))
        for label in ("x1 Null??", "x1 Null!?", "x2 Null?", "x1 Null? x1 Null?"):
            self.assertFalse(qa.prompt_matches([label + " required", "Offer"], "NULL"))
        self.assertFalse(qa.prompt_matches(["x1 Icicle? required", "Offer"], "Icicle"))
        with patch.object(qa, "read", return_value=["offered x1 null?"]), patch.object(game, "client_box"):
            self.assertEqual(qa._offer_receipt("NULL"), "item")
            self.assertNotEqual(qa._offer_receipt("Icicle"), "item")

    def test_corruption_spelling_requires_the_whole_item(self):
        item = qa.OFFERINGS["CORRUPTION"][1]
        for label in ("Curruptaine", "Corruptaine", "Corruptain", "Corruptaine II", "Corruption"):
            with (self.subTest(label=label), patch.object(qa, "read") as read, patch.object(game, "client_box")):
                expected = label in ("Curruptaine", "Corruptaine")
                self.assertEqual(qa.prompt_matches([f"x1 {label} required", "Offer"], item), expected)
                read.return_value = [f"offered x1 {label.lower()}"]
                self.assertEqual(qa._offer_receipt(item) == "item", expected)
                read.return_value = ["item required", f"you don't have {label.lower()}"]
                self.assertEqual(qa._offer_receipt(item) == "missing", expected)

    def test_inventory_rechecks_the_exact_found_variant_before_walking(self):
        for item, attempts, slot in (("NULL?", ["null"], 0),
                                     ("Curruptaine", ["curruptaine", "corruptaine"], 1)):
            with (self.subTest(item=item), patch.object(game, "open_by_click", return_value=True),
                  patch.object(game, "select_items", return_value=True),
                  patch.object(game, "search_item", side_effect=[None] * (len(attempts) - 1) + [0]) as search,
                  patch.object(game, "find_item", return_value=(slot, [])) as verify,
                  patch.object(game, "inventory_shown", return_value=True),
                  patch.object(game, "close_inventory", return_value=True) as close):
                self.assertEqual(qa._has_item(item, lambda: False, Mock()), slot == 0)
                self.assertEqual([call.args[0] for call in search.call_args_list], attempts)
                verify.assert_called_once_with(attempts[-1])
                close.assert_called_once()

    def test_frost_needs_exact_standalone_read_for_ambiguous_icicle(self):
        image = np.zeros((200, 320, 3), dtype=np.uint8)
        for i in range(7):
            image[72:86, 20 + i*40:48 + i*40] = 220
        box = [[10, 64], [300, 64], [300, 92], [10, 92]]
        frost = qa.Task("resonance of frost", "Icicle", biome="SNOWY")
        for value, certainty, expected in (("Icicle", .98, {frost}), ("lcicle", .98, set()),
                                           ("Icicle", .70, set()), ("Icicle x2", .99, set())):
            lines = [(box, "ResonanceofFrost", .99),
                     (box, "OfferlcicletotheGrailofResonance.", certainty), (box, "0/1", .99)]
            with (self.subTest(value=value, certainty=certainty),
                  patch.object(qa.ocr, "read_regions", return_value=lines),
                  patch.object(qa.ocr, "read_word", return_value=value) as word):
                self.assertEqual(qa.parse_tasks(qa._task_lines(image)), expected)
                if expected:
                    word.assert_called_once()
                    self.assertLess(word.call_args.args[0].shape[1], 48)
        self.assertFalse(qa.parse_tasks(["Resonance of Frost", "Offer lcicle to the Grail of Resonance.", "0/1"]))

    def test_resonance_ignores_only_spacing_within_title_and_objective(self):
        for biome, (suffix, item, _, _) in qa.OFFERINGS.items():
            if not suffix:
                continue
            title = f"Resonance of {suffix}"
            task = qa.Task(title.casefold(), item, biome=biome, number="3")
            rows = [title.replace(" ", "") + "#3", "Offerx1" + item.replace(" ", ""),
                    "totheGrailofResonance.", "0 / 1"]
            with self.subTest(biome=biome):
                self.assertEqual(qa.parse_tasks(rows), {task})
                self.assertFalse(qa.parse_tasks(rows, completed=True))
                rows[-1] = "1/1"
                self.assertFalse(qa.parse_tasks(rows))
                self.assertEqual(qa.parse_tasks(rows, completed=True), {task})

    def test_joined_resonance_still_requires_exact_item_count_and_progress(self):
        for line in ("OfferWindEssencetotheGrailofResonance.", "Offer Wind Essence to Grail of Resonance."):
            rows = ["ResonanceofWind", line, "0/1"]
            self.assertEqual(qa.parse_tasks(rows), {WIND})
            for bad in ("10/1", "00/1", "0/2", "0", "O/1", "pending", ""):
                self.assertFalse(qa.parse_tasks([*rows[:2], bad]))
        for line in ("Offerx2WindEssence", "OfferWindEssenceII", "Offer1xWindEssence",
                     "OfferEssence", "OfferIcicle", "GiveWindEssence"):
            self.assertFalse(qa.parse_tasks(["ResonanceofWind", line + "toGrailofResonance", "0/1"]))
        self.assertFalse(qa.parse_tasks(["ResonanceofFrost", "OfferlcicletotheGrailofResonance", "0/1"]))
        self.assertFalse(qa.parse_tasks(["ResonanceofWind", "OfferWindEssencetotheGrailofResonance",
                                         "ResonanceofSea", "0/1"]))

    def test_quest_line_batches_are_scoped_to_one_read_even_on_error(self):
        engine = Mock()
        engine.text_rec.rec_batch_num = 6
        sizes = []

        def recognize(*args, **kwargs):
            sizes.append(engine.text_rec.rec_batch_num)
            if len(sizes) == 2:
                raise RuntimeError("interrupted")
            return ([[[], "Quests", .99]], None)

        engine.side_effect = recognize
        frame = np.ones((185, 345, 3), dtype=np.uint8)
        with (patch.object(qa.ocr, "reader", return_value=engine),
              patch.object(game, "grab", return_value=frame)):
            self.assertEqual(qa._task_lines(frame), ["Quests"])
            self.assertEqual(engine.text_rec.rec_batch_num, 6)
            with self.assertRaises(RuntimeError):
                qa._task_lines(frame, separate_lines=True)
            self.assertEqual(engine.text_rec.rec_batch_num, 6)
            self.assertEqual(qa.read((0, 0, 345, 185)), ["quests"])
            self.assertEqual(sizes, [2, 1, 6])

    def test_delivery_dialogue_needs_one_exact_choice(self):
        image = np.zeros((40, 260, 3), np.uint8)
        polygon = [(4, 6), (244, 6), (244, 34), (4, 34)]
        row = (polygon, "Give Potion of Bound to Lime", .96)
        with (patch.object(qa.points, "box", return_value=(0, 100, 260, 140)),
              patch.object(qa, "read", return_value=["skip"]),
              patch.object(qa.game, "grab", return_value=image),
              patch.object(qa.ocr, "reader") as reader):
            reader.return_value.return_value = ([row], None)
            self.assertEqual(qa._choice(LIME), (124, 120))
            for unsafe in ([row, row], [(polygon, row[1], .75)], [(polygon, "Give Potion of Bound to Jake", .95)],
                           [(polygon, "Give x2 Potion of Bound", .99)], [(polygon, "Give Icicle to Lime", .99)]):
                reader.return_value.return_value = (unsafe, None)
                self.assertIsNone(qa._choice(LIME))

    def test_only_single_item_deliveries_with_matching_tier_and_npc(self):
        pairs = (("II", "Eternal Flame", "Stella"), ("IV", "Potion of Bound", "Lime"), ("V", "Warp Potion", "Jake"))
        for tier, item, npc in pairs:
            for level in ("I", "II", "III", "IV", "V"):
                for recipient in ("Stella", "Lime", "Jake", "Mari"):
                    card = [f"Delivery {level} #3", f"Give {item} to {recipient}.", "0/1"]
                    expected = {qa.Task("delivery " + tier.lower(), item, npc=npc, number="3")}
                    if (tier, npc) != (level, recipient):
                        expected = set()
                    with self.subTest(card=card):
                        self.assertEqual(qa.parse_tasks(card), expected)
                        self.assertEqual(qa.parse_tasks([*card[:-1], "1/1"], completed=True), expected)
        for title, objective in (
            ("Delivery I", "Give 10 Lucky Potions and 10 Speed Potions to Lime"),
            ("Delivery III", "Give Strange Potion I to Mari"),
            ("Delivery III", "Give Oblivion Potion to Stella"),
            ("Delivery I", "Give Heavenly Potion to Jake"),
            ("Delivery IV", "Give Icicle to Lime"),
        ):
            self.assertFalse(qa.parse_tasks([title, objective, "0/1"]))

    def test_known_heading_misreads_still_require_the_exact_objective(self):
        flame = ["Delivery Il #2", "Give Eternal Flame to Stella.", "0/1"]
        wind = ["Resononce of Wind", "Offer Wind Essence to the Grail of Resonance.", "0/1"]
        self.assertEqual(qa.parse_tasks(flame + wind), {qa.Task("delivery ii", "Eternal Flame", npc="Stella",
                                                              number="2"), WIND})
        self.assertFalse(qa.parse_tasks([flame[0], "Give Warp Potion to Jake.", "0/1"]))
        self.assertFalse(qa.parse_tasks([wind[0], "Offer Icicle to the Grail of Resonance.", "0/1"]))

    def test_an_invalid_delivery_never_enters_npc_dialogue(self):
        for bad in (replace(LIME, title="delivery i"), replace(LIME, item="Icicle"), replace(LIME, npc="Jake")):
            with self.subTest(task=bad), patch.object(qa, "wait") as wait, patch.object(game, "tap") as tap:
                self.assertFalse(qa._deliver(bad, lambda: False, object()))
                wait.assert_not_called()
                tap.assert_not_called()

    def test_compact_delivery_needs_its_own_single_counter(self):
        for text in ("GivePotionofBoundtoLime.", "Give x1 Potion of Bound to Lime",
                     "Give 1 Potion of Bound to Lime", '- Give "Potion of Bound" to Lime.'):
            with self.subTest(objective=text):
                card = ["DeliveryIV #18", text, "0/1"]
                self.assertEqual(qa.parse_tasks(card), {replace(LIME, number="18")})
                for other in ("1/1", "0 / 2", "5/5"):
                    self.assertFalse(qa.parse_tasks([*card, other]))
        for text in ("Givex10PotionofBoundtoLime.", "GivePotionofBoundtoLime!", 'Give "Potion of Bound to Lime'):
            self.assertFalse(qa.parse_tasks(["DeliveryIV", text, "0/1"]))

    def test_resonance_only_recognizes_the_correct_item_and_number(self):
        items = {"Wind": "Wind Essence", "Frost": "Icicle", "Sea": "Rainy Bottle", "Sand": "Hour Glass",
                 "Flame": "Eternal Flame", "Star": "Piece of Star", "Darkness": "NULL?", "Corruption": "Corruptaine"}
        for suffix, expected in items.items():
            for item in (*items.values(), "Feather Vial"):
                card = [f"Resonance of {suffix} #42", f'Offer "{item}" to the Grail of Resonance.', "0/1"]
                with self.subTest(card=card):
                    tasks = qa.parse_tasks(card)
                    self.assertEqual(len(tasks), int(item == expected))
                    if tasks:
                        task, = tasks
                        self.assertEqual(task.number, "42")
                        self.assertTrue(qa.prompt_matches([f"x1 {item} required", "Offer"], task.item))
                        self.assertFalse(qa.prompt_matches([f"x2 {item} required", "Offer"], task.item))
                        self.assertIn(task, qa.parse_tasks([*card[:-1], "1/1"], completed=True))
                        self.assertNotIn(task, qa.parse_tasks([card[0][:-1], card[1], "1/1"], completed=True))

    def test_scoped_delivery_and_offer(self):
        rows = ["Quests", "Delivery IV #3", "Give Potion of Bound", "to Lime.", "0 / 1",
                "Resonance of Wind", "Offer Wind Essence to the Grail of Resonance.", "0/1"]
        self.assertEqual(qa.parse_tasks(rows), {WIND, replace(LIME, number="3")})
        self.assertFalse(qa.parse_tasks(rows, completed=True))
        self.assertEqual(qa.parse_tasks(["Delivery IV", "Give Potion of Bound to Lime", "1/1"],
                                        completed=True), {LIME})

    def test_reject_incomplete_or_inconsistent(self):
        cases = [
            ["Delivery IV #", "Give Potion of Bound to Lime.", "0/1"],
            ["Delivery IV #1B", "Give Potion of Bound to Lime.", "0/1"],
            ["Delivery V", "Give Icicle to Mari.", "0/1"],
            ["Delivery VI", "Give Potion of Bound to Lime.", "0/1"],
            ["Delivery I", "Give 5 Icicle to Lime.", "0/1"],
            ["Delivery I", "Give something to Lime.", "0/1"],
            ["Delivery IV", "Give Potion of Bound to Lime.", "1/1"],
            ["Delivery IV", "Give Potion of Bound to Lime.", "0/2"],
            ["Delivery IV", "Give Potion of Bound to Lime.", "Delivery II", "0/1"],
            ["Resonance of Frost", "Offer Wind Essence to the Grail of Resonance.", "0/1"],
            ["Resonance of Wind", "Offer Wind Essence to the Grail of Resonance."],
        ]
        for rows in cases:
            with self.subTest(rows=rows):
                self.assertFalse(qa.parse_tasks(rows))

    def test_completion_must_belong_to_this_delivery_number(self):
        task, = qa.parse_tasks(["Delivery IV #3", "Give Potion of Bound to Lime", "0/1"])
        for title, matches in (("DeliveryIV#3", True), ("Delivery IV #18", False), ("Delivery IV", False)):
            done = qa.parse_tasks([title, "Give Potion of Bound to Lime", "1/1"], completed=True)
            with (self.subTest(title=title), patch.object(fishing, "nap", return_value=True),
                  patch.object(qa.points, "box", return_value=(0, 80, 200, 120)),
                  patch.object(qa, "read", return_value=[]), patch.object(qa, "_tasks", return_value=done) as scans):
                halt = lambda: False
                self.assertEqual(qa._confirmed(task, halt), matches)
                scans.assert_called_once_with(halt, completed=True, headers=qa.DELIVERY_HEADERS)

    def test_offer_requires_single_exact_item(self):
        self.assertTrue(qa.prompt_matches(["x1 Wind Essence required", "Offer"], "Wind Essence"))
        for label in ("x2 Wind Essence required Offer", "x1 Essence required Offer", "Offer",
                      "x1 Wind Essence required", "x1 Wind Essence required x1 Icicle required Offer"):
            self.assertFalse(qa.prompt_matches([label], "Wind Essence"))

    def test_incorrect_or_changed_prompt_never_spends(self):
        with (patch.object(qa.proximity, "keys", return_value=[(40, 35, 18)]),
              patch.object(qa.proximity, "labels_at", side_effect=[["x1 Icicle required", "Offer"],
                                                              ["x1 Icicle required", "Offer"],
                                                              ["x1 Wind Essence required", "Offer"]]),
              patch.object(qa, "read", return_value=[]), patch.object(game, "grab"),
              patch.object(game, "client_box"), patch.object(game, "tap") as tap):
            self.assertFalse(qa._offer("Icicle", lambda: False))
            tap.assert_not_called()

    def test_confirmed_prompt_spends_one(self):
        with (patch.object(qa.proximity, "keys", return_value=[(40, 35, 18)]) as keys,
              patch.object(qa.proximity, "labels_at", return_value=["x1 Icicle required", "Offer"]) as labels,
              patch.object(qa, "read", return_value=[]), patch.object(game, "grab"),
              patch.object(game, "client_box"), patch.object(game, "tap") as tap):
            self.assertTrue(qa._offer("Icicle", lambda: False))
            self.assertEqual(keys.call_args.args[1], "e")
            self.assertEqual(labels.call_args.args[1], (40, 35, 18))
            tap.assert_called_once_with("e")

    def test_stale_success_does_not_authorize_another_offering(self):
        with (patch.object(qa.proximity, "keys", return_value=[(40, 35, 18)]),
              patch.object(qa.proximity, "labels_at", return_value=["x1 Icicle required", "Offer"]),
              patch.object(qa, "read", return_value=["you offered icicle!"]),
              patch.object(game, "grab"), patch.object(game, "client_box"), patch.object(game, "tap") as tap):
            self.assertFalse(qa._offer("Icicle", lambda: False))
            tap.assert_not_called()


class QuestList(TestCase):
    def test_1600_by_900_keeps_all_three_checkbox_rows_and_their_full_counters(self):
        image = np.zeros((450, 560, 3), np.uint8)
        for top in (57, 194, 331):
            image[top:top+32, 511:543] = 220
            image[top+2:top+30, 513:541] = 0
            image[top+64:top+72, 275:285] = 255
        rows = qa._quest_rows(image)
        self.assertEqual(rows, [57, 194, 331])
        with (patch.object(qa, "_row_word", return_value="Resonance of Wind"),
              patch.object(qa, "_quest_progress", return_value="0/1") as progress,
              patch.object(qa, "_task_lines", return_value=["Resonance of Wind",
                           "Offer Wind Essence to the Grail of Resonance."])):
            pending, done = qa._card_tasks(image, [rows[0]], False)
        self.assertEqual((len(pending), len(done)), (1, 0))
        self.assertTrue(progress.call_args.args[0][70, 313:320].any())

    @staticmethod
    def panel(*tops):
        image = np.zeros((509, 633, 3), np.uint8)
        for y in tops:
            image[y:y+32, 583:615] = 220
            image[y+2:y+30, 585:613] = 0
        return image

    def test_partial_last_card_cannot_share_a_progress_bar(self):
        image = self.panel(63, 201, 339, 437)
        rows = qa._quest_rows(image)
        self.assertEqual(rows, [63, 201, 339, 437])
        with (patch.object(qa, "_row_word", return_value="Resonance of Wind") as title,
              patch.object(qa, "_quest_progress", return_value="0/1"),
              patch.object(qa, "_task_lines", side_effect=[
                  ["Resonance of Wind"], ["Offer Wind Essence to the Grail of Resonance"], []])):
            self.assertIsNone(qa._card_tasks(image, rows, False))
            title.assert_called_once()
        with patch.object(qa, "_row_word", return_value="Other") as title:
            self.assertEqual(qa._card_tasks(image, rows, False), (set(), set()))
            self.assertEqual(title.call_count, 3)

    def test_ambiguous_second_resonance_blocks_the_page_in_both_ocr_modes(self):
        first = ["Resonance of Wind #3", "Offer Wind Essence to the Grail of Resonance."]
        for second, count in ((first, "0/1"), (["Resonance of Wind #5", first[1]], ""),
                              (["Resonance of Wind #5", "Offer Wind ..."], "0/1"),
                              (["ResononceofWind#5", "Offer Wind ..."], "1/1"),
                              (["Resonance of Wind #?", first[1]], "1/1")):
            with (self.subTest(second=second, count=count, rows=True),
                  patch.object(game, "grab", return_value=self.panel(95, 231)),
                  patch.object(qa, "_row_word", side_effect=[first[0], second[0]] * 2),
                  patch.object(qa, "_quest_progress", side_effect=["0/1", count] * 2),
                  patch.object(qa, "_task_lines", side_effect=[first, second] * 2)):
                self.assertIsNone(qa._same_quest_page((0, 0, 633, 509), lambda: False))
            with (self.subTest(second=second, count=count, rows=False),
                  patch.object(game, "grab", return_value=self.panel()),
                  patch.object(qa, "_task_lines", return_value=[*first, "0/1", *second, count])):
                self.assertIsNone(qa._same_quest_page((0, 0, 633, 509), lambda: False))

    def test_resonance_alone_ignores_manual_deliveries_on_both_reads(self):
        wind = ["Resonance of Wind #3", "Offer Wind Essence to the Grail of Resonance."]
        for manual in (["Delivery III", "Give Strange Potion I to Mari."],
                       ["Delivery I", "Give 10 Lucky Potions and 10 Speed Potions to Lime."]):
            for completed, count in ((False, "0/1"), (True, "1/1")):
                for rows in (True, False):
                    with (self.subTest(quest=manual[0], rows=rows, count=count),
                          patch.object(game, "grab", return_value=self.panel(95, 231) if rows else self.panel()),
                          patch.object(qa, "_row_word", side_effect=[manual[0], wind[0]] * 2),
                          patch.object(qa, "_quest_progress", return_value=count),
                          patch.object(qa, "_task_lines", return_value=wind if rows else [*manual, "0/1", *wind, count])):
                        pair = qa._same_quest_page((0, 0, 633, 509), lambda: False, headers=qa.RESONANCE_HEADERS)
                        self.assertEqual(pair[1 + completed], {replace(WIND, number="3")})
                        self.assertFalse(pair[2 - completed])

    def test_unreadable_second_delivery_never_makes_the_first_unique(self):
        image = self.panel(95, 231)
        for count, objective in (("", "Give Eternal Flame to Stella."), ("0/1", "Give Eternal Flame to ...")):
            with (self.subTest(counter=count),
                  patch.object(game, "grab", return_value=image),
                  patch.object(qa, "_row_word", side_effect=["DeliveryIV", "DeliveryII"]),
                  patch.object(qa, "_quest_progress", side_effect=["0/1", count]),
                  patch.object(qa, "_task_lines", side_effect=[
                      ["DeliveryIV", "Give Potion of Bound to Lime."], ["DeliveryII", objective]])):
                self.assertIsNone(qa._same_quest_page((0, 0, 633, 509), lambda: False))

    def test_repeated_delivery_or_mismatched_number_cannot_authorize_a_visit(self):
        image = self.panel(95, 231)
        for header in ("DeliveryIV#3", "DeliveryIV#8", "DeliveryIV"):
            with (self.subTest(header=header), patch.object(qa, "_row_word", side_effect=["DeliveryIV#3", header]),
                  patch.object(qa, "_quest_progress", return_value="0/1"),
                  patch.object(qa, "_task_lines", return_value=["Delivery IV #3", "Give Potion of Bound to Lime."])):
                self.assertIsNone(qa._card_tasks(image, [95, 231], False))

    def test_resonance_card_title_must_match_the_read_objective_and_number(self):
        image = self.panel(95)
        for header in ("ResonanceofWind#8", "ResonanceofWind", "ResonanceofSea#3"):
            with (self.subTest(header=header), patch.object(qa, "_row_word", return_value=header),
                  patch.object(qa, "_quest_progress", return_value="0/1"),
                  patch.object(qa, "_task_lines", return_value=["Resonance of Wind #3",
                                                               "Offer Wind Essence to the Grail of Resonance."])):
                self.assertIsNone(qa._card_tasks(image, [95], False))

    def test_plain_ocr_does_not_merge_identical_or_unreadable_delivery_rows(self):
        first = ["Delivery IV", "Give Potion of Bound to Lime.", "0/1"]
        for other in (first, ["Delivery IV #?", "Give Potion of Bound to Lime.", "0/1"]):
            with (patch.object(game, "grab", return_value=self.panel()),
                  patch.object(qa, "_task_lines", return_value=first + other)):
                self.assertIsNone(qa._same_quest_page((0, 0, 633, 509), lambda: False))

    def test_checkbox_and_explicit_counter_must_agree(self):
        row = np.zeros((77, 633, 3), np.uint8)
        for checked in (False, True):
            row[10:20, 591:604] = 230 if checked else 0
            wanted = "1/1" if checked else "0/1"
            for counter in ("0/1", "1/1", "O/1", "0/2", "7/7", "0/10", ""):
                with self.subTest(checked=checked, counter=counter), \
                     patch.object(qa.ocr, "read_word", return_value=counter):
                    self.assertEqual(qa._quest_progress(row, checked), wanted if counter == wanted else "")

    def test_page_allows_only_a_single_pixel_shift_of_the_entire_list(self):
        top = self.panel(64, 202, 340, 438)
        for positions, same in [((63, 201, 339, 437), True), ((65, 203, 341, 439), True),
                                ((62, 200, 338, 436), False), ((64, 201, 339, 437), False),
                                ((63, 201, 339), False)]:
            with (self.subTest(positions=positions),
                  patch.object(game, "grab", side_effect=[top, self.panel(*positions)]),
                  patch.object(qa, "_card_tasks", return_value=({WIND}, set()))):
                pair = qa._same_quest_page((0, 0, 633, 509), lambda: False)
                self.assertEqual(pair, (list(positions), {WIND}, set()) if same else None)

    def test_page_animation_cannot_mask_a_changed_card_or_completion(self):
        for changed in [({LIME}, set()), (set(), {WIND}), ({WIND}, {WIND})]:
            with (self.subTest(changed=changed),
                  patch.object(game, "grab", side_effect=[self.panel(64, 202), self.panel(63, 201)]),
                  patch.object(qa, "_card_tasks", side_effect=[({WIND}, set()), changed])):
                self.assertIsNone(qa._same_quest_page((0, 0, 633, 509), lambda: False))

    def test_scroll_reads_hidden_card_twice_and_returns_to_top(self):
        from linux_desktop import Window
        window = Window("game", -1808, 21, 1808, 1018)
        top = self.panel(63, 201, 339, 437)
        bottom = self.panel(68, 206, 304, 402)
        area = (-1085, 275, -452, 784)
        for lower, expected in ((({WIND}, set()), ({WIND}, set())),
                                ((set(), {WIND}), None), (({LIME}, set()), None)):
            reads = [(set(), set())] * 2 + [({WIND}, set()), lower]
            with (self.subTest(lower=lower),
                  patch.object(game, "grab", side_effect=[top, top, bottom, bottom]),
                  patch.object(qa, "_card_tasks", side_effect=reads) as cards,
                  patch.object(game.desktop, "foreground", return_value=window),
                  patch.object(game, "unobstructed", return_value=True),
                  patch.object(game, "move_to") as move,
                  patch.object(game.desktop, "scroll") as wheel,
                  patch.object(fishing, "wait_seconds", return_value=True)):
                result = qa._visible_tasks(window, area, lambda: False, lambda: True)
                self.assertEqual(result, expected)
                self.assertEqual([c.args[2] for c in cards.call_args_list], [False, True, False, True])
                self.assertEqual([c.args[0] for c in wheel.call_args_list], [-5, 5])
                self.assertTrue(window.contains(*move.call_args.args))

    def test_halt_during_scroll_never_sends_another_input(self):
        from linux_desktop import Window
        window = Window("game", 0, 0, 1808, 1018)
        stop = Event()
        with (patch.object(qa, "_same_quest_page", return_value=([63, 201, 339], {LIME}, set())),
              patch.object(game, "unobstructed", return_value=True),
              patch.object(game, "move_to"), patch.object(game.desktop, "scroll") as wheel,
              patch.object(fishing, "wait_seconds", side_effect=lambda *a: stop.set())):
            self.assertIsNone(qa._visible_tasks(window, (0, 0, 633, 509), stop.is_set, lambda: True))
            wheel.assert_called_once_with(-5)


class Visits(TestCase):
    _tasks: Mock
    _has_item: Mock
    _approach: Mock
    _offer: Mock
    _deliver: Mock
    _confirmed: Mock

    def setUp(self):
        self.now = "NORMAL"
        self.report = Mock()
        self.halt = lambda: False
        for method in ("_tasks", "_has_item", "_approach", "_offer", "_deliver", "_confirmed"):
            setattr(self, method, self.enterContext(patch.object(qa, method, return_value=True)))
        self._tasks.return_value = set()
        self.enterContext(patch.object(game, "take_foreground", return_value=object()))

    def make(self, **settings):
        return qa.make_visits(settings, lambda: self.now, True)[0]

    def test_null_cannot_start_a_long_respawn_route_but_can_arrive_during_a_walk(self):
        for vip in (True, False):
            with self.subTest(vip=vip):
                self.now = "NULL"
                visit = qa.QuestActions(dict(auto_chalice=True, chalice_biomes="NULL,WINDY",
                                             grail_check_inventory=True), lambda: self.now, vip)
                self.assertTrue(visit.due())
                self.assertIs(visit.visit(self.halt, self.report), False)
                self.assertFalse(visit.due())
                self._approach.assert_not_called()
                self._has_item.assert_not_called()

        self.now = "WINDY"
        def arrive(*args, **kw):
            self.now = "NULL"
            return True

        self._approach.side_effect = arrive
        visit.visit(self.halt, self.report)
        self.assertEqual(self._offer.call_args.args[0], "NULL")
        self.assertEqual(visit.boosts, {"NULL"})

    def test_disabled_default_and_bad_settings(self):
        self.assertEqual(qa.make_visits({}, None, True), [])
        for bad in ("", "SNOWY,", "UNKNOWN", "NORMAL", "SNOWY,BOGUS", None):
            with self.assertRaises(ValueError):
                self.make(auto_chalice=True, chalice_biomes=bad)
        with self.assertRaises(ValueError):
            qa.validate({"auto_delivery": 1})
        with self.assertRaises(ValueError):
            qa.validate({"grail_check_inventory": "false"})
        with self.assertRaises(ValueError):
            qa.validate({"grail_vip_checks": "false"})
        self.assertEqual(qa.make_visits({"grail_vip_checks": True}, None, True), [])
        self.assertEqual(qa.make_visits({"grail_check_inventory": True}, None, True), [])

    def test_inventory_check_is_optional_for_both_offerings(self):
        self.now = "WINDY"
        self._tasks.return_value = {WIND}
        self._has_item.return_value = False
        for action in ({"auto_resonance": True}, {"auto_chalice": True, "chalice_biomes": "WINDY"}):
            for enabled in (False, True):
                with self.subTest(action=action, enabled=enabled):
                    self._has_item.reset_mock()
                    self._approach.reset_mock()
                    self._offer.reset_mock()
                    visit = self.make(**action, grail_check_inventory=enabled)
                    visit.visit(self.halt, self.report)
                    self.assertEqual(self._has_item.call_count, int(enabled))
                    self.assertEqual(self._approach.call_count, int(not enabled))
                    self.assertEqual(self._offer.call_count, int(not enabled))
                    self.assertFalse(visit.due())

    def test_delivery_cap_and_check(self):
        visit = self.make(auto_delivery=True)
        self._tasks.return_value = {LIME, WIND}
        visit.visit(self.halt, self.report)
        self.assertFalse(visit.due())
        self._deliver.assert_called_once()
        self._offer.assert_not_called()
        self._confirmed.assert_called_once_with(LIME, self.halt)

    def test_numbered_delivery_cannot_be_replaced_or_merged(self):
        first = ["Delivery IV #3", "Give Potion of Bound to Lime.", "0/1"]
        other = ["Delivery IV #18", "Give Potion of Bound to Lime.", "0/1"]
        for start, finish in ((first, other), (first, first + other), (first + other, first)):
            with self.subTest(start=start, finish=finish):
                self._tasks.side_effect = [qa.parse_tasks(start), qa.parse_tasks(finish)]
                self.make(auto_delivery=True).visit(self.halt, self.report)
                self._deliver.assert_not_called()
                self._confirmed.assert_not_called()

    def test_empty_scan_can_be_refreshed_after_board_acceptance_only_until_attempt(self):
        visit = self.make(auto_delivery=True)
        self._tasks.side_effect = [set(), {LIME}, {LIME}]
        self.assertFalse(visit.visit(self.halt, self.report))
        self.assertFalse(visit.due())
        visit.delivery_accepted()
        self.assertTrue(visit.due())
        visit.visit(self.halt, self.report)
        self._deliver.assert_called_once()
        visit.delivery_accepted()
        self.assertFalse(visit.due())

    def test_unconfirmed_handover_cannot_be_replayed_after_board_acceptance(self):
        visit = self.make(auto_delivery=True)
        self._tasks.return_value = {LIME}
        self._confirmed.return_value = False
        with self.assertRaises(game.DialogError):
            visit.visit(self.halt, self.report)
        visit.delivery_accepted()
        self.assertFalse(visit.due())
        self._deliver.assert_called_once()

    def test_no_inventory_no_walk(self):
        visit = self.make(auto_delivery=True)
        self._tasks.return_value = {LIME}
        self._has_item.return_value = False
        visit.visit(self.halt, self.report)
        self._has_item.assert_called_once_with(LIME.item, self.halt, self.report)
        self._approach.assert_not_called()
        self._deliver.assert_not_called()
        self.assertFalse(visit.due())

    def test_missing_offering_does_not_send_the_fisher_back_to_spawn(self):
        self.now = "SNOWY"
        for item, moved in ((False, False), (True, True)):
            stop = Event()
            settings = {"auto_chalice": True, "chalice_biomes": "SNOWY", "grail_check_inventory": True}
            visit = qa.QuestActions(settings, lambda: self.now, False)
            self._has_item.return_value = item
            self._approach.return_value = False
            fisher = fishing.Fisher(say=self.report)
            fisher.at_spot, fisher.pause, fisher.sell_pending = True, True, False
            fisher.caught, fisher.since_sell = 10, 4
            with (self.subTest(item=item), patch.object(game.desktop, "foreground", return_value=object()),
                  patch.object(game, "handle_daily_rewards", return_value=True),
                  patch.object(fisher, "prepare_spawn", return_value=True) as respawn,
                  patch.object(fisher, "step", side_effect=lambda *a, **kw: stop.set() or True)):
                app.run_game_actions(stop, Mock(current=self.now), self.report, None, fisher, {}, 0,
                                     stop.is_set, visits=[visit])
                self.assertEqual(respawn.called, moved)
                self.assertFalse(fisher.pause)
                self.assertEqual((fisher.caught, fisher.since_sell), (10, 4))

    def test_cancelled_quest_does_not_spend(self):
        visit = self.make(auto_delivery=True)
        self._tasks.side_effect = [{LIME}, set()]
        visit.visit(self.halt, self.report)
        self._deliver.assert_not_called()

    def test_new_second_delivery_at_destination_blocks_the_first(self):
        visit = self.make(auto_delivery=True)
        other = qa.Task("delivery v", "Warp Potion", npc="Jake")
        self._tasks.side_effect = [{LIME}, {LIME, other}]
        visit.visit(self.halt, self.report)
        self._deliver.assert_not_called()
        self.assertFalse(visit.due())

    def test_wait_for_correct_biome_and_deduplicate_chalice(self):
        visit = self.make(auto_resonance=True, auto_chalice=True, chalice_biomes="WINDY")
        self._tasks.return_value = {WIND, LIME}
        visit.visit(self.halt, self.report)
        self.assertFalse(visit.due())
        self._approach.assert_not_called()
        self.now = "[Event] Windy"
        self.assertTrue(visit.due())
        visit.visit(self.halt, self.report)
        visit.visit(self.halt, self.report)
        self._offer.assert_called_once()
        self.assertFalse(visit.due())
        self.assertEqual(visit.boosts, {"WINDY"})

    def test_biome_change_during_walk_does_not_consume_original_selection(self):
        self.now = "WINDY"
        visit = qa.QuestActions(dict(auto_chalice=True, chalice_biomes="WINDY"), lambda: self.now, False)
        def changed(route, halt, report, *, grail_vip, grail_vip_checks, stella_vip, ui_halt, arrival_biome):
            self.assertIs(grail_vip_checks, False)
            self.assertIs(grail_vip, False)
            self.assertIsNone(stella_vip)
            self.now = "SNOWY"
            self.assertFalse(halt())
            self.assertFalse(ui_halt())
            self.assertEqual(arrival_biome(report), "SNOWY")
            return True
        self._approach.side_effect = changed
        visit.visit(self.halt, self.report)
        self._offer.assert_not_called()
        self.now = "WINDY"
        self.assertTrue(visit.due())

    def test_new_target_after_walk_rechecks_only_new_inventory_if_enabled(self):
        for enabled in (False, True):
            with self.subTest(check=enabled):
                self.now = "WINDY"
                visit = self.make(auto_chalice=True, chalice_biomes="WINDY, SNOWY",
                                  grail_check_inventory=enabled)
                self._has_item.reset_mock()
                self._offer.reset_mock()
                self._approach.side_effect = lambda *a, **k: setattr(self, "now", "[Event] Snowy") or True
                visit.visit(self.halt, self.report)
                self.assertEqual([c.args[0] for c in self._has_item.call_args_list],
                                 ["Wind Essence", "Icicle"] if enabled else [])
                self._offer.assert_called_once()
                self.assertEqual(self._offer.call_args.args[0], "Icicle")
                self.assertEqual(visit.boosts, {"SNOWY"})
                self.assertFalse(visit.due())
                self.now = "WINDY"
                self.assertTrue(visit.due())

    def test_unavailable_biomes_finish_the_walk_and_never_tap_e(self):
        for name in ("NORMAL", "AURORA", "GLITCHED", "DREAMSPACE", "CYBERSPACE", "LOST FOREST",
                     "THE RADIANT FOREST", "RADIANT FOREST", "[Event] Aurora", "", None, "UNKNOWN"):
            with self.subTest(name=name):
                self.now = "WINDY"
                visit = self.make(auto_resonance=True, auto_chalice=True,
                                  chalice_biomes=", ".join(qa.OFFERINGS))
                self._tasks.return_value = {WIND}

                def changed(route, halt, *args, **kwargs):
                    self.now = name
                    self.assertFalse(halt())
                    return True

                self._approach.side_effect = changed
                visit.visit(self.halt, self.report)
                self._offer.assert_not_called()
                self.assertFalse(visit.due())
                self.assertFalse(visit.boosts)
                self.now = "WINDY"
                self.assertTrue(visit.due())

    def test_resonance_only_scan_and_arrival_request_no_deliveries(self):
        self.now = "WINDY"
        self._tasks.return_value = {WIND}
        self.make(auto_resonance=True).visit(self.halt, self.report)
        self.assertEqual([call.kwargs["headers"] for call in self._tasks.call_args_list],
                         [qa.RESONANCE_HEADERS, qa.RESONANCE_HEADERS])
        self._offer.assert_called_once()

    def test_numbered_resonance_cannot_be_replaced_or_merged(self):
        self.now = "WINDY"
        first, other = replace(WIND, number="3"), replace(WIND, number="18")
        for start, finish in (({first}, {other}), ({first}, {first, other}), ({first, other}, {other})):
            with self.subTest(start=start, finish=finish):
                self._tasks.side_effect = [start, finish]
                self.make(auto_resonance=True).visit(self.halt, self.report)
                self._offer.assert_not_called()
                self._confirmed.assert_not_called()

    def test_arrival_uses_current_active_quest_without_losing_the_original(self):
        self.now = "WINDY"
        frost = qa.Task("resonance of frost", "Icicle", biome="SNOWY")
        self._tasks.side_effect = [{WIND, frost}, {WIND, frost}]
        self._approach.side_effect = lambda *a, **k: setattr(self, "now", "SNOWY") or True
        visit = self.make(auto_resonance=True)
        visit.visit(self.halt, self.report)
        self.assertEqual(self._offer.call_args.args[0], frost.item)
        self.assertEqual(self._confirmed.call_args.args[0], frost)
        self.assertEqual(visit.boosts, {"SNOWY"})
        self.assertEqual(visit.pending, {"WINDY": WIND})

    def test_new_biome_does_not_renumber_the_departure_quest(self):
        self.now = "WINDY"
        wind = replace(WIND, number="3")
        frost = qa.Task("resonance of frost", "Icicle", biome="SNOWY", number="4")
        self._tasks.side_effect = [{wind}, {replace(wind, number="5"), frost}]
        self._approach.side_effect = lambda *a, **k: setattr(self, "now", "SNOWY") or True
        visit = self.make(auto_resonance=True)
        visit.visit(self.halt, self.report)
        self.assertEqual(self._confirmed.call_args.args[0], frost)
        self.assertEqual(visit.pending, {"WINDY": wind})

    def test_quest_only_never_offers_for_a_different_unassigned_biome(self):
        self.now = "WINDY"
        self._tasks.return_value = {WIND}
        self._approach.side_effect = lambda *a, **k: setattr(self, "now", "SNOWY") or True
        visit = self.make(auto_resonance=True)
        visit.visit(self.halt, self.report)
        self._offer.assert_not_called()
        self.assertEqual(visit.pending, {"WINDY": WIND})
        self.assertFalse(visit.due())

    def test_shared_effect_extends_for_three_different_biomes_then_all_unlock(self):
        self.now = "WINDY"
        visit = self.make(auto_resonance=True, auto_chalice=True, chalice_biomes="WINDY, SNOWY, RAINY")
        self._tasks.return_value = {WIND}
        with patch("time.monotonic", return_value=100.) as clock:
            visit.visit(self.halt, self.report)
            self._tasks.return_value = set()
            clock.return_value += 50 * 60
            self.now = "SNOWY"
            visit.visit(self.halt, self.report)
            clock.return_value += 50 * 60
            self.assertEqual(visit.boosts, {"WINDY", "SNOWY"})
            self.now = "RAINY"
            visit.visit(self.halt, self.report)
            clock.return_value += 3599.99
            for name in ("SNOWY", "WINDY", "RAINY"):
                self.now = name
                self.assertFalse(visit.due())
                visit.visit(self.halt, self.report)
            self.assertEqual(self._offer.call_count, 3)
            self.assertEqual(visit.boosts, {"WINDY", "SNOWY", "RAINY"})
            clock.return_value = 9700.
            self.assertFalse(visit.boosts)
            self.assertTrue(visit.due())
            visit.visit(self.halt, self.report)
            self.assertEqual(visit.boosts, {"RAINY"})
            self.assertEqual(self._offer.call_count, 4)

    def test_claimed_quest_must_not_renew_a_confirmed_effect_twice(self):
        self.now = "WINDY"
        self._tasks.return_value = {WIND}
        visit = self.make(auto_resonance=True, auto_chalice=True, chalice_biomes="WINDY, SNOWY")
        with patch("time.monotonic", return_value=100.) as clock:
            visit.visit(self.halt, self.report)
            self.assertEqual(visit.grail.quests, {"WINDY"})
            clock.return_value += 3500
            visit.rescan()
            visit.visit(self.halt, self.report)
            self.assertFalse(visit.due())
            self._offer.assert_called_once()
            self.assertEqual(visit.grail.until, 3700.)
            self.now = "SNOWY"
            self._confirmed.side_effect = qa._MissingOffering()
            visit.visit(self.halt, self.report)
            self.assertFalse(visit.due())
            self.assertEqual(visit.grail.until, 3700.)
            self.assertEqual(visit.boosts, {"WINDY"})
            clock.return_value = 3700.
            self.now = "WINDY"
            self.assertTrue(visit.due())
            self.assertFalse(visit.boosts)

    def test_arrival_in_a_boosted_biome_does_not_lock_it_past_expiry(self):
        visit = self.make(auto_chalice=True, chalice_biomes="WINDY, SNOWY")
        with patch("time.monotonic", return_value=100.) as clock:
            self.now = "WINDY"
            visit.visit(self.halt, self.report)
            self.now = "SNOWY"
            clock.return_value += 3300
            self._approach.side_effect = lambda *a, **k: setattr(self, "now", "WINDY") or True
            visit.visit(self.halt, self.report)
            self._offer.assert_called_once()
            self.assertFalse(visit.due())
            clock.return_value = 3700.
            self.assertTrue(visit.due())
            visit.visit(self.halt, self.report)
            self.assertEqual(self._offer.call_count, 2)

    def test_missing_replacement_after_successful_inventory_precheck_skips_input(self):
        self.now = "WINDY"
        visit = self.make(auto_chalice=True, chalice_biomes="WINDY, SNOWY", grail_check_inventory=True)
        self._has_item.side_effect = [True, False]
        self._approach.side_effect = lambda *a, **k: setattr(self, "now", "SNOWY") or True
        visit.visit(self.halt, self.report)
        self._offer.assert_not_called()
        self.assertFalse(visit.boosts)
        self.assertFalse(visit.due())

    def test_stop_after_the_walk_disables_retargeting(self):
        self.now = "WINDY"
        stop = Event()
        visit = self.make(auto_chalice=True, chalice_biomes="WINDY, SNOWY")
        self._approach.side_effect = lambda *a, **k: stop.set() or True
        visit.visit(stop.is_set, self.report)
        self._offer.assert_not_called()

    def test_weather_changes_while_verifying_e_and_later_during_the_receipt(self):
        self.now = "WINDY"
        visit = self.make(auto_chalice=True, chalice_biomes="WINDY, SNOWY, RAINY")

        def verify(item, halt, *, overhead):
            self.assertFalse(halt())
            if item == "Wind Essence":
                self.now = "SNOWY"
                self.assertTrue(halt())
                return False
            self.assertEqual(item, "Icicle")
            return True

        self._offer.side_effect = verify
        self._confirmed.side_effect = lambda *a, **kw: setattr(self, "now", "RAINY") or True
        visit.visit(self.halt, self.report)
        self._approach.assert_called_once()
        self.assertEqual(visit.boosts, {"SNOWY"})
        self.assertTrue(visit.due())

    def test_buff_toast_without_one_of_one_does_not_claim_quest_completion(self):
        self.now = "WINDY"
        visit = self.make(auto_resonance=True)
        self._tasks.return_value = {WIND}

        def receipt(task, halt, *, on_offered):
            on_offered()
            return False

        self._confirmed.side_effect = receipt
        visit.visit(self.halt, self.report)
        self.assertEqual(visit.boosts, {"WINDY"})
        self.assertFalse(visit.grail.quests)
        self.assertEqual(visit.pending, {"WINDY": WIND})
        self.assertFalse(visit.due())
        self.assertIn("1/1", self.report.call_args.args[0])

    def test_changed_quest_at_arrival_does_not_fall_back_to_chalice(self):
        self.now = "WINDY"
        visit = self.make(auto_resonance=True, auto_chalice=True, chalice_biomes="WINDY")
        self._tasks.side_effect = [{WIND}, set()]
        visit.visit(self.halt, self.report)
        self._offer.assert_not_called()
        self.assertFalse(visit.boosts)
        self.assertFalse(visit.due())

    def test_resonance_and_chalice_use_the_recording_for_the_selected_speed(self):
        self._tasks.return_value = {WIND}
        for vip in (False, True):
            for settings in ({"auto_chalice": True, "chalice_biomes": "WINDY"}, {"auto_resonance": True}):
                with self.subTest(vip=vip, settings=settings):
                    self._approach.reset_mock()
                    self._offer.reset_mock()
                    visit = qa.make_visits(dict(settings, grail_vip_checks=True), lambda: "WINDY", vip)[0]
                    visit.visit(self.halt, self.report)
                    self._has_item.assert_not_called()
                    self._approach.assert_called_once()
                    self.assertEqual(self._approach.call_args.args[0], routes.grail_route(vip))
                    self.assertIs(self._approach.call_args.kwargs["grail_vip"], vip)
                    self.assertIs(self._approach.call_args.kwargs["grail_vip_checks"], True)
                    self._offer.assert_called_once()
                    self.assertTrue(self._offer.call_args.kwargs["overhead"])

    def test_uncertain_result_cannot_repeat(self):
        self.now = "SNOWY"
        visit = self.make(auto_chalice=True, chalice_biomes="SNOWY")
        self._confirmed.return_value = False
        with self.assertRaises(game.DialogError):
            visit.visit(self.halt, self.report)
        visit.visit(self.halt, self.report)
        self._offer.assert_called_once()
        self.assertFalse(visit.due())
        self.assertFalse(visit.boosts)

    def test_stop_aborts_before_checks(self):
        visit = self.make(auto_delivery=True)
        visit.visit(lambda: True, self.report)
        self._tasks.assert_not_called()
        self._approach.assert_not_called()

    def test_routes_always_release_movement_keys(self):
        for vip in (False, True):
            for route in [routes.grail_route(vip), *(routes.npc_route(npc, vip)
                          for npc in ("Stella", "Lime", "Jake"))]:
                last = -1
                held = set()
                for at, action, key in route:
                    self.assertGreaterEqual(at, last)
                    self.assertIn(key, (" ", "w", "a", "s", "d", "left"))
                    last = at
                    if action == "down":
                        self.assertNotIn(key, held)
                        held.add(key)
                    else:
                        held.remove(key)
                self.assertFalse(held)
