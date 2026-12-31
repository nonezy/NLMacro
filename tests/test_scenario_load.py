"""Saved v1 recipes must keep the original action and effective permissions."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import desktop_config as config
import scenario_steps as recipes


class ScenarioLoad(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", folder / "test.json"))
        self.example = recipes.overnight(config.DEFAULTS)
        recipes.save("Night", self.example)
        self.original = recipes.path().read_text(encoding="utf-8")

    def reject_change(self, index, change):
        data = json.loads(self.original)
        change(data["recipes"]["Night"]["steps"][index])
        broken = json.dumps(data)
        recipes.path().write_text(broken, encoding="utf-8")
        with self.assertRaises(ValueError):
            recipes.read()
        with self.assertRaises(ValueError):
            recipes.save("Night", self.example, overwrite=True)
        self.assertEqual(recipes.path().read_text(encoding="utf-8"), broken)

    def test_all_fields_required_even_if_constructor_has_a_default(self):
        for key in ("action", "condition", "target", "on_timeout"):
            with self.subTest(key=key):
                self.reject_change(1, lambda step: step.pop(key))

    def test_refuse_substituted_sale_and_conflicting_sell_settings(self):
        self.reject_change(0, lambda step: step.update(action="sell"))
        for key, value in (("sell_limit", 3), ("sell_limit", False), ("sell_on_start", 1),
                           ("sell_on_start", False), ("biome_randomizer", True)):
            with self.subTest(key=key, value=value):
                self.reject_change(1, lambda step: step["profile"].update({key: value}))

    def test_saved_snapshot_survives_language_and_configuration_changes(self):
        fish = replace(self.example.steps[0], name="★ Ночная рыбалка", condition="caught",
                       target=12, on_timeout="next")
        custom = recipes.Scenario((fish, *self.example.steps[1:]), "05:30")
        recipes.save("Custom", custom)
        config.save(dict(config.DEFAULTS, vip=not fish.profile["vip"], sell_limit=4))
        with patch.object(recipes, "language", return_value="en"):
            self.assertEqual(recipes.read(), {"Night": self.example, "Custom": custom})
