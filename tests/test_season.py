"""Cross-feature checks with temporary profiles and no Discord or game traffic."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import desktop_config as config
import season


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", self.home / f"desktop-{season.SUFFIX}.json"))

    def test_current_release_uses_beta_two_data_in_place(self):
        import calibration
        import profiles
        import session_stats
        self.assertEqual(season.BETA, 6)
        self.assertEqual(season.RELEASE_VERSION, "0.2.2")
        self.assertEqual(season.VERSION, "0.2.2" if season.RELEASE else "0.1.6-beta-6")
        self.assertEqual(config.CONFIG.name, "desktop-016-beta2.json")
        self.assertEqual(session_stats.path().name, "stats-016-beta2.sqlite3")
        self.assertEqual(profiles.path().name, "profiles-016-beta2.json")
        self.assertEqual(calibration.path().name, "calibration-016-beta2.json")
        settings = dict(config.DEFAULTS, auto_chalice=True, chalice_biomes="WINDY", vip=True,
                        grail_vip_checks=True, language="en", second_webhook_link=False)
        config.CONFIG.write_text(json.dumps(settings))
        previous = config.CONFIG.read_bytes()
        point = ["nightcap", 1808, 1018, 605, 325]
        calibration.path().write_text(json.dumps({"play": [point]}))
        profiles.path().write_text(json.dumps({"my preset": profiles.gameplay(settings)}))
        self.assertEqual(config.load(), settings)
        self.assertEqual(calibration.load(), {"play": [point]})
        self.assertEqual(profiles.read()["my preset"], profiles.gameplay(settings))
        self.assertEqual(config.CONFIG.read_bytes(), previous)
        self.assertFalse(list(self.home.glob("*016-beta[34]*")))

    def test_isolated_settings_and_read_only_migration(self):
        old = self.home / "desktop-016-beta1.json"
        old.write_text(json.dumps({"finish_batch": True, "skip_stars_4": True, "pace_sale": 0.6}))
        original = old.read_bytes()
        new = config.load()
        self.assertTrue(new["finish_batch"] and new["skip_stars_4"])
        self.assertEqual(new["pace_sale"], 0.6)
        self.assertFalse(any(new[k] for k in season.RESOURCE_ACTIONS))
        new["finish_batch"] = False
        config.save(new)
        self.assertFalse(config.load()["finish_batch"])
        self.assertEqual(old.read_bytes(), original)
        self.assertEqual(config.CONFIG.stat().st_mode & 0o777, 0o600)

    def test_older_images_ignore_later_switches(self):
        for n in range(2, 7):
            saved = dict.fromkeys(season.DEFAULTS, True)
            loaded = season.sanitize(saved, n)
            self.assertEqual(n >= 3, loaded["auto_play"])
            self.assertEqual(n >= 4, loaded["auto_pop"])
            self.assertEqual(n >= 5, loaded["auto_craft"])
            self.assertEqual(n >= 6, loaded["auto_chalice"])
            self.assertEqual(n >= 6, loaded["auto_selector"])
            self.assertEqual(n >= 6, "memory_skip" in season.allowed(n))

    def test_old_settings_can_supply_plans_but_cannot_enable_spending(self):
        for name in ("desktop.json", "desktop-016-beta1.json"):
            old = self.home / name
            settings = dict.fromkeys(season.RESOURCE_ACTIONS, True)
            settings.update(pop_rules="NORMAL=Speed Potion*2", craft_rules="Fortune Potion I*1",
                            buy_rules="Lucky Potion*2@60", buy_budget=120)
            old.write_text(json.dumps(settings))
            migrated = config.load()
            with self.subTest(name=name):
                self.assertFalse(any(migrated[key] for key in season.RESOURCE_ACTIONS))
                for key in ("pop_rules", "craft_rules", "buy_rules", "buy_budget"):
                    self.assertEqual(migrated[key], settings[key])
                self.assertEqual(json.loads(old.read_text()), settings)

    def test_plan_round_trip_keeps_order_and_separate_budgets(self):
        import event_actions
        values = dict(config.DEFAULTS, auto_pop=True, auto_craft=True, merchant_buy=True, craft_route=True,
                      pop_rules="SNOWY=Lucky Potion*2;WINDY=Speed Potion*1;SNOWY=Speed Potion*4",
                      craft_rules="Fortune Potion I*2;Haste Potion II*3",
                      buy_rules="Jester=Lucky Potion*2@5;Mari=Lucky Potion*1@6",
                      buy_budget="6", jester_budget="10")
        season.validate(values)
        config.save(values)
        saved = config.load()
        self.assertEqual(saved, values)
        args = SimpleNamespace(mode="run")
        season.runner_options(args, saved)
        visit, = event_actions.make_visits(args.event_settings, lambda: "SNOWY", False)
        self.assertEqual([o.item for o in visit.pop["SNOWY"]], ["Lucky Potion", "Speed Potion"])
        self.assertEqual([o.item for o in visit.craft], ["Fortune Potion I", "Haste Potion II"])
        self.assertEqual({name: shop.budget for name, shop in visit.buy.items()}, {"Jester": 10, "Mari": 6})

    def test_monitor_does_not_inherit_game_input(self):
        flags = {key: True for key in season.RESOURCE_ACTIONS}
        args = SimpleNamespace(mode="monitor")
        season.runner_options(args, dict(config.DEFAULTS, auto_play=True, keep_aura=7, **flags))
        self.assertEqual(args.event_settings, {})
        self.assertFalse(args.keep_aura or args.auto_play)

    def test_optional_grail_check_only_applies_when_a_visit_is_enabled(self):
        import quest_actions

        config.CONFIG.write_text(json.dumps({"auto_resonance": True}))
        saved = config.load()
        self.assertFalse(saved["grail_check_inventory"])
        self.assertFalse(saved["grail_vip_checks"])
        args = SimpleNamespace(mode="run")
        for enabled in (False, True):
            settings = dict(saved, grail_check_inventory=enabled, grail_vip_checks=not enabled)
            season.validate(settings)
            config.save(settings)
            season.runner_options(args, config.load())
            visit, = quest_actions.make_visits(args.event_settings, lambda: "SNOWY", True)
            self.assertIs(visit.grail_check_inventory, enabled)
            self.assertIs(visit.grail_vip_checks, not enabled)
        season.runner_options(args, {"grail_check_inventory": True, "grail_vip_checks": True})
        self.assertEqual(args.event_settings, {})

    def test_resource_limits_not_expanded_or_restarted(self):
        values = dict(config.DEFAULTS, auto_pop=True, pop_rules="SNOWY=Lucky Potion*1")
        season.validate(values)
        args = SimpleNamespace(mode="run")
        season.runner_options(args, dict(values, private_server="fake", webhook_url="fake"))
        self.assertEqual(args.event_settings["pop_rules"], "SNOWY=Lucky Potion*1")
        self.assertNotIn("private_server", args.event_settings)
        self.assertNotIn("webhook_url", args.event_settings)
        with self.assertRaises(ValueError):
            season.validate(dict(values, auto_rejoin=True))
        season.validate(dict(values, pop_rules="SNOWY=Lucky Potion*100"))
        with self.assertRaises(ValueError):
            season.validate(dict(values, pop_rules="SNOWY=Lucky Potion*101"))

    def test_retired_options_are_dropped_only_in_memory_on_load(self):
        active = "THE HYPERSPACE REALM=Speed Potion*2;THE NULL'S EXISTENCE=Lucky Potion*3"
        expired = "[EVENT] Blood Rain=Speed Potion*5;GRAVEYARD=Lucky Potion*2;PUMPKIN_MOON=Rage Potion*1"
        for rows, expected in ((expired, ""), (expired + ";" + active, active)):
            data = dict(auto_pop=True, pop_rules=rows, memory_skip="Hallow Point, Coins,Blood Pack,Void Coin")
            config.CONFIG.write_text(json.dumps(data))
            loaded = config.load()
            self.assertEqual(loaded["pop_rules"], expected)
            self.assertEqual(loaded["auto_pop"], bool(expected))
            self.assertEqual(loaded["memory_skip"], "Coins,Void Coin")
            season.validate(loaded)
            self.assertEqual(json.loads(config.CONFIG.read_text()), data)

    def test_damaged_single_recipe_cannot_activate_the_saved_queue(self):
        data = dict(auto_craft=True, craft_rules="Fortune Potion I*5")
        for value in (False, None, 1, []):
            config.CONFIG.write_text(json.dumps(dict(data, craft_single=value)))
            loaded = config.load()
            self.assertFalse(loaded["auto_craft"])
            self.assertEqual(loaded["craft_rules"], data["craft_rules"])
        config.CONFIG.write_text(json.dumps(data))
        self.assertTrue(config.load()["auto_craft"])

    def test_selector_defaults_to_normal_and_rejects_a_damaged_source(self):
        settings = dict(auto_selector=True, selector_schedule="0=RAINY")
        config.CONFIG.write_text(json.dumps(settings))
        self.assertFalse(config.load()["selector_snowy"])
        for value in (1, "false", None):
            config.CONFIG.write_text(json.dumps(dict(settings, selector_snowy=value)))
            self.assertFalse(config.load()["auto_selector"])
        values = dict(config.DEFAULTS, **settings, selector_snowy=True)
        season.validate(values)
        config.save(values)
        self.assertEqual(config.load(), values)

    def test_launch_client_is_persistent_and_limited_to_supported_clients(self):
        for value, expected in (("Sober", "Nightcap"), ("Nightcap", "Nightcap"), ("unknown", "Nightcap")):
            original = json.dumps({"launch_client": value, "sell_every": 42, "auto_pop": False})
            config.CONFIG.write_text(original)
            self.assertEqual(config.load()["launch_client"], expected)
            self.assertEqual(config.load()["sell_every"], 42)
            self.assertFalse(config.load()["auto_pop"])
            self.assertEqual(config.CONFIG.read_text(), original)

    def test_invalid_memory_skip_cannot_reset_filter_silently(self):
        for value in (False, 1, ["Coins"], "not-an-item"):
            config.CONFIG.write_text(json.dumps({"memory_skip": value}))
            with self.assertRaises(ValueError):
                season.validate(config.load())

    def test_active_filters_and_time_preserved_through_tk(self):
        settings = {k: v if type(v) is bool else str(v) for k, v in config.DEFAULTS.items()}
        settings.update(stop_minutes="45", memory_skip="Coins", keep_aura="14", clip_aura="10000")
        season.validate(settings)
        self.assertEqual((settings["stop_minutes"], settings["keep_aura"], settings["clip_aura"]), (45,14,10000))
        self.assertEqual(settings["memory_skip"], "Coins")

    def test_log_rotates_and_keeps_recent_errors(self):
        import app
        log = self.home / "mmacro.log"
        old = self.home / "mmacro.log.1"
        old.write_text("obsolete")
        log.write_text("a" * 2097152)
        with patch.object(app, "STATE_DIR", self.home):
            app.say("new event")
        self.assertIn("new event", log.read_text())
        self.assertEqual(old.stat().st_size, 2097152)

    def test_beta_one_presets_are_not_modified_or_resurrected(self):
        import profiles
        old = self.home / "profiles-016-beta1.json"
        old.write_text(json.dumps({"existing": profiles.gameplay(config.DEFAULTS)}))
        original = old.read_bytes()
        self.assertIn("existing", profiles.read())
        profiles.delete("existing")
        self.assertEqual(profiles.read(), {})
        self.assertEqual(old.read_bytes(), original)
        self.assertNotEqual(profiles.path(), old)
