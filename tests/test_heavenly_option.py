"""Auto Heavenly spending opt-in and dispatch, with all game actions stubbed."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import desktop_config
import event_actions as actions
import season


class HeavenlyOptionTests(unittest.TestCase):
    def test_existing_profile_requires_fresh_opt_in(self):
        self.assertNotIn("auto_heavenly", season.DEFAULTS)
        self.assertIs(season.DEFAULTS["auto_heavenly_fp"], False)
        with TemporaryDirectory() as home:
            path = Path(home) / "desktop-016-beta2.json"
            path.write_text(json.dumps({"auto_heavenly": True}))
            with patch.object(desktop_config, "CONFIG", path):
                settings = desktop_config.load()
        self.assertNotIn("auto_heavenly", settings)
        self.assertIs(settings["auto_heavenly_fp"], False)
        args = SimpleNamespace(mode="run")
        season.runner_options(args, settings)
        self.assertFalse(args.event_settings)

    def test_spending_guards_apply_to_heavenly_alone(self):
        settings = dict(season.DEFAULTS, auto_heavenly_fp=True)
        season.validate(settings)
        with self.assertRaisesRegex(ValueError, "Auto Rejoin"):
            season.validate(dict(settings, auto_rejoin=True))
        self.assertFalse(season.sanitize(settings.copy(), 4)["auto_heavenly_fp"])
        for mode in ("monitor", "check", "diagnostics"):
            args = SimpleNamespace(mode=mode)
            season.runner_options(args, settings)
            self.assertFalse(args.auto_heavenly_fp or args.event_settings)
        for value in (1, "true", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                actions.validate({"auto_heavenly_fp": value})

    def test_conflicts_rejected_before_visiting(self):
        for options in (
            dict(merchant_buy=True, buy_rules="Mari=Lucky Potion*1@1", buy_budget=1, craft_route=True),
            dict(auto_craft=True, craft_rules="Fortune Potion I*1; heavenly potion * 2", craft_route=True),
            dict(auto_craft=True, craft_rules="Fortune Potion I*1"),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                season.validate(dict(season.DEFAULTS, auto_heavenly_fp=True, **options))

    def test_claimed_before_attempt_even_when_outcome_is_unknown(self):
        args = SimpleNamespace(mode="run")
        season.runner_options(args, dict(season.DEFAULTS, auto_heavenly_fp=True))
        visit, = actions.make_visits(args.event_settings, Mock(), True)
        self.assertTrue(visit.due())
        self.assertFalse(visit.craft or visit.buy)
        halt, report = Mock(return_value=False), Mock()

        def timeout(*_args):
            self.assertFalse(visit.due())
            raise TimeoutError

        buy = Mock(side_effect=timeout)
        with patch.dict(sys.modules, heavenly_fish=SimpleNamespace(buy_for_heavenly=buy)):
            visit.visit(lambda: True, report)
            buy.assert_not_called()
            self.assertTrue(visit.due())
            with self.assertRaises(TimeoutError):
                visit.visit(halt, report)
            buy.assert_called_once_with(True, halt, report)
            self.assertFalse(visit.due())

    def test_heavenly_runs_first_and_leaves_other_orders_for_later_visits(self):
        settings = dict(season.DEFAULTS, auto_heavenly_fp=True, auto_craft=True, craft_route=True,
                        craft_rules="Fortune Potion I*2", auto_pop=True, pop_rules="NORMAL=Speed Potion*1")
        season.validate(settings)
        visit, = actions.make_visits(settings, lambda: "NORMAL", False)
        halt, report = Mock(return_value=False), Mock()
        buy, craft, consume = Mock(), Mock(), Mock()
        with patch.dict(sys.modules, heavenly_fish=SimpleNamespace(buy_for_heavenly=buy),
                        event_crafting=SimpleNamespace(craft=craft), event_inventory=SimpleNamespace(consume=consume)):
            visit.visit(halt, report)
            buy.assert_called_once_with(False, halt, report)
            craft.assert_not_called()
            consume.assert_not_called()
            self.assertTrue(visit.due())
            visit.visit(halt, report)
            craft.assert_called_once_with([actions.Order("Fortune Potion I", 2)], True, False, halt, report)
            self.assertTrue(visit.due())
            visit.visit(halt, report)
            consume.assert_called_once()
            buy.assert_called_once()
            self.assertFalse(visit.due())
