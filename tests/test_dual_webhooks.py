"""Exercise the two Discord destinations with synthetic values and loopback only."""

import json
import unittest
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

import desktop_config as config
import discord_notify as dn

FIRST = "https://discord.com/api/webhooks/1000001/fixture_one"
SECOND = "https://discord.com/api/v10/webhooks/2000002/fixture_two"
INVITE = "https://www.roblox.com/share?code=LOCAL_TEST_FIXTURE&type=Server"
DEFAULT_EVENTS = tuple(key for key in config.NOTIFICATION_LABELS if config.DEFAULTS[key])


def settings(**overrides):
    cfg = dict(
        config.DEFAULTS, webhook_url=FIRST, webhook_url_2=SECOND, private_server=INVITE, discord=True
    )
    return {**cfg, **overrides}


def targets(**overrides):
    return dn.webhook_settings(settings(**overrides))


def emit_all(n):
    n.emit_status(True)
    n.emit_biome("RAINY")
    n.emit_biome("RAINY", ended=True)
    for name in ("Mari", "Rin", "Jester"):
        n.emit_merchant(name)
    n.emit_controller("biome randomizer")
    n.emit_controller("strange controller")
    n.emit_status(False)


class SettingsTests(unittest.TestCase):
    def test_old_profile_and_private_atomic_save(self):
        old = settings()
        del old["webhook_url_2"]
        with TemporaryDirectory() as d, patch.object(config, "CONFIG", Path(d) / "desktop-beta.json"):
            stable = Path(d) / "desktop.json"
            original = json.dumps(old)
            stable.write_text(original)
            loaded = config.load()
            self.assertEqual(loaded["webhook_url_2"], "")
            self.assertNotIn("webhook_2_share_server", loaded)
            hooks = dn.webhook_settings(loaded)
            self.assertEqual(len(hooks), 1)
            self.assertEqual(hooks[0].private_server, INVITE)
            config.save(settings())
            self.assertEqual(config.load(), settings())
            self.assertEqual(stable.read_text(), original)
            self.assertEqual(config.CONFIG.stat().st_mode & 0o777, 0o600)

    def test_existing_beta_profile_cannot_enable_invite_sharing(self):
        with TemporaryDirectory() as d, patch.object(config, "CONFIG", Path(d) / "desktop-beta.json"):
            config.CONFIG.write_text(json.dumps(settings(webhook_2_share_server=True)))
            saved = config.load()
            self.assertNotIn("webhook_2_share_server", saved)
            self.assertEqual([h.private_server for h in dn.webhook_settings(saved)], [INVITE, ""])

    def test_beta_save_does_not_change_stable_or_read_later_stable_edits(self):
        with TemporaryDirectory() as d, patch.object(config, "CONFIG", Path(d) / "desktop-beta.json"):
            stable = Path(d) / "desktop.json"
            self.assertFalse(config.load()["discord"])
            config.save(settings())
            self.assertFalse(stable.exists())
            stable.write_text(json.dumps({"webhook_url": "old"}))
            self.assertEqual(config.load()["webhook_url"], FIRST)

    def test_empty_slots_and_second_only(self):
        with self.assertRaises(ValueError):
            targets(webhook_url=" ", webhook_url_2="")
        self.assertEqual([h.number for h in targets(webhook_url_2="  ")], [1])
        (only,) = targets(webhook_url="")
        self.assertEqual(only.number, 2)
        self.assertEqual(only.private_server, "")

    def test_duplicates_even_across_aliases(self):
        for duplicate in (
            FIRST,
            FIRST + "?wait=false",
            FIRST.replace("discord.com/api/", "ptb.discord.com/api/v10/"),
        ):
            with self.assertRaises(ValueError):
                targets(webhook_url_2=duplicate)

    def test_invalid_hook_never_exposes_credential(self):
        for url in (
            SECOND.replace("https:", "http:"),
            SECOND.replace("discord.com", "example.invalid"),
            SECOND + "#fixture",
            SECOND.replace("/webhooks/", "/other/"),
        ):
            with self.assertRaises(ValueError) as err:
                targets(webhook_url_2=url)
            self.assertIn("2", str(err.exception))
            self.assertNotIn("fixture", str(err.exception))
        self.assertNotIn("fixture", repr(targets()))

    def test_wait_and_thread_preserved(self):
        hook = targets(webhook_url_2=" " + SECOND + "?thread_id=567&wait=false ")[1]
        self.assertEqual(parse_qs(urlsplit(hook.endpoint).query), {"thread_id": ["567"], "wait": ["true"]})

    def test_private_invite_first_slot_only(self):
        self.assertEqual([h.private_server for h in targets()], [INVITE, ""])
        self.assertEqual([h.private_server for h in targets(webhook_2_share_server=True)], [INVITE, ""])
        self.assertEqual([h.private_server for h in targets(private_server="")], ["", ""])
        with self.assertRaises(ValueError):
            targets(private_server="https://example.invalid/not-a-server")


