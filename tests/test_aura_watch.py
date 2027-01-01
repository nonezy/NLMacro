import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import aura_features
import app
import aura_watch as aw
import biome
import desktop_config as config
import discord_notify as dn
import live_session as live


def rpc(state, title="Sol's RNG"):
    data = {"largeImage": {"hoverText": "NORMAL"}, "smallImage": {"hoverText": title}, "state": state}
    return ("[FLog::CreatorOutput] [BloxstrapRPC] "
            + json.dumps({"command": "SetRichPresence", "data": data}) + "\n")


class EquippedTests(TestCase):
    def setUp(self):
        self.alert = Mock()
        self.watch = aw.AuraWatch(1_000_000, self.alert)

    def test_presence_uses_exact_game_identifiers_without_losing_catalog_rarity(self):
        for raw, canonical in (("Aquatic_Flame", "Aquatic : Flame"), ("Aegis", "﴾AEGIS﴿"),
                               ("Hasuen", "蓮苑❀ㅤHasuenㅤ✻"), ("Luminosity", "[ LUMINOSITY ]"),
                               ("Virtual_FULL CONTROL", "VIRTUAL // FULL CONTROL"),
                               ("Lost Soul_Styx", "Lost Soul : Styx")):
            index = aw.equipped_id(f'Equipped "{raw}"')
            self.assertGreater(index, 0)
            self.assertEqual(index, aw.equipped_id(f'Equipped "{canonical}"'))
        for name in ("Aegis!", "Aquatic__Flame", "Luminosity 2", "Lost Soul_Styx!!!", "origin?"):
            self.assertEqual(aw.equipped_id(f'Equipped "{name}"'), aw.UNKNOWN)
        self.watch.read("Equipped _None_", "NORMAL", fresh=False)
        self.watch.read('Equipped "Hasuen"', "LOST FOREST", fresh=True)
        self.watch.read('Equipped "蓮苑❀ㅤHasuenㅤ✻"', "LOST FOREST", fresh=True)
        self.alert.assert_called_once_with("蓮苑❀ㅤHasuenㅤ✻", 242500000)

    def test_dictionary_exact_label_and_biome_odds(self):
        self.assertEqual(aw.equipped_id('Equipped "Gifted"'), 477)
        self.assertEqual(len(aw.AURAS), 485)
        for i, (name, odds, regions) in enumerate(aw.AURAS, 1):
            self.assertEqual(aw.equipped_id(f'Equipped "{name}"'), i)
            self.assertEqual(aw.details(i, "NORMAL"), (name, odds))
            natural = [n for region, n in regions.items() if region != "aurora"]
            self.assertEqual(aw.details(i, "GLITCHED"), (name, regions.get("glitched", min(natural, default=odds))))
            for key, n in regions.items():
                self.assertEqual(aw.details(i, key.upper()), (name, n))
        self.assertEqual(aw.details(aw.equipped_id('Equipped "gilded"'), "[EVENT] Sand Storm"), ("Gilded", 128))

    def test_gifted_in_snowy_is_not_an_empty_slot(self):
        alert = Mock()
        watch = aw.AuraWatch(10_000, alert)
        watch.read('Equipped "Gifted"', "SNOWY", fresh=False)
        self.assertEqual(aw.details(watch.current, "SNOWY"), ("Gifted", 19_000))
        alert.assert_not_called()
        watch.read("Equipped _None_", "SNOWY", fresh=True)
        watch.read('Equipped "Gifted"', "SNOWY", fresh=True)
        alert.assert_called_once_with("Gifted", 19_000)

    def test_christmas_aurora_bonus_is_separate_from_snowy_and_glitched(self):
        for name, snowy, aurora in (
            ("Gifted", 19_000, 9_500),
            ("Mellow", 880_000, 440_000),
            ("Krampus", 70_000_000, 35_000_000),
            ("Snow Spirit", 1_427_001_703, 713_500_851),
            ("Glacier", 768, 384),
            ("Permafrost", 24_500, 12_250),
            ("Blizzard", 9_105_000, 4_552_500),
            ("CHILLSEAR", 125_000_000, 62_500_000),
            ("Eisveil", 276_666_666, 138_333_333),
        ):
            with self.subTest(name=name):
                index = aw.equipped_id(f'Equipped "{name}"')
                self.assertEqual(aw.details(index, "[EVENT] AURORA"), (name, aurora))
                self.assertEqual(aw.details(index, "SNOWY"), (name, snowy))
                self.assertEqual(aw.details(index, "GLITCHED"), (name, snowy))

    def test_christmas_equips_use_the_current_biome_for_the_threshold(self):
        watch = aw.AuraWatch(10_000, self.alert)
        watch.read("Equipped _None_", "AURORA", fresh=False)
        watch.read('Equipped "Gifted"', "AURORA", fresh=True)
        self.alert.assert_not_called()
        for name, odds in (("Eirlys", 279_000_000), ("Guiding Star", 1_730_000),
                           ("Northern Dream", 47_000_000), ("Wishing Star", 650_000_056)):
            watch.read(f'Equipped "{name}"', "AURORA", fresh=True)
            self.alert.assert_called_once_with(name, odds)
            self.alert.reset_mock()

    def test_never_echo_unknown_or_unrelated_text(self):
        for state in (None, {}, "Ready", 12, "Equipped", 'Equipped "meta" | extra', "Equipped alias\n"):
            self.assertIsNone(aw.equipped_id(state))
        self.assertEqual(aw.equipped_id("Equipped _None_"), 0)
        for state in ('Equipped "test @everyone"', 'Equipped "origin?"'):
            self.assertEqual(aw.equipped_id(state), aw.UNKNOWN)
            self.watch.read(state, "NORMAL", fresh=True)
        self.alert.assert_not_called()
        run = live.Run()
        run.start()
        run.read(live.event("aura", aw.UNKNOWN))
        self.assertEqual(run.aura_name(), live.tr("Неизвестная аура"))
        run.read(live.event("aura", 0))
        self.assertEqual(run.aura_name(), "—")
        for index in (None, False, -1, 0, len(aw.AURAS) + 1, "meta", 1.0):
            self.assertEqual(aw.details(index, "NORMAL"), (None, 0))

    def test_only_after_a_change_above_threshold_with_known_odds(self):
        for state in ("Origin", "Origin", "meta", "_None_", "Cruor", "STARLIGHT", "Origin", "Origin"):
            self.watch.read("Equipped " + state, "NORMAL", fresh=True)
        self.alert.assert_called_once_with("Origin", 6500000)
        self.watch.reset()
        self.watch.read("Equipped Starborn", "NORMAL", fresh=True)
        self.watch.read("Equipped Origin", "NORMAL", fresh=False)
        self.assertEqual(self.alert.call_count, 1)

    def test_repeat_cooldown_survives_rejoin_and_is_per_aura(self):
        with patch.object(aw.time, "monotonic", return_value=1) as now:
            for t in (1, 65, 300.99, 301):
                now.return_value = t
                self.watch.reset()
                for state in ("_None_", "Origin", "Starborn"):
                    self.watch.read("Equipped " + state, "NORMAL", fresh=True)
        self.assertEqual([c.args[0] for c in self.alert.call_args_list], ["Origin", "Starborn"] * 2)

    def test_file_rotation_and_prefix_and_partial_writes(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        p = directory / "input.log"
        log = biome.BiomeLog([p], track_session=True)
        log.auras = self.watch
        old = rpc("Equipped _None_") + rpc("Equipped Origin") + rpc("Equipped meta")
        p.write_text(old)
        log.poll()
        self.assertEqual(self.watch.current, aw.equipped_id("Equipped meta"))
        origin = rpc('Equipped "Origin"')
        with p.open("a") as f:
            f.write("[FLog::ExpChat] " + origin + "player says " + origin + rpc("Equipped Origin", "Elsewhere"))
            f.write("[I/Roblox] 2026-12-17T05:33:12.017Z,2.1,ab29,6,Info " + origin[:-1])
        log.poll()
        self.alert.assert_not_called()
        with p.open("a") as f:
            f.write("\n")
        log.poll()
        log.poll()
        self.alert.assert_called_once_with("Origin", 6500000)
        p.rename(directory / "old.log")
        p.write_text(rpc("Equipped _None_") + rpc("Equipped Starborn"))
        log.poll()
        self.assertEqual(self.watch.current, aw.equipped_id("Equipped Starborn"))
        p.unlink()
        log.poll()
        self.assertIsNone(self.watch.current)
        self.assertEqual(self.alert.call_count, 1)

    def test_unknown_odds_and_biome_threshold(self):
        for name, region in (("_None_", "NORMAL"), ("Cruor", "NORMAL"), ("STARLIGHT : KUNZITE", "STARFALL"),
                             ("STARLIGHT : KUNZITE", "NORMAL"), ("_None_", "NORMAL"),
                             ("STARLIGHT : KUNZITE", "NORMAL")):
            self.watch.read(f'Equipped "{name}"', region, fresh=True)
        self.alert.assert_called_once_with("STARLIGHT : KUNZITE", 1_000_000)

    def test_gui_protocol_sends_only_bounded_numeric_ids(self):
        run = live.Run()
        run.start()
        index = aw.equipped_id("Equipped Origin")
        run.read(live.event("aura", index))
        for value in (False, -3, 500, "Origin", 1.5):
            self.assertIsNone(live.event("aura", value))
            run.read(live.PREFIX + "aura " + str(value))
        self.assertEqual(run.aura, index)
        self.assertEqual(run.aura_name(), "Origin · ~1 / 6,500,000")
        run.read(live.event("aura", 0))
        self.assertEqual(run.aura, 0)

    def test_notifications_disabled_by_default_never_forward_server_links(self):
        self.assertIs(config.DEFAULTS["notify_aura"], False)
        hooks = [dn.Webhook(1, "mock1", "invite"), dn.Webhook(2, "mock2", "")]
        with patch.object(dn, "_Delivery", side_effect=lambda hook, _: SimpleNamespace(hook=hook, enqueue=Mock())):
            notifier = dn.Notifier(hooks, Mock(), events=set())
            notifier.emit_aura("Origin", 6500000)
            notifier.events = {"notify_aura"}
            notifier.emit_aura("Origin", 6500000)
            for channel in notifier.channels:
                channel.enqueue.assert_called_once()
                message = channel.enqueue.call_args.args[0]
                self.assertNotIn("invite", str(message))
                self.assertEqual(message["allowed_mentions"]["parse"], [])
                self.assertEqual(message["embeds"][0]["title"], "Equipped aura")
                self.assertIn("6,500,000", message["embeds"][0]["description"])

    def test_old_and_invalid_settings_keep_default_floor(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        with patch.object(config, "CONFIG", directory / "settings.json"):
            for value in (None, True, 0, "100000", 1.2, 300000):
                config.CONFIG.write_text(json.dumps({"aura_floor": value}))
                self.assertEqual(config.load()["aura_floor"], 1_000_000)
            for n in aura_features.FLOORS:
                config.CONFIG.write_text(json.dumps({"aura_floor": n}))
                self.assertEqual(config.load()["aura_floor"], n)

    def test_restore_and_notification_overrides_reach_the_runner(self):
        opts = ["mmacro", "run", "--desktop-config", "--no-fishing", "--no-items",
                "--restore-aura-slot", "13", "--aura-floor", "10000"]
        settings = dict(config.DEFAULTS, keep_aura=7, aura_floor=100_000)
        with (patch.object(sys, "argv", opts), patch.object(config, "load", return_value=settings),
              patch.object(app, "run_instance", return_value=0) as start, patch.object(app, "say"),
              patch.object(app.game, "desktop", Mock(commands=(), background=False)),
              patch.object(app.signal, "signal"), patch.object(app.game, "ABORT", False)):
            self.assertEqual(app.main(), 0)
        args, _, log, _, events = start.call_args.args[:5]
        self.assertEqual(args.keep_aura, 13)
        self.assertEqual(args.aura_floor, 10_000)
        self.assertIn("notify_aura", events)
        self.assertTrue(log.track_session)
