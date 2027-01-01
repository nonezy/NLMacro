"""Simulated phone commands. Never contacts Discord or a game client."""
import os
from queue import Queue
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock, call

from desktop_config import DEFAULTS
from live_session import Run
import remote_control as remote
import recovery


OWNER = "123456789123456789"
CHANNEL = "123456789987654321"
DM = dict(id=CHANNEL, type=1, recipients=[{"id": OWNER}])
NOW = 1_800_000_000
discord_request = remote.request


def msg(command, seconds=0, **changes):
    snowflake = str((int((NOW + seconds) * 1000) - 1420070400000) << 22)
    return dict(id=snowflake, channel_id=CHANNEL, author={"id": OWNER}, content=command, type=0) | changes


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(remote, "request", return_value=[]))
        self.now = self.enterContext(patch.object(remote.time, "time", return_value=NOW))
        self.box = remote.Inbox(OWNER, DM)
        self.now.return_value = NOW + 10

    def test_bad_dm(self):
        for bad in (dict(type=3), dict(recipients=[{"id": CHANNEL}]), dict(id="1/2")):
            with self.assertRaises(ValueError):
                remote.Inbox(OWNER, DM | bad)

    def test_reject_older_untrusted_and_unknown(self):
        self.api.return_value = [
            msg("/start", -1), msg("/start", 1, author=dict(id=CHANNEL)),
            msg("/start", 2, author=dict(id=OWNER, bot=True)), msg("/start", 3, guild_id=CHANNEL),
            msg("/start", 4, webhook_id=OWNER), msg("/start", 5, edited_timestamp="edited"),
            msg("/start", 6, channel_id=OWNER), msg("/start foo", 7), msg("/stop", 8, type=1),
        ]
        self.assertEqual(self.box.poll(), [])

    def test_no_replay(self):
        self.api.return_value = [msg("/status", 1)]
        self.assertEqual(self.box.poll(), ["/status"])
        self.assertEqual(self.box.poll(), [])
        self.now.return_value = NOW + 60
        self.api.return_value = [msg("/start", 2)]
        self.assertEqual(self.box.poll(), [])

    def test_stop_priority(self):
        self.api.return_value = [msg("/start", 5), msg("/stop", 3)]
        self.assertEqual(self.box.poll(), ["/stop"])
        self.assertEqual(self.box.poll(), [])

    def test_recovery_after_a_long_outage_keeps_only_authenticated_stop_and_disarm(self):
        for delay in (24, 60, 125):
            with self.subTest(delay=delay):
                self.api.return_value = []
                self.now.return_value = NOW
                inbox = remote.Inbox(OWNER, DM)
                self.now.return_value += delay
                self.api.return_value = [
                    msg("/stop", -1), msg("/stop", 1), msg("/disarm", 2),
                    msg("/stop", 3, author={"id": CHANNEL}), msg("/stop", 4, edited_timestamp="edited"),
                    msg("/profile Day", 5), msg("/start", delay - 1)]
                self.assertEqual(inbox.poll(), ["/stop", "/disarm"])
                self.assertEqual(inbox.stop_sent, NOW + 1)
                self.assertEqual(inbox.poll(), [])
                self.assertIsNone(inbox.stop_sent)

    def test_old_controls_do_not_cross_connections(self):
        self.api.return_value = [msg("/stop", -2), msg("/disarm", -1)]
        self.assertEqual(self.box.poll(), [])

    def test_batch_is_chronological_authenticated_and_not_replayed(self):
        self.api.return_value = [msg("/start", 5), msg("/profile Private", 2, author={"id": CHANNEL}),
                                 msg("/profiles", 1), msg("/profile Квесты на ночь", 4), msg("/stats", 7),
                                 msg("/rejoin now", 6, application_id=OWNER), msg("/start extra", 3)]
        self.assertEqual(self.box.poll(), ["/profiles", "/profile Квесты на ночь", "/start", "/stats"])
        self.assertEqual(self.box.poll(), [])

    def test_stop_and_disarm_prevent_mutations_in_same_batch(self):
        self.api.return_value = [msg("/start", 7), msg("/stop", 8), msg("/status", 1), msg("/screenshot", 2),
                                 msg("/stop", 3), msg("/disarm", 4), msg("/rejoin now", 5)]
        self.assertEqual(self.box.poll(), ["/stop", "/disarm", "/status"])
        self.api.return_value = [msg("/disarm", 9), msg("/start", 10)]
        self.assertEqual(self.box.poll(), ["/disarm"])

    def test_429_uses_discord_delay_without_exposing_credentials_or_response(self):
        with patch.object(remote, "HTTPSConnection") as https:
            response = https.return_value.getresponse.return_value
            response.status = 429
            response.getheader.return_value = "7"
            for data, expected in ((b'{"retry_after": 4.1}', 5), (b'{"retry_after": -1}', 7), (b'no body', 7)):
                response.read.return_value = data
                with self.assertRaises(remote.DiscordError) as ctx:
                    discord_request("/users/@me/channels", token="test-secret")
                self.assertEqual(ctx.exception.status, 429)
                self.assertEqual(ctx.exception.delay, expected)
                self.assertNotIn("test-secret", str(ctx.exception))

    def test_token_not_passed_to_children(self):
        with patch.object(remote, "_token", ""), patch.object(remote, "_owner", ""), \
                patch.dict(os.environ, {remote.OWNER_KEY: OWNER, remote.TOKEN_KEY: "local-test"}):
            remote.prepare()
            self.assertNotIn(remote.TOKEN_KEY, os.environ)
            self.assertNotIn(remote.OWNER_KEY, os.environ)

    def test_request_refuses_redirect(self):
        with patch.object(remote, "HTTPSConnection") as https:
            conn = https.return_value
            conn.getresponse.return_value.status = 302
            with self.assertRaises(OSError):
                discord_request("/users/@me/channels", {"recipient_id": OWNER})
            https.assert_called_once_with("discord.com", timeout=6)
            self.assertIn(remote.season.VERSION, conn.request.call_args.kwargs["headers"]["User-Agent"])
            conn.close.assert_called_once()


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.host = Mock(environment={"DISPLAY": ":10"})
        self.w = SimpleNamespace(session=SimpleNamespace(run=Run()), stop=Mock(), closing=False, stop_requested=False,
                                 child=None, background=SimpleNamespace(host=self.host, busy=False))
        self.profile = dict(DEFAULTS, biome_randomizer=False, strange_controller=False, stop_minutes=45)
        self.modes = self.enterContext(patch.object(remote.profiles, "read", return_value={}))
        self.saved = self.enterContext(patch.object(remote.desktop_config, "load", return_value=self.profile))

    def test_personal_bot_stops_the_original_run_after_reconnect(self):
        self.w.child = Mock()
        self.w.session.run.started = 70
        session = remote.Session(self.w, True, False, repeat=True, owner=OWNER, token="test-secret")
        enqueue = session.incoming.put

        def dispatch(item):
            enqueue(item)
            session.tick(Mock())

        commands = [msg("/stop", 1), msg("/disarm", 2), msg("/start", 23)]
        with (patch.object(remote.time, "monotonic", return_value=100),
              patch.object(remote.time, "time", side_effect=[NOW, NOW + 24, NOW + 24, NOW + 24, NOW + 24]),
              patch.object(remote, "request", side_effect=[DM, [], OSError(), commands, {}]) as api,
              patch.object(session.cancel, "wait", side_effect=[False, False, True]),
              patch.object(session.incoming, "put", side_effect=dispatch)):
            session.serve()
        self.w.stop.assert_called_once()
        self.assertFalse(session.step or session.repeat)
        reply = api.call_args.args[1]["content"]
        self.assertIn("Stop requested", reply)
        self.assertIn(remote.DISARMED, reply)

    def test_reconnected_stop_cannot_hit_a_new_run_and_disarm_still_applies(self):
        self.w.child = Mock()
        self.w.session.run.started = 95
        session = remote.Session(self.w, True, False, repeat=True)
        enqueue = session.incoming.put

        def dispatch(item):
            enqueue(item)
            session.tick(Mock())

        with (patch.object(remote.time, "monotonic", return_value=100),
              patch.object(remote.time, "time", return_value=NOW + 24),
              patch.object(session.incoming, "put", side_effect=dispatch)):
            result = session.answer(["/stop", "/disarm"], stop_sent=NOW + 1)
        self.assertIn(remote.STOP_CHANGED, result[0]["content"])
        self.assertIn(remote.DISARMED, result[0]["content"])
        self.assertIsNone(session.step)
        self.assertFalse(session.repeat)
        self.w.stop.assert_not_called()

    def test_disarm_is_effective_even_if_tk_does_not_reply(self):
        session = remote.Session(self.w, True, False, repeat=True)
        with patch.object(remote, "Queue") as response:
            response.return_value.get.side_effect = remote.Empty
            result = session.answer(["/stop", "/disarm"])
        self.assertIn(remote.STOP_EXPIRED, result[0]["content"])
        self.assertIn(remote.DISARMED, result[0]["content"])
        with patch("scenarios.Sequence") as launch:
            self.assertIn("Unavailable", session.act("/start"))
            launch.assert_not_called()
        self.assertIsNone(session.step)
        self.assertFalse(session.repeat)

    def test_stats_separate_confirmed_spending_and_negative_net_from_sales(self):
        session = remote.Session(self.w, False, False)
        self.w.session.run.counts.update(points=1100, spent=6250, unpriced=2)
        self.assertIn("FP 1100 · Quests 0 · Spent FP 6250 · Net FP -5150 · Sales with unknown FP 2", session.act("/stats"))

    def test_start_requires_timer_and_no_spending(self):
        for setting in (dict(stop_minutes=0), dict(auto_pop=True), dict(auto_selector=True),
                        dict(auto_delivery=True), dict(biome_randomizer=True), dict(keep_aura=3)):
            self.saved.return_value = self.profile | setting
            with self.assertRaises(ValueError):
                remote.Session(self.w, True, False)

    def test_one_shot_start(self):
        w = remote.Session(self.w, True, False)
        with patch("scenarios.Sequence") as sequence:
            w.act("/start")
            w.act("/start")
            sequence.return_value.launch.assert_called_once()
            self.assertEqual(sequence.call_args.args[1][0].minutes, 45)

    def test_rejoin_only_reports_automatic_while_armed(self):
        session = remote.Session(self.w, False, False)
        plan = self.w.recovery = recovery.Recovery({})
        self.assertIn("inactive", session.act("/rejoin"))
        self.w.child = Mock()
        self.assertIn("inactive", session.act("/rejoin"))
        plan.config["auto_rejoin"] = True
        self.assertIn("unarmed", session.act("/rejoin"))
        plan.ticket = object()
        self.assertIn("automatic", session.act("/rejoin"))
        plan.attempts = recovery.MAX_RELAUNCHES
        plan.pending = True
        self.assertIn("pending", session.act("/rejoin"))
        plan.pending = False
        self.assertIn("exhausted", session.act("/rejoin"))
        plan.attempts = 0
        plan.stop_ns = 0
        self.assertIn("stopped", session.act("/rejoin"))
        plan.stop_ns = None
        plan.cancel.set()
        self.assertIn("stopped", session.act("/rejoin"))

    def test_stop_revokes_start(self):
        session = remote.Session(self.w, True, False)
        session.act("/stop")
        self.w.stop.assert_called_once()
        self.assertIsNone(session.step)

    def test_stop_is_cancelled_after_disconnect(self):
        session = remote.Session(self.w, False, False)
        now = remote.time.monotonic()
        session.incoming.put((["/stop"], Queue(), now, remote.StopRequest(None, now)))
        session.cancel.set()
        session.tick(Mock())
        self.w.stop.assert_not_called()

    def test_no_start_or_preview_on_new_display(self):
        session = remote.Session(self.w, True, True)
        self.w.background.host = Mock()
        self.assertIn("Unavailable", session.act("/start"))
        self.w.child = Mock()
        self.w.session.run.start()
        self.assertIn("Unavailable", session.act("/screenshot"))

    def test_preview_requires_opt_in_and_running_game_and_rate_limit(self):
        self.assertIn("Unavailable", remote.Session(self.w, False, True).act("/screenshot"))
        self.w.child = Mock()
        self.w.child.poll.return_value = None
        self.w.session.run.start()
        self.assertIn("Unavailable", remote.Session(self.w, False, False).act("/screenshot"))
        session = remote.Session(self.w, False, True)
        self.assertEqual(session.act("/screenshot"), remote.Preview(self.w.child, self.host.environment))
        self.assertIn("Unavailable", session.act("/screenshot"))

    def test_preview_refused_while_stopping_or_after_exit(self):
        self.w.child = Mock()
        self.w.child.poll.return_value = None
        self.w.session.run.start()
        session = remote.Session(self.w, False, True)
        self.w.stop_requested = True
        self.assertIn("Unavailable", session.act("/screenshot"))
        self.w.stop_requested = False
        self.w.child.poll.return_value = 0
        self.assertIn("Unavailable", session.act("/screenshot"))

    def test_preview_rechecked_before_sending(self):
        def dispatch(item):
            command, reply, _, _ = item
            if reply is not None:
                reply.put([session.act(cmd) for cmd in command])

        def capture(env):
            self.assertEqual(env, self.host.environment)
            if change == "stop":
                self.w.stop_requested = True
            if change == "restart":
                self.w.child = Mock()
                self.w.child.poll.return_value = None
            if change == "display":
                self.w.background.host = Mock()
            return b"test-frame"

        for change in ("none", "stop", "restart", "display"):
            self.w.background.host = self.host
            self.w.stop_requested = False
            self.w.child = Mock()
            self.w.child.poll.return_value = None
            self.w.session.run.start()
            session = remote.Session(self.w, False, True)
            with (self.subTest(change=change), patch.object(remote, "Inbox") as inbox,
                  patch.object(remote, "request") as request, patch.object(remote, "capture", side_effect=capture) as grab,
                  patch.object(session.cancel, "wait", side_effect=[False, True]),
                  patch.object(session.incoming, "put", side_effect=dispatch)):
                inbox.return_value.poll.return_value = ["/screenshot"]
                session.serve()
                grab.assert_called_once_with(self.host.environment)
                if change == "none":
                    self.assertEqual(request.call_args.args[-1], b"test-frame")
                else:
                    request.assert_called_once()  # Only the initial DM lookup.

    def test_invalid_preview(self):
        with patch.object(remote.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=b"logs")):
            with self.assertRaises(ValueError):
                remote.capture({})

    def test_preview_never_on_unconfirmed_job(self):
        with patch("nested_desktop.NestedDesktop") as desktop, patch("biome.BiomeLog"), \
                patch("biome.player_sources"), patch("biome.live_game", return_value=None):
            self.assertEqual(remote.preview(), 1)
            desktop.return_value.grab.assert_not_called()
            desktop.return_value.close.assert_called_once()

    def test_help_profile_and_stats_never_show_credentials(self):
        self.profile.update(webhook_url="hook-secret", private_server="server-secret")
        session = remote.Session(self.w, True, True, owner=OWNER, token="test-secret")
        self.w.session.run.counts.update(caught=7, sold=3, points=122, claimed=1)
        self.assertEqual(session.act("/stats"), "Caught 7 · Sold 3 · FP 122 · Quests 1 · Spent FP 0 · Net FP 122")
        self.assertIn("NLMacro", session.act("/status"))
        self.assertIn("/profile <name>", session.act("/help"))
        self.assertIn("/rejoin now", session.act("/help"))
        self.assertIn("45 min", session.act("/profile"))
        for cmd in ("/help", "/status", "/profile", "/profiles", "/profile test-secret"):
            result = session.act(cmd)
            self.assertNotIn("secret", result)
            self.assertNotIn(OWNER, result)
        self.assertNotIn("webhook_url", session.step.profile)

    def test_selected_profile_is_frozen_and_only_applied_to_next_safe_start(self):
        import scenarios
        self.modes.return_value = {"На ночь": self.profile | {"fishing": False, "memory_match": True},
                                   "Blocked": self.profile | {"strange_controller": True}}
        session = remote.Session(self.w, True, False, minutes="32")
        self.assertIn("На ночь", session.act("/profiles"))
        self.assertNotIn("Blocked", session.act("/profiles"))
        original = session.step
        self.assertIn("unavailable", session.act("/profile Blocked"))
        self.assertIs(session.step, original)
        self.modes.return_value["На ночь"]["memory_match"] = False
        self.w.child = Mock()
        self.assertIn("memory_match", session.act("/profile На ночь"))
        self.assertIn("Unavailable", session.act("/start"))
        self.w.child = None
        with patch("scenarios.Sequence") as sequence:
            session.act("/start")
        step = sequence.call_args.args[1][0]
        self.assertEqual(step.name, "На ночь")
        self.assertEqual(step.minutes, 32)
        effective = scenarios.step_config(step.profile, step.minutes)
        self.assertTrue(effective["memory_match"])
        self.assertFalse(any(effective[k] for k in ("unequip_once", "fishing", "discord", "auto_rejoin",
                                                   "biome_randomizer", "strange_controller", *remote.season.RESOURCE_ACTIONS)))
        self.assertNotIn("На ночь", session.act("/profiles"))
        self.assertFalse(self.profile["memory_match"])

    def test_named_mode_is_explicit_and_never_uses_saved_spending_actions(self):
        self.modes.return_value = {"Pure": dict(self.profile)}
        self.profile.update(auto_craft=True, strange_controller=True, stop_minutes=0)
        session = remote.Session(self.w, True, False, selected="Pure", minutes=90)
        self.assertEqual(session.step.name, "Pure")
        self.assertNotIn("auto_craft", session.step.profile)
        self.assertFalse(session.step.profile["strange_controller"])
        for bad in ("", "0", 1441, "10.5"):
            with self.assertRaises(ValueError):
                remote.Session(self.w, True, False, selected="Pure", minutes=bad)

    def test_explicit_safe_copy_can_be_prepared_without_changing_normal_settings(self):
        import scenarios
        self.profile.update(auto_craft=True, strange_controller=True, keep_aura=2, sell_every=77)
        original = self.profile.copy()
        name, modes = remote.modes(self.profile)
        self.assertIsNone(name)
        self.assertEqual(len(modes), 1)
        with self.assertRaises(ValueError):
            remote.Session(self.w, True, False)
        session = remote.Session(self.w, True, False, selected=next(iter(modes)))
        effective = scenarios.step_config(session.step.profile, session.step.minutes)
        self.assertTrue(remote.safe_mode(effective))
        self.assertEqual(effective["sell_every"], 77)
        self.assertFalse(effective["unequip_once"])
        self.assertEqual(self.profile, original)

    def test_repeated_starts_need_opt_in_and_disarm_is_final(self):
        with patch("scenarios.Sequence") as sequence:
            off = remote.Session(self.w, False, False, repeat=True)
            self.assertIn("Unavailable", off.act("/start"))
            session = remote.Session(self.w, True, False, repeat=True)
            session.act("/start")
            session.act("/stop")
            self.assertIn("repeat", session.act("/profile"))
            session.act("/start")
            self.assertEqual(sequence.return_value.launch.call_count, 2)
            session.act("/disarm")
            session.act("/profile X")
            self.assertIn("Unavailable", session.act("/start"))
            self.assertFalse(session.repeat)
            self.assertIsNone(session.step)

    def test_local_rejoin_permission_is_separate_and_requires_active_recovery(self):
        self.w.child = Mock()
        self.w.child.poll.return_value = None
        plan = self.w.recovery = recovery.Recovery({})
        plan.config["auto_rejoin"] = True
        plan.ticket = object()
        request = self.w.request_remote_rejoin = Mock(return_value=True)
        session = remote.Session(self.w, False, False)
        self.assertIn("not allowed", session.act("/rejoin now"))
        allowed = remote.Session(self.w, False, False, rejoin=True)
        self.assertIn("automatic", allowed.act("/rejoin"))
        self.assertIn("automatic", allowed.act("/rejoin status"))
        plan.pending = True
        self.assertIn("pending", allowed.act("/rejoin now"))
        plan.pending = False
        self.w.stop_requested = True
        self.assertIn("stopped", allowed.act("/rejoin now"))
        request.assert_not_called()
        self.w.stop_requested = False
        self.assertEqual(allowed.act("/rejoin now"), "Rejoin requested.")
        request.assert_called_once_with()
        request.return_value = False
        self.assertIn("unavailable", allowed.act("/rejoin now"))
        allowed.cancel.set()
        self.assertEqual(allowed.act("/rejoin now"), "Disconnected.")
        self.assertEqual(request.call_count, 2)

    def test_expired_command_cannot_run(self):
        session = remote.Session(self.w, True, False)
        now = remote.time.monotonic() - remote.STOP_WAIT - 1
        reply = Queue()
        session.incoming.put((["/stop"], reply, now, remote.StopRequest(None, now)))
        session.tick(Mock())
        self.w.stop.assert_not_called()
        self.assertEqual(reply.get_nowait(), [remote.STOP_EXPIRED])

    def test_bad_profile_cannot_trigger_start_in_same_batch(self):
        session = remote.Session(self.w, True, False)
        reply = Queue()
        session.incoming.put((["/profile Missing", "/start", "/status"], reply, remote.time.monotonic(), None))
        with patch("scenarios.Sequence") as sequence:
            session.tick(Mock())
            sequence.assert_not_called()
        lines = reply.get_nowait()
        self.assertIn("skipped", lines[1])
        self.assertIn("NLMacro", lines[2])

    def test_failed_selection_blocks_future_batches_and_repeat_until_success(self):
        self.modes.return_value = {"Test": self.profile}
        session = remote.Session(self.w, True, False, repeat=True)
        with patch("scenarios.Sequence") as sequence:
            session.act("/profile Misspelled")
            self.assertIn("blocked", session.act("/profile"))
            session.act("/stop")
            session.act("/profiles")
            self.assertIn("skipped", session.act("/start"))
            sequence.assert_not_called()
            self.assertIn("Test", session.act("/profile Test"))
            session.act("/start")
            sequence.return_value.launch.assert_called_once()

    def test_failed_poll_revokes_start_even_if_the_dm_is_still_fresh(self):
        session = remote.Session(self.w, True, False, repeat=True, owner=OWNER, token="test-secret")
        self.assertTrue(session.step)
        enqueue = session.incoming.put

        def dispatch(item):
            enqueue(item)
            session.tick(Mock())

        with (patch.object(remote.time, "time", side_effect=[NOW, NOW + 4]),
              patch.object(remote, "request", side_effect=[DM, [], OSError(), [msg("/start", 3)], {}]) as api,
              patch.object(session.cancel, "wait", side_effect=[False, False, True]),
              patch.object(session.incoming, "put", side_effect=dispatch),
              patch("scenarios.Sequence") as sequence):
            session.serve()
        sequence.assert_not_called()
        self.assertIn("Start is off", api.call_args.args[1]["content"])
        self.assertFalse(session.step or session.repeat)

    def test_poll_reconnect_backoff_preserves_watermark(self):
        session = remote.Session(self.w, False, False, owner=OWNER, token="test-secret")
        with (patch.object(remote, "request", side_effect=[OSError("test-secret"), DM, [], OSError(),
                                                           remote.DiscordError(503), [], []]) as api,
              patch.object(session.cancel, "wait", side_effect=[False, False, False, False, False, True]) as wait):
            session.serve()
        self.assertIsNone(session.failure)
        self.assertEqual(wait.call_args_list, [call(3), call(3), call(3), call(6), call(3), call(3)])
        self.assertEqual(api.call_count, 7)
        for args in api.call_args_list:
            self.assertEqual(args.kwargs["token"], "test-secret")
        self.assertNotIn("test-secret", str(list(session.incoming.queue)))
        self.assertEqual(sum("limit=1" == c.args[0].partition("?")[2] for c in api.call_args_list), 1)

    def test_rate_limit_retries_reply_only_once_and_never_repeats_local_actions(self):
        session = remote.Session(self.w, False, False, owner=OWNER, token="test-secret")
        def dispatch(item):
            commands, reply, _, _ = item
            if reply is not None:
                reply.put([session.act(cmd) for cmd in commands])
        clock = [0]

        def advance(delay):
            clock[0] += delay
            return clock[0] >= 21

        with (patch.object(remote.time, "time", return_value=NOW),
              patch.object(remote.time, "monotonic", side_effect=lambda: clock[0]),
              patch.object(remote, "request", side_effect=[DM, [], [msg("/stop")],
                                                           remote.DiscordError(429, 13), [], [], [], [], [], {}]) as api,
              patch.object(session.cancel, "wait", side_effect=advance) as wait,
              patch.object(session.incoming, "put", side_effect=dispatch)):
            session.serve()
        self.w.stop.assert_called_once()
        self.assertEqual(wait.call_args_list, [call(3)] * 7)
        self.assertEqual(api.call_args_list[-1], api.call_args_list[3])
        for request in api.call_args_list[4:-1]:
            self.assertIn("?after=", request.args[0])
        self.assertEqual(api.call_args.args[1]["allowed_mentions"]["parse"], [])

    def test_ambiguous_failed_post_is_not_resent(self):
        session = remote.Session(self.w, False, False, owner=OWNER, token="test-secret")
        with (patch.object(remote.time, "time", return_value=NOW),
              patch.object(remote, "request", side_effect=[DM, [], [msg("/stop")],
                                                           OSError("timeout"), [msg("/stop")]]) as api,
              patch.object(session.cancel, "wait", side_effect=[False, False, True]),
              patch.object(session, "answer", return_value=({"content": "ok"}, None, None)) as answer):
            session.serve()
        answer.assert_called_once_with(["/stop"], stop_sent=NOW)
        self.assertIn("?after=", api.call_args.args[0])

    def test_auth_failure_and_bad_dm_release_controls_and_hide_http_data(self):
        for error in (remote.DiscordError(401), remote.DiscordError(403), DM | {"type": 3}):
            session = remote.Session(self.w, False, False, owner=OWNER, token="test-secret")
            with (patch.object(remote, "request", side_effect=[error]), patch.object(session.cancel, "wait") as wait):
                session.serve()
            wait.assert_not_called()
            self.assertTrue(session.failure)
            self.assertNotIn("test-secret", session.failure)
            self.assertNotIn(OWNER, session.failure)


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs nested X11")
class DialogTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from tkinter import ttk
        import remote_dialog
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.w = SimpleNamespace(root=self.root, closing=False, child=None,
                                 background=SimpleNamespace(host=Mock(), busy=False))
        self.profile = dict(DEFAULTS, biome_randomizer=False, strange_controller=False, stop_minutes=45)
        self.enterContext(patch.object(remote.desktop_config, "load", return_value=self.profile))
        self.enterContext(patch.object(remote.profiles, "read", return_value={"Test": self.profile}))
        self.enterContext(patch.object(remote_dialog.threading, "Thread", side_effect=self.thread))
        self.enterContext(patch.object(remote_dialog.phone_cloud, "load", return_value=None))
        self.enterContext(patch.object(remote, "_owner", ""))
        self.enterContext(patch.object(remote, "_token", ""))
        self.saved = self.enterContext(patch.object(remote.desktop_config, "write_json"))
        self.api = self.enterContext(patch.object(remote, "request", side_effect=remote.DiscordError(401)))
        remote.show(self.w)
        self.dialog = self.w.remote_dialog
        self.dialog.update_idletasks()
        widgets = self.dialog.winfo_children()[0].winfo_children()
        widgets[0].children["personal"].invoke()
        self.owner, self.token, self.timer = [item for item in widgets if type(item) is ttk.Entry]
        self.selector, = [item for item in widgets if type(item) is ttk.Combobox]
        self.control, = [item for item in widgets if type(item) is ttk.Button]
        self.start, self.repeat, self.rejoin, self.images = [item for item in widgets if type(item) is ttk.Checkbutton]

    def thread(self, *, target, daemon):
        self.session = target.__self__
        return SimpleNamespace(start=target)

    def test_development_notice_is_visible_for_both_bots(self):
        from tkinter import ttk
        panel = self.dialog.winfo_children()[0]
        for name in ("shared", "personal"):
            panel.winfo_children()[0].children[name].invoke()
            self.dialog.update_idletasks()
            notices = [c.cget("text") for c in panel.winfo_children()
                       if isinstance(c, ttk.Label) and c.winfo_ismapped()]
            self.assertTrue(any(remote.text("В разработке", "In development") in s and "Stop" in s
                                for s in notices))

    def test_ephemeral_credentials_and_manual_retry(self):
        self.assertTrue(self.token.cget("show"))
        self.assertFalse(int(self.token.cget("exportselection")))
        self.control.invoke()
        self.api.assert_not_called()
        self.owner.insert(0, OWNER)
        self.token.insert(0, "test-secret-for-bot-auth")
        self.control.invoke()
        self.assertTrue(self.session.failure)
        self.assertTrue(self.session.cancel.is_set())
        self.assertEqual(self.control.cget("text"), remote.text("Повторить подключение", "Retry connection"))
        self.assertNotIn("disabled", self.token.state())
        self.token.delete(0, "end")
        self.token.insert(0, "different-local-test-token")
        with patch.object(remote.Session, "serve", lambda self: None):
            self.control.invoke()
        self.assertEqual(self.session.token, "different-local-test-token")
        self.assertEqual(self.session.owner, OWNER)
        self.assertFalse(self.session.cancel.is_set())
        self.assertIn("disabled", self.token.state())
        self.control.invoke()
        self.assertTrue(self.session.cancel.is_set())
        self.assertEqual(remote._token, "")
        self.assertNotIn(remote.TOKEN_KEY, os.environ)
        self.saved.assert_not_called()

    def test_local_permissions_and_timer_are_used_without_saving_settings(self):
        self.assertIn("disabled", self.repeat.state())
        self.start.invoke()
        self.assertNotIn("disabled", self.repeat.state())
        self.repeat.invoke()
        self.images.invoke()
        self.rejoin.invoke()
        self.selector.set("Test")
        self.timer.delete(0, "end")
        self.timer.insert(0, "125")
        self.owner.insert(0, OWNER)
        self.token.insert(0, "test-secret-for-bot-auth")
        with patch.object(remote.Session, "serve", lambda self: None):
            self.control.invoke()
        self.assertTrue(self.session.images)
        self.assertTrue(self.session.repeat)
        self.assertTrue(self.session.rejoin)
        self.assertEqual(self.session.step.name, "Test")
        self.assertEqual(self.session.step.minutes, 125)
        self.assertEqual(self.profile["stop_minutes"], 45)
        self.saved.assert_not_called()
