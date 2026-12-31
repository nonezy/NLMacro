"""Cross-visit tests with a simulated game clock and no desktop input."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import app
import game
import quest_actions as qa
import questboard as qb
from grail_state import GrailEffect, QUESTS
from roblox_session import RobloxSession

JOB = "12345678-1234-1234-1234-123456789abc"
JOIN = f"[FLog::Output] ! Joining game '{JOB}' place 15532962292 at 127.0.0.1"
ACCEPT = "[DFLog::NetworkClient] Connection accepted from 127.0.0.1|10000"
LOAD = "[FLog::GameJoinLoadTime] referral_page:, placeid:15532962292, userid:7234512345, universeid:12, "
LEFT = "[FLog::UgcExperienceController] UgcExperienceController: doTeleport: url"
READY = "[FLog::CreatorOutput] [BloxstrapRPC]"
WIND = qb.Paper("Resonance of Wind #4", "resonance", "accept", 3)
FROST = qb.Paper("Resonance of Frost", "resonance", "accept", 3)


def playing(load=LOAD):
    session = RobloxSession().read(JOIN).read(load).read(ACCEPT)
    return session.read("[FLog::CreatorOutput] [BloxstrapRPC]", in_game=True)


def rejoined(session, left, ready, *, load=LOAD):
    def line(at, entry):
        date = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return f"{date},1.01,123,6,Info {entry}"

    session = session.read(line(left, LEFT))
    for event in (JOIN, load, ACCEPT):
        session = session.read(line(left + 0.1, event))
    session = session.read(line(left + 1, READY), in_menu=True)
    return session.read(line(ready, READY), in_game=True)


class EffectTests(TestCase):
    def setUp(self):
        self.report = Mock()
        self.mono = self.enterContext(patch("time.monotonic", return_value=200.))
        self.epoch = self.enterContext(patch("time.time", return_value=100000.))
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(self.folder)))

    def advance(self, seconds):
        self.mono.return_value += seconds
        self.epoch.return_value += seconds

    def load(self, session=None, identity=(1, 2)):
        effect = GrailEffect()
        effect.bind(session or playing(), identity, self.report)
        return effect

    def test_only_native_player_for_this_place_between_join_and_accept_can_identify(self):
        for bad in ("[FLog::Chat] " + LOAD, "[FLog::CreatorOutput] " + LOAD,
                    LOAD.replace("15532962292", "42"), LOAD.replace("7234512345", "0")):
            with self.subTest(bad=bad):
                self.assertFalse(playing(bad).account_tag)
        self.assertFalse(RobloxSession().read(LOAD).account_tag)
        self.assertFalse(RobloxSession().read(JOIN).read(ACCEPT).read(LOAD).account_tag)
        session = playing("[I/Roblox] 2026-12-28T07:56:11Z,2.52,abc,6 " + LOAD)
        self.assertTrue(session.account_tag)
        self.assertNotIn(session.account_tag, repr(session))
        self.assertNotIn("7234512345", repr(session))
        self.assertFalse(session.disconnected().account_tag)
        self.assertFalse(session.read(JOIN).account_tag)

    def test_restart_preserves_remaining_time_and_quest_origin_without_crossing_accounts(self):
        effect = self.load()
        self.assertEqual(effect.path.name, f"grail-016-beta2-{playing().account_tag}.json")
        self.assertTrue(effect.confirm("WINDY", self.report, quest=True))
        self.advance(3000)
        restored = self.load(identity=(5, 6))
        self.assertEqual(restored.active, {"WINDY"})
        self.assertEqual(restored.quests, {"WINDY"})
        self.assertEqual(restored.until, 3800)
        self.assertTrue(restored.confirm("RAINY", self.report))
        self.assertFalse(restored.confirm("NORMAL", self.report))
        self.assertFalse(restored.confirm("WINDY", self.report))
        other = self.load(playing(LOAD.replace("7234512345", "7234512346")))
        self.assertFalse(other.active)
        self.assertNotEqual(other.path, restored.path)
        self.assertFalse(other.path.exists())
        self.assertEqual(restored.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("7234512345", str(restored.path) + restored.path.read_text())
        self.assertNotIn(JOB, restored.path.read_text())
        self.advance(3599)
        latest = self.load()
        self.assertEqual(latest.active, {"WINDY", "RAINY"})
        self.assertEqual(latest.quests, {"WINDY"})
        self.advance(1)
        self.assertFalse(latest.active)
        self.assertFalse(latest.quests)
        self.assertFalse(self.load().active)
        self.assertTrue(latest.confirm("WINDY", self.report))
        self.assertEqual(latest.active, {"WINDY"})

    def test_clock_stops_until_actual_gameplay_and_does_not_count_a_reloaded_log_twice(self):
        effect = self.load()
        effect.confirm("RAINY", self.report, quest=True)
        self.advance(114.49)
        effect.confirm("SNOWY", self.report)
        deadline = effect.until
        self.advance(2200)
        resumed = rejoined(playing(), 102000, 102030.585)
        self.assertAlmostEqual(self.load(resumed).until, deadline + 30.585)
        self.advance(15)
        again = self.load(resumed)
        self.assertAlmostEqual(again.until, deadline + 30.585)
        self.assertEqual(again.active, {"SNOWY", "RAINY"})
        self.assertEqual(again.quests, {"RAINY"})
        self.assertAlmostEqual(self.load().until, deadline + 30.585)
        self.advance(450)
        second = rejoined(resumed, 102440, 102455.125)
        self.assertAlmostEqual(self.load(second).until, deadline + 45.71)
        self.assertAlmostEqual(self.load(second).until, deadline + 45.71)
        self.advance(3600)
        self.assertFalse(self.load(second).active)

    def test_loading_across_expiry_keeps_only_the_time_that_remained_at_disconnect(self):
        self.load().confirm("WINDY", self.report)
        self.advance(3628)
        resumed = rejoined(playing(), 103598, 103628)
        recovered = self.load(resumed)
        self.assertAlmostEqual(recovered.until - self.mono.return_value, 2)
        self.assertEqual(recovered.active, {"WINDY"})
        self.advance(2)
        self.assertFalse(self.load(resumed).active)
        self.assertFalse(recovered.active)

    def test_only_same_account_gaps_within_the_effect_can_extend_it(self):
        self.load().confirm("WINDY", self.report)
        self.advance(300)
        other = LOAD.replace("7234512345", "7234512346")
        for session in (rejoined(playing(), 99900, 99950),
                        rejoined(playing(other), 100100, 100200),
                        rejoined(playing(), 100100, 100030),
                        rejoined(playing(), 100200, 101000)):
            self.assertEqual(self.load(session).until, 3800)
        self.advance(3400)
        self.assertFalse(self.load(rejoined(playing(), 103610, 103699)).active)

    def test_new_offering_replaces_prior_gap_credits_and_old_pauses_stay_ignored(self):
        self.load().confirm("RAINY", self.report)
        self.advance(200)
        resumed = rejoined(playing(), 100100, 100130)
        effect = self.load(resumed)
        self.assertEqual(effect.until, 3830)
        effect.confirm("SNOWY", self.report)
        self.advance(150)
        self.assertEqual(self.load(resumed).until, 4000)
        self.assertEqual(self.load(rejoined(resumed, 100250, 100260)).until, 4010)

    def test_restart_does_not_mix_unknown_players_after_a_new_join(self):
        session = playing("")
        effect = self.load(session)
        effect.confirm("STARFALL", self.report)
        self.assertEqual(self.load(session).active, {"STARFALL"})
        self.assertFalse(self.load(session, (1, 9)).active)
        self.assertFalse(self.load(session.read(JOIN).read(ACCEPT).read(
            "[FLog::CreatorOutput] [BloxstrapRPC]", in_game=True)).active)
        self.assertFalse(self.load().active)

    def test_incomplete_or_corrupt_state_never_populates_the_active_list(self):
        effect = self.load()
        effect.confirm("RAINY", self.report)
        valid = json.loads(effect.path.read_text())
        for data in ("{", "null", json.dumps(dict(valid, expires=1e15)),
                     json.dumps(dict(valid, expires=float("nan"))),
                     json.dumps(dict(valid, biomes=["AURORA"])),
                     json.dumps(dict(valid, quests=["WINDY"])), json.dumps(dict(valid, biomes={})),
                     json.dumps(dict(valid, quests=[[]]))):
            with self.subTest(data=data):
                effect.path.write_text(data)
                self.assertFalse(self.load().active)
        with patch("grail_state.write_json", side_effect=OSError):
            self.assertTrue(effect.confirm("WINDY", self.report))
            self.assertEqual(effect.active, {"RAINY", "WINDY"})

    def test_confirmed_at_e_not_at_end_of_ocr_and_duplicate_does_not_extend(self):
        effect = self.load()
        self.advance(4.5)
        self.assertTrue(effect.confirm("WINDY", self.report, at=200.))
        self.advance(3595)
        self.assertFalse(effect.confirm("WINDY", self.report))
        self.assertEqual(effect.until, 3800)
        self.advance(.5)
        self.assertTrue(effect.confirm("SNOWY", self.report))
        self.assertEqual(effect.active, {"SNOWY"})


class BoardTests(TestCase):
    def setUp(self):
        self.now = self.enterContext(patch("time.monotonic", return_value=100.))
        self.report = Mock()
        self.halt = lambda: False
        self.grail = GrailEffect()
        self.grail.confirm("WINDY", self.report, quest=True)
        self.now.return_value += 3000
        self.rescan = Mock()
        self.board = qb.QuestBoard(False, {"resonance"}, False, grail=self.grail, on_resonance=self.rescan)
        self.enterContext(patch.object(game.desktop, "require_foreground", return_value="window"))
        self.enterContext(patch.object(qb, "open_board", return_value=qb.BoardState.OPEN))
        self.enterContext(patch.object(qb, "close_board", return_value=True))
        self.enterContext(patch.object(qb, "next_page", return_value=True))
        self.press = self.enterContext(patch.object(qb, "press", return_value=True))
        self.dismiss = self.enterContext(patch.object(qb, "dismiss", return_value=True))
        self.cards = self.enterContext(patch.object(qb, "after_turn"))

    def visit(self, *cards):
        self.cards.side_effect = cards
        self.board.visit(self.halt, self.report)

    def test_all_eight_resonance_titles_use_the_canonical_biome(self):
        self.assertEqual(set(QUESTS), set(qb.TITLES["resonance"]))
        for title, biome in QUESTS.items():
            kind, normalized = qb.identify(title.replace("Resonance", "Resononce") + " #3")
            self.grail.confirm(biome, self.report)
            self.assertTrue(self.board._defer(qb.Paper(normalized, kind, "accept")))

    def test_blocked_wind_stays_on_board_frost_can_be_taken_and_claim_is_not_blocked(self):
        self.visit(WIND, FROST, WIND, WIND, FROST)
        self.press.assert_called_once_with("window", FROST, self.halt, self.report)
        self.dismiss.assert_not_called()
        self.rescan.assert_called_once()
        self.assertEqual(self.board.deferred, {"WINDY"})
        self.assertEqual(self.board.next_visit, 3700.)
        self.assertFalse(self.board.due())
        self.press.reset_mock()
        self.board.claim = True
        claim = qb.Paper(WIND.title, WIND.kind, "claim")
        with patch.object(qb, "clear_badge"), patch.object(qb, "badge", return_value=False):
            self.visit(claim, WIND, WIND)
        self.press.assert_called_once_with("window", claim, self.halt, self.report)
        self.dismiss.assert_not_called()

    def test_extension_moves_the_deferred_visit_and_expiry_reenables_all(self):
        self.visit(WIND, WIND)
        self.press.assert_not_called()
        self.dismiss.assert_not_called()
        self.assertEqual(self.board.next_visit, 3700.)
        self.grail.confirm("RAINY", self.report)
        self.assertEqual(self.board.next_visit, 6700.)
        self.now.return_value = 3700.
        self.assertFalse(self.board.due())
        self.now.return_value = 6699.99
        self.assertFalse(self.board.due())
        self.now.return_value = 6700.
        self.assertTrue(self.board.due())
        self.visit(WIND, WIND, WIND)
        self.press.assert_called_once_with("window", WIND, self.halt, self.report)
        self.dismiss.assert_not_called()
        self.rescan.assert_called_once()
        self.assertFalse(self.board.due())

    def test_deferred_handling_never_weakens_explicit_exclusions_or_slot_limit(self):
        self.board.skip = frozenset([FROST.title])
        self.visit(WIND, FROST, WIND, FROST)
        self.dismiss.assert_called_once_with("window", FROST, self.halt, self.report)
        self.press.assert_not_called()
        self.board.skip = frozenset()
        full = [qb.Paper(str(i), "delivery", "active") for i in range(3)]
        self.visit(WIND, FROST, *full, WIND)
        self.press.assert_not_called()
        self.rescan.assert_not_called()

    def test_star_exclusion_precedes_deferring_an_active_resonance(self):
        self.board.skip_stars = frozenset({3})
        self.visit(WIND, WIND, WIND)
        self.dismiss.assert_called_once_with("window", WIND, self.halt, self.report)
        self.press.assert_not_called()
        self.assertFalse(self.board.deferred)

    def test_failed_accept_does_not_schedule_a_spend(self):
        self.press.return_value = False
        self.visit(FROST, FROST, FROST)
        self.rescan.assert_not_called()
        self.assertEqual(self.board.next_visit, 3100 + qb.RETRY_INTERVAL)

    def test_acceptance_rescans_active_quests_only_without_repeating_a_delivery(self):
        action = qa.QuestActions(dict(auto_delivery=True, auto_resonance=True), lambda: "SNOWY",
                                 False, grail=self.grail)
        self.board.on_resonance = action.rescan
        delivery = qa.Task("delivery iv", "Potion of Bound", npc="Lime")
        frost = qa.Task("resonance of frost", "Icicle", biome="SNOWY")
        with (patch.object(qa, "_tasks", side_effect=[{delivery}, {delivery}, {delivery, frost}, {delivery, frost}]),
              patch.object(qa, "_approach", return_value=True), patch.object(qa, "_has_item", return_value=True),
              patch.object(qa, "_confirmed", return_value=True),
              patch.object(qa, "_offer", return_value=True) as offer,
              patch.object(game, "take_foreground", return_value=object()),
              patch.object(qa, "_deliver", return_value=True) as deliver):
            action.visit(self.halt, self.report)
            self.assertFalse(action.due())
            self.visit(FROST, FROST, FROST)
            self.assertTrue(action.due())
            action.visit(self.halt, self.report)
            deliver.assert_called_once()
            offer.assert_called_once()
            self.assertEqual(offer.call_args.args[0], "Icicle")
            self.assertEqual(self.grail.quests, {"WINDY", "SNOWY"})
            self.assertFalse(action.due())

    def test_app_shares_the_effect_without_requiring_stats_or_claims(self):
        args = SimpleNamespace(quest_board=("resonance",), claim_quests=False, event_settings={
            "auto_chalice": True, "chalice_biomes": "WINDY", "auto_resonance": True},
            vip=False, memory_match=False, fishing=False, biome_randomizer=False, strange_controller=False,
            anti_afk=False, skip_quest=(), skip_stars=(), wait=0, unequip_once=False)
        with (patch.object(app, "wait_for_game", return_value=True),
              patch.object(app, "wait_for_initial_biome", return_value=True),
              patch.object(game.desktop, "foreground", return_value=object()),
              patch.object(app.ocr, "reader"), patch.object(app, "run_game_session", return_value=0) as session):
            app.run_macro(args, Event(), Mock(current="WINDY"), self.report)
            board, action = session.call_args.kwargs["visits"]
            self.assertIs(board.grail, action.grail)
            self.assertIs(action.grail, session.call_args.kwargs["grail"])
            action.grail.confirm("WINDY", self.report)
            self.assertTrue(board._defer(WIND))
            args.event_settings = {}
            app.run_macro(args, Event(), Mock(current="WINDY"), self.report)
            board, = session.call_args.kwargs["visits"]
            self.assertIsNotNone(board.grail)
            self.assertIs(board.grail, session.call_args.kwargs["grail"])
