from contextlib import redirect_stderr
from io import StringIO
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import app
from aura_watch import AuraWatch, equipped_id
import desktop_config as config
import fishing
import game
import keep_aura as keep
from linux_desktop import Window


class LabelTests(TestCase):
    def test_shadow_cannot_override_the_known_title_or_a_different_denominator(self):
        frame = np.full((49, 230, 3), 16, np.uint8)
        frame[:29, :43] = (35, 56, 52)
        frame[10:21, 80:155:2] = 255
        with (patch.object(keep, "read_label") as read,
              patch.object(keep.ocr, "read_lines", return_value=["meta", "1in 1", "10,000"]) as lines):
            read.side_effect = [("l meta", "1in 10,000"), ("meta", "1in 10,000")]
            self.assertTrue(keep._preview_matches(frame, "meta"))
            for first, corrected, words in (
                    ("l meta", "1in 90,000", ["meta", "1in 1", "10,000"]),
                    ("l meta", "1in 10,000", ["meta", "1in 1", "10,001"]),
                    ("l meta", "1in 10,000", ["meta", "1in 2", "10,000"]),
                    ("Solar", "1in 10,000", ["meta", "1in 1", "10,000"]),
                    ("l meta", "1in 10,000", ["meta", "Remove", "10,000"])):
                with self.subTest(first=first, words=words):
                    read.side_effect = [(first, "1in 10,000"), ("meta", corrected)]
                    lines.return_value = words
                    self.assertFalse(keep._preview_matches(frame, "meta"))

    def test_compact_italic_rarity_can_be_clearer_at_native_size(self):
        frame = np.zeros((49, 230, 3), np.uint8)
        frame[31:42, 75:155:2] = 255
        with (patch.object(keep, "read_label", return_value=("oth", "1 in 050.000.000")),
              patch.object(keep.ocr, "read_lines", return_value=["Sloth", "1tn650,000,000"]),
              patch.object(keep.ocr, "read_word", side_effect=lambda a:
                           "1in650.000,000" if len(a) == 16 else "1in65o.000.000")):
            self.assertTrue(keep._preview_matches(frame, "Sloth"))
            self.assertFalse(keep._preview_matches(frame, "Solar"))

    def test_dim_colored_rarity_requires_two_titles_and_two_matching_odds(self):
        frame = np.zeros((49, 230, 3), np.uint8)
        frame[31:43, 61:168:2] = (19, 155, 63)
        full = "1 in 330 400.472"
        with (patch.object(keep, "read_label", return_value=("CYTOKINESIS", "15 338422472 7")) as title,
              patch.object(keep.ocr, "read_lines", return_value=["CYTOKINESIS"]) as lines,
              patch.object(keep.ocr, "read_word", return_value=full) as word):
            self.assertTrue(keep._preview_matches(frame, "CYTOKINESIS"))
            word.side_effect = [full, "1 in 330 450.472"]
            self.assertFalse(keep._preview_matches(frame, "CYTOKINESIS"))
            word.reset_mock(side_effect=True)
            for caption in (["A"], ["CYTOKINESIS", "Remove"], []):
                lines.return_value = caption
                self.assertFalse(keep._preview_matches(frame, "CYTOKINESIS"))
            lines.return_value = ["CYTOKINESIS"]
            title.return_value = ("CYTOKINESIS", "1in 330.400.420")
            self.assertFalse(keep._preview_matches(frame, "CYTOKINESIS"))
            title.return_value = ("CYTOKINESIS", "15 338422472 7")
            frame[34:42, 19, 2] = 230
            self.assertFalse(keep._preview_matches(frame, "CYTOKINESIS"))
            word.assert_not_called()

    def test_compact_preview_rechecks_only_a_damaged_rarity_under_a_complete_name(self):
        frame = np.full((49, 230, 3), 25, np.uint8)
        frame[32:39, 78:156:2] = (202, 213, 239)
        with (patch.object(keep, "read_label", return_value=("oth", "1fn050,000,000")) as split,
              patch.object(keep.ocr, "read_lines", return_value=["Sloth", "1t050,000,000"]) as full,
              patch.object(keep.ocr, "read_word", return_value="1 in 650.000.000") as read):
            self.assertTrue(keep._preview_matches(frame, "Sloth"))
            full.return_value = ["Sloth", "1 in 050.000.000"]
            self.assertTrue(keep._preview_matches(frame, "Sloth"))
            for text in ("1in650,000", "in650000000", "1 in 650.000.000 x2"):
                read.return_value = text
                self.assertFalse(keep._preview_matches(frame, "Sloth"))
            read.reset_mock()
            read.return_value = "1 in 650.000.000"
            full.return_value = ["Sloth", "1in150,000,000"]
            self.assertFalse(keep._preview_matches(frame, "Sloth"))
            full.return_value = ["Sloth", "1t050,000,000", "Remove"]
            self.assertFalse(keep._preview_matches(frame, "Sloth"))
            full.return_value = ["Sloth", "1t050,000,000"]
            split.return_value = ("Solar", "1fn050,000,000")
            self.assertFalse(keep._preview_matches(frame, "Sloth"))
            read.assert_not_called()

    def test_title_preserves_descenders_without_the_rarity(self):
        rgb = np.zeros((59, 237, 3), dtype=np.uint8)
        rgb[33:35, 100:104, 0] = 220
        rgb[35:46, 120:124, 1] = 220
        with patch.object(keep.ocr, "read_word") as word:
            keep.read_label(rgb)
        title = word.call_args_list[0].args[0]
        self.assertGreater(title[:, :, 0].max(), 140)
        self.assertEqual(title[:, :, 1].max(), 0)

    def test_rarity_excludes_title_and_border_but_keeps_colored_outer_digits(self):
        rgb = np.zeros((59, 237, 3), dtype=np.uint8)
        rgb[32:34, 100:140] = 255
        rgb[55] = 255
        rgb[37:47, 105:135, 0] = 210
        for x in (4, 225):
            with self.subTest(x=x), patch.object(keep.ocr, "read_word") as word:
                preview = rgb.copy()
                preview[37:47, x:x + 4, 2] = 220
                keep.read_label(preview)
                rarity = word.call_args.args[0]
                self.assertEqual(rarity[:, :, 1].max(), 0)
                self.assertGreater(rarity[:, :, 0].max(), 140)
                self.assertGreater(rarity[:, :, 2].max(), 140)

    def test_damaged_rarity_prefix_is_not_inferred(self):
        self.assertFalse(keep.matches(("Aquatic", "in 40,000"), "Aquatic"))
        self.assertFalse(keep.matches(("Diaboli", 'h1004"'), "Diaboli"))

    def test_wide_glyph_retry_requires_exact_name_and_original_rarity(self):
        image = np.zeros((56, 259, 3), dtype=np.uint8)
        name = "﴾AEGIS﴿"
        with (patch.object(keep, "read_label", return_value=("Aeqis", "1in825.000,000")),
              patch.object(keep.ocr, "read_lines", return_value=["A", "leais", "1in 825,000,000"]),
              patch.object(keep.ocr, "read_word", return_value="Aegis") as retry):
            self.assertTrue(keep._preview_matches(image, name))
            self.assertEqual(retry.call_args.args[0].shape, (56, 293, 3))
            retry.return_value = "Aeqis"
            self.assertFalse(keep._preview_matches(image, name))

    def test_title_retry_cannot_override_a_conflict_or_guess_a_tier(self):
        image = np.zeros((56, 259, 3), dtype=np.uint8)
        for first, rarity, target in (("Aeqis", "1in825,000", "﴾AEGIS﴿"),
                                      ("Aeqis", "1in825,000,000", "AEGIS : WATERGUN"),
                                      ("Solar", "1in5,000", "Lunar")):
            with (self.subTest(first=first, target=target),
                  patch.object(keep, "read_label", return_value=(first, rarity)),
                  patch.object(keep.ocr, "read_lines", return_value=[]),
                  patch.object(keep.ocr, "read_word", return_value=target) as retry):
                self.assertFalse(keep._preview_matches(image, target))
                retry.assert_not_called()


