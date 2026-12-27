"""Appearance changes must preserve saved gameplay and device settings."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import desktop_config as config


class AppearanceTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "desktop.json"
        self.enterContext(patch.object(config, "CONFIG", self.path))

    def test_default_and_first_change(self):
        self.assertEqual(config.load()["theme"], "dark")
        config.save_appearance("en", "light")
        self.assertEqual(config.load(), dict(config.DEFAULTS, language="en", theme="light"))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with patch.object(config, "write_json") as write:
            config.save_appearance("en", "light")
            write.assert_not_called()

    def test_only_appearance_is_written(self):
        saved = dict(language="ru", theme="unsupported", fishing=False, pace_fishing=.9,
                     sell_limit=4, unknown={"version": 1})
        self.path.write_text(json.dumps(saved))
        self.assertEqual(config.load()["theme"], "dark")
        config.save_appearance("en", "light")
        self.assertEqual(json.loads(self.path.read_text()), dict(saved, language="en", theme="light"))

    def test_invalid_input_and_damaged_files_are_not_overwritten(self):
        for language, theme in (("x", "light"), ("ru", ""), ([], "dark")):
            with self.assertRaises(ValueError):
                config.save_appearance(language, theme)
        self.assertFalse(self.path.exists())
        for data in ("{", "[]", "false"):
            self.path.write_text(data)
            with self.assertRaises(ValueError):
                config.save_appearance("en", "light")
            self.assertEqual(self.path.read_text(), data)
