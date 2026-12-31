from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import app
import fishing
import game
import live_session as live
import questboard as qb
import session_stats
from localization import tr


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.run = live.Run()
        self.clock = self.enterContext(patch.object(live, "time")).monotonic
        self.clock.return_value = 0.

    def read(self, key, value):
        self.run.read(live.event(key, value))

    def test_confirmed_cost_travels_over_ui_pipe_and_resets_between_runs(self):
        self.run.start()
        self.read("points", 500)
        self.read("spent", 6250)
        self.assertEqual(self.run.counts["spent"], 6250)
        self.assertEqual(self.run.counts["points"] - self.run.counts["spent"], -5750)
        self.run.start()
        self.assertEqual(self.run.counts["spent"], 0)

    def test_idle_running_frozen_stop_and_restart(self):
        self.assertEqual(self.run.status(), tr("Готов к запуску"))
        self.assertEqual(self.run.clocks()["biome"], "—")
        self.run.start()
        self.clock.return_value = 59.9
        self.read("caught", 7)
        self.read("stage", "route")
        self.assertEqual(self.run.status(), tr("Иду к воде"))
        self.assertEqual(self.run.clocks()["rate"], "—")
        self.clock.return_value = 120
        self.assertEqual(self.run.clocks()["rate"], "210.0")
        self.clock.return_value = 26 * 3600 + 1
        self.run.stop()
        self.clock.return_value += 600
        self.run.stop()
        self.assertEqual(self.run.clocks()["elapsed"], "26:00:01")
        self.read("caught", 1)
        self.assertEqual(self.run.counts["caught"], 7)
        self.run.start()
        self.assertFalse(self.run.counts)
        self.assertEqual(self.run.clocks()["elapsed"], "00:00:00")

    def test_queued_disabled_active_and_completed(self):
        self.run.start()
        self.read("next-board", 0)
        self.read("next-sc", 123.5)
        self.read("next-memory", 12 * 3600)
        clocks = self.run.clocks()
        self.assertEqual(clocks["sc"], "00:02:04")
        self.assertEqual(clocks["board"], tr("В очереди"))
        self.assertEqual(clocks["memory"], "12:00:00")
        self.assertEqual(clocks["br"], "—")
        self.read("stage", "board")
        self.assertEqual(self.run.clocks()["board"], tr("Сейчас"))
        self.read("stage", "fishing")
        self.read("next-board", 3605)
        self.clock.return_value = 130
        self.assertEqual(self.run.clocks()["board"], "00:57:55")
        self.assertEqual(self.run.clocks()["sc"], tr("В очереди"))
        self.run.stop()
        for key in live.TIMERS:
            self.assertEqual(self.run.clocks()[key], "—")

    def test_whole_hour_deadline_with_fractional_monotonic_clock(self):
        self.run.start()
        for start in (41.01, 42.37, 43.99):
            self.clock.return_value = start
            self.read("next-board", start + 3600)
            self.assertEqual(self.run.clocks()["board"], "01:00:00")
            self.clock.return_value += 1
            self.assertEqual(self.run.clocks()["board"], "00:59:59")
            self.clock.return_value = start + 3599.8
            self.assertEqual(self.run.clocks()["board"], "00:00:01")
            self.clock.return_value = start + 3601
            self.assertEqual(self.run.clocks()["board"], tr("В очереди"))

    def test_grail_countdown_rounds_remaining_time_only_once(self):
        self.run.start()
        self.clock.return_value = 1200.4
        self.read("grail", ({"SNOWY"}, 1753.619))
        self.assertEqual(self.run.grail_status(), (("SNOWY",), "00:09:14"))
        self.clock.return_value = 1753.618
        self.assertEqual(self.run.grail_status(), (("SNOWY",), "00:00:01"))
        self.clock.return_value = 1753.619
        self.assertEqual(self.run.grail_status(), ((), "—"))

    def test_grail_biomes_share_a_countdown_and_expire_instead_of_queueing(self):
        self.run.start()
        self.read("grail", ({"WINDY"}, 3600.))
        self.assertEqual(self.run.grail_status(), (("WINDY",), "01:00:00"))
        self.clock.return_value = 3000.
        self.assertEqual(self.run.grail_status()[1], "00:10:00")
        self.read("grail", ({"WINDY", "RAINY"}, 6600.))
        self.clock.return_value = 3600.
        self.assertEqual(self.run.grail_status(), (("WINDY", "RAINY"), "00:50:00"))
        for line in ("grail -1 7212", "grail 512 8595", "grail 0 42 x", "grail 2 nan", "grail foo 6000",
                     "grail 1 4.3.2", "grail 1 -10.0", "grail 1 42e5", "grail 1 0.1234567"):
            self.run.read(live.PREFIX + line)
        self.assertEqual(self.run.grail_status(), (("WINDY", "RAINY"), "00:50:00"))
        self.clock.return_value = 6600.
        self.assertEqual(self.run.grail_status(), ((), "—"))
        for data in (({"NORMAL"}, 123.), ({"WINDY"}, float("inf")), ("WINDY", 30.)):
            self.assertIsNone(live.event("grail", data))
        self.read("grail", ({"WINDY"}, 8800.))
        self.run.stop()
        self.assertEqual(self.run.grail_status(), ((), "—"))
        self.run.start()
        self.assertEqual(self.run.grail_status(), ((), "—"))

    def test_slots_unknown_until_current_visit_is_confirmed(self):
        self.run.start()
        self.read("slots", 2)
        self.read("stage", "fishing")
        self.assertEqual(self.run.slots, 2)
        self.read("stage", "board")
        self.read("stage", "idle")
        self.assertIsNone(self.run.slots)
        self.read("stage", "board")
        self.read("slots", 0)
        self.assertEqual(self.run.slots, 0)

    def test_biome_clock_and_five_latest_known_biomes(self):
        self.run.start()
        self.run.biome("NORMAL")
        self.clock.return_value = 5
        self.run.biome("NORMAL")
        self.assertEqual(self.run.clocks()["biome"], "00:00:05")
        self.run.biome("untrusted")
        self.assertEqual(self.run.clocks()["biome"], "—")
        for name in ("RAINY", "RAINY", "STARFALL", "WINDY", "HELL", "NORMAL"):
            self.run.biome(name)
        self.assertEqual(tuple(self.run.history), ("NORMAL", "HELL", "WINDY", "STARFALL", "RAINY"))
        self.clock.return_value += 63
        self.run.stop()
        self.run.biome("NULL")
        self.clock.return_value += 400
        self.assertEqual(self.run.clocks()["biome"], "00:01:03")
        self.run.start()
        self.assertFalse(self.run.history)

    def test_no_unknown_free_form_or_negative_events(self):
        self.run.start()
        self.read("slots", 2)
        for text in ("untrusted", "stage x", "caught 2.0", "slots 4", "next-board -5", "points 1234567891234",
                     "next-else 1", "stage fishing\nhello", "sold -1", "claimed 1 someone"):
            self.run.read(live.PREFIX + text)
        self.assertEqual(self.run.stage, "waiting")
        self.assertFalse(self.run.timers or self.run.counts)
        self.assertEqual(self.run.slots, 2)
        for k, v in (("bad", 10), ("points", False), ("next-br", float("inf")), ("stage", "secret"), ("slots", 4)):
            self.assertIsNone(live.event(k, v))

    def test_pipe_only_in_desktop_sessions_and_not_in_logs(self):
        stream = StringIO()
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.object(app, "STATE_DIR", folder), redirect_stdout(stream):
            with patch.object(app, "_DESKTOP_PROGRESS", False):
                app.progress("caught", 5)
            with patch.object(app, "_DESKTOP_PROGRESS", True):
                app.progress("board", 1)
                app.progress("stage", "secret")
                app.progress("next-br", 3600.6)
        self.assertEqual(stream.getvalue().splitlines(), [live.event("board", 1), live.event("next-br", 3601)])
        self.assertFalse(list(folder.iterdir()))

    def test_timer_change_after_visit_and_no_duplicate_idle_notifications(self):
        stop = Event()
        log = SimpleNamespace(current="WINDY")
        board = qb.QuestBoard(True, {"fishing"}, False)
        board.next_visit = 0

        def finish(*_):
            board.next_visit = 99999999999

        attempts = 0

        def advance(_):
            nonlocal attempts
            attempts += 1
            if attempts == 5:
                stop.set()

        with (patch.object(app, "_DESKTOP_PROGRESS", True), patch.object(app, "progress") as send,
              patch.object(game.desktop, "foreground", return_value=object()),
              patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(board, "visit", side_effect=finish), patch.object(stop, "wait", side_effect=advance)):
            app.run_game_actions(stop, log, Mock(), None, None, {game.BR: 0}, 0, stop.is_set,
                                 visits=[board], held=("WINDY",))
        self.assertEqual([x.args for x in send.call_args_list], [
            ("next-board", 0), ("next-br", 0), ("stage", "board"),
            ("next-board", 99999999999), ("stage", "idle")])

    def test_final_slot_count_only_after_confirmed_actions(self):
        done = qb.Paper("Minnow Rookie", "fishing", "claim")
        active = qb.Paper("Basic Hunt", "aura", "active")
        offer = qb.Paper("River Angler", "fishing", "accept")
        for ok, expected in ((True, [2]), (False, [])):
            slots = []
            with (patch.object(qb, "wait_paper", side_effect=[done, active, offer, active, active, offer]),
                  patch.object(qb, "next_page", return_value=True), patch.object(qb, "press", side_effect=[True, ok])):
                self.assertEqual(qb.review(None, lambda: False, Mock(), {"fishing"}, True, on_slots=slots.append), ok)
            self.assertEqual(slots, expected)

    def test_unconfirmed_result_is_separate_from_failures_and_never_prompts_a_sale(self):
        self.run.start()
        data = Path(self.enterContext(tempfile.TemporaryDirectory())) / "stats.sqlite3"
        recorder = session_stats.Recorder(data, self.fail)
        recorder.on_event = lambda k, n, _: self.read(k, n)
        fisher = fishing.Fisher(record=recorder.record, sell_every=1, sell_on_start=False, say=Mock())
        fisher.pause = True
        for outcome in ("lost", "unread_result", "pending", "failed"):
            self.assertTrue(fisher.finish_catch(lambda: False, outcome, 20))
            self.assertFalse(fisher.sell_pending or fisher.since_sell)
        self.assertTrue(fisher.finish_catch(lambda: False, "caught", 20))
        self.assertTrue(fisher.sell_pending)
        recorder.close()
        self.assertEqual(self.run.counts, {"caught": 1, "uncertain": 3, "failed": 1})
        self.assertEqual(session_stats.summary(file=data).counts, self.run.counts)
