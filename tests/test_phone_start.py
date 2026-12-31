"""Foreground phone starts use a temporary profile, with no real game or network."""
import os
from pathlib import Path
from queue import Queue
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import desktop_config
from live_session import Run
import phone_game
import recovery
import remote_control as remote
import scenarios


class PhoneStartTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "desktop.json"
        self.enterContext(patch.object(desktop_config, "CONFIG", self.path))
        desktop_config.save(dict(desktop_config.DEFAULTS, desktop_mode="hyprland", fishing=True,
                                 stop_minutes=0, vip=True, sell_every=37, auto_craft=True,
                                 strange_controller=True, biome_randomizer=True, keep_aura=2,
                                 discord=True, webhook_url="private-webhook", private_server="private-server"))
        self.original = self.path.read_bytes()
        self.target = self.focused = phone_game.Target(345, "0x1234")
        self.w = SimpleNamespace(
            config=desktop_config.load(), closing=False, child=None, stop_requested=False, last_error=None,
            background=SimpleNamespace(host=None, busy=False), recovery=recovery.Recovery({}),
            session=SimpleNamespace(run=Run(), refresh=Mock()), stop=Mock(),
            _launch_worker=Mock(side_effect=self.launch), _running_controls=Mock(),
            caught=Mock(), sold=Mock(), status=Mock(), feedback=Mock(), biome=Mock(),
        )
        self.candidate = self.enterContext(patch.object(phone_game, "candidate", return_value=self.target))
        self.enterContext(patch.object(phone_game, "foreground",
                                       side_effect=lambda w, target: w is self.w and target == self.focused))
        self.enterContext(patch.object(scenarios, "Sequence", side_effect=AssertionError("background launch")))

    def launch(self):
        self.env = self.w.recovery.environment({})
        self.w.child = Mock()
        self.w.child.poll.return_value = None

    def arm(self, *, repeat=False):
        _, modes = remote.modes(self.w.config)
        return remote.Session(self.w, True, False, selected=next(iter(modes)), minutes=120,
                              repeat=repeat, target=self.target)

    def finish(self):
        self.w.child = None
        self.w.session.run.stop()

    def test_worker_rechecks_binding_and_never_waits_for_a_different_window(self):
        import app
        import contextlib
        import io
        plan = scenarios.PhonePlan(self.arm().step, self.target)
        env = plan.environment({})
        for focused in (False, True):
            with (self.subTest(focused=focused), patch.dict(os.environ, env),
                  patch.object(app.sys, "argv", ["macro", "run", "--desktop-config"]),
                  patch.object(app.signal, "signal"), patch.object(app.game, "ABORT", False),
                  patch.object(app.game.desktop, "background", False, create=True),
                  patch.object(app.game.desktop, "commands", ()), patch.object(app.game.desktop, "close"),
                  patch.object(phone_game, "active", return_value=focused) as active,
                  patch.object(app, "run_instance", return_value=0) as run, patch.object(app, "say")):
                if focused:
                    self.assertEqual(app.main(), 0)
                    args = run.call_args.args[0]
                    self.assertEqual(args.phone_target, self.target)
                    self.assertEqual(args.wait, 0)
                    self.assertTrue(args.fishing)
                    self.assertFalse(args.strange_controller or args.biome_randomizer)
                    self.assertEqual(args.stop_at, plan.stop_ns)
                else:
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                        app.main()
                    run.assert_not_called()
                active.assert_called_once_with(self.target)

    def test_isolated_worker_receives_original_target_deadline_and_safe_copy(self):
        session = self.arm()
        start = time.monotonic_ns()
        session.act("/start")
        end = time.monotonic_ns()
        self.w._launch_worker.assert_called_once()
        self.assertIsInstance(self.w.recovery, scenarios.StepPlan)
        self.assertEqual(self.env["NLMACRO_SCENARIO"], "1")
        self.assertEqual(phone_game.parse(self.env["NLMACRO_PHONE_TARGET"]), self.target)
        deadline = int(self.env[recovery.TIMER])
        self.assertEqual(self.w.recovery.stop_ns, deadline)
        duration = 120 * 60_000_000_000
        self.assertLessEqual(start + duration, deadline)
        self.assertLessEqual(deadline, end + duration)
        with patch.dict(os.environ, self.env):
            cfg = scenarios.worker_config()
        self.assertTrue(cfg["fishing"] and cfg["vip"])
        self.assertEqual((cfg["sell_every"], cfg["stop_minutes"]), (37, 120))
        self.assertTrue(remote.safe_mode(cfg))
        self.assertFalse(any(cfg[k] for k in ("unequip_once", "discord", "private_server",
                                              "webhook_url", "auto_rejoin")))
        self.finish()
        session.act("/start")
        self.w._launch_worker.assert_called_once()
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_focus_loss_and_window_replacement_do_not_consume_one_start(self):
        session = self.arm()
        original_plan = self.w.recovery
        for focused in (None, phone_game.Target(346, self.target.address),
                        phone_game.Target(self.target.pid, "0x9999")):
            with self.subTest(focused=focused):
                self.focused = focused
                self.candidate.return_value = focused or self.target
                session.act("/start")
                self.w._launch_worker.assert_not_called()
                self.assertIs(self.w.recovery, original_plan)
                self.assertEqual(session.step.minutes, 120)
        self.candidate.return_value = self.focused = self.target
        session.act("/start")
        self.w._launch_worker.assert_called_once()

    def test_start_permission_and_revocation(self):
        remote.Session(self.w, False, False).act("/start")
        for command in ("/stop", "/disarm"):
            session = self.arm()
            session.act(command)
            session.act("/start")
        self.w._launch_worker.assert_not_called()
        self.w.stop.assert_called_once()

    def test_start_cannot_interrupt_a_transition_between_scenario_workers(self):
        session = self.arm()
        self.w.scenario_studio = SimpleNamespace(active=True)
        session.act("/start")
        self.w._launch_worker.assert_not_called()
        self.assertIsNotNone(session.step)
        self.w.scenario_studio.active = False
        session.act("/start")
        self.w._launch_worker.assert_called_once()

    def test_refuse_new_game_before_authorization_and_foreground_screenshots(self):
        self.candidate.return_value = phone_game.Target(346, self.target.address)
        with self.assertRaises(ValueError):
            self.arm()
        self.candidate.return_value = self.target
        _, modes = remote.modes(self.w.config)
        with self.assertRaises(ValueError):
            remote.Session(self.w, True, True, selected=next(iter(modes)), minutes=120, target=self.target)
        self.w._launch_worker.assert_not_called()

    def test_failed_spawn_keeps_permission_and_previous_session_intact(self):
        session = self.arm()
        previous = self.w.recovery
        self.w.last_error = "old error"
        self.w._launch_worker.side_effect = OSError("test failure")
        session.incoming.put((["/start"], Queue(), time.monotonic(), None))
        session.tick(Mock())
        self.w._launch_worker.assert_called_once()
        self.assertIs(self.w.recovery, previous)
        self.assertEqual(self.w.last_error, "old error")
        self.assertFalse(self.w.session.run.running)
        self.w._launch_worker.side_effect = self.launch
        session.act("/start")
        self.assertIsNotNone(self.w.child)

    def test_repeat_needs_idle_worker_and_explicit_permission_until_disarmed(self):
        session = self.arm(repeat=True)
        session.act("/start")
        first = self.w.recovery
        session.act("/start")
        self.w._launch_worker.assert_called_once()
        self.finish()
        session.act("/start")
        self.assertIsNot(self.w.recovery, first)
        self.assertEqual(self.w._launch_worker.call_count, 2)
        self.finish()
        session.act("/disarm")
        session.act("/start")
        self.assertEqual(self.w._launch_worker.call_count, 2)
