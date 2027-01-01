import contextlib
from io import StringIO
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import biome
import desktop_config
import game
from linux_desktop import Window
import points


class BiomePickTests(unittest.TestCase):
    def test_default_and_protected_names(self):
        self.assertFalse(desktop_config.held_biomes(desktop_config.DEFAULTS))
        for name in desktop_config.BIOME_HOLDS:
            with self.subTest(name=name):
                self.assertTrue(biome.allows_items(name))
                self.assertFalse(biome.allows_items("[Event] " + name.lower().replace(" ", ""), (name,)))
        for name in (None, "", "NEW EVENT", *biome.PROTECTED):
            self.assertFalse(biome.allows_items(name))
        self.assertFalse(biome.allows_items("EVENT - TheRadiantForest"))

    def test_cli_and_desktop_selections_combine(self):
        argv = ["mmacro", "run", "--desktop-config", "--hold-biome", "sand-storm", "--hold-biome", "Windy"]
        config = {**desktop_config.DEFAULTS, "hold_starfall": True}
        with (patch.object(app.sys, "argv", argv), patch.object(desktop_config, "load", return_value=config),
              patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
              patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
              patch.object(game, "ABORT", False), patch.object(app, "say")):
            self.assertEqual(app.main(), 0)
        self.assertEqual(run.call_args.args[0].hold_biome, ["SAND STORM", "WINDY", "STARFALL"])

    def test_cli_typo_does_not_start_macro(self):
        with (patch.object(app.sys, "argv", ["mmacro", "run", "--hold-biome", "starfal"]),
              contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc):
            app.main()
        self.assertEqual(exc.exception.code, 2)

    def test_winter_selector_respects_cli_hold_and_protects_destinations(self):
        config = dict(desktop_config.DEFAULTS, auto_selector=True, selector_snowy=True,
                      selector_schedule="0=STARFALL;60=SANDSTORM")
        argv = ["mmacro", "run", "--desktop-config", "--hold-biome", "SNOWY"]
        with (patch.object(app.sys, "argv", argv), patch.object(desktop_config, "load", return_value=config),
              patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0) as run,
              patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
              patch.object(game, "ABORT", False), patch.object(app, "say")):
            with contextlib.redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                app.main()
            run.assert_not_called()
            argv[-1] = "NORMAL"
            self.assertEqual(app.main(), 0)
            self.assertEqual(run.call_args.args[0].hold_biome, ["NORMAL", "STARFALL", "SAND STORM"])


