"""Private temporary credentials, fake Tk sessions and mock HTTPS. No live service."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import desktop_config
from live_session import Run, event
import phone_cloud as cloud
import remote_control as remote


DEVICE = cloud.Device("a" * 64, "123456789123456789", "Тестовый ПК", "f" * 16)
SESSION = "b" * 32
REQUEST = "123456789987654321"
CODE = "c" * 24


def command(value, ident=REQUEST):
    return {"commands": [{"command": value, "id": ident}]}


class Isolated(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(desktop_config, "CONFIG", root / "mmacro-linux" / "test.json"))
        self.https = self.enterContext(patch.object(cloud, "HTTPSConnection"))
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.getheader.return_value = None
        self.response.status = 200
        self.response.read.return_value = b'{"ok": true}'


class PairingTests(Isolated):
    def test_dashboard_only_reads_pairing_at_initialization(self):
        w = SimpleNamespace()
        self.assertFalse(remote.dashboard(w)["paired"])
        with patch.object(cloud, "load", return_value=DEVICE) as load:
            remote.initialize_dashboard(w)
            status = remote.dashboard(w)
            self.assertEqual(status["device"], DEVICE.device)
            self.assertTrue(status["paired"])
            self.assertFalse(status["connected"] or status["connecting"] or status["start"])
            status["start"] = True
            self.assertFalse(remote.dashboard(w)["start"])
            load.assert_called_once()
        with patch.object(cloud, "load", side_effect=cloud.CloudError()):
            remote.initialize_dashboard(w)
            self.assertFalse(remote.dashboard(w)["paired"])
        self.https.assert_not_called()

    def test_pair_code_is_normalized_and_device_is_private(self):
        with patch.object(cloud, "post", return_value=asdict(DEVICE)) as api:
            paired = cloud.pair("-".join(["CCCC"] * 6))
            api.assert_called_once_with("pair", {"code": CODE})
            self.assertEqual(paired, DEVICE)
            self.assertEqual(cloud.load(), paired)
            self.assertEqual(cloud.path().name, "phone-016-beta2.json")
            self.assertEqual(cloud.path().stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(cloud.path().read_bytes()), asdict(DEVICE))
            self.assertFalse(desktop_config.CONFIG.exists())
            self.assertNotIn(DEVICE.token, repr(paired))
            with self.assertRaises(cloud.CloudError):
                cloud.pair(CODE)
            api.assert_called_once()

    def test_invalid_code_and_invalid_pairing_cannot_write(self):
        for value in ("", "x" * 24, "c-" * 24, CODE + "0", CODE[:8] + "\n" + CODE[8:]):
            with self.assertRaises(cloud.CloudError):
                cloud.pair(value)
        self.https.assert_not_called()
        for change in ({"token": "short"}, {"owner": "012"}, {"id": 123}, {"device": "\nbad"},
                       {"images": True}, {"token": []}):
            with patch.object(cloud, "post", return_value=asdict(DEVICE) | change):
                with self.assertRaises(cloud.CloudError) as error:
                    cloud.pair(CODE)
                self.assertNotIn(DEVICE.token, str(error.exception))
                self.assertFalse(cloud.path().exists())

    def test_file_failure_attempts_to_revoke_issued_token(self):
        with (patch.object(cloud, "post", side_effect=[asdict(DEVICE), {"ok": True}]) as api,
              patch.object(desktop_config, "write_json", side_effect=OSError("private")),
              self.assertRaises(cloud.CloudError)):
            cloud.pair(CODE)
        self.assertEqual(api.call_args_list[-1], call("unlink", {}, DEVICE.token))
        self.assertIsNone(cloud.load())

    def test_refuse_overexposed_file_and_symlinks(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        cloud.path().chmod(0o644)
        with self.assertRaises(cloud.CloudError):
            cloud.load()
        target = cloud.path().with_name("other")
        cloud.path().rename(target)
        target.chmod(0o600)
        cloud.path().symlink_to(target)
        with self.assertRaises(cloud.CloudError):
            cloud.load()

    def test_unlink_requires_confirmation_from_server_or_revocation(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        with patch.object(cloud, "post", side_effect=cloud.CloudError(503)), self.assertRaises(cloud.CloudError):
            cloud.unlink(DEVICE)
        self.assertEqual(cloud.load(), DEVICE)
        with patch.object(cloud, "post", side_effect=cloud.CloudError(401)):
            cloud.unlink(DEVICE)
        self.assertIsNone(cloud.load())
        replacement = cloud.Device("b" * 64, DEVICE.owner, "Other", "e" * 16)
        desktop_config.write_json(cloud.path(), asdict(replacement))
        cloud.forget(DEVICE)
        self.assertEqual(cloud.load(), replacement)

    def test_fixed_https_json_no_secret_in_path_no_redirects(self):
        cloud.post("pair", {"code": CODE})
        self.https.assert_called_once_with(cloud.HOST, timeout=7)
        request = self.conn.request.call_args
        self.assertEqual(request.args, ("POST", "/phone/pair"))
        self.assertNotIn("Authorization", request.kwargs["headers"])
        self.assertEqual(request.kwargs["headers"]["User-Agent"], "NLMacro/" + cloud.season.VERSION)
        self.assertEqual(json.loads(request.kwargs["body"]), {"code": CODE})
        cloud.post("open", {}, DEVICE.token)
        request = self.conn.request.call_args
        self.assertEqual(request.args, ("POST", "/phone/open"))
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer " + DEVICE.token)
        self.response.status = 302
        self.response.getheader.return_value = "https://invalid.local/"
        with self.assertRaises(cloud.CloudError) as error:
            cloud.post("poll", {"session": SESSION}, DEVICE.token)
        self.assertEqual(error.exception.status, 302)
        self.assertEqual(self.https.call_count, 3)
        self.assertEqual(self.conn.close.call_count, 3)
        for action, token in (("bad", DEVICE.token), ("pair", DEVICE.token), ("reply", None)):
            with self.assertRaises(cloud.CloudError):
                cloud.post(action, {}, token)
        self.assertEqual(self.https.call_count, 3)

    def test_transport_redacts_error_responses_and_cancels_stale_upload(self):
        self.conn.request.side_effect = OSError(DEVICE.token)
        with self.assertRaises(cloud.CloudError) as err:
            cloud.post("open", {}, DEVICE.token)
        self.assertNotIn(DEVICE.token, str(err.exception))
        self.conn.request.reset_mock()
        can_send = [True]
        self.conn.connect.side_effect = lambda: can_send.clear()
        cloud.post("reply", {"image": "not-a-frame"}, DEVICE.token, guard=lambda: bool(can_send))
        self.conn.request.assert_not_called()


class LocalWindow(Isolated):
    def setUp(self):
        super().setUp()
        self.host = Mock(environment={"DISPLAY": ":10"})
        self.w = SimpleNamespace(session=SimpleNamespace(run=Run()), stop=Mock(), closing=False, stop_requested=False,
                                 child=Mock(), background=SimpleNamespace(host=self.host, busy=False), feedback=Mock())
        self.w.child.poll.return_value = None
        self.host.running.return_value = True
        self.w.session.run.start()
        self.session = cloud.CloudSession(self.w, DEVICE)

    def dispatch(self, item):
        commands, reply, _, _ = item
        if reply is not None:
            reply.put([self.session.act(command) for command in commands])


class SessionTests(LocalWindow):
    def deliver_stop(self, seconds, *, before_tick=None, sent=1):
        now = 1_800_000_000
        ident = str(((now + sent) * 1000 - 1420070400000) << 22)
        self.w.session.run.started = 90
        enqueue = self.session.incoming.put

        def dispatch(item):
            enqueue(item)
            clock.return_value += seconds
            if before_tick:
                before_tick()
            self.session.tick(Mock())

        with (patch.object(remote.time, "monotonic", return_value=100) as clock,
              patch.object(remote.time, "time", return_value=now + 5),
              patch.object(self.session.incoming, "put", side_effect=dispatch),
              patch.object(cloud, "post") as post):
            for _ in range(2):
                self.session.handle(SESSION, command("/stop", ident))
        post.assert_called_once()
        return post.call_args.args[1]["text"]

    def test_delayed_stop_survives_a_short_tk_stall_and_is_not_replayed(self):
        self.assertIn("Stop requested", self.deliver_stop(3.1))
        self.w.stop.assert_called_once()

    def test_timed_out_stop_reports_failure_without_late_execution(self):
        self.assertEqual(self.deliver_stop(remote.STOP_WAIT + .1), remote.STOP_EXPIRED)
        self.w.stop.assert_not_called()

    def test_pre_poll_worker_change_refuses_older_interaction(self):
        self.assertEqual(self.deliver_stop(.2, sent=-6), remote.STOP_CHANGED)
        self.w.stop.assert_not_called()

    def test_queued_stop_cannot_follow_a_replacement_worker(self):
        changed = lambda: setattr(self.w, "child", Mock())
        self.assertEqual(self.deliver_stop(.2, before_tick=changed), remote.STOP_CHANGED)
        self.w.stop.assert_not_called()

    def test_stop_applies_across_workers_of_the_same_scenario(self):
        self.w.scenario_studio = Mock(queue=SimpleNamespace(started=70, active=True))
        changed = lambda: setattr(self.w, "child", Mock())
        self.assertIn("Stop requested", self.deliver_stop(3.1, before_tick=changed, sent=-10))
        self.w.scenario_studio.abort.assert_called_once()
        self.w.stop.assert_called_once()

    def test_stats_reports_spending_and_net(self):
        self.w.session.run.read(event("points", 7250))
        self.w.session.run.read(event("spent", 6250))
        self.assertIn("Spent FP 6250 · Net FP 1000", self.session.act("/stats"))

    def test_relay_disarm_is_applied_even_when_tk_stalls(self):
        cfg = dict(desktop_config.DEFAULTS, biome_randomizer=False, strange_controller=False, stop_minutes=45)
        with (patch.object(desktop_config, "load", return_value=cfg),
              patch.object(remote.profiles, "read", return_value={})):
            session = cloud.CloudSession(self.w, DEVICE, allow_start=True, repeat=True)
        with (patch.object(remote, "Queue") as reply, patch.object(cloud, "post") as post):
            reply.return_value.get.side_effect = remote.Empty
            session.handle(SESSION, command("/disarm"))
            session.handle(SESSION, command("/disarm"))
        post.assert_called_once()
        self.assertEqual(post.call_args.args[1]["text"], remote.DISARMED)
        self.w.child = None
        with patch("scenarios.Sequence") as launch:
            self.assertIn("Unavailable", session.act("/start"))
            launch.assert_not_called()
        self.assertFalse(session.repeat or session.step)

    def test_shared_profiles_and_fresh_confirmation_guidance(self):
        import phone_game
        self.w.background.host = self.w.child = None
        target = phone_game.Target(123, "0xa11")
        cfg = dict(desktop_config.DEFAULTS, biome_randomizer=False, strange_controller=False, stop_minutes=45)
        with (patch.object(desktop_config, "load", return_value=cfg),
              patch.object(remote.profiles, "read", return_value={"Lake": cfg}),
              patch.object(phone_game, "candidate", return_value=target),
              patch.object(phone_game, "foreground", return_value=False),
              patch("scenarios.launch_step") as launch):
            session = cloud.CloudSession(self.w, DEVICE, allow_start=True, target=target)
            for language, phrase in (("ru", "«Подтвердить» в новом сообщении"),
                                     ("en", "Confirm in the new message")):
                with patch.object(remote, "language", return_value=language):
                    self.assertIn("/nl profile", session.act("/profiles"))
                    self.assertNotIn("/profile <name>", session.act("/profiles"))
                    self.assertIn("Lake", session.act("/profiles"))
                    self.assertIn(phrase, session.act("/start"))
                    self.assertIsNotNone(session.step)
            launch.assert_not_called()

    def test_connected_only_after_open_and_during_healthy_polls(self):
        states = []
        def wait(_):
            states.append(self.session.connected)
            return len(states) == 3
        with (patch.object(cloud, "post", side_effect=[{"session": SESSION}, cloud.CloudError(503),
                                                      {"commands": []}, {"ok": True}]),
              patch.object(self.session.cancel, "wait", side_effect=wait)):
            self.assertFalse(self.session.connected)
            self.session.serve()
        self.assertEqual(states, [True, False, True])
        self.assertFalse(self.session.connected)

    def test_open_poll_reply_duplicate_and_close(self):
        data = command("/stop")
        with (patch.object(cloud, "post", side_effect=[{"session": SESSION}, data, {"ok": True},
                                                      data, {"commands": []}, {"ok": True}]) as api,
              patch.object(self.session.cancel, "wait", side_effect=[False, False, False, True]) as wait,
              patch.object(self.session.incoming, "put", side_effect=self.dispatch)):
            self.session.serve()
        self.assertIsNone(self.session.failure)
        self.assertEqual(wait.call_args_list, [call(4), call(.2), call(4), call(4)])
        self.assertEqual(api.call_args_list[0], call("open", {}, DEVICE.token))
        self.assertEqual(api.call_args_list[1], call("poll", {"session": SESSION}, DEVICE.token))
        action, payload, bearer = api.call_args_list[2].args
        self.assertEqual((action, bearer), ("reply", DEVICE.token))
        self.assertEqual(set(payload), {"session", "id", "text"})
        self.assertEqual(payload["session"], SESSION)
        self.assertEqual(payload["id"], REQUEST)
        self.assertIn("Stop requested", payload["text"])
        self.assertEqual(api.call_args_list[-1], call("close", {"session": SESSION}, DEVICE.token))
        self.w.stop.assert_called_once()

    def test_five_commands_drain_before_expiry_then_resume_idle_polling(self):
        now = 0.0
        waits, replies = [], []
        jobs = [command("/status", str(int(REQUEST) + i)) for i in range(5)]

        def wait(seconds):
            nonlocal now
            waits.append(seconds)
            now += seconds
            return len(waits) == 7

        def api(action, data, token):
            nonlocal now
            now += .35
            if action == "poll":
                return jobs.pop(0) if jobs and now < 15 else {"commands": []}
            self.assertEqual(action, "reply")
            replies.append((data["id"], now))
            return {"ok": True}

        with (patch.object(cloud, "post", side_effect=api),
              patch.object(cloud.time, "monotonic", side_effect=lambda: now),
              patch.object(self.session.cancel, "wait", side_effect=wait),
              patch.object(self.session.incoming, "put", side_effect=self.dispatch)):
            self.session.loop(SESSION)
        self.assertEqual([ident for ident, _ in replies], [str(int(REQUEST) + i) for i in range(5)])
        self.assertLess(replies[-1][1], 15)
        self.assertEqual(waits, [4, .2, .2, .2, .2, .2, 4])

    def test_burst_is_bounded_and_backoff_never_uses_fast_interval(self):
        data = []
        for i in range(7):
            data += [command("/status", str(int(REQUEST) + i)), {"ok": True}]
        data.append(cloud.CloudError(503))
        with (patch.object(cloud, "post", side_effect=data),
              patch.object(self.session.cancel, "wait", side_effect=[False] * 8 + [True]) as wait,
              patch.object(self.session.incoming, "put", side_effect=self.dispatch)):
            self.session.loop(SESSION)
        self.assertEqual([item.args[0] for item in wait.call_args_list], [4, .2, .2, .2, .2, .2, 4, .2, 8])

    def test_bad_profile_blocks_separately_delivered_starts_until_valid_selection(self):
        cfg = dict(desktop_config.DEFAULTS, biome_randomizer=False, strange_controller=False, stop_minutes=45)
        self.w.child = None
        with (patch.object(desktop_config, "load", return_value=cfg),
              patch.object(remote.profiles, "read", return_value={"Night": cfg})):
            self.session = cloud.CloudSession(self.w, DEVICE, allow_start=True)
        with (patch.object(self.session.incoming, "put", side_effect=self.dispatch),
              patch.object(cloud, "post") as api, patch("scenarios.Sequence") as sequence):
            for i, cmd in enumerate(("/profile Nigt", "/status", "/start", "/profiles", "/start")):
                self.session.handle(SESSION, command(cmd, str(int(REQUEST) + i)))
            sequence.assert_not_called()
            self.assertIn("skipped", api.call_args.args[1]["text"])
            self.session.handle(SESSION, command("/profile Night", str(int(REQUEST) + 10)))
            self.session.handle(SESSION, command("/start", str(int(REQUEST) + 11)))
            self.assertEqual(sequence.call_args.args[1][0].name, "Night")
            sequence.return_value.launch.assert_called_once()

    def test_unrecognized_commands_cannot_trigger_local_actions(self):
        with patch.object(self.session, "answer") as answer:
            for data in (command("/start bad"), command("/stop", "bogus"), command("/profile x\n/stop"),
                         command({"command": "/stop"})):
                self.session.handle(SESSION, data)
            for data in ({}, {"commands": "bad"}, {"commands": [None]}, {"commands": [{}, {}]}):
                with self.assertRaises(cloud.CloudError):
                    self.session.handle(SESSION, data)
            answer.assert_not_called()

    def test_minimal_consent_is_bound_to_original_worker(self):
        session = cloud.CloudSession(self.w, DEVICE, minimal=True)
        for cmd in ("/profiles", "/start", "/rejoin", "/rejoin now", "/screenshot", "/disarm"):
            self.assertIn("only", session.act(cmd))
        self.assertIn("NLMacro", session.act("/status"))
        self.assertIn("Caught", session.act("/stats"))
        session.act("/stop")
        self.w.stop.assert_called_once()
        self.w.child = Mock()
        self.assertTrue(session.ended())
        self.assertEqual(session.act("/stop"), "Disconnected.")
        self.w.stop.assert_called_once()
        for flags in (dict(images=True), dict(allow_start=True), dict(rejoin=True)):
            with self.assertRaises(ValueError):
                cloud.CloudSession(self.w, DEVICE, minimal=True, **flags)

    def test_transient_poll_error_and_heartbeat_timeout(self):
        with (patch.object(cloud, "post", side_effect=[{"session": SESSION}, cloud.CloudError(503),
                                                      {"commands": []}, cloud.CloudError(429, 50),
                                                      {"ok": True}]) as api,
              patch.object(self.session.cancel, "wait", side_effect=[False, False, False]) as wait):
            self.session.serve()
        self.assertEqual(wait.call_args_list, [call(4), call(8), call(4)])
        self.assertTrue(self.session.failure)
        self.assertEqual(api.call_args_list[-1], call("close", {"session": SESSION}, DEVICE.token))

    def test_missed_heartbeat_does_not_run_late_command(self):
        with (patch.object(cloud.time, "monotonic", side_effect=[0, 4, 41]),
              patch.object(cloud, "post", side_effect=[{"session": SESSION}, command("/start"), {"ok": True}]),
              patch.object(self.session.cancel, "wait", return_value=False),
              patch.object(self.session, "answer") as act):
            self.session.serve()
        act.assert_not_called()
        self.assertTrue(self.session.failure)

    def test_server_revocation_or_conflict_stops_polling(self):
        for status in (401, 403, 409):
            session = cloud.CloudSession(self.w, DEVICE)
            desktop_config.write_json(cloud.path(), asdict(DEVICE))
            with (patch.object(cloud, "post", side_effect=cloud.CloudError(status)) as api,
                  patch.object(session.cancel, "wait") as wait):
                session.serve()
            self.assertTrue(session.failure)
            self.assertEqual(session.revoked, status != 409)
            self.assertEqual(cloud.load(), DEVICE if status == 409 else None)
            self.assertNotIn(DEVICE.token, session.failure)
            api.assert_called_once_with("open", {}, DEVICE.token)
            wait.assert_not_called()

    def test_image_only_when_enabled_and_verified_during_capture(self):
        for change in ("none", "display", "child", "cancel", "stopped"):
            self.w.background.host = self.host
            self.w.stop_requested = False
            self.w.child = Mock()
            self.w.child.poll.return_value = None
            self.session = cloud.CloudSession(self.w, DEVICE, images=True)

            def capture(env):
                if change == "display":
                    self.w.background.host = Mock()
                elif change == "child":
                    self.w.child = Mock()
                elif change == "cancel":
                    self.session.cancel.set()
                elif change == "stopped":
                    self.w.stop_requested = True
                return b"test-frame"

            with (patch.object(remote, "capture", side_effect=capture),
                  patch.object(self.session.incoming, "put", side_effect=self.dispatch),
                  patch.object(cloud, "post") as api):
                self.session.handle(SESSION, command("/screenshot"))
            if change == "none":
                self.assertEqual(api.call_args.args[1]["image"], "dGVzdC1mcmFtZQ==")
                self.assertTrue(api.call_args.kwargs["guard"]())
            else:
                api.assert_not_called()

    def test_out_of_order_stop_is_not_lost_and_410_keeps_the_session_alive(self):
        older = str(int(REQUEST) - 1)
        with (patch.object(cloud, "post", side_effect=[{"session": SESSION}, command("/status"),
                                                      cloud.CloudError(410), cloud.CloudError(410),
                                                      command("/stop", older), {"ok": True},
                                                      command("/stop", older), {"ok": True}]),
              patch.object(self.session.cancel, "wait", side_effect=[False, False, False, False, True]),
              patch.object(self.session.incoming, "put", side_effect=self.dispatch)):
            self.session.serve()
        self.assertIsNone(self.session.failure)
        self.w.stop.assert_called_once()
        self.assertEqual(list(self.session.seen), [REQUEST, older])


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs nested X11")
class PairingDialogTests(LocalWindow):
    def setUp(self):
        super().setUp()
        import tkinter as tk
        import remote_dialog
        try:
            self.w.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.w.root.withdraw()
        self.addCleanup(self.w.root.destroy)
        self.enterContext(patch.object(remote_dialog.threading, "Thread",
                                       side_effect=lambda *, target, daemon: SimpleNamespace(start=target)))
        self.enterContext(patch.object(remote, "_paired_consent", False))
        self.enterContext(patch.object(remote, "_token", ""))
        self.enterContext(patch.object(remote, "_owner", ""))
        self.started = []
        self.enterContext(patch.object(cloud.CloudSession, "serve", lambda obj: self.started.append(obj)))

    def fields(self):
        from tkinter import ttk
        dialog = self.w.remote_dialog
        dialog.update_idletasks()
        panel = dialog.winfo_children()[0]
        self.cloud = panel.children["cloud"]
        self.pair = self.cloud.children["pair"]
        self.code = self.cloud.children["code"]
        self.control, = [item for item in panel.winfo_children() if type(item) is ttk.Button]
        self.permissions = [item for item in panel.winfo_children() if type(item) is ttk.Checkbutton]

    def test_status_only_and_local_opt_in_on_ordinary_nightcap(self):
        import phone_game
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        self.w.background.host = None
        self.w.child = None
        target = phone_game.Target(123, "0xa11")
        with patch.dict(os.environ, {remote.PAIR_KEY: "status"}):
            self.assertTrue(remote.prepare())
            self.assertNotIn(remote.PAIR_KEY, os.environ)
        with patch.object(phone_game, "candidate", return_value=target):
            remote.open_status(self.w)
            self.fields()
            status, = self.started
            self.assertTrue(status.status_only)
            self.assertTrue(remote.dashboard(self.w)["statusOnly"])
            for cmd in ("/stats", "/start", "/rejoin now", "/screenshot", "/profiles"):
                self.assertIn("Only Status and Stop", status.act(cmd))
            self.assertIn("NLMacro", status.act("/status"))
            self.w.stop.assert_not_called()
            status.act("/stop")
            self.w.stop.assert_called_once()
            self.control.invoke()
            self.assertTrue(status.cancel.is_set())
            fields = self.control.master.children
            self.assertNotIn("disabled", fields["start"].state())
            self.assertIn("disabled", fields["images"].state())
            self.assertFalse(any("selected" in item.state() for item in self.permissions))
            fields["start"].invoke()
            self.control.invoke()
            self.assertEqual(len(self.started), 2)
            granted = self.started[-1]
            self.assertEqual(granted.target, target)
            self.assertFalse(granted.status_only or granted.images or granted.rejoin or granted.repeat)
            self.assertEqual(granted.step.minutes, 120)
            snapshot = remote.dashboard(self.w)
            self.assertEqual(snapshot["mode"], "nightcap")
            self.assertFalse(snapshot["statusOnly"])
            self.assertEqual(status.act("/start"), "Disconnected.")

    def test_dashboard_permissions_follow_live_session_without_secrets_or_pending_grants(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        remote.show(self.w)
        self.fields()
        for field in self.permissions:
            field.invoke()
        self.assertFalse(remote.dashboard(self.w)["start"])
        with patch.object(cloud.CloudSession, "serve", lambda obj: setattr(obj, "connected", True)):
            self.control.invoke()
        state = remote.dashboard(self.w)
        self.assertEqual(state["device"], DEVICE.device)
        self.assertEqual(state["mode"], "background")
        self.assertTrue(all(state[k] for k in ("connected", "paired", "start", "repeat", "images", "rejoin",
                                              "minutes", "profile")))
        self.assertFalse(state["connecting"] or state["personal"])
        for value in (DEVICE.id, DEVICE.owner, DEVICE.token):
            self.assertNotIn(value, json.dumps(state))
        self.control.invoke()
        self.assertFalse(remote.dashboard(self.w)["start"])
        self.w.remote_dialog.destroy()
        state = remote.dashboard(self.w)
        self.assertEqual(state["device"], DEVICE.device)
        self.assertFalse(any(state[k] for k in ("connected", "connecting", "start", "repeat", "images",
                                               "rejoin", "minutes", "profile")))

    def test_refresh_game_requires_fresh_consent_for_replacement(self):
        import phone_game
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        self.w.background.host = self.w.child = None
        target = phone_game.Target(123, "0xa11")
        with patch.object(phone_game, "candidate", side_effect=[None, target, phone_game.Target(456, "0xb22")]):
            remote.show(self.w)
            self.fields()
            fields = self.control.master.children
            refresh, = [f.children["refresh"] for f in fields.values() if "refresh" in f.children]
            self.assertIn("disabled", fields["start"].state())
            refresh.invoke()
            fields["start"].invoke()
            self.assertIn("selected", fields["start"].state())
            refresh.invoke()
            self.assertNotIn("selected", fields["start"].state())
            self.assertFalse(self.started)

    def test_status_mode_never_grants_start_or_images(self):
        for field in ("images", "rejoin", "allow_start", "repeat"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                cloud.CloudSession(self.w, DEVICE, status_only=True, **{field: True})

    def test_default_shared_pair_shows_owner_and_needs_explicit_enable(self):
        remote.show(self.w)
        self.fields()
        self.assertEqual(self.cloud.winfo_manager(), "grid")
        self.assertTrue(self.code.cget("show"))
        self.assertIn("disabled", self.control.state())
        self.assertFalse(self.control.winfo_manager())
        self.assertFalse(any(c.winfo_manager() for c in self.permissions))
        self.code.insert(0, CODE)
        with patch.object(cloud, "post", return_value=asdict(DEVICE)) as api:
            self.pair.invoke()
        api.assert_called_once_with("pair", {"code": CODE})
        self.assertFalse(self.started)
        self.assertEqual(self.code.get(), "")
        identity = self.cloud.children["identity"].cget("text")
        self.assertIn(DEVICE.owner, identity)
        self.assertIn(DEVICE.device, identity)
        self.assertIn(DEVICE.id, identity)
        self.assertNotIn(DEVICE.token, identity)
        self.assertNotIn("disabled", self.control.state())
        self.assertEqual(self.control.winfo_manager(), "grid")
        self.assertFalse(self.control.master.children["repeat"].winfo_manager())
        self.control.invoke()
        session, = self.started
        self.assertFalse(session.images or session.step or session.rejoin)
        self.assertEqual(session.device, DEVICE)
        self.assertIn("disabled", self.pair.state())
        self.control.invoke()
        self.assertTrue(session.cancel.is_set())
        self.assertEqual(cloud.load(), DEVICE)

    def test_failed_connection_cannot_silently_rearm_start(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        remote.show(self.w)
        self.fields()
        fields = self.control.master.children
        fields["start"].invoke()
        fields["repeat"].invoke()

        def fail(session):
            self.assertIsNotNone(session.step)
            self.assertTrue(session.repeat)
            session.disarmed.set()
            session.failure = "Session ended."

        with patch.object(cloud.CloudSession, "serve", fail):
            self.control.invoke()
        self.assertNotIn("selected", fields["start"].state())
        self.assertNotIn("selected", fields["repeat"].state())
        self.control.invoke()
        session, = self.started
        self.assertFalse(session.step or session.repeat)

    def test_expired_status_only_session_does_not_block_manual_consent(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        with patch.object(cloud.CloudSession, "serve", lambda obj: setattr(obj, "failure", "Session ended.")):
            remote.open_status(self.w)
        self.fields()
        self.control.master.children["start"].invoke()
        self.control.invoke()
        session, = self.started
        self.assertFalse(session.status_only)
        self.assertIsNotNone(session.step)

    def test_expired_status_only_session_preserves_scope_on_plain_retry(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        with patch.object(cloud.CloudSession, "serve", lambda obj: setattr(obj, "failure", "Session ended.")):
            remote.open_status(self.w)
        self.fields()
        self.control.invoke()
        session, = self.started
        self.assertTrue(session.status_only)
        self.assertFalse(session.step or session.images or session.rejoin)

    def test_linked_device_can_connect_without_a_ready_background_game(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        self.w.child = None
        self.w.session.run = Run()
        for state in ("absent", "busy", "stopped"):
            with self.subTest(state=state):
                self.w.background.host = None if state == "absent" else self.host
                self.w.background.busy = state == "busy"
                self.host.running.return_value = state != "stopped"
                remote.show(self.w)
                self.fields()
                fields = self.control.master.children
                for name in ("start", "repeat", "images"):
                    self.assertIn("disabled", fields[name].state())
                self.assertNotIn("disabled", fields["rejoin"].state())
                self.assertNotIn("disabled", fields["enable"].state())
                fields["enable"].invoke()
                self.assertEqual(len(self.started), 1)
                session = self.started.pop()
                self.assertFalse(session.images or session.step or session.repeat or session.rejoin)
                self.assertIn(self.w.session.run.status(), session.act("/status"))
                self.w.remote_dialog.destroy()
                self.assertTrue(session.cancel.is_set())

    def test_lost_background_before_enable_drops_only_dependent_permissions(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        remote.show(self.w)
        self.fields()
        fields = self.control.master.children
        for name in ("start", "repeat", "images", "rejoin"):
            fields[name].invoke()
            self.assertIn("selected", fields[name].state())
        self.w.background.host = None
        fields["enable"].invoke()
        session, = self.started
        self.assertTrue(session.rejoin)
        self.assertIn("selected", fields["rejoin"].state())
        self.assertFalse(session.step or session.repeat or session.images)
        for name in ("start", "repeat", "images"):
            self.assertNotIn("selected", fields[name].state())
        self.assertIn(self.w.session.run.status(), session.act("/status"))

    def test_permissions_are_not_saved_and_unlink_requires_action(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        remote.show(self.w)
        self.fields()
        for checkbox in self.permissions:
            checkbox.invoke()
        self.w.remote_dialog.destroy()
        remote.show(self.w)
        self.fields()
        self.assertFalse(any("selected" in c.state() for c in self.permissions))
        with patch.object(cloud, "post", return_value={"ok": True}) as api:
            self.pair.invoke()
        api.assert_called_once_with("unlink", {}, DEVICE.token)
        self.assertIsNone(cloud.load())
        self.assertIn("disabled", self.control.state())
        self.assertFalse(self.started)

    def test_one_run_consent_is_consumed_before_child_environment_copy(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        self.assertFalse(remote.enable_paired(self.w))
        with patch.dict(os.environ, {remote.PAIR_KEY: "1"}):
            remote.prepare()
            self.assertNotIn(remote.PAIR_KEY, os.environ)
            self.assertTrue(remote.enable_paired(self.w))
        self.fields()
        self.assertEqual(self.w.remote_dialog.state(), "withdrawn")
        session, = self.started
        self.assertIs(session.bound, self.w.child)
        self.assertTrue(all("disabled" in item.state() for item in self.permissions))
        self.assertFalse(remote.enable_paired(self.w, consent=True))
        self.w.remote_dialog.destroy()
        self.assertFalse(remote.enable_paired(self.w))
        self.assertTrue(session.cancel.is_set())

    def test_minimal_opt_in_never_opens_without_pairing_or_active_worker(self):
        self.assertFalse(remote.enable_paired(self.w, consent=True))
        self.w.feedback.set.assert_called_once()
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        self.w.child = None
        self.assertFalse(remote.enable_paired(self.w, consent=True))
        self.assertFalse(self.started)

    def test_failed_connection_offers_retry_and_revocation_returns_to_pairing(self):
        desktop_config.write_json(cloud.path(), asdict(DEVICE))
        remote.show(self.w)
        self.fields()
        with patch.object(cloud.CloudSession, "serve", lambda obj: setattr(obj, "failure", "Session ended.")):
            self.control.invoke()
        self.assertEqual(self.control.cget("text"), remote.text("Повторить подключение", "Retry connection"))
        def revoked(obj):
            obj.failure = "Revoked."
            obj.revoked = True
            cloud.forget(obj.device)
        with patch.object(cloud.CloudSession, "serve", revoked):
            self.control.invoke()
        self.assertIn("disabled", self.control.state())
        self.assertEqual(self.code.winfo_manager(), "grid")
        self.assertIsNone(cloud.load())
