"""Replay private Player logs against the real scenario worker, with no desktop input."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import biome
import desktop_config as config
from private_server import PLACE_ID
import profiles
import scenarios


JOIN = (f"[FLog::Output] ! Joining game '12345678-1234-1234-1234-123456789abc' place {PLACE_ID}\n"
        "[DFLog::NetworkClient] Connection accepted from localhost\n")
WINDY = ('[FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence","data":'
         '{"largeImage":{"hoverText":"Windy"},"state":"Equipped aura"}}\n')
LOST = "[FLog::Network] Connection lost\n"


class ScenarioSession(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.file = root / "test_Player_live.log"
        self.enterContext(patch.object(config, "CONFIG", root / "test.json"))
        self.enterContext(patch.object(app, "RUNTIME", root / "runtime"))
        self.enterContext(patch.object(app, "STATE_DIR", root / "state"))
        self.enterContext(patch.object(biome, "player_sources", return_value=(root,)))
        self.enterContext(patch.object(app, "BIOME_STARTUP_WAIT", 0))
        self.enterContext(patch.object(app, "control"))
        self.enterContext(patch.object(app, "say"))
        self.enterContext(patch.object(app.game, "ABORT", False))
        self.enterContext(patch.object(app.signal, "signal"))
        self.desktop = self.enterContext(patch.object(app.game, "desktop", Mock(commands=(), background=True)))
        self.enterContext(patch.object(app.sys, "argv", ["macro", "run", "--desktop-config",
                                                         "--background-window", "--no-stats"]))

    def worker(self, *, condition="biome", target="WINDY", on_login="", during_wait="", on_exit=""):
        profile = config.DEFAULTS | profiles.preset("Наблюдение")
        plan = scenarios.StepPlan(scenarios.Step("Wait", 1, profile, condition=condition, target=target))
        first_poll = Event()
        follow, run_macro = app.follow, app.run_macro

        def observe(log, stop, notifier, merchants, stats, **kw):
            once = Mock()
            once.is_set.side_effect = [False, False, True] if on_login else [False, True]
            def login(_):
                if on_login and once.wait.call_count == 1:
                    with self.file.open("a") as stream:
                        stream.write(on_login)
            once.wait.side_effect = login
            follow(log, once, notifier, merchants, stats, **kw)
            first_poll.set()

        def run(args, stop, log, **kw):
            self.assertTrue(first_poll.wait(2))
            self.assertTrue(log.track_session)
            self.assertEqual(log.paths, (self.file.parent,))

            def wait(_):
                self.assertEqual(pause.call_count, 1, "worker continued after disconnect")
                if during_wait:
                    with self.file.open("a") as stream:
                        stream.write(during_wait)
                    log.poll()
                else:
                    args.scenario_elapsed = True
                    stop.set()

            with patch.object(stop, "wait", side_effect=wait) as pause:
                result = run_macro(args, stop, log, report=Mock(), **kw)
            if on_exit:
                with self.file.open("a") as stream:
                    stream.write(on_exit)
            return result

        with (patch.dict(os.environ, plan.environment({})), patch.object(app, "follow", side_effect=observe),
              patch.object(app, "run_macro", side_effect=run), redirect_stdout(StringIO()) as output):
            code = app.main()
        self.desktop.arm.assert_not_called()
        reports = [line[len(scenarios.RESULT):].split()[0] for line in output.getvalue().splitlines()
                   if line.startswith(scenarios.RESULT)]
        return code, reports

    def test_already_active_biome_and_valid_timer_can_advance_without_input(self):
        self.file.write_text(JOIN + WINDY)
        self.assertEqual(self.worker(), (0, ["done"]))
        self.assertEqual(self.worker(condition="timer", target=0), (0, ["elapsed"]))

    def test_menu_does_not_hide_the_same_biome_on_admission(self):
        self.file.write_text(JOIN + WINDY.replace("Equipped aura", "In Main Menu"))
        self.assertEqual(self.worker(on_login=WINDY), (0, ["done"]))

    def test_disconnected_unadmitted_menu_and_stale_files_cannot_branch(self):
        for text in (JOIN + WINDY + LOST, JOIN + WINDY + LOST + WINDY, WINDY,
                     JOIN + WINDY.replace("Equipped aura", "In Main Menu")):
            with self.subTest(text=text):
                self.file.write_text(text)
                self.assertEqual(self.worker(), (1, []))
        self.file.write_text(JOIN + WINDY)
        os.utime(self.file, (1, 1))
        self.assertEqual(self.worker(), (1, []))

    def test_disconnect_or_readmission_to_same_job_aborts_even_during_cleanup(self):
        for interruption in (LOST, LOST + JOIN + WINDY):
            self.file.write_text(JOIN + WINDY)
            self.assertEqual(self.worker(target="RAINY", during_wait=interruption), (1, []))
            self.file.write_text(JOIN + WINDY)
            self.assertEqual(self.worker(on_exit=interruption), (1, []))
            self.file.write_text(JOIN + WINDY)
            self.assertEqual(self.worker(condition="timer", target=0, on_exit=interruption), (1, []))