class RestoreTests(TestCase):
    def setUp(self):
        self.active = equipped_id('Equipped "meta"')
        self.log = SimpleNamespace(auras=SimpleNamespace(current=self.active), session=SimpleNamespace(job="one"))
        self.keeper = keep.Keeper(self.active, 2, "nightcap", "one")
        self.clock = self.enterContext(patch.object(keep.time, "monotonic", return_value=0))
        self.session = self.enterContext(patch.object(keep.biome, "live_game", return_value=((1, 2), 3, "one")))
        self.say = Mock()
        self.stop = Event()
        self.layout = {fishing.AURA_REGULAR: (1, 1, 10, 10), fishing.AURA_EQUIP: (30, 30, 50, 50)}
        self.assertFalse(self.keeper.due(self.log))

    def ready(self):
        self.log.auras.current = 0
        self.assertFalse(self.keeper.due(self.log))
        self.clock.return_value += 2
        self.assertTrue(self.keeper.due(self.log))

    def mock_window(self):
        self.enterContext(patch.object(fishing, "nap", return_value=True))
        self.enterContext(patch.object(fishing, "open_aura_storage", return_value=self.layout))
        self.enterContext(patch.object(fishing, "aura_storage_layout", return_value=self.layout))
        self.close = self.enterContext(patch.object(fishing, "close_aura_storage", return_value=True))
        self.enterContext(patch.object(keep, "shifted", return_value=(11, 12, 20, 20)))
        self.controls = self.enterContext(patch.object(fishing, "click_aura_control", return_value=True))
        self.selected = self.enterContext(patch.object(keep, "selected", return_value=True))
        self.button = self.enterContext(patch.object(fishing, "aura_equip_target", return_value=("equip", (40, 40))))
        self.hover = self.enterContext(patch.object(game, "move_to"))
        self.click = self.enterContext(patch.object(game.desktop, "click_at", return_value=False))
        self.enterContext(patch.object(game, "type_term", side_effect=AssertionError))

    def restore(self):
        self.keeper.restore(self.log, self.stop.is_set, self.say)

    def test_exact_name_and_rarity_required_for_the_entire_catalog(self):
        labels = set()
        for index, (name, base, overrides) in enumerate(keep.AURAS, 1):
            with self.subTest(name=name):
                if keep.supported(index):
                    key = keep.normalized(name)
                    self.assertNotIn(key, labels)
                    labels.add(key)
                    for odds in (base, *overrides.values()):
                        self.assertTrue(keep.matches([name, f"1 in {odds:,}"], name))
                    self.assertFalse(keep.matches([name, "1 in 0"], name))
                    self.assertFalse(keep.matches([name + " V", f"1 in {base}"], name))
                else:
                    with self.assertRaises(ValueError):
                        keep.Keeper(index, 1, "nightcap", "one")
        for invalid in (False, None, 0, -1, len(keep.AURAS) + 1):
            self.assertFalse(keep.supported(invalid))
        self.assertFalse(keep.matches(["meta", "1 in 100,000"], "meta"))
        self.assertFalse(keep.matches(["meta", "1 in 10,000", "Remove"], "meta"))

    def test_unverified_initial_aura_never_arms_input(self):
        window = Window("g", 0, 0, 1280, 720, "nightcap")
        args = SimpleNamespace(keep_aura=1, log_file=None, log_dir=None)
        self.log.session.ready = True
        self.log.path = app.biome.PLAYER_LOG_SOURCES[window.client] / "test.log"
        with (patch.object(app, "wait_for_session", return_value=True),
              patch.object(game.desktop, "foreground", return_value=window),
              patch.object(game.desktop, "arm") as arm):
            for value in (0, None, equipped_id('Equipped "Cruor"'), equipped_id('Equipped "★"')):
                self.log.auras.current = value
                self.assertEqual(app.run_game_session(args, self.stop, self.log, self.say, None, None, {}, 0), 1)
            arm.assert_not_called()

    def test_both_opt_in_modes_skip_unequip_on_spawn(self):
        args = SimpleNamespace(memory_match=False, quest_board=(), claim_quests=False, fishing=True,
                               biome_randomizer=False, strange_controller=False, daily_rewards=False, wait=0,
                               vip=False, sell_every=0, sell_on_start=False, sell_limit=0, record_stats=False,
                               anti_afk=False)
        with (patch.object(app, "wait_for_game", return_value=True),
              patch.object(app, "wait_for_initial_biome", return_value=True),
              patch.object(game.desktop, "foreground", return_value=object()),
              patch.object(app, "aura_restart_count", return_value=0),
              patch.object(app.ocr, "reader"), patch.object(app, "run_game_session") as run):
            for leave, slot, expected in ((False, None, True), (True, None, False), (False, 1, False)):
                args.unequip_once, args.keep_aura = not leave, slot
                app.run_macro(args, self.stop, self.log, self.say)
                self.assertEqual(run.call_args.args[5].unequip_on_spawn, expected)

    def test_finish_reeling_and_restore_before_casting_again(self):
        self.ready()
        fisher = Mock(at_spot=True, line_out=True, failure=None)
        actions = []

        def finish(*_, **kwargs):
            self.assertTrue(fisher.line_out)
            fisher.line_out = False
            actions.append("reel")
            self.assertFalse(fisher.before_cast())
            return True

        def restore(*_):
            actions.append("restore")
            self.stop.set()

        fisher.step.side_effect = finish
        with (patch.object(game.desktop, "foreground", return_value=object()),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(self.keeper, "restore", side_effect=restore)):
            app.run_game_actions(self.stop, self.log, self.say, None, fisher, {}, 0,
                                 self.stop.is_set, keeper=self.keeper)
        self.assertEqual(actions, ["reel", "restore"])

    def test_only_first_two_regular_rows_with_adjusted_coordinates(self):
        for n in range(1, 17):
            slot = keep.slot_key(n)
            self.assertEqual(slot, f"auraStorageAuraCell[{1+(n-1)//8},{1+(n-1)%8}]")
        for n in (False, 0, -1, 17, "1", 1.5):
            with self.assertRaises(ValueError):
                keep.slot_key(n)
        with patch.object(keep.points, "rule_box", side_effect=[(5, 5, 14, 14), (23, 45, 80, 90)]):
            self.assertEqual(keep.shifted(self.layout, "cell"), (19, 41, 76, 86))

    def test_only_after_persistent_change_in_confirmed_original_session(self):
        self.ready()
        self.log.auras.current = self.active
        self.assertFalse(self.keeper.due(self.log))
        self.log.auras.current = None
        self.clock.return_value = 40
        self.assertFalse(self.keeper.due(self.log))
        self.log.auras.current = 1
        self.assertFalse(self.keeper.due(self.log))
        self.clock.return_value = 40.1
        self.assertFalse(self.keeper.due(self.log))
        self.log.session.job = "other"
        self.clock.return_value = 101
        self.assertFalse(self.keeper.due(self.log))
        self.log.session.job = "one"
        self.session.return_value = None
        self.assertFalse(self.keeper.due(self.log))
        self.clock.return_value = 105
        self.assertFalse(self.keeper.due(self.log))

    def test_one_click_and_log_confirmation_then_cooldown(self):
        self.ready()
        self.mock_window()
        def acknowledge(*_):
            self.log.auras.current = self.active
            return True
        self.click.side_effect = acknowledge
        self.restore()
        self.click.assert_called_once_with(40, 40)
        self.assertEqual(self.selected.call_count, 2)
        self.assertEqual(self.button.call_count, 2)
        self.assertEqual(self.controls.call_count, 2)
        self.close.assert_called_once()
        self.assertFalse(self.keeper.disabled)
        self.assertIn("meta", self.say.call_args.args[0])
        self.log.auras.current = 1
        self.assertFalse(self.keeper.due(self.log))
        self.clock.return_value = 59
        self.assertFalse(self.keeper.due(self.log))
        self.clock.return_value = 62
        self.assertTrue(self.keeper.due(self.log))

    def test_confirmed_keep_aura_restore_is_not_a_new_clip_or_discord_event(self):
        announce = Mock()
        self.log.auras = watch = AuraWatch(1, announce)
        watch.current = self.active
        self.ready()
        self.mock_window()

        def acknowledge(*_):
            watch.read("Equipped meta", "NORMAL", fresh=True)
            return True

        self.click.side_effect = acknowledge
        self.restore()
        self.assertEqual(watch.current, self.active)
        announce.assert_not_called()
        # A later manual change has the same RPC as an automatic equip.
        watch.read("Equipped _None_", "NORMAL", fresh=True)
        watch.read("Equipped meta", "NORMAL", fresh=True)
        announce.assert_called_once()

    def test_wrong_name_after_hover_disables_for_the_rest_of_the_run(self):
        self.ready()
        self.mock_window()
        self.selected.side_effect = [True, False]
        self.restore()
        self.hover.assert_called_once()
        self.click.assert_not_called()
        self.close.assert_called_once()
        self.assertTrue(self.keeper.disabled)
        self.clock.return_value = 99999
        self.assertFalse(self.keeper.due(self.log))

    def test_never_click_unequip_remove_shifted_or_unreadable_button(self):
        self.mock_window()
        for after in (None, ("remove", (40, 40)), ("unequip", (40, 40)), ("equip", (45, 40))):
            self.keeper = keep.Keeper(self.active, 2, "nightcap", "one")
            self.ready()
            self.button.side_effect = [("equip", (40, 40)), after]
            self.restore()
            self.click.assert_not_called()
            self.assertTrue(self.keeper.disabled)

    def test_stop_or_focus_loss_during_hover(self):
        self.mock_window()
        self.ready()
        self.hover.side_effect = lambda *a, **k: self.stop.set()
        self.restore()
        self.click.assert_not_called()
        self.close.assert_not_called()

    def test_no_retry_if_server_did_not_confirm(self):
        self.mock_window()
        self.ready()
        self.click.return_value = True
        with patch.object(fishing, "_until", return_value=False):
            self.restore()
        self.click.assert_called_once()
        self.close.assert_called_once()
        self.assertTrue(self.keeper.disabled)

    def test_reject_stale_layout_before_close(self):
        self.mock_window()
        self.ready()
        self.selected.return_value = False
        self.close.return_value = False
        with self.assertRaises(RuntimeError):
            self.restore()
        self.click.assert_not_called()

    def test_invalid_cli_rejected_before_start(self):
        self.assertFalse(config.DEFAULTS.get("keep_aura"))
        for options in ("run --restore-aura-slot 0", "run --restore-aura-slot 17", "run --restore-aura-slot 4 --keep-aura",
                        "run --restore-aura-slot 1 --log-file file", "check --restore-aura-slot 1"):
            with (patch.object(app.sys, "argv", ["mmacro", *options.split()]), redirect_stderr(StringIO()),
                  patch.object(app, "run_instance") as start, self.assertRaises(SystemExit)):
                app.main()
            start.assert_not_called()
