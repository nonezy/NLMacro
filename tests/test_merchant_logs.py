"""Exercise the actual log tail, run configuration and shopping queue without game input."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
import biome
import desktop_config as config
import event_actions
from merchant_watch import MerchantWatch
from private_server import PLACE_ID
from scenario_steps import Goal
import season


JOIN = (f"[FLog::Output] ! Joining game '11111111-2222-3333-4444-555555555555' place {PLACE_ID}\n"
        "[DFLog::NetworkClient] Connection accepted from localhost\n")
READY = ('[FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence","data":'
         '{"largeImage":{"hoverText":"Windy"},"state":"Equipped aura"}}\n')
OPTIONS = dict(merchant_auto=True, merchant_buy=True, merchant_expchat=True,
               buy_rules="Mari=Lucky Potion*1@100", buy_budget=100)


class LogDispatch(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home / "test_Player_live.log"
        self.log = biome.BiomeLog([self.file], track_session=True)
        self.enterContext(patch.object(config, "CONFIG", self.home / "desktop-016-beta2.json"))

    def test_expchat_permission_does_not_follow_old_profiles_or_monitor(self):
        self.assertFalse(config.DEFAULTS["merchant_expchat"])
        self.assertFalse(config.DEFAULTS["merchant_chat_ocr"])
        config.CONFIG.with_name("desktop-016-beta1.json").write_text(
            '{"merchant_auto":true,"merchant_buy":true,"merchant_expchat":true}')
        self.assertFalse(any(config.load()[k] for k in ("merchant_auto", "merchant_buy", "merchant_expchat")))
        for invalid in (dict(merchant_auto=False), dict(merchant_buy=False), dict(merchant_expchat=1)):
            with self.assertRaises(ValueError):
                season.validate(config.DEFAULTS | OPTIONS | invalid)
            with self.assertRaises(ValueError):
                event_actions.validate(OPTIONS | invalid)
        settings = config.DEFAULTS | OPTIONS
        season.validate(settings)
        config.save(settings)
        self.assertTrue(config.load()["merchant_expchat"])
        args = SimpleNamespace(mode="monitor")
        season.runner_options(args, config.load())
        self.assertFalse(args.event_settings or args.merchant_expchat)

    def test_only_complete_live_lines_in_a_ready_session_can_queue_a_requested_shop(self):
        args = SimpleNamespace(mode="run", pc_speed=1, record_stats=False, summary_minutes=0)
        season.runner_options(args, config.DEFAULTS | OPTIONS)
        messages = []

        def run(*_, **kwargs):
            watch = follow.call_args.args[3]
            visit, = event_actions.make_visits(args.event_settings, self.log.snapshot, False,
                                               arrivals=args.merchant_arrivals)

            def line(ms, npc="Mari"):
                stamp = (watch.started_at + timedelta(milliseconds=ms)).isoformat(timespec="milliseconds")
                return (stamp.replace("+00:00", "Z") + ",248.568878,abc123,6,Info [FLog::CreatorOutput] "
                        "[ExpChat/mountClientApp (Debug)] - Incoming MessageReceived Status: Success "
                        f"Text: [Merchant]: {npc} has arrived on the island...\n")

            def append(text):
                with self.file.open("a") as out:
                    out.write(text)
                self.log.poll(watch)

            self.file.write_text(JOIN + line(10))
            self.log.poll(watch)
            append(line(20))
            self.assertFalse(visit.due())
            append(READY + line(20) + line(30, "Jester"))
            self.assertTrue(self.log.session.ready)
            self.assertFalse(visit.due())
            append(line(40)[:-2])
            self.assertFalse(visit.due())
            append(".\n")
            self.assertTrue(visit.due())
            self.assertIn("merchant_queued name=Mari source=ExpChat", messages)
            self.assertFalse(any("MessageReceived" in m for m in messages))
            append("[FLog::Network] Connection lost\n")
            self.assertFalse(visit.due())
            self.file.write_text(JOIN + READY + line(50))
            self.log.poll(watch)
            self.assertFalse(visit.due())
            return 0

        with (patch.object(app, "RUNTIME", self.home / "runtime"),
              patch.object(app, "STATE_DIR", self.home / "state"),
              patch.object(app, "say", side_effect=messages.append),
              patch.object(app, "control"), patch.object(app, "follow") as follow,
              patch.object(app.discord_notify, "Notifier"),
              patch.object(MerchantWatch, "follow_chat") as ocr,
              patch.object(app, "run_macro", side_effect=run)):
            self.assertEqual(app.run_instance(args, Event(), self.log, webhook="test", watch_chat=True), 0)
            ocr.assert_not_called()

    def test_quote_and_ocr_cannot_finish_a_step_or_hide_a_real_log_event(self):
        goal = Goal("merchant", "Mari")
        args = SimpleNamespace(mode="run", pc_speed=1, record_stats=False, summary_minutes=0,
                               scenario_goal=goal, scenario_condition="merchant", scenario_action="timed")
        season.runner_options(args, config.DEFAULTS)

        def run(*_, **kwargs):
            watch = follow.call_args.args[3]
            self.file.write_text(JOIN + READY)
            self.log.poll(watch)
            self.assertTrue(self.log.session.ready)
            stamp = (watch.started_at + timedelta(milliseconds=100)).isoformat().replace("+00:00", "Z")
            line = (stamp + ",248.568878,abc123,6,Info [FLog::CreatorOutput] "
                    "[ExpChat/mountClientApp (Debug)] - Incoming MessageReceived Status: Success Text: "
                    "[Merchant]: Mari has arrived on the island...\n")
            with self.file.open("a") as out:
                out.write(line.replace("Text: ", "Text: John: ").replace("...\n", "... yesterday.\n"))
            self.log.poll(watch)
            watch.observe_chat(set())
            watch.observe_chat({"Mari"})
            self.assertFalse(goal.reached)
            progress.assert_not_called()
            with self.file.open("a") as out:
                out.write(line + line)
            self.log.poll(watch)
            self.assertTrue(goal.reached)
            progress.assert_called_once_with("merchant", 1)
            return 0

        with (patch.object(app, "RUNTIME", self.home / "runtime"),
              patch.object(app, "STATE_DIR", self.home / "state"),
              patch.object(biome, "player_sources", return_value=(self.home,)),
              patch.object(app, "control"), patch.object(app, "follow") as follow,
              patch.object(app, "progress") as progress, patch.object(app, "say"),
              patch.object(app, "run_macro", side_effect=run)):
            self.assertEqual(app.run_instance(args, Event(), self.log), 0)
