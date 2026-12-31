from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch
import json

import numpy as np

import app
import desktop_config as config
import game
import profiles
import questboard as qb


class FilterTests(TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(config, "CONFIG", Path(temp) / "desktop-beta.json"))

    def test_exact_titles_with_distinct_roman_numerals_and_ocr_variants(self):
        self.assertEqual(len(config.QUEST_NAMES), 36)
        self.assertEqual(len(qb.KNOWN), len(config.QUEST_NAMES))
        for name in config.QUEST_NAMES:
            kind, title = qb.identify(name + " #5")
            self.assertEqual(title, name + " #5")
            self.assertIn(name, config.QUEST_TITLES[kind])
        self.assertEqual(config.skipped_quests("Delivery IV, Delivery V"), {"Delivery IV", "Delivery V"})
        self.assertEqual(config.skipped_quests(""), set())
        for value in ("Delivery", "Minnow", "Delivery IV;", "Unknown", "Player Hunt #9", ["River Angler"], 1):
            with self.assertRaises(ValueError):
                config.skipped_quests(value)

    def test_large_panel_keeps_strict_markers_and_normalizes_scale_for_ocr(self):
        image = np.zeros((1234, 768, 3), np.uint8)
        image[1158:1180, 90:210] = 65, 255, 75
        with patch.object(qb.ocr, "read_word", side_effect=["Objects", "Dismiss", "Delivery V", "Accept"]) as read:
            self.assertEqual(qb.read_panel(image), qb.Paper("Delivery V", "delivery", "accept"))
            self.assertEqual(read.call_args_list[0].args[0].shape[1], 345)
        with patch.object(qb.ocr, "read_word", return_value="bjects"):
            self.assertIsNone(qb.read_panel(image))

    def test_small_panel_retries_unreadable_text_once_and_keeps_all_guards(self):
        image = np.zeros((329, 205, 3), np.uint8)
        image[305:318, 50:115] = 65, 255, 75
        words = ["bjects", "Objects", "Dismiss", "Delivery V", "Accept"]
        with patch.object(qb.ocr, "read_word", side_effect=words) as read:
            self.assertEqual(qb.read_panel(image), qb.Paper("Delivery V", "delivery", "accept"))
            self.assertLess(read.call_args_list[0].args[0].shape[1], read.call_args_list[1].args[0].shape[1])
        with patch.object(qb.ocr, "read_word", return_value="bjects") as read:
            self.assertIsNone(qb.read_panel(image))
            self.assertEqual(read.call_count, 2)
            self.assertIsNone(qb.read_panel(image[:0]))

    def test_exclusion_only_affects_new_offers_not_completed_or_active(self):
        done = qb.Paper("Minnow Rookie", "fishing", "claim")
        active = qb.Paper("Legendary Fisher", "fishing", "active")
        skipped = qb.Paper("Minnow Rookie #1", "fishing", "accept")
        wanted = qb.Paper("River Angler", "fishing", "accept")
        not_selected = qb.Paper("Meditation I", "meditation", "accept")
        cycle = [skipped, not_selected, active, wanted]
        with (patch.object(qb, "wait_paper", side_effect=[done, *cycle, skipped, *cycle]),
              patch.object(qb, "next_page", return_value=True),
              patch.object(qb, "dismiss", return_value=True) as dismiss,
              patch.object(qb, "press", return_value=True) as press):
            self.assertTrue(qb.review(None, lambda: False, Mock(), {"fishing"}, True,
                                      skip={"Minnow Rookie", "Legendary Fisher"}))
            self.assertEqual([c.args[1] for c in press.call_args_list], [done, wanted])
            self.assertEqual([c.args[1] for c in dismiss.call_args_list], [skipped, not_selected])

    def test_identical_category_distinguishes_levels(self):
        papers = [qb.Paper(name, "delivery", "accept") for name in config.QUEST_TITLES["delivery"]]
        with (patch.object(qb, "wait_paper", side_effect=[*papers, papers[0], *papers]),
              patch.object(qb, "dismiss", return_value=True) as dismiss,
              patch.object(qb, "next_page", return_value=True), patch.object(qb, "press", return_value=True) as press):
            self.assertTrue(qb.review(None, lambda: False, Mock(), {"delivery"}, False,
                                      skip={"Delivery I", "Delivery III", "Delivery IV"}))
            self.assertEqual([c.args[1].title for c in press.call_args_list], ["Delivery II", "Delivery V"])
            self.assertEqual([c.args[1].title for c in dismiss.call_args_list], ["Delivery I", "Delivery III", "Delivery IV"])

    def test_clovers_and_jester_can_be_accepted_independently(self):
        titles = ["A symbol of luck #1", "Finding a person #2"]
        offers = [qb.Paper(title, qb.identify(title)[0], "accept") for title in titles]
        for selected, expected in (({"clovers"}, titles[:1]), ({"jester"}, titles[1:]),
                                   ({"clovers", "jester"}, titles), (set(), [])):
            with (self.subTest(selected=selected),
                  patch.object(qb, "wait_paper", side_effect=[*offers, offers[0], *offers]),
                  patch.object(qb, "next_page", return_value=True),
                  patch.object(qb, "dismiss", return_value=True) as dismiss,
                  patch.object(qb, "press", return_value=True) as press):
                self.assertTrue(qb.review(None, lambda: False, Mock(), selected, False))
                self.assertEqual([c.args[1].title for c in press.call_args_list], expected)
                self.assertEqual([c.args[1].title for c in dismiss.call_args_list],
                                 [title for title in titles if selected and title not in expected])

    def test_combined_setting_migrates_in_config_and_profiles(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                old = profiles.gameplay(config.DEFAULTS)
                old.pop("quest_clovers")
                old.pop("quest_jester")
                old.update(quest_other=enabled, quest_skip="Finding a person")
                config.CONFIG.write_text(json.dumps(old))
                profiles.path().write_text(json.dumps({"old": old}))
                original = profiles.path().read_bytes()
                for data in (config.load(), profiles.read()["old"]):
                    self.assertNotIn("quest_other", data)
                    self.assertEqual((data["quest_clovers"], data["quest_jester"]), (enabled, enabled))
                    self.assertEqual(data["quest_skip"], "Finding a person")
                self.assertEqual(profiles.path().read_bytes(), original)
                settings = dict(config.load(), quest_clovers=True, quest_jester=False)
                config.save(settings)
                profiles.save("old", settings, overwrite=True)
                for data in (config.load(), profiles.read()["old"]):
                    self.assertTrue(data["quest_clovers"])
                    self.assertFalse(data["quest_jester"])

    def test_old_profile_migrates_in_memory_and_preserves_filters_on_resave(self):
        old = profiles.gameplay(config.DEFAULTS)
        del old["quest_skip"]
        profiles.path().write_text(json.dumps({"v8": old}))
        saved = profiles.path().read_bytes()
        restored = profiles.read()["v8"]
        self.assertEqual(restored, dict(old, quest_skip=""))
        self.assertEqual(saved, profiles.path().read_bytes())
        profiles.save("new", dict(restored, quest_skip="Deep-Sea Hunter"))
        self.assertEqual(profiles.read()["new"]["quest_skip"], "Deep-Sea Hunter")
        self.assertEqual(profiles.read()["v8"], restored)

    def test_bad_filter_cannot_silently_allow_quests(self):
        for value in ("bad", 10, ["Delivery IV"]):
            config.CONFIG.write_text(json.dumps({"quest_board": True, "quest_skip": value}))
            with self.assertRaises(ValueError):
                profiles.gameplay(config.load())
            with (patch.object(app.sys, "argv", ["mmacro", "run", "--desktop-config"]),
                  patch.object(app, "run_instance") as start, redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
                app.main()
            start.assert_not_called()

    def test_cli_and_profile_exclusions_combine_without_writing(self):
        profiles.save("one", dict(config.DEFAULTS, quest_board=True, skip_stars_2=True, quest_skip="Snowy Breakthrough"))
        before = profiles.path().read_bytes()
        with (patch.object(app.sys, "argv", ["mmacro", "run", "--profile", "one", "--skip-quest", "Basic Hunt",
                                             "--skip-quest", "Meditation II"]),
              patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
              patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
              patch.object(game, "ABORT", False), patch.object(app, "say")):
            self.assertEqual(app.main(), 0)
            self.assertEqual(run.call_args.args[0].skip_stars, (2,))
            self.assertEqual(set(run.call_args.args[0].skip_quest),
                             {"Snowy Breakthrough", "Basic Hunt", "Meditation II"})
        self.assertEqual(profiles.path().read_bytes(), before)

    def test_bad_cli_title_never_reaches_a_board(self):
        argv = ["mmacro", "run", "--quest-board", "fishing", "--skip-quest", "River"]
        with (patch.object(app.sys, "argv", argv), patch.object(app, "run_instance") as start,
              redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
            app.main()
        start.assert_not_called()

    def test_slow_closing_quest_menu_is_rechecked_without_another_click(self):
        from linux_desktop import Window
        window = Window("game", 0, 0, 1920, 1080)
        with (patch.object(qb, "quests_button", return_value=(10, 543, 58, 591)),
              patch.object(qb, "badge", return_value=True),
              patch.object(game.desktop, "foreground", return_value=window), patch.object(game, "grab"),
              patch.object(qb, "quests_visible", side_effect=[True, True, True, False]),
              patch.object(qb.fishing, "nap", return_value=True),
              patch.object(qb.fishing, "click_with_hover", return_value=True) as click):
            qb.clear_badge(window, lambda: False)
            self.assertEqual(click.call_count, 2)
