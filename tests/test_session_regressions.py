"""Offline regression tests for input guards, session transitions and rate limits."""

import io
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import app
import aura_watch as aw
import biome
import biome_selector as bs
import desktop_config as cfg
import discord_notify as dn
import event_inventory as inv
import fishing
import game
import heavenly_fish as hf
import heavenly_progress as hp
import merchant_watch as mw
import points
import quest_actions as qa
import season
import test_heavenly_fish as thf
import test_merchant_orders as tmo


def active():
    return False


def fixture(test, cls):
    helper = cls()
    test.addCleanup(helper.doCleanups)
    helper.setUp()
    return helper


class RegressionTests(unittest.TestCase):
    def test_controller_changed_after_hover(self):
        """Use must recheck which controller is selected after movement."""
        state = {"item": "somewhat flimsy according to"}
        desk = Mock()
        with (
            patch.object(game, "desktop", desk),
            patch.object(game, "take_foreground", return_value=Mock()),
            patch.object(game, "select_controller", return_value=True),
            patch.object(game, "use_one", return_value=True),
            patch.object(game, "inventory_shown", return_value=True),
            patch.object(game, "inventory_open", return_value=True),
            patch.object(game, "controller_amount_one", return_value=True),
            patch.object(game, "use_lit", return_value=True),
            patch.object(game, "unobstructed", return_value=True),
            patch.object(points, "box", return_value=(10, 10, 30, 30)),
            patch.object(
                game,
                "move_to",
                side_effect=lambda *a, **k: state.update(
                    item="fully functional regardless of"
                ),
            ),
            patch.object(
                game, "selected_description", side_effect=lambda: state["item"]
            ),
            patch.object(game, "await_biome_change", return_value="RAINY"),
        ):
            game.press_use(0, game.SC, Mock(), lambda: "NORMAL", active)
        self.assertEqual(
            desk.click_at.call_count, 0, "Use sent despite SC → BR selection change"
        )

    def test_partial_rich_presence(self):
        """Invalidate the last biome when only the closing bracket has yet to arrive."""

        def allowed(end):
            log = biome.BiomeLog()
            log.current = "NORMAL"
            list(log._records(io.BytesIO(b"[FLog::CreatorOutput] [BloxstrapRPC" + end)))
            return biome.allows_items(log.current)

        self.assertFalse(allowed(b"]"))
        self.assertFalse(allowed(b""), "NORMAL remains actionable with a torn marker")

    def test_selector_on_existing_cooldown(self):
        """A known cooldown before Confirm must keep the entry pending."""
        entry = bs.Selector([(0, "CORRUPTION")], lambda: "SNOWY", "SNOWY")
        self.assertTrue(entry.due())
        import numpy as np

        error = None
        with (
            patch.object(bs, "_open", return_value=2),
            patch.object(game, "client_box", return_value=(0, 0, 1920, 1080)),
            patch.object(game, "grab", return_value=np.ones((720, 1100, 3), np.uint8)),
            patch.object(
                bs.labels, "selector", return_value=[(bs.labels.TITLE, (1, 1, 2, 2))]
            ),
            patch.object(
                bs.ocr, "read_lines", return_value=["Biome Selector", "Cooldown 30:00"]
            ),
            patch.object(bs, "wait", side_effect=lambda check, *_: check()),
            patch.object(bs, "click") as send,
        ):
            try:
                entry.visit(active, Mock())
            except game.DialogError as exc:
                error = str(exc)
        send.assert_not_called()
        self.assertEqual((error, len(entry.pending)), (None, 1))

    def test_first_time_vs_interval(self):
        schedule = lambda rows: bs.schedule(
            dict(auto_selector=True, selector_schedule=rows)
        )
        self.assertEqual(schedule("30=HELL;90=RAINY"), [(30, "HELL"), (90, "RAINY")])
        with self.assertRaises(ValueError):
            schedule("0=HELL;30=RAINY")

    def test_manual_delivery_and_wind(self):
        """An unsupported delivery must not erase an independent valid quest."""
        for rank in ("I", "III"):
            lines = [
                "Delivery " + rank,
                (
                    "Give 10 Lucky Potions and 10 Speed Potions to Lime."
                    if rank == "I"
                    else "Give Strange Potion I to Mari."
                ),
                "0/1",
                "Resonance of Wind #3",
                "Offer Wind Essence to the Grail of Resonance.",
                "0/1",
            ]
            with (
                self.subTest(rank=rank),
                patch.object(game, "grab", return_value=Mock()),
                patch.object(qa, "_quest_rows", return_value=[]),
                patch.object(qa, "_task_lines", return_value=lines),
            ):
                read = lambda hdr: qa._same_quest_page(
                    (0, 0, 633, 509), active, headers=hdr
                )
                alone = read(qa.RESONANCE_HEADERS)
                self.assertTrue(alone and len(alone[1]) == 1)
                self.assertEqual(read(qa.QUEST_HEADERS), alone)

    def test_max_without_stock(self):
        """VISION.md promises checking Stock Left before and after selecting Max."""
        helper = fixture(self, tmo.ShopChecks)
        with patch.object(inv.merchant_offer, "stock", return_value=None) as stock:
            result = helper.max_payment()
        self.assertEqual(
            result, 0, f"stock checks={stock.call_count}, simulated cost={result}"
        )

    def test_heavenly_progress_during_second_quote(self):
        """Real _Progress, real observer thread, synthetic OCR and mock payment only."""
        helper = fixture(self, thf.PurchaseTests)
        first = helper.forms.return_value
        other = Mock(box=first.box, product=first.product + 1, crop=first.crop)
        helper.forms.side_effect = [first, other]
        helper.steady.side_effect = [7000, 750]
        toast = ["Auto Crafted", "Your Heavenly Potion was automatically crafted."]
        readings, events = [], []
        source = Mock()
        source.require_foreground.return_value = (
            helper.desktop.require_foreground.return_value
        )
        source.grab.return_value = first.product

        def quote(form):
            if form is other:
                events.append("second quote + toast")
                readings.extend(toast)
            else:
                events.append("first quote")
            return True

        def observe(*args):
            events.append("observer sees toast" if readings else "observer sees empty")
            return list(readings)

        helper.quote.side_effect = quote
        helper.desktop.click_at.side_effect = lambda *a: events.append("pay") or True
        self.assertTrue(hp._crafted(toast))
        with self.assertRaises(game.DialogError):
            hp.checked_additions(toast)
        with (
            patch.object(game, "create_desktop", return_value=source),
            patch.object(game, "client_box", return_value=(1, 2, 3, 4)),
            patch.object(hp.ocr, "read_lines", side_effect=observe),
            patch.object(hp, "_observe_craft", return_value=False),
            hp.watch_progress(1) as progress,
        ):
            try:
                hf._confirm(7000, active, Mock(), progress)
            except game.DialogError:
                pass
        self.assertIn("second quote + toast", events)
        self.assertNotIn("pay", events)

    def test_unreadable_fish(self):
        """Test real to_sell and sell_all guards with an unavailable product crop."""
        clicks = []

        def hover(at, halt, *, verify, **kw):
            if not verify():
                return False
            clicks.append(at)
            return True

        yes = ((50, 60), (70, 80))
        with (
            patch.object(points, "grab", return_value=None),
            patch.object(
                points,
                "centre",
                side_effect=lambda key: (
                    (10, 20) if key == fishing.SELL_SLOT else (30, 40)
                ),
            ),
            patch.object(fishing, "sell_page", return_value=True),
            patch.object(fishing, "sells_for", return_value=10),
            patch.object(fishing, "nap", return_value=True),
            patch.object(fishing, "click_with_hover", side_effect=hover),
            patch.object(game, "handle_daily_rewards", return_value=True),
            patch.object(fishing, "sell_confirmation", side_effect=[None, yes]),
            patch.object(fishing, "confirm_up", return_value=yes),
            patch.object(fishing, "answer", return_value=True),
        ):
            if fishing.to_sell(active):
                fishing.sell_all(active, Mock())
        self.assertNotIn(yes[0], clicks)

    def test_quoted_merchant(self):
        """A chat quotation should not notify or suppress a real announcement."""
        announced, recorded = [], []
        watch = mw.MerchantWatch(
            ["Mari"], announced.append, record=lambda *a: recorded.append(a)
        )

        def line(ms, data):
            stamp = (
                (watch.started_at + timedelta(milliseconds=ms))
                .isoformat()
                .replace("+00:00", "Z")
            )
            return stamp + ",1.000000,abc,6,Info " + data + "\n"

        msg = "[Merchant]: Mari has arrived on the island..."
        watch.read_log(
            line(1, "[FLog::CreatorOutput] Someone quoted " + msg), allow_undated=True
        )
        first = list(announced)
        watch.read_log(line(2, "[FLog::Output] " + msg), allow_undated=True)
        self.assertEqual(recorded, [("merchant", 1, "Mari")])
        self.assertEqual((first, announced), ([], ["Mari"]))

    def test_glitched_aurora_default(self):
        """Check the release rule only. Does not decide disputed in-game odds."""
        changed = {}
        for i, (name, base, values) in enumerate(aw.AURAS, 1):
            if "aurora" in values and "glitched" not in values:
                nonwinter = min(
                    (n for k, n in values.items() if k != "aurora"), default=base
                )
                actual = aw.details(i, "GLITCHED")[1]
                if actual != nonwinter:
                    changed[name] = (actual, nonwinter)
        affected = [
            k
            for k, (a, b) in changed.items()
            if any(a < t <= b for t in season.AURA_FLOORS)
        ]
        self.assertEqual(
            len(changed), 0, f"{len(changed)} differ, threshold crossed for {affected}"
        )

    def test_invalid_settings_do_not_enable_actions(self):
        """A broken file should require review before returning active settings."""
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(cfg, "CONFIG", Path(folder) / "settings.json"),
        ):
            cfg.CONFIG.write_text('{"fishing":false,')
            result = cfg.load()
        active_keys = (
            "fishing",
            "sell_on_start",
            "biome_randomizer",
            "strange_controller",
        )
        self.assertEqual([k for k in active_keys if result[k]], [])

    def test_explicit_menu_without_join(self):
        """Never authorize input in a NORMAL main menu through the wrapper fallback."""
        import threading
        from types import SimpleNamespace
        import test_reconnect as rc

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample_Player_live.log"
            source.write_text((rc.PRESENCE % "In Main Menu") + "\n")
            log = biome.BiomeLog([source], track_session=True)
            self.assertEqual(log.poll(), "NORMAL")
            self.assertFalse(log.session.ready)
            stop = threading.Event()
            args = SimpleNamespace(
                log_file=None, log_dir=None, hold_biome=(), private_server=""
            )
            desk = Mock()
            desk.foreground.return_value = rc.Window(
                "sample", 0, 0, 1808, 1018, "nightcap"
            )
            with (
                patch.object(game, "desktop", desk),
                patch.object(app, "BIOME_STARTUP_WAIT", 0),
                patch.object(game, "INTERRUPT", None),
                patch.object(game, "daily_claims", None),
                patch.object(biome, "player_sources", return_value=(Path(tmp),)),
                patch.object(
                    app, "run_game_actions", side_effect=lambda *a, **kw: stop.set()
                ) as actions,
            ):
                app.run_game_session(
                    args, stop, log, Mock(), None, None, {game.BR: 0}, 0
                )
            self.assertEqual((desk.arm.call_count, actions.call_count), (0, 0))

    def test_menu_after_accepted_session(self):
        """A later explicit main menu should revoke an earlier admission."""
        import test_reconnect as rc

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample_Player_live.log"
            source.write_text(
                "\n".join(
                    [rc.join(rc.FIRST), rc.ACCEPTED, rc.PRESENCE % "Equipped _None_"]
                )
                + "\n"
            )
            log = biome.BiomeLog([source], track_session=True)
            with (
                patch.dict(biome.PLAYER_LOG_SOURCES, nightcap=Path(tmp)),
                patch.object(biome, "player_sources", return_value=(Path(tmp),)),
            ):
                log.poll()
                self.assertIsNotNone(biome.live_game(log, "nightcap"))
                with source.open("a") as out:
                    out.write(rc.PRESENCE % "In Main Menu" + "\n")
                log.poll()
                self.assertIsNone(biome.live_game(log, "nightcap"))

    def test_quoted_join_line(self):
        import test_reconnect as rc

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.log"
            source.write_text((rc.PRESENCE % "Equipped _None_") + "\n")
            log = biome.BiomeLog([source], track_session=True)
            self.assertEqual(log.poll(), "NORMAL")
            with source.open("a") as out:
                out.write("[FLog::Chat] quoted: ! Joining game\n")
            self.assertEqual(log.poll(), "NORMAL")

    def test_new_biome_between_polls(self):
        """Initial replay should be silent, fresh transitions should reach the event stream."""
        import threading
        import test_reconnect as rc

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.log"
            data = (rc.PRESENCE % "Equipped _None_") + "\n"
            source.write_text(data)
            log = biome.BiomeLog([source], track_session=True)
            stop, stats, hook = threading.Event(), Mock(), Mock()
            seen = []

            def tick(*args):
                seen.append(log.snapshot())
                if len(seen) > 1:
                    stop.set()
                else:
                    with source.open("a") as out:
                        out.write(data.replace("Normal", "GLITCHED") + data)

            with patch.object(stop, "wait", side_effect=tick), patch.object(app, "say"):
                app.follow(log, stop, notifier=hook, stats=stats)
            self.assertEqual(seen, [("NORMAL", 1), ("NORMAL", 3)])
            self.assertEqual(
                [c.args[0] for c in hook.observe_biome.call_args_list],
                ["NORMAL", "GLITCHED", "NORMAL"],
            )

    def test_controller_cannot_count_cosmetic_rename(self):
        self.assertEqual(biome.base_biome("[EVENT] NORMAL"), "NORMAL")
        result = game.await_biome_change(
            "NORMAL", lambda: "[EVENT] NORMAL", active, timeout=0
        )
        self.assertIsNone(result, "A label alias alone was counted as a biome change")

    def test_config_invalid_hold(self):
        import json

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(cfg, "CONFIG", Path(folder) / "settings.json"),
        ):
            data = dict(
                cfg.DEFAULTS,
                auto_selector=True,
                selector_schedule="0=HELL",
                hold_normal="true",
            )
            cfg.CONFIG.write_text(json.dumps(data))
            result = cfg.load()
            try:
                plan = bs.schedule(result)
            except ValueError:
                return
            self.assertFalse(plan, "Corrupt hold leaves the selector active")

    def test_short_full_bag_notice(self):
        """Timing model only, actual lifetime of the live toast is unmeasured."""
        now, clicks, checks = [0.0], [], []

        def wait(seconds, *_):
            now[0] += seconds
            return True

        def fired(_):
            clicks.append(now[0])
            return True

        def bag():
            checks.append(round(now[0] - clicks[-1], 3))
            return checks[-1] <= 2.0

        with (
            patch.object(game, "take_foreground", return_value=Mock()),
            patch.object(fishing, "wait_cast_ready", return_value="fish"),
            patch.object(fishing, "window_state", return_value="fish"),
            patch.object(fishing.time, "monotonic", side_effect=lambda: now[0]),
            patch.object(fishing, "cast_click", side_effect=fired),
            patch.object(fishing, "bag_full", side_effect=bag),
            patch.object(fishing, "nap", side_effect=wait),
        ):
            result = fishing.cast(active, say=Mock())
        self.assertEqual(
            (result, len(clicks)), ("full", 1), f"checked after {checks} seconds"
        )

    def test_long_429_does_not_flush_next_notification(self):
        """The second delivery must wait until the server's requested time."""
        from urllib.error import HTTPError
        from unittest.mock import MagicMock
        from types import SimpleNamespace
        from queue import Queue

        now, times = [0], []

        def advance(t):
            now[0] += t

        def respond(*args, **kwargs):
            times.append(now[0])
            if len(times) == 1:
                raise HTTPError(
                    "https://test.invalid/",
                    429,
                    "retry later",
                    {"Retry-After": "5"},
                    io.BytesIO(b'{"retry_after": 5.0}'),
                )
            obj = MagicMock()
            obj.__enter__.return_value.status = 204
            return obj

        delivery = object.__new__(dn._Delivery)
        delivery.hook = SimpleNamespace(number=1, endpoint="https://test.invalid/")
        delivery.log, delivery.closed, delivery.queue = Mock(), False, Queue()
        delivery.enqueue({"content": "First"})
        delivery.enqueue({"content": "Second"})
        delivery.finish()
        with (
            patch.object(dn, "build_opener") as builder,
            patch.object(dn.time, "sleep", side_effect=advance),
        ):
            builder.return_value.open.side_effect = respond
            delivery._deliver()
        self.assertTrue(
            len(times) >= 2 and times[1] >= 5, f"transport calls at {times}"
        )

    def test_auto_rejoin_share_url(self):
        import recovery
        import private_server

        cfg = dict(
            auto_rejoin=True,
            private_server="https://www.roblox.com/share?code=sample&type=Server",
        )
        with self.assertRaises(private_server.UnsupportedShareLink):
            private_server.game_uri(cfg["private_server"], "nightcap")
        with self.assertRaises(ValueError):
            recovery.validate(cfg)

    def test_conflicting_pop_order(self):
        """A UI warning or rejection is preferable, effects may be active together."""
        import event_actions

        cfg = dict(
            auto_pop=True, pop_rules="RAINY=Heavenly Potion*1;RAINY=Oblivion Potion*1"
        )
        with self.assertRaises(ValueError):
            event_actions.validate(cfg)

    def test_selector_timer_visible(self):
        import live_session

        entry = bs.Selector([(30, "RAINY")], lambda: "NORMAL")
        self.assertIsNotNone(
            live_session.event("next-" + entry.activity, entry.next_visit)
        )

    def test_retry_once_before_use(self):
        """recheck a safe, conclusively pre-confirm failure before dropping a row."""
        entry = bs.Selector([(0, "HELL")], lambda: "NORMAL")
        with (
            patch.object(bs, "_open", return_value=None),
            patch.object(bs, "_close_inventory"),
            patch.object(bs, "_press") as confirm,
        ):
            entry.visit(active, Mock())
        confirm.assert_not_called()
        self.assertEqual(len(entry.pending), 1)

    def test_daily_rewards_statistics_split(self):
        from types import SimpleNamespace
        from session_stats import profile_key

        self.assertNotEqual(
            profile_key(SimpleNamespace(daily_rewards=True)),
            profile_key(SimpleNamespace(daily_rewards=False)),
        )

    def test_unknown_aura_is_not_unequipped(self):
        self.assertNotEqual(
            aw.equipped_id('Equipped "Carillion"'), aw.equipped_id("Equipped _None_")
        )

    def test_proxy_incomplete_reply(self):
        """A partial, disconnected local service must not report UDP readiness. Fake bytes only."""
        from unittest.mock import MagicMock
        import nightcap_proxy as proxy

        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.makefile.return_value = io.BytesIO(bytes([5, 0, 5, 0, 0]))
        with (
            patch.object(proxy.socket, "create_connection", return_value=conn),
            self.assertRaises(ValueError),
        ):
            proxy.check_udp(1234)

    def test_winter_selector_holds(self):
        base = dict(auto_selector=True, selector_snowy=True, selector_schedule="0=HELL")
        for overrides in (dict(hold_snowy=True), dict(selector_schedule="0=SNOWY")):
            with self.assertRaises(ValueError):
                bs.validate(base | overrides)
        self.assertFalse(bs.Selector([(0, "HELL")], lambda: "NORMAL", "SNOWY").due())
        self.assertFalse(
            bs.Selector([(0, "HELL")], lambda: "[EVENT] SNOWY", "SNOWY").due()
        )
        self.assertTrue(bs.Selector([(0, "HELL")], lambda: "SNOWY", "SNOWY").due())

    def test_stop_during_personal_bot_rate_limit(self):
        """An outgoing reply should not starve incoming Stop on a different route."""
        import remote_control as rc
        import test_remote_control as trc

        context = fixture(self, trc.SessionTest)
        session = rc.Session(context.w, False, False, owner=trc.OWNER, token="stub")
        history = []

        def api(path, data=None, image=None):
            if path == "/users/@me/channels":
                return trc.DM
            if "limit=1" in path and "after=" not in path:
                return []
            if data is not None:
                history.append("reply 429")
                raise rc.DiscordError(429, 5)
            history.append("poll")
            return (
                [trc.msg("/status", 1)]
                if history.count("poll") == 1
                else [trc.msg("/stop", 5)]
            )

        clock = [trc.NOW]

        def wait(delay):
            clock[0] += delay
            return clock[0] - trc.NOW >= 18

        with (
            patch.object(rc.time, "time", side_effect=lambda: clock[0]),
            patch.object(session, "api", side_effect=api),
            patch.object(
                session, "answer", return_value=({"content": "ok"}, None, None)
            ) as answer,
            patch.object(session.cancel, "wait", side_effect=wait),
        ):
            session.serve()
        self.assertFalse(session.failure)
        self.assertTrue(
            any("/stop" in call.args[0] for call in answer.call_args_list), str(history)
        )

    def test_monitor_auto_play_needs_an_explicit_hint(self):
        """Monitor is documented as read-only. An inapplicable option should be reported."""
        from types import SimpleNamespace

        args = SimpleNamespace(
            auto_play=True,
            fishing=False,
            anti_afk=False,
            vip=False,
            quest_board=(),
            claim_quests=False,
            biome_randomizer=False,
            strange_controller=False,
            memory_match=False,
        )
        report = Mock()
        with patch.object(app, "PlayButton") as button:
            result = app.run_macro(args, Mock(), Mock(), report)
        self.assertEqual(result, 0)
        button.assert_not_called()
        self.assertTrue(report.called, "Ignored Auto Play with no warning")

    def test_selector_overdue_latest_only(self):
        with patch.object(bs.time, "monotonic", return_value=0) as now:
            entry = bs.Selector([(0, "HELL"), (60, "RAINY")], lambda: "NORMAL")
            now.return_value = 4200
            with (
                patch.object(bs, "_open", return_value=None) as op,
                patch.object(bs, "_close_inventory"),
            ):
                entry.visit(active, Mock())
            self.assertEqual(op.call_count, 1)
            self.assertEqual(op.call_args.args[0], bs.DRIVES["RAINY"])
            self.assertFalse(entry.pending)

    def test_selector_after_stop(self):
        """Avoid silently accepting a row after the scheduled end of a session."""
        data = dict(
            cfg.DEFAULTS,
            auto_selector=True,
            selector_schedule="90=HELL",
            stop_minutes=30,
        )
        with self.assertRaises(ValueError):
            season.validate(data)

    def test_damaged_timer_must_not_allow_an_unbounded_session(self):
        import json

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(cfg, "CONFIG", Path(folder) / "settings.json"),
        ):
            data = dict(cfg.DEFAULTS, stop_minutes="60", fishing=True)
            cfg.CONFIG.write_text(json.dumps(data))
            result = cfg.load()
            try:
                season.validate(result)
            except ValueError:
                return
            self.assertFalse(result["stop_minutes"] == 0 and result["fishing"])

    def test_clip_eden_while_pending(self):
        """A separate Eden event should be identified even when recording another aura."""
        import aura_clips as clips
        import test_aura_clips as tclip

        helper = fixture(self, tclip.ClipTests)
        rec, desk = helper.rec, helper.d
        rec.tick(desk, 0)
        with patch.object(clips.time, "monotonic", return_value=1.0):
            rec.request("Origin")
            rec.tick(desk, 1.1)
        with patch.object(clips.time, "monotonic", return_value=5.5):
            rec.request("Eden")
            rec.tick(desk, 5.6)
        with patch.object(clips, "save", return_value="clip.mp4") as save:
            for now in [6.1, 6.2, 7, 10.6, 12]:
                rec.tick(desk, now)
        self.assertIn("Eden", [call.args[0] for call in save.call_args_list])


if __name__ == "__main__":
    unittest.main(verbosity=2)