class DeliveryTests(unittest.TestCase):
    def run_events(self, *, enabled=DEFAULT_EVENTS, **cfg):
        saved = defaultdict(list)
        logs = []

        def send(endpoint, payload):
            saved[urlsplit(endpoint).path.split("/")[-2]].append(payload)

        with patch.object(dn, "send", send):
            notifier = dn.Notifier(targets(**cfg), logs.append, events=enabled)
            emit_all(notifier)
            notifier.close()
        for channel in notifier.channels:
            self.assertFalse(channel.worker.is_alive())
        self.assertNotIn("fixture", str(logs))
        self.assertNotIn(INVITE, str(logs))
        return saved

    def test_all_events_order_and_link_boundaries(self):
        saved = self.run_events()
        first, second = saved["1000001"], saved["2000002"]
        titles = lambda entries: [e["embeds"][0]["title"] for e in entries]
        self.assertEqual(len(first), 9)
        self.assertEqual(titles(first), titles(second))
        self.assertEqual([i for i, e in enumerate(first) if INVITE in str(e)], [1, 3, 4, 5])
        self.assertNotIn(INVITE, str(second))
        for payload in first + second:
            self.assertEqual(payload["allowed_mentions"], {"parse": []})

    def test_legacy_share_flag_has_no_effect_on_any_secondary_message(self):
        data = self.run_events(webhook_2_share_server=True)
        self.assertIn(INVITE, str(data["1000001"]))
        self.assertNotIn(INVITE, str(data["2000002"]))
        self.assertNotIn("LOCAL_TEST_FIXTURE", str(data["2000002"]))

    def test_second_alone_still_receives_every_event_without_the_invite(self):
        data = self.run_events(webhook_url="", webhook_2_share_server=True)
        self.assertEqual(len(data["2000002"]), 9)
        self.assertNotIn(INVITE, str(data))

    def test_all_other_embed_fields_match(self):
        data = self.run_events()
        first, second = data["1000001"], data["2000002"]
        for a, b in zip(first, second, strict=True):
            left, right = a["embeds"][0], b["embeds"][0]
            left.pop("timestamp")
            right.pop("timestamp")
            if INVITE in left["description"]:
                left["description"] = ""
            self.assertEqual(a, b)

    def test_same_filter_both_channels_and_single_channel_mode(self):
        data = self.run_events(enabled=["notify_rin", "notify_sc"])
        for messages in data.values():
            self.assertEqual(
                [e["embeds"][0]["title"] for e in messages],
                ["Merchant Arrived: Rin", "Strange Controller Used"],
            )
        self.assertFalse(self.run_events(enabled=[]))
        self.assertEqual(set(self.run_events(webhook_url_2="")), {"1000001"})
        self.assertEqual(set(self.run_events(webhook_url="")), {"2000002"})

    def test_failure_does_not_log_credentials_or_stop_either_worker(self):
        logs, attempts = [], defaultdict(int)

        def send(endpoint, data):
            attempts[endpoint] += 1
            if "fixture_one" in endpoint:
                if attempts[endpoint] == 1:
                    raise RuntimeError(endpoint)
                return "HTTP 404"

        with patch.object(dn, "send", send):
            n = dn.Notifier(targets(), logs.append, events=DEFAULT_EVENTS)
            n.emit_status(True)
            n.emit_status(False)
            n.close()
        self.assertEqual(sorted(attempts.values()), [2, 2])
        self.assertNotIn("fixture", str(logs))
        self.assertEqual(sum("#2" in msg for msg in logs), 2)
        self.assertTrue(any("HTTP 404" in msg and "#1" in msg for msg in logs))

    def test_one_slow_destination_cannot_stall_or_fill_the_other(self):
        started, release, received = Event(), Event(), Event()
        sent = []

        def send(endpoint, data):
            if "fixture_one" in endpoint:
                started.set()
                release.wait(5)
            else:
                sent.append(data)
                received.set()

        logs = []
        with patch.object(dn, "send", send):
            n = dn.Notifier(targets(), logs.append, events=DEFAULT_EVENTS)
            try:
                n.emit_status(True)
                self.assertTrue(started.wait(1))
                self.assertTrue(received.wait(1))
                for i in range(66):
                    received.clear()
                    n.emit_biome(str(i))
                    self.assertTrue(received.wait(1))
                self.assertEqual(len(sent), 67)
            finally:
                release.set()
                n.close()
            self.assertTrue(all(not ch.worker.is_alive() for ch in n.channels))
        self.assertEqual(sum("#2" in line for line in logs), 67)