class ControllerHoldTests(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.log = biome.BiomeLog()
        self.log.current = "NORMAL"
        self.due = {game.SC: 0.0, game.BR: 0.0}
        self.report, self.notifier, self.record = Mock(), Mock(), Mock()
        self.start_time = 20.0
        self.enterContext(patch.object(app.time, "monotonic", return_value=self.start_time))
        self.enterContext(patch.object(game.desktop, "foreground", return_value=object()))
        self.enterContext(patch.object(game, "handle_daily_rewards", return_value=True))
        self.enterContext(patch.object(game, "INTERRUPT", None))
        self.enterContext(patch.object(game, "ABORT", False))
        self.close = self.enterContext(patch.object(game, "close_inventory"))
        self.use = self.enterContext(patch.object(game, "item_pass", return_value=()))

    def run_actions(self, *next_biomes, fisher=None):
        updates = iter(next_biomes)

        def advance(_seconds):
            try:
                self.log.current = next(updates)
            except StopIteration:
                self.stop.set()

        with patch.object(self.stop, "wait", side_effect=advance):
            app.run_game_actions(self.stop, self.log, self.report, self.notifier, fisher, self.due, 0,
                                 self.stop.is_set, held=("STARFALL", "WINDY"), record=self.record)

    def test_holds_log_once_and_release_as_soon_as_allowed(self):
        self.log.current = "Starfall"
        self.run_actions("[EVENT] STARFALL", "WINDY", "WINDY", None, "NORMAL", "NORMAL")
        self.assertEqual(self.report.call_count, 2)
        self.assertEqual([c.kwargs["terms"] for c in self.use.call_args_list], [(game.SC,), (game.BR,)])
        self.assertEqual(self.due[game.SC], self.start_time + app.RETRY)
        self.assertEqual(self.due[game.BR], self.start_time + app.RETRY)

    def test_hold_does_not_interrupt_fishing(self):
        self.log.current = "WINDY"
        fisher = SimpleNamespace(unequip_on_spawn=True, at_spot=True, line_out=False, pause=False, failure=None)
        fisher.step = Mock(side_effect=lambda *a, **k: self.stop.set() or True)
        self.run_actions(fisher=fisher)
        fisher.step.assert_called_once()
        self.assertTrue(fisher.at_spot)
        self.assertFalse(fisher.pause)
        self.use.assert_not_called()

    def test_external_clock_sets_only_that_controllers_next_attempt(self):
        def on_wait(current, *, say, terms, cooldowns=None):
            if cooldowns is not None:
                cooldowns[terms[0]] = 744
            return []
        self.use.side_effect = on_wait
        self.run_actions()
        self.assertEqual(self.due, {game.SC: self.start_time + 744 + 15, game.BR: 0.0})
        self.record.assert_not_called()
        self.notifier.emit_controller.assert_not_called()

    def test_cooldown_overrides_a_natural_biome_change_even_when_a_hold_starts(self):
        def on_wait(current, *, say, terms, cooldowns):
            self.log.current = "STARFALL"
            cooldowns[terms[0]] = 888
            return []

        self.use.side_effect = on_wait
        self.run_actions("STARFALL", "NORMAL")
        self.assertEqual(self.due[game.SC], self.start_time + 888 + 15)
        self.assertEqual([c.kwargs["terms"] for c in self.use.call_args_list], [(game.SC,), (game.BR,)])
        self.record.assert_not_called()
        self.notifier.emit_controller.assert_not_called()

    def test_rare_or_unknown_biomes_cannot_trigger_use(self):
        self.log.current = "GLITCHED"
        self.run_actions("future event", None, "LOSTFOREST", "唱")
        self.use.assert_not_called()
        self.assertNotIn("future event", repr(self.report.call_args_list).lower())

    def test_hold_during_hover_keeps_the_same_item_due(self):
        def attempt(current, *, say, terms, cooldowns):
            if self.use.call_count == 1:
                self.assertFalse(game.press_use(0, terms[0], say, current))
                self.assertTrue(game.stopped())
            return ()

        self.use.side_effect = attempt
        with (patch.object(game, "select_controller", return_value=True), patch.object(game, "use_one", return_value=True),
              patch.object(game, "controller_amount_one", return_value=True),
              patch.object(game, "inventory_shown", return_value=True), patch.object(game, "use_lit", return_value=True),
              patch.object(game, "selected_description", return_value="somewhat flimsy according to"),
              patch.object(points, "box", return_value=(10, 10, 30, 30)),
              patch.object(game, "take_foreground", return_value=Window("client", 0, 0, 1920, 1080)),
              patch.object(game, "move_to", side_effect=lambda *a, **kw: setattr(self.log, "current", "WINDY")) as move,
              patch.object(game.desktop, "click_at") as click):
            self.run_actions("WINDY", "NORMAL")
            move.assert_called_once()
            click.assert_not_called()
        self.assertEqual([c.kwargs["terms"] for c in self.use.call_args_list], [(game.SC,), (game.SC,)])
        self.assertEqual(self.close.call_count, 2)
        self.notifier.emit_controller.assert_not_called()
        self.record.assert_not_called()

    def test_successful_controller_starting_a_hold_keeps_its_cooldown(self):
        def use(current, *, say, terms, cooldowns):
            self.log.current = "STARFALL"
            self.assertTrue(game.stopped())
            return terms

        self.use.side_effect = use
        self.run_actions("STARFALL", "STARFALL")
        self.use.assert_called_once()
        self.assertEqual(self.due, {game.SC: self.start_time + app.COOLDOWN[game.SC], game.BR: 0.0})
        self.notifier.emit_controller.assert_called_once_with(game.SC)
        self.record.assert_called_once_with("sc")
