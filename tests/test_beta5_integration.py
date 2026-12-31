"""Desktop, worker and game handoffs without connecting to a running client."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import desktop_ui
import fishing
import scenarios
import ui_controller


class LiveTests(unittest.TestCase):
    def test_idle_controller_does_not_copy_tk_text_buffer(self):
        cache = ui_controller.LogSnapshot()
        window = SimpleNamespace(log=Mock())
        window.log.get.return_value = "\n".join(map(str, range(130)))
        lines = cache.read(window)
        self.assertEqual(lines, list(map(str, range(129, 29, -1))))
        for _ in range(250):
            self.assertIs(cache.read(window), lines)
        window.log.get.assert_called_once()
        window.log_revision = 1
        window.log.get.return_value = "updated"
        self.assertEqual(cache.read(window), ["updated"])

    def test_rejoin_can_only_target_disconnected_game_with_local_recovery(self):
        w = Mock(stop_requested=False, closing=False)
        w.recovery.may_retry.return_value = True
        w.background.busy = False
        w.background.host = None
        w.child.poll.return_value = None
        w.session.run.stage = "fishing"
        self.assertFalse(desktop_ui.Window.request_remote_rejoin(w))
        w.background.host = Mock()
        w.background.host.server.poll.return_value = None
        w.background.host.player.poll.return_value = None
        self.assertFalse(desktop_ui.Window.request_remote_rejoin(w))
        w.background.host.player.poll.return_value = 1
        w.recovery.may_retry.return_value = False
        self.assertFalse(desktop_ui.Window.request_remote_rejoin(w))
        w.child.terminate.assert_not_called()
        w.recovery.may_retry.return_value = True
        self.assertTrue(desktop_ui.Window.request_remote_rejoin(w))
        w.child.terminate.assert_called_once()
        self.assertTrue(w.recovery.lost_player)
        w.background.host.player.terminate.assert_not_called()

    def test_done_marker_is_consumed_before_normal_logs(self):
        w = Mock()
        line = scenarios.result_line("done")
        desktop_ui.Window.log_line(w, line)
        w.recovery.accept_result.assert_called_once_with(line)
        w.log.insert.assert_not_called()


class Actions(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(app.game, "handle_daily_rewards", return_value=True))
        self.enterContext(patch.object(app, "progress"))
        self.report = Mock()

    def test_board_and_memory_only_advance_at_explicit_boundary(self):
        for activity, result in [("memory", "skip"), ("memory", "done"), ("board", "done"), ("board", None)]:
            v = Mock(activity=activity, outcome=result)
            self.assertEqual(app.run_single_action(activity, None, [v], lambda: False, self.report), result)
            v.visit.assert_called_once()
        self.assertIsNone(app.run_single_action("board", None, [], lambda: False, self.report))
        v = Mock(activity="memory", outcome="done")
        self.assertIsNone(app.run_single_action("memory", None, [v], lambda: True, self.report))
        v.visit.assert_not_called()

    def test_scenario_sale_requires_full_sale_and_closed_dialogue_and_never_casts(self):
        for sold, done, closed, status in [(0,True,True,"done"), (8,True,True,"done"),
                                          (2,False,True,None), (8,True,False,None)]:
            with self.subTest(sold=sold,done=done,closed=closed):
                f = fishing.Fisher(sell_on_start=True, sell_limit=0, say=self.report)
                with (patch.object(f, "prepare_spawn", return_value=True),
                      patch.object(fishing.game, "align_camera", return_value=True),
                      patch.object(fishing, "nap", return_value=True),
                      patch.object(fishing, "walk", return_value=True) as walk,
                      patch.object(fishing, "talked", return_value=True),
                      patch.object(fishing, "sell", return_value=(sold,done)) as sale,
                      patch.object(fishing, "close_fishing_shop", return_value=True),
                      patch.object(fishing, "close_flarg_dialogue", return_value=closed)):
                    self.assertEqual(app.run_single_action("sell",f,[],lambda:False,self.report), status)
                    sale.assert_called_once()
                    self.assertTrue(sale.call_args.kwargs["every"])
                    self.assertEqual(walk.call_count,1)
                    self.assertFalse(f.sell_pending)
