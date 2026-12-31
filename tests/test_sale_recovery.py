"""A reconnect can land exactly between a sale click and its acknowledgement."""
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import fishing
import game
from linux_desktop import Window
from roblox_session import RobloxSession


class SaleRecoveryTests(TestCase):
    def setUp(self):
        self.stop = Event()
        self.log = SimpleNamespace(session=RobloxSession(job="one", ready=True, accepted=True), identity=1)
        self.args = SimpleNamespace(private_server="test", log_file="test", log_dir=None,
                                    vip=False, sell_every=25, hold_biome=())
        self.fisher = fishing.Fisher(say=Mock(), unequip_on_spawn=False)
        window = Window("0x1", 0, 0, 1280, 720, "nightcap")
        self.enterContext(patch.object(game.desktop, "foreground", return_value=window))
        self.enterContext(patch.object(game.desktop, "arm"))
        self.close = self.enterContext(patch.object(game.desktop, "close"))

    def session(self):
        return app.run_game_session(self.args, self.stop, self.log, Mock(), None, self.fisher, {}, 0)

    def test_fp_tracking_for_live_session_and_summary_without_history(self):
        args = SimpleNamespace(memory_match=False, quest_board=(), claim_quests=False, fishing=True,
                               biome_randomizer=False, strange_controller=False, wait=0, vip=False,
                               sell_every=25, sell_on_start=True, sell_limit=0, record_stats=False,
                               anti_afk=False, unequip_once=True)
        with (patch.object(app, "wait_for_game", return_value=True),
              patch.object(app, "wait_for_initial_biome", return_value=True),
              patch.object(app.ocr, "reader"), patch.object(app, "run_game_session") as run):
            for history, desktop, events, expected in (
                    (False, False, None, False), (False, False, {"notify_status"}, False),
                    (False, False, {"notify_summary"}, True), (False, True, None, True),
                    (True, False, None, True)):
                args.record_stats = history
                notifier = None if events is None else SimpleNamespace(events=events)
                with self.subTest(history=history, desktop=desktop, events=events), \
                        patch.object(app, "_DESKTOP_PROGRESS", desktop):
                    app.run_macro(args, self.stop, self.log, Mock(), notifier=notifier)
                    self.assertIs(run.call_args.args[5].track_points, expected)
                    self.assertEqual(args.record_stats, history)

    def test_worker_recovery_needs_a_cast_before_another_sale(self):
        args = SimpleNamespace(memory_match=False, quest_board=(), claim_quests=False, fishing=True,
                               biome_randomizer=False, strange_controller=False, wait=0, vip=False,
                               sell_every=25, sell_on_start=True, sell_limit=0, record_stats=False,
                               anti_afk=False, unequip_once=True)
        with (patch.object(app, "wait_for_game", return_value=True),
              patch.object(app, "wait_for_initial_biome", return_value=True),
              patch.object(app.ocr, "reader"), patch.object(app, "run_game_session") as run):
            for ticket, restarts in ((object(), 0), (None, 1)):
                args.resume_ticket = ticket
                with patch.object(app, "aura_restart_count", return_value=restarts):
                    app.run_macro(args, self.stop, self.log, Mock())
                fisher = run.call_args.args[5]
                self.assertFalse(fisher.unequip_on_spawn or fisher.sell_pending)
                fisher.full_bag()
                self.assertTrue(fisher.failure)
                self.assertFalse(fisher.sell_pending)

    def test_interruption_in_shop_cannot_rearm_or_schedule_a_second_sale(self):
        def interrupted(*a, **kw):
            self.log.session = self.log.session.disconnected()
            return 0, False

        def act(*args, **kwargs):
            self.fisher.to_spot(args[7], selling=True)

        with (patch.object(self.fisher, "prepare_spawn", return_value=True),
              patch.object(game, "align_camera", return_value=True),
              patch.object(fishing, "walk", return_value=True),
              patch.object(fishing, "nap", return_value=True),
              patch.object(fishing, "talked", return_value=True),
              patch.object(fishing, "sell", side_effect=interrupted) as sell,
              patch.object(app, "run_game_actions", side_effect=act),
              patch.object(app, "wait_for_reconnect", return_value=None) as resume):
            self.assertEqual(self.session(), 1)
            sell.assert_called_once()
            self.assertFalse(self.fisher.sell_pending)
            resume.assert_not_called()

    def test_reconnect_preserves_full_bag_guard_and_attempt_limit(self):
        self.fisher.after_sell = True
        self.fisher.sell_pending = False
        self.fisher.route_retries = 2

        def act(*args, **kwargs):
            fisher = args[4]
            if fisher is self.fisher:
                self.log.session = RobloxSession(job="one", ready=True, accepted=True, generation=1)
            else:
                self.stop.set()
                self.assertEqual(fisher.route_retries, 2)
                fisher.full_bag()
                self.assertTrue(fisher.failure)
                self.assertFalse(fisher.sell_pending)

        with (patch.object(app, "run_game_actions", side_effect=act),
              patch.object(app, "wait_for_reconnect", side_effect=lambda *a, **kw: self.log.session)):
            self.assertEqual(self.session(), 0)

    def test_close_before_waiting_for_disconnect_after_route_error(self):
        def wait(stop, log, check, duration):
            if duration == app.RECONNECT_GRACE:
                self.close.assert_called()
                return False
            return True

        with (patch.object(app, "run_game_actions", return_value="no landing"),
              patch.object(app, "wait_for_session", side_effect=wait)):
            self.assertEqual(self.session(), 1)
