from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import time
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import desktop_config as config
import recovery
import scenario_steps
import scenarios


class StopTimerTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {app.AURA_RESTART_ENV: "0", recovery.TIMER: ""}))
        self.enterContext(patch.object(config, "CONFIG", root / "local.json"))
        self.enterContext(patch.object(app, "RUNTIME", root / "run"))
        self.enterContext(patch.object(app, "STATE_DIR", root / "state"))
        self.enterContext(patch.object(app.signal, "signal"))
        self.enterContext(patch.object(app.game, "ABORT", False))
        self.enterContext(patch.object(app.game.desktop, "commands", ()))
        self.enterContext(patch.object(app.game.desktop, "close"))
        self.say = self.enterContext(patch.object(app, "say"))

    def cli(self, flags):
        with patch.object(app.sys, "argv", ["mmacro", *flags.split()]):
            return app.main()

    def test_limit_is_for_one_run(self):
        self.assertNotIn("stop_after", config.DEFAULTS)
        with patch.object(app.time, "monotonic_ns", return_value=345), patch.object(app, "run_instance", return_value=0) as start:
            for value in (1, 37, 1440, None):
                args = f" --stop-after {value}" if value else ""
                self.assertEqual(self.cli("run --desktop-config" + args), 0)
                expected = 345 + value * 60_000_000_000 if value else None
                self.assertEqual(start.call_args.args[0].stop_at, expected)

    def test_invalid_limit_rejected_before_start(self):
        for mode, value in (("stats", "2"), ("stop", "3"), ("run", "-1"), ("run", "0"),
                            ("run", "1.5"), ("run", "nan"), ("run", "1441")):
            with patch.object(app, "run_instance") as start, redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                self.cli(f"{mode} --stop-after {value}")
            start.assert_not_called()

    def test_timer_runs_during_monitoring_then_releases_session_lock(self):
        for attempt in range(2):
            with (patch.object(recovery, "stop_at", side_effect=lambda *_: time.monotonic_ns() + 120_000_000),
                  patch.object(app, "follow"),
                  patch.object(app.game.desktop, "arm", side_effect=AssertionError)):
                self.assertEqual(self.cli("run --stop-after 10 --no-items --no-fishing --no-stats"), 0)
                self.assertFalse((app.RUNTIME / "control.sock").exists())
        self.assertEqual([x.args[0] for x in self.say.call_args_list].count(app.tr("Таймер истёк. Останавливаю макрос.")), 2)

    def test_external_stop_and_socket_noise(self):
        stop, listener = threading.Event(), Mock()
        listener.recv.side_effect = [socket.timeout(), b"stop later", b"stop"]
        app.control(listener, stop, time.monotonic_ns() + 900_000_000)
        self.assertTrue(stop.is_set())
        self.assertEqual(listener.recv.call_count, 3)
        self.say.assert_not_called()

    def test_cli_or_sigterm_during_scenario_cleanup_overrides_timer(self):
        plan = scenarios.StepPlan(scenario_steps.overnight(config.DEFAULTS).steps[0])

        def wait_for_timer(args, stop, log, **_):
            self.assertTrue(stop.wait(2))
            self.assertTrue(args.scenario_elapsed)
            return 0

        def signal_stop():
            handlers = dict(call.args for call in app.signal.signal.call_args_list)
            handlers[app.signal.SIGTERM](app.signal.SIGTERM, None)

        def socket_stop():
            self.assertEqual(self.cli("stop"), 0)

        for cancel in (socket_stop, signal_stop, None):
            with (self.subTest(cancel=cancel), patch.dict(os.environ, plan.environment({})),
                  patch.object(recovery, "stop_at", side_effect=lambda *_: time.monotonic_ns() + 120_000_000),
                  patch.object(app, "follow"), patch.object(app, "run_macro", side_effect=wait_for_timer),
                  patch.object(app.session_stats, "Recorder") as stats, redirect_stdout(StringIO()) as output):
                stats.return_value.close.side_effect = cancel
                self.assertEqual(self.cli("run --desktop-config --no-stats"), 0)
                reports = [line for line in output.getvalue().splitlines() if line.startswith(scenarios.RESULT)]
                if cancel:
                    self.assertEqual(reports, [])
                else:
                    self.assertEqual(len(reports), 1)
                    self.assertTrue(reports[0].startswith(scenarios.RESULT + "elapsed "))

    def test_limit_survives_socket_error(self):
        stop, listener = threading.Event(), Mock()
        listener.recv.side_effect = OSError()
        deadline = time.monotonic_ns() + 20_000_000
        app.control(listener, stop, deadline)
        self.assertTrue(stop.is_set())
        self.assertGreaterEqual(time.monotonic_ns(), deadline)
        self.say.assert_called_once()

    def test_stop_during_aura_cleanup_prevents_restart(self):
        def fail(args, stop, log, **_):
            stop.wait = Mock(return_value=False)  # Skip the two-second recovery delay.
            raise app.fishing.AuraStorageError("fixture")

        def signal_stop():
            handlers = dict(call.args for call in app.signal.signal.call_args_list)
            handlers[app.signal.SIGTERM](app.signal.SIGTERM, None)

        def socket_stop():
            self.assertEqual(self.cli("stop"), 0)

        for cancel in (socket_stop, signal_stop, None):
            with (self.subTest(cancel=cancel), patch.object(app, "follow"),
                  patch.object(app, "run_macro", side_effect=fail),
                  patch.object(app.session_stats, "Recorder") as stats,
                  patch.object(os, "execve", side_effect=OSError()) as restart):
                stats.return_value.close.side_effect = cancel
                self.assertEqual(self.cli("run --no-stats"), 0 if cancel else 1)
                self.assertEqual(restart.call_count, 0 if cancel else 1)
                self.assertFalse((app.RUNTIME / "control.sock").exists())

    def test_stop_queued_immediately_before_socket_unlink_is_processed(self):
        closed, listener, request_stop = threading.Event(), Mock(), Mock()
        closed.set()
        listener.recv.side_effect = [b"noise", b"stop"]
        app.control(listener, closed, request_stop=request_stop)
        request_stop.assert_called_once_with()

    def test_retry_does_not_arm_newly_saved_spending_actions(self):
        settings = dict(config.DEFAULTS, auto_pop=True, pop_rules="SNOWY=Lucky Potion*1")
        with (patch.object(config, "load", return_value=settings),
              patch.object(app, "run_instance", return_value=0) as start):
            with patch.dict(os.environ, {app.AURA_RESTART_ENV: "1"}):
                self.assertEqual(self.cli("run --desktop-config"), 1)
                start.assert_not_called()
            self.assertEqual(self.cli("run --desktop-config"), 0)
            self.assertTrue(start.call_args.args[0].event_settings["auto_pop"])

    def test_deadline_expiring_during_cleanup_cancels_restart(self):
        with (patch.object(app.time, "monotonic_ns", side_effect=(1, 2, 60_000_000_001)),
              patch.object(app, "run_instance", side_effect=app.fishing.AuraStorageError("fixture")),
              patch.object(os, "execve") as restart):
            self.assertEqual(self.cli("run --stop-after 1"), 0)
            restart.assert_not_called()

    def test_restart_passes_deadline_and_does_not_extend_it(self):
        with (patch.object(app.time, "monotonic_ns", return_value=101),
              patch.object(app, "run_instance", side_effect=app.fishing.AuraStorageError("fixture")),
              patch.object(os, "execve", side_effect=OSError()) as restart):
            self.assertEqual(self.cli("run --stop-after 1"), 1)
            env = restart.call_args.args[-1]
        self.assertEqual(env[app.AURA_RESTART_ENV], "1")
        self.assertEqual(env[recovery.TIMER], "60000000101")
        with patch.dict(os.environ, env), patch.object(app.time, "monotonic_ns", return_value=9_000_000_000):
            self.assertEqual(recovery.stop_at(1, os.environ), 60_000_000_101)
            self.assertEqual(recovery.stop_at(None, os.environ), 60_000_000_101)
        with patch.dict(os.environ, env), patch.object(app.time, "monotonic_ns", return_value=65_000_000_000):
            with patch.object(app, "run_instance") as start:
                self.assertEqual(self.cli("run --stop-after 1"), 0)
                start.assert_not_called()
