"""Desktop editor messages and worker transitions without a real display or input."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import desktop_config as config
import profiles
from remote_control import Session
import scenario_steps as recipes
from scenario_studio import Studio
import scenarios
import season
from ui_controller import session_running


class StudioTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "CONFIG", folder / "test.json"))
        self.clock = self.enterContext(patch.object(scenarios.time, "monotonic_ns", return_value=1000))
        owner = self.w = Mock(child=None, closing=False, scenario_dialog=None)
        owner.background.busy = False
        owner.background.host.running.return_value = True
        owner._launch_worker.side_effect = lambda: setattr(owner, "child", SimpleNamespace(returncode=None))
        self.messages = []
        self.editor = owner.scenario_studio = Studio(owner, self.send)

    def send(self, **data):
        self.messages.append(json.loads(json.dumps(data)))

    def request(self, op, **args):
        before = len(self.messages)
        self.editor.request(dict(action="scenario", op=op, **args))
        response = self.messages[before]["studio"]
        self.assertEqual(response["op"], op)
        return response

    def complete_step(self):
        self.clock.return_value = self.w.recovery.stop_ns
        self.assertTrue(self.w.recovery.accept_result(scenarios.result_line("elapsed")))
        self.w.child.returncode = 0
        self.w.child = None

    def test_all_options_are_validated_snapshots_without_secrets_or_spending(self):
        cfg = dict(config.DEFAULTS, webhook_url="SECRET", private_server="PRIVATE", discord=True, auto_rejoin=True,
                   **dict.fromkeys(season.RESOURCE_ACTIONS, True))
        config.save(cfg)
        profiles.save("Mine", cfg)
        before = config.CONFIG.read_bytes()
        data = self.request("open")
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["options"]), 9)
        self.assertEqual([o["action"] for o in data["options"][-3:]], ["sell", "board", "memory"])
        self.assertEqual(data["template"]["stop_time"], "08:00")
        self.assertEqual(len(data["template"]["steps"]), 5)
        self.assertEqual(set(data["named"]), {"biome", "merchant"})
        for option in data["options"]:
            step = dict(option, minutes=10, condition="timer", target=0, on_timeout="stop")
            recipes.decode(dict(steps=[step], stop_time=""))
        data = self.request("save", name="Night", recipe=data["template"])
        self.assertTrue(data["ok"])
        self.assertNotIn("SECRET", str(self.messages))
        self.assertNotIn("PRIVATE", str(self.messages))
        self.assertTrue(set(profiles.KEYS).isdisjoint(season.RESOURCE_ACTIONS))
        for row in data["options"] + data["template"]["steps"] + data["recipes"]["Night"]["steps"]:
            self.assertEqual(set(row["profile"]), set(profiles.KEYS))
            self.assertFalse(any(row["profile"][k] for k in ("biome_randomizer", "strange_controller", "unequip_once")))
        self.assertEqual(before, config.CONFIG.read_bytes())
        self.w._launch_worker.assert_not_called()

    def test_disabled_quest_types_are_not_reenabled_for_template(self):
        config.save(dict(config.DEFAULTS, **{"quest_" + k: False for k in config.QUEST_KINDS}))
        data = self.request("open")
        self.assertTrue(data["ok"])
        self.assertTrue(data["templateError"])
        self.assertEqual([step["action"] for step in data["template"]["steps"]], ["timed", "sell", "memory", "timed"])
        for entry in data["options"] + data["template"]["steps"]:
            self.assertFalse(entry["profile"]["quest_board"])
            self.assertFalse(config.quest_kinds(entry["profile"]))
        self.assertTrue(self.request("save", name="No board", recipe=data["template"])["ok"])

    def test_library_conflict_explicit_overwrite_and_delete(self):
        recipe = self.request("open")["template"]
        saved = self.request("save", recipe=recipe, name="  Test ")
        self.assertEqual(saved["name"], "Test")
        recipe["steps"][0].update(minutes=40, condition="caught", target=8, on_timeout="next")
        refused = self.request("save", recipe=recipe, name="Test")
        self.assertFalse(refused["ok"])
        self.assertTrue(refused["conflict"])
        self.assertFalse(self.request("save", recipe=recipe, name="Test", overwrite=1)["ok"])
        self.assertEqual(self.request("open")["recipes"], saved["recipes"])
        self.assertTrue(self.request("save", recipe=recipe, name="Test", overwrite=True)["ok"])
        config.save(dict(config.DEFAULTS, sell_limit=4))
        self.assertEqual(self.request("open")["recipes"]["Test"], recipe)
        self.assertEqual(self.request("delete", name="Test")["recipes"], {})
        self.assertFalse(self.request("delete", name="Test")["ok"])
        self.assertEqual(recipes.read(), {})

    def test_reject_unsafe_or_malformed_requests_before_saving_or_launching(self):
        original = self.request("open")["template"]
        for change in (
                lambda s: s["profile"].update(merchant_buy=True),
                lambda s: s["profile"].update(strange_controller=True),
                lambda s: s["profile"].update(unequip_once=True),
                lambda s: s["profile"].update(sell_on_start=1),
                lambda s: s.update(action="sell"),
                lambda s: s.pop("action"),
                lambda s: s.update(minutes=False),
                lambda s: s.update(condition="caught", target=0)):
            recipe = deepcopy(original)
            change(recipe["steps"][0])
            for op in ("save", "start"):
                response = self.request(op, recipe=recipe, name="test")
                self.assertFalse(response["ok"])
                self.assertTrue(response["error"])
        self.assertFalse(self.request("start", recipe=None)["ok"])
        self.assertFalse(self.request("start", recipe=dict(original, steps=original["steps"] * 3))["ok"])
        self.assertFalse(self.request("unknown")["ok"])
        self.assertFalse(recipes.path().exists())
        self.w._launch_worker.assert_not_called()

    def test_queue_progress_only_on_changes_and_ends_on_last_step(self):
        template = self.request("open")["template"]
        recipe = dict(steps=template["steps"][::4], stop_time="")
        self.assertTrue(self.request("start", recipe=recipe)["ok"])
        self.assertTrue(self.messages[-1]["scenarioRun"]["active"])
        self.assertEqual(self.messages[-1]["scenarioRun"]["index"], 0)
        size = len(self.messages)
        self.editor.poll()
        self.assertEqual(size, len(self.messages))
        self.complete_step()
        self.assertTrue(session_running(self.w))
        self.assertFalse(self.request("start", recipe=recipe)["ok"])
        self.editor.poll()
        self.assertEqual(self.w._launch_worker.call_count, 2)
        self.assertEqual(self.messages[-1]["scenarioRun"]["index"], 1)
        self.complete_step()
        self.editor.poll()
        final = self.messages[-1]["scenarioRun"]
        self.assertFalse(session_running(self.w))
        self.assertEqual(final["history"], ["timer", "timer"])
        self.assertFalse(final["active"])
        self.assertEqual(final["index"], 1)
        self.assertTrue(final["message"])

    def test_stop_after_exit_never_launches_another_step(self):
        recipe = self.request("open")["template"]
        recipe["stop_time"] = ""
        self.request("start", recipe=recipe)
        self.complete_step()
        scenarios.cancel(self.w)
        self.editor.poll()
        self.assertFalse(self.messages[-1]["scenarioRun"]["active"])
        self.w._launch_worker.assert_called_once()

    def test_stop_received_while_spawning_the_next_worker_targets_the_queue(self):
        recipe = self.request("open")["template"]
        recipe["stop_time"] = ""
        self.request("start", recipe=recipe)
        self.complete_step()
        session = Session(self.w, False, False)
        self.w.stop.side_effect = lambda: setattr(self.w, "stop_requested", True)
        queued = Event()
        enqueue = session.incoming.put
        results = []
        worker = Thread(target=lambda: results.append(session.answer(["/stop"])), daemon=True)

        def push(item):
            enqueue(item)
            queued.set()

        def launch():
            worker.start()
            self.assertTrue(queued.wait(2))
            self.w.child = SimpleNamespace(returncode=None)

        self.w._launch_worker.side_effect = launch
        with patch.object(session.incoming, "put", side_effect=push):
            self.editor.poll()
            session.tick(Mock())
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertIn("Stop requested", results[0][0]["content"])
        self.assertFalse(self.editor.active)
        self.w.stop.assert_called_once()

    def test_cancel_or_failure_during_launch_does_not_leave_a_live_worker(self):
        for fail in (False, True):
            self.w.child = None
            self.w.stop.reset_mock()
            recipe = self.request("open")["template"]
            recipe["stop_time"] = ""
            self.w._launch_worker.side_effect = lambda: setattr(self.w, "child", SimpleNamespace(returncode=None))
            self.assertTrue(self.request("start", recipe=recipe)["ok"])
            self.complete_step()

            def launch():
                self.w.child = SimpleNamespace(returncode=None)
                if fail:
                    raise OSError("partial startup")
                self.editor.abort()

            self.w._launch_worker.side_effect = launch
            self.editor.poll()
            self.assertFalse(self.editor.active)
            self.w.stop.assert_called_once()

    def test_busy_or_unavailable_background_does_not_prevent_editing(self):
        self.w.child = Mock()
        recipe = self.request("open")["template"]
        self.assertTrue(self.request("save", recipe=recipe, name="Next")["ok"])
        self.assertFalse(self.request("start", recipe=recipe)["ok"])
        self.w.child = self.w.background.host = None
        self.assertFalse(self.request("start", recipe=recipe)["ok"])
        self.w._launch_worker.assert_not_called()
        self.assertFalse(any("scenarioRun" in m for m in self.messages))

    def test_closing_stops_running_child_and_suppresses_ui_messages(self):
        self.request("start", recipe=self.request("open")["template"])
        size = len(self.messages)
        self.w.closing = True
        self.editor.poll()
        self.assertEqual(len(self.messages), size)
        self.assertFalse(self.editor.queue.active)
        self.w.stop.assert_called_once()

    def test_failed_next_worker_finishes_and_does_not_leak_local_path(self):
        recipe = self.request("open")["template"]
        recipe["stop_time"] = ""
        self.request("start", recipe=recipe)
        self.complete_step()
        self.w._launch_worker.side_effect = OSError("private path")
        self.editor.poll()
        final = self.messages[-1]["scenarioRun"]
        self.assertFalse(final["active"])
        self.assertTrue(final["message"])
        self.assertNotIn("private path", final["message"])