class LocalReceiverTests(unittest.TestCase):
    def test_two_separate_http_receivers_retry_and_no_post_on_check(self):
        received = defaultdict(list)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                received[self.server.server_port].append(("GET", self.path, None))
                self.send_response(200)
                self.end_headers()

            def do_POST(self):
                obj = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                bucket = received[self.server.server_port]
                bucket.append(("POST", self.path, obj))
                limited = self.server is one and len(bucket) == 2
                self.send_response(429 if limited else 204)
                self.end_headers()
                if limited:
                    self.wfile.write(b'{"retry_after": 0.02}')

        one = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        two = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        for server in (one, two):
            Thread(target=server.serve_forever, args=(0.03,), daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)

        class LocalOnly:
            def open(self, request, timeout):
                parts = urlsplit(request.full_url)
                port = one.server_port if "fixture_one" in parts.path else two.server_port
                dest = f"http://127.0.0.1:{port}{parts.path}"
                if parts.query:
                    dest += "?" + parts.query
                safe = Request(
                    dest,
                    data=request.data,
                    headers=dict(request.header_items()),
                    method=request.get_method(),
                )
                return build_opener(ProxyHandler({}), dn.NoRedirect()).open(safe, timeout=timeout)

        logs = []
        with patch.object(dn, "build_opener", return_value=LocalOnly()):
            hooks = targets()
            for h in hooks:
                self.assertIsNone(dn.check_webhook(h.endpoint))
            for srv in (one, two):
                bucket = received[srv.server_port]
                self.assertEqual(len(bucket), 1)
                self.assertEqual(bucket[0][0], "GET")
                self.assertNotIn("?", bucket[0][1])
            n = dn.Notifier(hooks, logs.append, events=config.NOTIFICATION_LABELS)
            n.emit_biome("RAINY")
            n.record_activity("accepted", 1, "Minnow Rookie")
            n.record_activity("claimed", 1, "River Angler")
            n.record_activity("memory", 4, "")
            n.record_activity("rejoin", 1, "")
            n.emit_status(False)
            n.close()
        first, second = received[one.server_port], received[two.server_port]
        self.assertEqual(len(first), 9)
        self.assertEqual(len(second), 8)
        self.assertEqual(first[1][2], first[2][2])
        self.assertEqual(len(logs), 14)
        self.assertNotIn(INVITE, str(first[3:]))
        for batch in (first[3:], second[2:]):
            self.assertEqual([x[2]["embeds"][0]["title"] for x in batch],
                             ["Quest accepted", "Quest rewards claimed", "Memory Match complete",
                              "Rejoined the game", "Session summary", "🛑 Monitoring Stopped"])
        for row in first[1:] + second[1:]:
            self.assertEqual(row[0], "POST")
            self.assertIn("?wait=true", row[1])
        self.assertIn(INVITE, str(first))
        self.assertNotIn(INVITE, str(second))


class SessionTests(unittest.TestCase):
    def exercise(self, enabled):
        # Exercise the actual desktop settings -> runner -> notifier wiring,
        # without game input, Discord, scans of user logs, or existing sockets.
        import sys

        import app

        sent = defaultdict(list)

        def run_game(args, stop, log, notifier=None, record=None):
            if enabled:
                self.assertIsNotNone(notifier)
                notifier.emit_biome("RAINY")
            else:
                self.assertIsNone(notifier)
            return 0

        def send(endpoint, payload):
            sent[endpoint].append(payload["embeds"][0]["title"])

        with TemporaryDirectory() as d:
            root = Path(d)
            with (
                patch.object(app, "RUNTIME", root / "runtime"),
                patch.object(app, "STATE_DIR", root / "state"),
                patch.object(config, "CONFIG", root / "desktop.json"),
                patch.object(app, "say"),
                patch.object(app, "control"),
                patch.object(app.signal, "signal"),
                patch.object(app, "follow"),
                patch.object(app.biome, "BiomeLog"),
                patch.object(app, "run_macro", side_effect=run_game),
                patch.object(app.game, "ABORT", False),
                patch.object(dn, "send", side_effect=send),
                patch.object(sys, "argv", ["mmacro", "run", "--desktop-config"]),
            ):
                config.save(
                    settings(
                        discord=enabled,
                        fishing=False,
                        anti_afk=False,
                        biome_randomizer=False,
                        strange_controller=False,
                        merchant_chat_ocr=False,
                    )
                )
                self.assertEqual(app.main(), 0)
        return sent

    def test_run_reads_both_and_flushes_stop(self):
        sent = self.exercise(True)
        self.assertEqual(set(sent), {h.endpoint for h in targets()})
        for msgs in sent.values():
            self.assertEqual(
                msgs, ["✅ Monitoring Started", "Biome Started: RAINY", "🛑 Monitoring Stopped"]
            )

    def test_global_off_disables_both(self):
        self.assertFalse(self.exercise(False))
