"""The setup page and main window own just two shared preferences."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desktop_config as cfg


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = root / "desktop-016-beta2.json"
        self.enterContext(patch.object(cfg, "CONFIG", self.config))

    def test_change_does_not_save_other_fields_or_discard_unknown_options(self):
        values = dict(language="ru", theme="dark", extra={"custom": [1, 2]},
                      stop_minutes=18, auto_heavenly_fp=False, webhook="local-placeholder")
        self.config.write_text(json.dumps(values))
        cfg.save_appearance("en", "light")
        self.assertEqual(json.loads(self.config.read_text()), dict(values, language="en", theme="light"))
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)

    def test_invalid_or_damaged_settings_are_never_overwritten(self):
        with self.assertRaises(ValueError):
            cfg.save_appearance("xx", "dark")
        with self.assertRaises(ValueError):
            cfg.save_appearance("ru", "invalid")
        self.assertFalse(self.config.exists())
        for contents in ("{", "[]", "false"):
            with self.subTest(contents=contents):
                self.config.write_text(contents)
                with self.assertRaises(ValueError):
                    cfg.save_appearance("en", "dark")
                self.assertEqual(self.config.read_text(), contents)

    def test_switching_theme_on_first_launch_preserves_beta1_and_imports_its_options(self):
        previous = self.config.with_name("desktop-016-beta1.json")
        original = json.dumps(dict(language="ru", theme="dark", stop_minutes=18))
        previous.write_text(original)
        cfg.save_appearance("en", "light")
        saved = json.loads(self.config.read_text())
        self.assertEqual(previous.read_text(), original)
        self.assertEqual((saved["language"], saved["theme"], saved["stop_minutes"]), ("en", "light", 18))
