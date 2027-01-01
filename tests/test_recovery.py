from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import biome
import desktop_config
import game
from linux_desktop import Window
from private_server import PLACE_ID
import recovery
from roblox_session import RobloxSession


JOB = "12345678-1234-1234-1234-123456789abc"
LINK = f"https://www.roblox.com/games/{PLACE_ID}?privateServerLinkCode=testonly"
CLIENT = "nightcap"
APP_ID = recovery.CLIENTS[CLIENT]


class RecoveryTests(TestCase):
    def setUp(self):
        self.player_dir = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(biome.PLAYER_LOG_SOURCES, nightcap=self.player_dir))
        path = self.player_dir / "old_Player_123.log"
        path.write_text("test")
        self.session = RobloxSession(job=JOB, accepted=True, ready=True)
        self.log = SimpleNamespace(session=self.session, path=path, identity=(path.stat().st_dev, path.stat().st_ino))
        self.config = dict(desktop_config.DEFAULTS, auto_rejoin=True, private_server=LINK, stop_minutes=2)
        self.enterContext(patch.object(desktop_config, "load", return_value=self.config))
        self.active = self.enterContext(patch.object(recovery, "active_clients", return_value=[APP_ID]))
        self.launch = self.enterContext(patch.object(recovery.subprocess, "Popen"))
        self.plan = recovery.Recovery(self.config)
        self.ticket = self.plan.ticket = recovery.confirmed_ticket(CLIENT, LINK, self.log, self.session)
        self.assertIsNotNone(self.ticket)

    def test_share_link_fails_with_a_specific_reason_and_no_secret(self):
        for route in ("share", "share-links"):
            share = f"https://www.roblox.com/{route}?code=private123&type=Server"
            reason = recovery.unavailable_reason("nightcap", share)
            self.assertIn("privateServerLinkCode", reason)
            self.assertNotIn("private123", reason)
            self.assertNotIn("privateServerLinkCode", recovery.unavailable_reason("sober", share))
        for other in (LINK, "", "https://example.org/"):
            self.assertNotIn("privateServerLinkCode", recovery.unavailable_reason("nightcap", other))

    def test_only_live_appearance_changes_allow_the_same_restart(self):
        appearance = dict(self.config, theme="light", language="en")
        for key, value in (("theme", "light"), ("language", "en")):
            with patch.object(desktop_config, "load", return_value=self.config | {key: value}):
                self.plan.check_config()
        with patch.object(desktop_config, "load", return_value=appearance):
            self.plan.check_config()
        for key, value in (("private_server", LINK + "2"), ("sell_every", 100), ("stop_minutes", 1),
                           ("vip", not self.config["vip"]), ("future_option", True)):
            with (self.subTest(key=key), patch.object(desktop_config, "load", return_value=appearance | {key: value}),
                  self.assertRaises(RuntimeError)):
                self.plan.check_config()

    def test_requires_valid_link_and_no_spending(self):
        for config in [dict(self.config, private_server=""), dict(self.config, private_server="https://example.org"),
                       *(dict(self.config, **{key: True}) for key in recovery.RESOURCE_ACTIONS)]:
            with self.assertRaises(ValueError):
                recovery.Recovery(config)
        self.assertFalse(recovery.Recovery({}).may_retry())

    def test_client_only_armed_with_one_confirmed_native_log_and_supported_server_uri(self):
        variants = [[], [APP_ID, APP_ID], [APP_ID, "org.vinegarhq.Sober"], ["org.vinegarhq.Sober"]]
        for clients in variants:
            self.active.return_value = clients
            self.assertIsNone(recovery.confirmed_ticket(CLIENT, LINK, self.log, self.session))
        self.active.return_value = [APP_ID]
        self.assertIsNone(recovery.confirmed_ticket(CLIENT, "https://roblox.com/share?code=abc&type=Server",
                                                   self.log, self.session))
        self.log.path.unlink()
        self.assertIsNone(recovery.confirmed_ticket(CLIENT, LINK, self.log, self.session))

    def test_ticket_is_private_and_bound_to_server_client_and_file(self):
        encoded = self.ticket.encode()
        self.assertNotIn(JOB, encoded)
        self.assertNotIn("testonly", encoded)
        self.assertEqual(self.ticket, recovery.Ticket.parse(encoded))
        for bad in (encoded + " asdf", "not-json", encoded.replace(CLIENT, "other"), encoded.replace(CLIENT, "sober")):
            with self.assertRaises(ValueError):
                recovery.Ticket.parse(bad)
        self.assertTrue(self.ticket.matches(CLIENT, self.log, self.session))
        self.assertFalse(self.ticket.matches("sober", self.log, self.session))
        self.assertFalse(self.ticket.matches(CLIENT, self.log, replace(self.session, job="wrong")))
        self.assertFalse(self.ticket.matches(CLIENT, self.log, replace(self.session, accepted=False)))
        self.log.identity = (0, 0)
        self.assertFalse(self.ticket.matches(CLIENT, self.log, self.session))

    def test_stop_on_disconnect_disables_an_otherwise_authorized_relaunch(self):
        self.plan.ticket = recovery.Ticket("nightcap", recovery.job_tag(JOB), self.log.identity)
        self.assertTrue(self.plan.may_retry())
        with patch.dict(recovery.os.environ, NLMACRO_STOP_ON_DISCONNECT="1"):
            self.assertFalse(self.plan.may_retry())
        self.assertTrue(self.plan.may_retry())

    def test_manual_stop_or_expired_timer_cancels_pending_launch(self):
        self.assertTrue(self.plan.may_retry())
        self.plan.attempts = recovery.MAX_RELAUNCHES
        self.assertFalse(self.plan.may_retry())
        self.plan.attempts = 0
        self.plan.pending = True
        self.assertFalse(self.plan.may_retry())
        self.plan.pending = False
        with patch.object(recovery.time, "monotonic_ns", return_value=self.plan.stop_ns):
            self.assertFalse(self.plan.may_retry())
            self.assertEqual(self.plan.relaunch({}, False), (None, None))
        self.active.side_effect = lambda: self.plan.cancel.set() or []
        self.assertEqual(self.plan.relaunch({}, False), (None, None))
        self.launch.assert_not_called()

    def test_open_client_or_config_change_prevents_duplicate_launch(self):
        with patch.object(self.plan.cancel, "wait"), self.assertRaises(RuntimeError):
            self.plan.relaunch({}, False)
        self.active.return_value = []
        self.config["private_server"] = LINK + "other"
        with self.assertRaises(RuntimeError):
            self.plan.relaunch({}, False)
        self.launch.assert_not_called()

    def test_fresh_log_resume_preserves_stop_deadline_and_host(self):
        self.active.side_effect = [[], [APP_ID]]
        player = Mock()
        player.poll.return_value = None

        def launch(command, **kwargs):
            self.assertIn(APP_ID, command)
            self.assertIn("--nosocket=wayland", command)
            self.assertEqual(kwargs["env"]["DISPLAY"], ":99")
            self.assertTrue(command[-1].startswith("roblox://experiences/start?placeId="))
            (self.player_dir / "new_Player_123.log").write_text("new")
            return player

        self.launch.side_effect = launch
        actual, ticket = self.plan.relaunch({"DISPLAY": ":99"}, True)
        self.assertIs(actual, player)
        self.assertEqual(ticket.server, self.ticket.server)
        self.assertNotEqual(ticket.identity, self.ticket.identity)
        self.assertEqual(self.plan.environment({}, ticket)[recovery.TIMER],
                         self.plan.environment({})[recovery.TIMER])
        self.assertEqual(self.plan.environment({}, ticket)[recovery.RESUME], ticket.encode())

    def test_only_touching_old_file_does_not_authorize_restart(self):
        self.active.return_value = []
        self.launch.return_value.poll.side_effect = [None, 0]
        self.log.path.touch()
        with patch.object(self.plan.cancel, "wait"):
            player, ticket = self.plan.relaunch({}, False)
        self.assertIs(player, self.launch.return_value)
        self.assertIsNone(ticket)

    def test_wrong_job_blocks_both_auto_play_and_normal_input(self):
        stop = Event()
        args = SimpleNamespace(log_file=None, log_dir=None, auto_rejoin=True, auto_play=True,
                               resume_ticket=self.ticket, private_server=LINK)
        window = Window("game", 0, 0, 1600, 900, CLIENT)
        self.log.session = replace(self.session, menu=True, ready=False, job="wrong")
        with (patch.object(app, "BIOME_STARTUP_WAIT", 0),
              patch.object(game.desktop, "foreground", return_value=window),
              patch.object(game.desktop, "arm") as arm,
              patch.object(app.PlayButton, "check") as play):
            self.assertEqual(app.run_game_session(args, stop, self.log, Mock(), None, None, {}, 0), 1)
            play.assert_not_called()
            self.log.session = replace(self.session, job="wrong")
            self.assertEqual(app.run_game_session(args, stop, self.log, Mock(), None, None, {}, 0), 1)
            arm.assert_not_called()

    def test_same_ready_server_authorizes_runner_and_records_rejoin(self):
        stop, record = Event(), Mock()
        args = SimpleNamespace(log_file=None, log_dir=None, auto_rejoin=True, auto_play=False,
                               resume_ticket=self.ticket, private_server=LINK, hold_biome=())
        window = Window("game", 0, 0, 1600, 900, CLIENT)
        with (patch.object(app, "_DESKTOP_PROGRESS", True), patch("builtins.print") as output,
              patch.object(game.desktop, "foreground", return_value=window),
              patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "close"),
              patch.object(app, "run_game_actions", side_effect=lambda *a, **k: stop.set())):
            self.assertEqual(app.run_game_session(args, stop, self.log, Mock(), None, None, {}, 0, record=record), 0)
            output.assert_called_once_with(recovery.READY + self.ticket.encode(), flush=True)
            record.assert_called_once_with("rejoin")
            arm.assert_called_once_with(window)

    def test_desktop_stop_during_pending_restart_blocks_new_worker(self):
        from desktop_ui import Window as Desktop
        desktop = Desktop.__new__(Desktop)
        desktop.recovery = self.plan
        desktop.recovery.pending = True
        desktop.child = Mock()
        desktop.child.poll.return_value = 1
        desktop.status = desktop.stop_button = desktop.feedback = Mock()
        desktop.background = SimpleNamespace(host=None)
        desktop.closing = False
        desktop._launch_worker = Mock()
        desktop.stop()
        self.assertTrue(self.plan.halted())
        self.assertFalse(desktop._resume(Mock(), self.ticket, None))
        desktop._launch_worker.assert_not_called()
        desktop.child.terminate.assert_not_called()

    def test_desktop_relaunch_preserves_timer_and_replaces_dead_game_handle(self):
        from desktop_ui import Window as Desktop
        desktop = Desktop.__new__(Desktop)
        desktop.recovery = self.plan
        desktop.recovery.pending = True
        desktop.background = SimpleNamespace(host=Mock())
        desktop.closing = False
        desktop.feedback = Mock()
        desktop._launch_worker = Mock()
        player = Mock()
        player.poll.return_value = None
        deadline = self.plan.deadline
        self.assertTrue(desktop._resume(player, self.ticket, None))
        self.assertIs(desktop.background.host.player, player)
        self.assertEqual(self.plan.deadline, deadline)
        desktop._launch_worker.assert_called_once_with(self.ticket)

    def test_settings_validate_tk_integer_without_silently_disabling_timer(self):
        self.assertEqual(recovery.minutes("1440"), 1440)
        self.assertEqual(recovery.minutes("0"), 0)
        for value in (True, False, "xyz", "1441", "", 0.1, -1):
            with self.assertRaises(ValueError):
                recovery.minutes(value)
