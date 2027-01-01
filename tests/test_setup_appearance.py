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
        for contents in ("{", "[]", "false", "{}", '{"fishing":false,"fishing":true}', '{"stop_minutes":"90"}'):
            with self.subTest(contents=contents):
                self.config.write_text(contents)
                with self.assertRaises(ValueError):
                    cfg.save_appearance("en", "dark")
                self.assertEqual(self.config.read_text(), contents)

    def test_explicit_save_preserves_an_original_corrupt_profile_privately(self):
        broken = b'{"stop_minutes":'
        self.config.write_bytes(broken)
        draft = cfg.load()
        self.assertIsInstance(draft, cfg.NeedsReview)
        self.assertFalse(draft["fishing"] or draft["auto_rejoin"])
        cfg.save(draft)
        backup, = self.config.parent.glob("*.damaged-*")
        self.assertEqual(backup.read_bytes(), broken)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertNotIsInstance(cfg.load(), cfg.NeedsReview)

    def test_old_rejoin_setting_without_link_shows_a_warning_in_a_draft_only(self):
        import recovery

        for url in ("", "https://www.roblox.com/share?code=SECRET&type=Server"):
            original = dict(cfg.DEFAULTS, auto_rejoin=True, private_server=url)
            with self.subTest(url=url):
                form, message = recovery.initial_form(original)
                self.assertTrue(original["auto_rejoin"])
                self.assertFalse(form["auto_rejoin"])
                self.assertIn("Auto Rejoin", message)
                self.assertNotIn("SECRET", message)
                with self.assertRaises(ValueError):
                    recovery.validate(original)
        direct = dict(original, private_server="https://www.roblox.com/games/15532962292?privateServerLinkCode=test")
        self.assertEqual(recovery.initial_form(direct), (direct, ""))

    def test_switching_theme_on_first_launch_preserves_beta1_and_imports_its_options(self):
        previous = self.config.with_name("desktop-016-beta1.json")
        original = json.dumps(dict(language="ru", theme="dark", stop_minutes=18))
        previous.write_text(original)
        cfg.save_appearance("en", "light")
        saved = json.loads(self.config.read_text())
        self.assertEqual(previous.read_text(), original)
        self.assertEqual((saved["language"], saved["theme"], saved["stop_minutes"]), ("en", "light", 18))
