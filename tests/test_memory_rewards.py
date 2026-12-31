from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import memory_match as mm
import memory_rewards as rewards


def face(title, amount=1):
    card = mm.Face(np.zeros((64, 64, 3), np.uint8), np.zeros(3), amount)
    card.reward = title
    return card


class RewardTests(TestCase):
    def test_dim_reward_cards_use_the_neutral_quantity_ink_for_color(self):
        samples = (
            ("Speed Potion", [142,160,181,171,207,243,170,207,243,111,120,128]),
            ("Haste Potion II", [148,167,176,185,216,231,185,216,231,111,120,128]),
            ("Lucky Potion", [147,182,118,181,242,151,181,242,150,110,120,128]),
        )
        raw = np.zeros((88, 82, 3), np.uint8)
        raw[20:53, 20:60] = (142, 160, 181)
        raw[75:82, 36:38] = (242, 242, 242)
        for expected, features in samples:
            with self.subTest(expected=expected), patch.object(mm, "quantity", return_value=1), \
                    patch.object(rewards, "features", return_value=np.array(features, np.float32)):
                card = mm.Face.read(raw)
                self.assertEqual(card.reward, expected)
                np.testing.assert_array_equal(card.look, mm.small(raw))

    def test_single_highlight_or_colored_quantity_is_not_a_white_reference(self):
        raw = np.zeros((88, 82, 3), np.uint8)
        raw[75:82, 36:38] = (242, 242, 249)
        raw[80, 65] = 241
        self.assertEqual(mm._white_level(raw), 255)
        raw[75:82, 36:38] = 133
        self.assertEqual(mm._white_level(raw), 255)

    def test_all_current_names_and_signatures_are_distinct(self):
        self.assertEqual(len(rewards.NAMES), 25)
        self.assertTrue(rewards.RETIRED_REWARDS.isdisjoint(rewards.NAMES))
        for name, signature in rewards.REWARDS.items():
            with self.subTest(name=name), patch.object(rewards, "features", return_value=np.array(signature)):
                self.assertEqual(rewards.identify(None), name)

    def test_blank_unseen_or_ambiguous_never_skipped(self):
        for color in (0, 100, 255):
            image = np.full((64, 64, 3), color, np.uint8)
            self.assertIsNone(rewards.identify(image))
        image[10:47, 21:46] = (5, 245, 220)
        self.assertIsNone(rewards.identify(image))
        with patch.object(rewards, "PATTERNS", np.array([np.zeros(12), np.ones(12)])), \
                patch.object(rewards, "features", return_value=np.full(12, .5)):
            self.assertIsNone(rewards.identify(image))

    def test_opt_in_and_cache(self):
        memory = mm.Memory()
        memory.faces = {n: mm.Face(np.zeros((64, 64, 3), np.uint8), np.zeros(3), 1) for n in range(2)}
        with patch.object(rewards, "identify", return_value="Coins") as identify:
            self.assertEqual(memory.choose(), 0)
            identify.assert_not_called()
            memory.skip = {"Coins"}
            self.assertEqual(memory.choose(), 2)
            self.assertEqual(memory.choose(0), 2)
            self.assertEqual(identify.call_count, 2)

    def test_neither_side_of_a_known_pair_may_be_skipped(self):
        for pair in ((None, "Coins"), ("Coins", None), ("Coins", "Coins")):
            with self.subTest(pair=pair):
                memory = mm.Memory(skip=["Coins"])
                memory.faces = {0: face(pair[0], 99), 1: face(pair[1], 99), 2: face("Lucky Potion"), 3: face(None)}
                self.assertEqual(memory.choose(), 2)
                self.assertEqual(memory.choose(0), 4)
                self.assertEqual(memory.choose(1), 4)
                self.assertEqual(memory.choose(2), 3)

    def test_all_skipped_still_plays_every_turn_and_counts_lucky_matches(self):
        memory = mm.Memory(skip=["Coins"])
        for n in range(10):
            first = memory.choose()
            self.assertEqual(first, 2 * n)
            memory.faces[first] = face("Coins")
            second = memory.choose(first)
            self.assertEqual(second, first + 1)
            memory.faces[second] = face("Coins")
            memory.record(first, second, n == 4)
        self.assertEqual(memory.done, {8, 9})


class RewardSettings(TestCase):
    def test_exclusions_normalize_names_and_reject_mistakes(self):
        self.assertEqual(rewards.parse(""), frozenset())
        self.assertEqual(rewards.parse("Coins, Haste Potion II, Coins"), {"Coins", "Haste Potion II"})
        for value in (False, None, "Fortune Potion", "Coin", "Coins, Coins II", [None], [42], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                mm.MemoryMatch(True, skip=value)

    def test_every_visit_uses_validated_exclusions(self):
        visit = mm.MemoryMatch(True, skip="Coins, Rune of Wind")
        with (patch.object(mm.game.desktop, "require_foreground",
                           return_value=mm.game.desktop) as foreground,
              patch.object(mm, "layout", return_value=((), None, None)),
              patch.object(visit, "open", return_value=False) as opening):
            visit.visit(lambda: False, Mock())
        foreground.assert_called_once()
        board = opening.call_args.args[0]
        self.assertEqual(board.memory.skip, {"Coins", "Rune of Wind"})
