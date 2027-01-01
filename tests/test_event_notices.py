"""Event notifications with synthetic game data and an in-memory sink."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin

import discord_notify as dn


class EventNotices(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(dn, "time"))
        self.clock.monotonic.return_value = 10
        self.clock.time.return_value = 5000
        self.receiver = self.enterContext(patch.object(dn, "_Delivery"))
        self.receiver.side_effect = lambda hook, _: Sink(hook)

    def start(self, *events, **options):
        hooks = dn.webhook_settings(dict(
            webhook_url="https://discord.com/api/webhooks/1000001/fixture_one",
            webhook_url_2="https://discord.com/api/webhooks/2000002/fixture_two",
            private_server="https://www.roblox.com/share?code=LOCAL_TEST_FIXTURE&type=Server",
            **options))
        self.n = dn.Notifier(hooks, self.fail, events={"notify_biome_start", "notify_biome_end", *events})
        self.a, self.b = self.n.channels

    def test_old_filters_and_roles_are_ignored(self):
        self.start(biome_filter_1="rainy", biome_filter_2="snowy", biome_role_2="123456789012345678")
        self.n.observe_biome("RAINY")
        self.n.observe_biome("[EVENT] Sand Storm")
        self.n.observe_biome("Sand-Storm")
        self.n.observe_biome("SNOWY")
        for channel in self.n.channels:
            self.assertEqual(channel.titles(), ["Biome Started: RAINY", "Biome Ended: RAINY",
                "Biome Started: SAND STORM", "Biome Ended: SAND STORM", "Biome Started: SNOWY"])
            for item in channel.sent:
                self.assertEqual(item["allowed_mentions"], {"parse": []})
                self.assertNotIn("content", item)
        self.assertNotIn("LOCAL_TEST_FIXTURE", str(self.b.sent))

    def test_unknown_events_require_opt_in_and_use_only_generic_text(self):
        malicious = "[EVENT] https://example.invalid PRIVATE @everyone"
        self.start()
        self.n.observe_biome(malicious)
        self.assertEqual(self.a.sent, [])
        self.start("notify_unknown", second_webhook_link=True)
        self.n.observe_biome(malicious)
        self.n.observe_biome("A second raw untrusted name")
        self.assertEqual(self.b.titles(), self.a.titles())
        self.assertNotIn("LOCAL_TEST_FIXTURE", str(self.b.sent))
        self.assertEqual(self.a.titles(), ["Biome Started: UNKNOWN"])
        self.assertEqual(self.a.sent[0]["allowed_mentions"], {"parse": []})
        for item in ("example.invalid", "PRIVATE", "everyone", "LOCAL_TEST_FIXTURE", "987654321012345678"):
            self.assertNotIn(item, str(self.a.sent))

    def test_second_link_requires_explicit_boolean(self):
        for value in (True, False, "true", 1, None):
            with self.subTest(value=value):
                self.start("notify_mari", second_webhook_link=value)
                self.n.observe_biome("RAINY")
                self.n.emit_merchant("Mari")
                self.n.emit_biome("RAINY", ended=True)
                self.assertEqual(self.a.titles(), self.b.titles())
                for channel in self.n.channels:
                    share = channel is self.a or value is True
                    self.assertEqual(["LOCAL_TEST_FIXTURE" in str(x) for x in channel.sent],
                                     [share, share, False])

    def test_first_observation_is_silent_and_duration_and_estimates_use_transitions(self):
        self.start("notify_times", "notify_mari")
        self.n.observe_biome("RAINY", first=True)
        self.assertFalse(self.a.sent)
        self.clock.monotonic.return_value = 23
        self.n.observe_biome("唱")
        self.assertIn("00:00:13", str(self.a.sent[0]))
        self.assertIn("<t:5189:R>", str(self.a.sent[1]))
        self.n.observe_biome(None)
        self.n.observe_biome("踊")
        self.assertNotIn("Estimated song end", str(self.a.sent[-1]))
        self.n.record_activity("rejoin", 1, "")
        self.clock.monotonic.return_value = 32
        self.n.emit_merchant("Mari")
        self.assertIn("00:00:09", str(self.a.sent[-1]))
        self.assertIn("00:00:22", str(self.a.sent[-1]))
        self.assertNotIn("LOCAL_TEST_FIXTURE", str(self.b.sent))

    def test_connection_alerts_are_opt_in_and_success_resets_the_wait(self):
        self.start()
        self.n.emit_connection("waiting")
        self.assertFalse(self.a.sent)
        self.start("notify_connection", "notify_rejoin")
        self.n.emit_connection("waiting")
        self.n.emit_connection("waiting")
        self.n.record_activity("rejoin", 1, "")
        self.n.emit_connection("waiting")
        self.n.emit_connection("failed")
        self.assertEqual(self.a.titles(), ["Waiting for Roblox to reconnect", "Rejoined the game",
                                           "Waiting for Roblox to reconnect", "Could not confirm rejoin"])
        self.assertNotIn("LOCAL_TEST_FIXTURE", str(self.a.sent))

    def test_missing_invalid_or_symlinked_images_fall_back_to_text(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(root)))
        self.start(local_biome_images=True)
        self.n.emit_biome("SNOWY")
        payload = self.b.sent[0]
        dest = root / "nlmacro/biomes/SNOWY.png"
        dest.parent.mkdir(parents=True)
        for action in ("missing", "corrupt", "oversize", "symlink"):
            if action == "corrupt":
                dest.write_bytes(b"not an image")
            elif action == "oversize":
                Image.new("RGB", (1025, 1)).save(dest)
            elif action == "symlink":
                dest.unlink()
                Image.new("RGB", (32, 32)).save(root / "private.png")
                dest.symlink_to(root / "private.png")
            body, media = dn._body(payload)
            self.assertEqual(media, "application/json")
            self.assertNotIn("thumbnail", json.loads(body)["embeds"][0])
            self.assertNotIn(b"_local_biome", body)

    def test_local_png_is_reencoded_without_metadata_or_disk_path(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(root)))
        dest = root / "nlmacro/biomes/SNOWY.png"
        dest.parent.mkdir(parents=True)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Test", "PRIVATE METADATA")
        Image.new("RGB", (16, 16)).save(dest, pnginfo=meta)
        self.start(local_biome_images=True)
        self.n.emit_biome("SNOWY")
        body, media = dn._body(self.b.sent[0])
        self.assertTrue(media.startswith("multipart/form-data; boundary="))
        self.assertIn(b'attachment://biome.png', body)
        self.assertIn(b'files[0]', body)
        self.assertIn(b'\x89PNG', body)
        self.assertNotIn(b"PRIVATE METADATA", body)
        self.assertNotIn(str(root).encode(), body)
        self.assertNotIn(b"LOCAL_TEST_FIXTURE", body)
        self.assertNotIn(b"_local_biome", body)


class Sink:
    def __init__(self, hook):
        self.hook = hook
        self.sent = []

    def enqueue(self, payload, *, final=False):
        self.sent.append(payload)

    def titles(self):
        return [v["embeds"][0]["title"] for v in self.sent]


class RunnerNotices(unittest.TestCase):
    def test_follow_redacts_unknown_presence_and_suppresses_duplicate(self):
        import app
        from unittest.mock import Mock
        log, stop = Mock(auras=None), Mock()
        stop.is_set.side_effect = [False, False, False, True]
        log.poll.side_effect = ["NORMAL", "untrusted", "untrusted again"]
        hook = dn.Webhook(1, "dummy", "private")
        with patch.object(dn, "_Delivery", side_effect=lambda hook, _: Sink(hook)), patch.object(app, "say"):
            n = dn.Notifier([hook], self.fail, events={"notify_unknown", "notify_biome_start"})
            app.follow(log, stop, n)
        self.assertEqual(n.channels[0].titles(), ["Biome Started: UNKNOWN"])
        self.assertNotIn("private", str(n.channels[0].sent))

    def test_stop_during_reconnect_does_not_send_failure(self):
        import app
        from threading import Event
        from types import SimpleNamespace
        from unittest.mock import Mock, call
        for manual in (True, False):
            log = SimpleNamespace(session=SimpleNamespace(generation=1, ready=True), identity=1)
            args = SimpleNamespace(private_server="", log_file="fixture", log_dir=None, hold_biome=())
            stop, notifier = Event(), Mock()

            def disconnected(*args, **kwargs):
                log.session = SimpleNamespace(generation=2, ready=False)

            def wait(*args, **kwargs):
                if manual:
                    stop.set()

            with (self.subTest(manual=manual), patch.object(app.game.desktop, "foreground"),
                  patch.object(app.game.desktop, "arm"), patch.object(app.game.desktop, "close"),
                  patch.object(app, "run_game_actions", side_effect=disconnected),
                  patch.object(app, "wait_for_reconnect", side_effect=wait)):
                result = app.run_game_session(args, stop, log, self.fail, notifier, None, {}, 0)
                self.assertEqual(result, int(not manual))
                expected = [call("waiting")] if manual else [call("waiting"), call("failed")]
                self.assertEqual(notifier.emit_connection.call_args_list, expected)
