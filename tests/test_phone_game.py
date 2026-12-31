"""No display, game or real compositor is used by these tests."""
import json
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import phone_game as game


class PhoneGameTests(unittest.TestCase):
    def setUp(self):
        self.run = self.enterContext(patch.object(game.subprocess, "run"))
        self.w = SimpleNamespace(
            config={"launch_client": "Nightcap", "desktop_mode": "auto"},
            launch_env={"XDG_CURRENT_DESKTOP": "Hyprland", "XDG_SESSION_TYPE": "wayland"},
            background=SimpleNamespace(busy=False, host=None), closing=False)
        self.row = dict(pid=120, address="0xdead", mapped=True, hidden=False,
                        workspace={"id": 2}, **{"class": game.NIGHTCAP_APP_ID})
        self.target = game.Target(120, "0xdead")

    def answer(self, data):
        self.run.return_value = SimpleNamespace(stdout=json.dumps(data).encode())

    def test_selects_unique_game_behind_dialog_or_on_another_workspace(self):
        dialog = self.row | {"class": "Toplevel", "pid": 121, "address": "0xbeef"}
        for workspace in (2, 3):
            self.answer([dialog | {"workspace": {"id": workspace}}, self.row])
            self.assertEqual(game.candidate(self.w), self.target)
            self.answer(dialog)
            self.assertFalse(game.foreground(self.w, self.target))
            self.answer(self.row)
            self.assertTrue(game.foreground(self.w, self.target))
        self.assertEqual([call.args[0] for call in self.run.call_args_list],
                         [["hyprctl", "-j", name] for name in ("clients", "activewindow", "activewindow")] * 2)

    def test_never_selects_between_multiple_games(self):
        self.answer([self.row, self.row | {"address": "0xabba"}])
        self.assertIsNone(game.candidate(self.w))

    def test_focus_requires_same_process_and_window(self):
        for changed in ({"pid": 121}, {"address": "0xaaa"}, {"mapped": False}, {"hidden": True},
                        {"class": "browser", "title": game.NIGHTCAP_APP_ID}):
            self.answer(self.row | changed)
            self.assertFalse(game.active(self.target))
            self.assertFalse(game.foreground(self.w, self.target))
        self.assertFalse(game.active(None))

    def test_invalid_identity_is_not_eligible(self):
        self.assertEqual(game.parse('{"pid":312,"address":"0xf"}'), game.Target(312, "0xf"))
        for raw in ('{}', 'null', '[]', 'not JSON', '{"pid":true,"address":"0xf"}',
                    '{"pid":312,"address":"0x0"}', '{"pid":312,"address":"0xf","other":1}'):
            self.assertIsNone(game.parse(raw))
        for changed in ({"pid": 0}, {"pid": True}, {"address": None}, {"address": "0x0"},
                        {"address": "not-hex"}, {"mapped": False}, {"hidden": True}):
            self.answer([self.row | changed])
            self.assertIsNone(game.candidate(self.w))

    def test_unknown_controller_and_incompatible_modes_do_not_query_hyprland(self):
        self.assertIsNone(game.candidate(SimpleNamespace()))
        self.assertFalse(game.foreground(SimpleNamespace(), self.target))
        for obj, change in [(self.w, dict(closing=True)), (self.w.background, dict(host=object())),
                            (self.w.background, dict(busy=True)), (self.w, dict(config={})),
                            (self.w, dict(launch_env={"XDG_SESSION_TYPE": "x11"}))]:
            with patch.dict(vars(obj), change):
                self.assertIsNone(game.candidate(self.w))
                self.assertFalse(game.foreground(self.w, self.target))
        self.run.assert_not_called()

    def test_compositor_failure_and_invalid_replies_are_unavailable(self):
        for data in ({}, None, [None, "invalid"]):
            self.answer(data)
            self.assertIsNone(game.candidate(self.w))
            self.assertFalse(game.active(self.target))
        self.run.return_value = SimpleNamespace(stdout=b"truncated")
        self.assertIsNone(game.candidate(self.w))
        for error in (subprocess.TimeoutExpired("hyprctl", .6), FileNotFoundError()):
            self.run.side_effect = error
            self.assertIsNone(game.candidate(self.w))
            self.assertFalse(game.foreground(self.w, self.target))
