from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import app
import desktop_config as config
import game
import profiles
import season


class ProfileTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", root / "desktop-beta.json"))
        self.settings = dict(config.DEFAULTS, webhook_url="SECRET1", webhook_url_2="SECRET2", private_server="SECRET3",
                             discord=True, proxy_port="9876", language="en", desktop_mode="kde", hold_starfall=True,
                             vip=False, quest_claim=True, sell_limit=4, sell_every=9, notify_status=False)

    def test_tk_preset_and_saved_profile_clear_pending_spending(self):
        from desktop_ui import Window
        profiles.save("quiet", self.settings)
        for action in ("preset", "load"):
            with self.subTest(action=action):
                window = Window.__new__(Window)
                window.child = None
                window.profile_choice = Mock()
                window.profile_choice.get.return_value = "quiet"
                window.feedback = Mock()
                window.fields = {key: Mock() for key in self.settings}
                if action == "preset":
                    window.apply_preset("Наблюдение")
                else:
                    window.edit_profile("load")
                for key in season.RESOURCE_ACTIONS:
                    window.fields[key].set.assert_called_once_with(False)
                window.fields["keep_aura"].set.assert_called_once_with(0)
                window.fields["webhook_url"].set.assert_not_called()
                window.fields["private_server"].set.assert_not_called()

    def test_roundtrip_only_whitelisted_gameplay_and_private_permissions(self):
        profiles.save("  Тихая рыбалка  ", self.settings)
        path = profiles.path()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(config.CONFIG.exists())
        self.assertEqual(profiles.read()["Тихая рыбалка"], {k: self.settings[k] for k in profiles.KEYS})
        for value in ("SECRET", "9876", "webhook", "notify_", "discord", "private_server", "desktop_mode", "language"):
            self.assertNotIn(value, path.read_text())

    def test_legacy_aura_default_and_disabled_roundtrip(self):
        old = profiles.gameplay(self.settings)
        del old["unequip_once"]
        profiles.path().write_text(json.dumps({"old": old}))
        self.assertTrue(profiles.read()["old"]["unequip_once"])
        profiles.save("new", dict(self.settings, unequip_once=False))
        self.assertFalse(profiles.read()["new"]["unequip_once"])

    def test_name_is_data_never_a_file_path(self):
        for bad in (None, " ", "a" * 31, "two\nlines", "hidden\x00"):
            with self.assertRaises(ValueError):
                profiles.save(bad, self.settings)
        profiles.save("../sample", self.settings)
        self.assertEqual(list(profiles.read()), ["../sample"])
        self.assertEqual(list(profiles.path().parent.iterdir()), [profiles.path()])

    def test_overwrite_delete_and_profile_limit(self):
        with patch.object(profiles, "MAX_PROFILES", 1):
            profiles.save("test", config.DEFAULTS)
            with self.assertRaises(FileExistsError):
                profiles.save("test", self.settings)
            self.assertFalse(profiles.read()["test"]["quest_claim"])
            profiles.save("test", self.settings, overwrite=True)
            self.assertTrue(profiles.read()["test"]["quest_claim"])
            with self.assertRaises(ValueError):
                profiles.save("second", self.settings)
            profiles.delete("test")
            self.assertEqual(profiles.read(), {})

    def test_corrupt_file_does_not_get_overwritten_or_applied(self):
        valid = profiles.gameplay(self.settings)
        for bad in ("not json", "[]", *[json.dumps({"name": x}) for x in (
                {}, {**valid, "quest_claim": 1}, {**valid, "sell_limit": "4"},
                {**valid, "webhook_url": "test"}, {**valid, "anti_afk_interval": 0})]):
            profiles.path().write_text(bad)
            with self.assertRaises(ValueError):
                profiles.save("name", self.settings, overwrite=True)
            self.assertEqual(profiles.path().read_text(), bad)

    def test_atomic_save_failure_keeps_prior_version(self):
        profiles.save("test", self.settings)
        before = profiles.path().read_bytes()
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            profiles.save("test", config.DEFAULTS, overwrite=True)
        self.assertEqual(profiles.path().read_bytes(), before)
        self.assertEqual(list(profiles.path().parent.iterdir()), [profiles.path()])

    def test_presets_change_only_switches_and_do_not_spend_or_collect(self):
        for key in profiles.PRESETS:
            data = profiles.preset(key)
            self.assertEqual(set(data), set(profiles.SWITCHES))
            self.assertFalse(data["quest_claim"] or data["biome_randomizer"] or data["strange_controller"])
            self.assertEqual(data["anti_afk"], key != "Наблюдение")
            self.assertEqual(data["quest_board"], key == "Квесты")
            self.assertEqual(data["memory_match"], key == "Memory Match")
            self.assertEqual(data["fishing"], key == "Рыбалка")

    def test_invalid_quest_and_limits_rejected_before_save(self):
        for bad in ({"quest_board": True, **{"quest_" + k: False for k in config.QUEST_KINDS}},
                    {"sell_every": -1}, {"anti_afk_interval": "0"}, {"sell_limit": 101}, {"sell_limit": True}):
            with self.assertRaises(ValueError):
                profiles.save("bad", {**self.settings, **bad})
            self.assertFalse(profiles.path().exists())

    def test_run_profile_allows_cli_overrides_without_writing_settings_or_loading_webhooks(self):
        profiles.save("fish", self.settings)
        config.save(self.settings)
        before = config.CONFIG.read_bytes()
        argv = ["mmacro", "run", "--profile", "fish", "--sell-every", "0", "--vip", "--no-items"]
        with (patch.object(app.sys, "argv", argv), patch.object(app.signal, "signal"),
              patch.object(app, "run_instance", return_value=0) as run, patch.object(game.desktop, "commands", ()),
              patch.object(game.desktop, "close"), patch.object(game, "ABORT", False), patch.object(app, "say")):
            self.assertEqual(app.main(), 0)
        args, _, _, webhook = run.call_args.args[:4]
        self.assertTrue(args.vip and args.claim_quests)
        self.assertEqual(args.hold_biome, ["STARFALL"])
        self.assertFalse(app.enabled_controllers(args))
        self.assertEqual((args.sell_every, args.sell_limit), (0, 4))
        self.assertIsNone(webhook)
        self.assertEqual(config.CONFIG.read_bytes(), before)

    def test_missing_profile_stops_before_run(self):
        with (patch.object(app.sys, "argv", ["mmacro", "run", "--profile", "missing"]),
              patch.object(app, "run_instance") as start, redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
            app.main()
        start.assert_not_called()

    def test_batch_cap_only_applies_with_interrupting_actions(self):
        for extra, expected in (([], 45), (["--no-items"], 253), (["--no-items", "--quest-board"], 45),
                                (["--no-items", "--claim-quests"], 45), (["--no-items", "--memory-match"], 45),
                                (["--finish-batch"], 253), (["--no-fishing"], 253)):
            argv = ["mmacro", "run", "--sell-every", "253", *extra]
            with (self.subTest(extra=extra), patch.object(app.sys, "argv", argv), patch.object(app.signal, "signal"),
                  patch.object(app, "run_instance", return_value=0) as run, patch.object(game.desktop, "commands", ()),
                  patch.object(game.desktop, "close"), patch.object(game, "ABORT", False), patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                self.assertEqual(run.call_args.args[0].sell_every, expected)

    def test_existing_long_profile_is_limited_without_rewriting(self):
        profiles.save("long", dict(self.settings, fishing=True, quest_claim=True, sell_every=250, finish_batch=False))
        before = profiles.path().read_bytes()
        with (patch.object(app.sys, "argv", ["mmacro", "run", "--profile", "long"]),
              patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
              patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
              patch.object(game, "ABORT", False), patch.object(app, "say")):
            self.assertEqual(app.main(), 0)
        self.assertEqual(run.call_args.args[0].sell_every, 45)
        self.assertEqual(profiles.path().read_bytes(), before)
