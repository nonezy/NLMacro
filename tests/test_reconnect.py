from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import biome
import game
from linux_desktop import Window
from roblox_session import RobloxSession


FIRST = "12345678-1234-1234-1234-123456789abc"
SECOND = "23456789-1234-1234-1234-123456789abc"
LOSS = "[FLog::Network] AckTimeout: Last Packet received time: 20009 ms"
DISCONNECT_REASON = (
    "[FLog::Network] Client has been disconnected with reason: "
    "Lost connection to the game server, please reconnect"
)
LOST_REASON = (
    "[FLog::Network] Lost connection with reason : "
    "Lost connection to the game server, please reconnect"
)
ACCEPTED = "[DFLog::NetworkClient] Connection accepted from 127.0.0.1|10000"
TELEPORT = "[FLog::UgcExperienceController] UgcExperienceController: doTeleport: url"
PRESENCE = ('[FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence","data":{'
            '"smallImage":{"hoverText":"Sol\'s RNG"},"largeImage":{"hoverText":"Normal"},"state":"%s"}}')


def join(job, place="15532962292"):
    return f"[FLog::Output] ! Joining game '{job}' place {place} at 127.0.0.1"


def arrived(session, job):
    return session.read(join(job)).read(ACCEPTED).read(PRESENCE % "Equipped _None_", in_game=True)


class RobloxSessionTests(unittest.TestCase):
    def test_select_player_log_before_starting_the_watcher(self):
        explicit = Path("test_Player_log.log")
        for flags, paths in (([], biome.player_sources("nightcap")),
                             (["--log-file", str(explicit)], (explicit,))):
            with (patch.object(app.sys, "argv", ["nlmacro", "run", *flags]),
                  patch.object(app.game, "desktop", Mock(commands=(), background=False)),
                  patch.object(app, "run_instance", return_value=0) as start,
                  patch.object(app.signal, "signal"), patch.object(app.game, "ABORT", False),
                  patch.object(app.desktop_config, "load", return_value=app.desktop_config.DEFAULTS),
                  patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                log = start.call_args.args[2]
                self.assertTrue(log.track_session)
                self.assertEqual(log.paths, paths)

    def test_only_the_last_join_in_a_new_log_can_start_actions(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.log"
            log = biome.BiomeLog((path,), track_session=True)
            initial = None
            for _ in range(2):
                entered, proceed = Event(), Event()
                old = [join(FIRST), ACCEPTED, PRESENCE % "Equipped _None_"]
                latest = [join(SECOND), ACCEPTED, (PRESENCE % "Equipped _None_").replace("Normal", "Rainy")]
                # The second pass replaces an already tracked log.
                new = path.with_suffix(".new")
                new.write_text("\n".join(old + latest) + "\n")
                new.replace(path)
                records = log._records

                def pause_after_first(source):
                    for index, line in enumerate(records(source)):
                        yield line
                        if index == 2:
                            entered.set()
                            proceed.wait(3)

                with patch.object(log, "_records", side_effect=pause_after_first):
                    worker = Thread(target=log.poll)
                    worker.start()
                    try:
                        self.assertTrue(entered.wait(2))
                        self.assertFalse(log.session.ready)
                        self.assertIsNone(log.current)
                        self.assertIsNone(log.snapshot()[0])
                        with patch.object(app, "BIOME_STARTUP_WAIT", 0):
                            self.assertFalse(app.wait_for_initial_biome(Event(), log, Mock()))
                    finally:
                        proceed.set()
                        worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertTrue(log.session.confirms(SECOND))
                self.assertEqual(log.current, "RAINY")
                if initial is not None:
                    self.assertGreater(log.session.generation, initial)
                initial = log.session.generation
                self.assertEqual(log.poll(), "RAINY")
                self.assertEqual(log.session.generation, initial)

    def test_live_loss_is_visible_before_the_next_record_is_read(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.log"
            path.write_text("\n".join([join(FIRST), ACCEPTED, PRESENCE % "Equipped _None_"]) + "\n")
            log = biome.BiomeLog((path,), track_session=True)
            self.assertEqual(log.poll(), "NORMAL")
            initial = log.session.generation
            with path.open("a") as out:
                out.write(LOSS + "\n" + join(SECOND) + "\n" + ACCEPTED + "\n")

            records = log._records

            def observe_loss(source):
                for line in records(source):
                    yield line
                    if line.strip() == LOSS:
                        self.assertFalse(log.session.ready)
                        self.assertGreater(log.session.generation, initial)
                        self.assertIsNone(log.snapshot()[0])

            with patch.object(log, "_records", side_effect=observe_loss):
                self.assertIsNone(log.poll())
            self.assertTrue(log.session.accepted)
            self.assertFalse(log.session.ready)

    def test_nightcap_wrapper_and_native_log_agree(self):
        session = RobloxSession()
        timestamp = "[I/Roblox] 2026-12-17T10:27:02.113Z,2.52,abc,6 "
        session = session.read(timestamp + join(FIRST)).read(timestamp + ACCEPTED)
        self.assertTrue(session.accepted)
        self.assertFalse(session.ready)
        session = session.read(timestamp + PRESENCE % "Equipped _None_", in_game=True)
        self.assertEqual(session, arrived(RobloxSession(), FIRST))
        self.assertEqual(session.read(timestamp + LOSS), session.disconnected())
        self.assertEqual(session.read(timestamp + "[FLog::Chat] " + join(SECOND)), session)

    def test_same_job_requires_acceptance_and_a_fresh_ingame_signal(self):
        original = arrived(RobloxSession(), FIRST)
        dropped = original.read(LOSS)
        self.assertEqual(dropped.generation, original.generation + 1)
        self.assertFalse(dropped.confirms(FIRST))
        self.assertEqual(dropped.read("[FLog::Network] Connection lost"), dropped)
        candidate = dropped.read(join(FIRST))
        self.assertFalse(candidate.read(PRESENCE % "Equipped _None_", in_game=True).confirms(FIRST))
        accepted = candidate.read(ACCEPTED)
        self.assertFalse(accepted.read(PRESENCE % "In Main Menu").confirms(FIRST))
        self.assertTrue(accepted.read(PRESENCE % "Equipped _None_", in_game=True).confirms(FIRST))

    def test_new_job_and_other_place_do_not_prove_the_original_server(self):
        dropped = arrived(RobloxSession(), FIRST).read(LOSS)
        self.assertFalse(arrived(dropped, SECOND).confirms(FIRST))
        other = dropped.read(join(FIRST, "1")).read(ACCEPTED)
        self.assertFalse(other.read(PRESENCE % "Equipped _None_", in_game=True).confirms(FIRST))

    def test_native_disconnect_without_277_pauses_through_the_loading_screen(self):
        original = arrived(RobloxSession(), FIRST)
        detected = original.read("2026-12-09T12:43:16.421Z,49804.421875,555c66c0,7 " + DISCONNECT_REASON)
        self.assertEqual(detected.generation, original.generation + 1)
        self.assertFalse(detected.ready)
        duplicate = detected.read(LOST_REASON)
        self.assertEqual(duplicate, detected)
        admitted = duplicate.read(join(SECOND)).read(ACCEPTED).read(PRESENCE % "In Main Menu")
        self.assertFalse(admitted.ready)
        self.assertTrue(admitted.read(PRESENCE % "Equipped _None_", in_game=True).ready)

    def test_lost_reason_warning_is_sufficient_when_it_is_the_only_marker(self):
        original = arrived(RobloxSession(), FIRST)
        self.assertEqual(original.read(LOST_REASON).generation, original.generation + 1)
        self.assertEqual(original.read("[FLog::Network] Disconnect from 1"), original)

    def test_creator_output_cannot_masquerade_as_a_native_join(self):
        state = RobloxSession().read("[FLog::CreatorOutput] " + join(FIRST)).read(ACCEPTED)
        self.assertFalse(state.read(PRESENCE % "Equipped _None_", in_game=True).confirms(FIRST))

    def test_teleport_invalidates_the_session_once_even_without_error_277(self):
        original = arrived(RobloxSession(), FIRST)
        teleport = original.read(TELEPORT)
        self.assertFalse(teleport.ready)
        self.assertEqual(teleport.generation, original.generation + 1)
        self.assertEqual(arrived(teleport, SECOND).generation, teleport.generation)
        self.assertEqual(arrived(original, SECOND).generation, teleport.generation)
        self.assertEqual(original.read(LOSS).read(TELEPORT).generation, teleport.generation)

    def test_transition_clears_the_previous_biome(self):
        for marker in (LOSS, TELEPORT):
            with self.subTest(marker=marker), TemporaryDirectory() as directory:
                path = Path(directory) / "player.log"
                path.write_text("\n".join((join(FIRST), ACCEPTED, PRESENCE % "Equipped _None_")) + "\n")
                log = biome.BiomeLog((path,), track_session=True)
                self.assertEqual(log.poll(), "NORMAL")
                with path.open("a") as file:
                    file.write(marker + "\n")
                self.assertIsNone(log.poll())
                self.assertFalse(log.session.ready)

    def test_loading_gap_survives_full_nightcap_log_replay_only_for_the_same_player(self):
        account = "[FLog::GameJoinLoadTime] placeid:15532962292, userid:7234512345, universeid:12,"

        def line(clock, record):
            return f"[I/Roblox] 2026-12-28T{clock}Z,1.00,abab,6,Info {record}\n"

        with TemporaryDirectory() as directory:
            path = Path(directory) / "player.log"
            path.write_text("".join(line("09:10:30", record) for record in
                                    (join(FIRST), account, ACCEPTED, PRESENCE % "Equipped _None_")))
            log = biome.BiomeLog((path,), track_session=True)
            self.assertEqual(log.poll(), "NORMAL")
            with path.open("a") as out:
                out.write(line("09:26:27.315", TELEPORT))
                for record in (join(SECOND), account, ACCEPTED, PRESENCE % "In Main Menu"):
                    out.write(line("09:26:33.938", record))
            log.poll()
            self.assertFalse(log.session.ready)
            self.assertFalse(log.session.pauses)
            with path.open("a") as out:
                out.write(line("09:26:57.900", PRESENCE % "Equipped _None_"))
                out.write(line("09:27:20", PRESENCE % "Equipped _None_"))
            log.poll()
            (start, end), = log.session.pauses
            self.assertAlmostEqual(end - start, 30.585, places=5)
            replay = biome.BiomeLog((path,), track_session=True)
            replay.poll()
            self.assertEqual(replay.session.pauses, log.session.pauses)
            with path.open("a") as out:
                for record in (LOSS, join(FIRST), account.replace("7234", "9234"), ACCEPTED,
                               PRESENCE % "Equipped _None_"):
                    out.write(line("09:28:00", record))
            replay.poll()
            self.assertTrue(replay.session.ready)
            self.assertFalse(replay.session.pauses)

    def test_without_trustworthy_timestamps_there_is_no_pause_to_credit(self):
        load = "[FLog::GameJoinLoadTime] placeid:15532962292, userid:7234512345, universeid:12,"
        first = RobloxSession().read(join(FIRST)).read(load).read(ACCEPTED).read(
            PRESENCE % "Equipped _None_", in_game=True)
        for damaged in ("", "2026-99-55T21:40:00Z,1.00,aa,6,Info ", "prefix 2026-12-28T12:00:00Z,1,1,6 "):
            second = first.read(damaged + TELEPORT).read(join(SECOND)).read(load).read(ACCEPTED)
            second = second.read("2026-12-28T12:01:00Z,1,1,6 " + PRESENCE % "Equipped _None_", in_game=True)
            self.assertTrue(second.ready)
            self.assertFalse(second.pauses)

    def test_player_log_ignores_stale_biome_and_incomplete_lines(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "player.log"
            path.write_text("\n".join((join(FIRST), ACCEPTED, PRESENCE % "In Main Menu")) + "\n")
            log = biome.BiomeLog((path,), track_session=True)
            self.assertEqual(log.poll(), "NORMAL")
            self.assertFalse(log.session.ready)
            with path.open("a") as file:
                file.write(PRESENCE % "Equipped _None_")
            log.poll()
            self.assertFalse(log.session.ready)
            with path.open("a") as file:
                file.write("\n")
            log.poll()
            self.assertTrue(log.session.ready)
            with path.open("a") as file:
                file.write(LOSS + "\n")
            log.poll()
            self.assertFalse(log.session.ready)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.window = Window("0x1", 0, 0, 1280, 720, "nightcap")
        self.stop = Event()
        self.report = Mock()
        self.original = arrived(RobloxSession(), FIRST)
        self.lost = self.original.read(LOSS)

    def test_start_does_not_arm_input_on_a_main_menu_biome(self):
        menu = RobloxSession().read(join(FIRST)).read(ACCEPTED).read(PRESENCE % "In Main Menu")
        log = SimpleNamespace(session=menu, identity=1, current="NORMAL")
        args = SimpleNamespace(private_server="valid", log_file="fixture", log_dir=None)
        with (patch.object(app, "BIOME_STARTUP_WAIT", 0), patch.object(app, "wait_for_session", return_value=False),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "close"),
              patch.object(app, "run_game_actions", return_value="unexpected input")):
            self.assertEqual(app.run_game_session(
                args, self.stop, log, self.report, None, app.fishing.Fisher(), {}, 0,
            ), 1)
            arm.assert_not_called()

    def test_source_change_during_roster_check_must_not_send_input(self):
        log = SimpleNamespace(session=arrived(self.lost, SECOND), identity=1)

        def replaced(window):
            log.identity = 2
            return None, (1230, 25)

        with (patch.object(app, "RECONNECT_TIMEOUT", 0),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(app.player_list, "inspect", side_effect=replaced),
              patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "move_for_click"),
              patch.object(game.desktop, "click_at"), patch.object(game.desktop, "close")):
            self.assertIsNone(app.wait_for_reconnect(
                self.stop, log, self.report, 0, FIRST, self.window, 1,
            ))
            arm.assert_not_called()

    def test_wait_rejects_other_server_window_or_log_source(self):
        good = arrived(self.lost, FIRST)
        wrong_window = Window("0x2", 0, 0, 1280, 720, "nightcap")
        for session, window, inode in ((arrived(self.lost, SECOND), self.window, 1),
                                       (good, wrong_window, 1), (good, self.window, 2)):
            with self.subTest(job=session.job, window=window.address, inode=inode):
                log = SimpleNamespace(session=session, identity=inode)
                with patch.object(app, "RECONNECT_TIMEOUT", 0), patch.object(
                    game.desktop, "foreground", return_value=window
                ), patch.object(app.player_list, "inspect", return_value=(None, None)):
                    self.assertIsNone(app.wait_for_reconnect(
                        self.stop, log, self.report, 0, FIRST, self.window, 1,
                    ))

    def test_wait_accepts_a_new_instance_only_after_solo_verification(self):
        session = arrived(self.lost, SECOND)
        log = SimpleNamespace(session=session, identity=1)
        with patch.object(app, "RECONNECT_SETTLE", 0), patch.object(
            game.desktop, "foreground", return_value=self.window
        ), patch.object(app.player_list, "inspect", return_value=(1, None)):
            self.assertEqual(app.wait_for_reconnect(
                self.stop, log, self.report, 0, FIRST, self.window, 1,
            ), session)

    def test_log_replaced_before_recovery_cannot_authorize_input(self):
        log = SimpleNamespace(session=self.original, identity=1)
        args = SimpleNamespace(private_server="valid", log_file="fixture", log_dir=None, vip=False, sell_every=25,
                               hold_biome=())

        def run(*args, **kwargs):
            self.assertEqual(log.identity, 1, "resumed using a different log")
            log.identity = 2
            log.session = arrived(self.lost, FIRST)

        with (patch.object(app, "RECONNECT_TIMEOUT", 0), patch.object(app, "RECONNECT_SETTLE", 0),
              patch.object(app, "run_game_actions", side_effect=run),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "close")):
            self.assertEqual(app.run_game_session(
                args, self.stop, log, self.report, None, app.fishing.Fisher(), {}, 0,
            ), 1)
            arm.assert_called_once()

    def test_stop_on_disconnect_never_probes_a_new_solo_server(self):
        log = SimpleNamespace(session=self.original, identity=1)
        args = SimpleNamespace(private_server="", log_file="fixture", log_dir=None, hold_biome=())

        def leave(*a, **kw):
            log.session = arrived(self.lost, SECOND)

        with (patch.dict(app.os.environ, NLMACRO_STOP_ON_DISCONNECT="1"),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "close"),
              patch.object(app, "run_game_actions", side_effect=leave),
              patch.object(app, "wait_for_reconnect", return_value=None) as reconnect):
            self.assertEqual(app.run_game_session(args, self.stop, log, self.report, None,
                                                  None, {game.SC: 0}, 0), 1)
            arm.assert_called_once()
            reconnect.assert_not_called()

    def test_teleport_interrupts_actions_before_loading_and_resumes_after_solo_check(self):
        log = SimpleNamespace(session=self.original, identity=1)
        args = SimpleNamespace(private_server="valid", log_file="fixture", log_dir=None, vip=False, sell_every=25,
                               hold_biome=("STARFALL",))
        menu = self.original.read(TELEPORT).read(join(SECOND)).read(ACCEPTED).read(PRESENCE % "In Main Menu")

        def run(stop, log, report, notifier, fisher, due, restarts, halt, *, anti_afk, visits, held, record,
                finish_batch, keeper, daily_rewards, scenario_goal=None):
            self.assertIsNone(scenario_goal)
            self.assertFalse(daily_rewards)
            self.assertIsNone(keeper)
            self.assertEqual(held, ("STARFALL",))
            self.assertFalse(halt())
            if log.session == self.original:
                log.session = menu
                self.assertTrue(halt(), "still fishing during teleport")
            else:
                self.assertTrue(log.session.confirms(SECOND))
                stop.set()

        def finish_loading(seconds):
            self.assertEqual(log.session, menu)
            log.session = menu.read(PRESENCE % "Equipped _None_", in_game=True)

        with (patch.object(app, "RECONNECT_SETTLE", 0), patch.object(self.stop, "wait", side_effect=finish_loading),
              patch.object(app, "run_game_actions", side_effect=run),
              patch.object(game.desktop, "foreground", return_value=self.window),
              patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "close"),
              patch.object(app.player_list, "inspect", return_value=(1, None)) as inspect):
            self.assertEqual(app.run_game_session(
                args, self.stop, log, self.report, None, app.fishing.Fisher(), {}, 0,
            ), 0)
            self.assertEqual(arm.call_count, 2)
            inspect.assert_called_once_with(self.window)

    def test_anti_afk_only_waits_for_loading_without_using_the_player_list(self):
        session = arrived(self.lost, SECOND)
        log = SimpleNamespace(session=session, identity=1)
        with patch.object(app, "RECONNECT_SETTLE", 0), patch.object(
            game.desktop, "foreground", return_value=self.window
        ), patch.object(app.player_list, "inspect") as inspect:
            self.assertEqual(app.wait_for_reconnect(
                self.stop, log, self.report, 0, None, self.window, 1, verify_server=False,
            ), session)
            inspect.assert_not_called()

    def test_rejects_occupied_instance_even_if_another_player_later_leaves(self):
        session = arrived(self.lost, SECOND)
        log = SimpleNamespace(session=session, identity=1)

        def wait(stop, log, check, seconds):
            self.assertFalse(check(session))
            self.assertFalse(check(session))
            return False

        with patch.object(app, "RECONNECT_SETTLE", 0), patch.object(
            game.desktop, "foreground", return_value=self.window
        ), patch.object(app.player_list, "inspect", side_effect=[(2, None), (1, None)]) as inspect, patch.object(
            app, "wait_for_session", side_effect=wait
        ):
            self.assertIsNone(app.wait_for_reconnect(
                self.stop, log, self.report, 0, FIRST, self.window, 1,
            ))
            inspect.assert_called_once()

    def test_expands_closed_roster_before_accepting_new_instance(self):
        session = arrived(self.lost, SECOND)
        log = SimpleNamespace(session=session, identity=1)

        def wait(stop, log, check, seconds):
            self.assertFalse(check(session))
            return check(session)

        with patch.object(app, "RECONNECT_SETTLE", 0), patch.object(app, "RECONNECT_PROBE_INTERVAL", 0), patch.object(
            game.desktop, "foreground", return_value=self.window
        ), patch.object(app.player_list, "inspect", side_effect=[(None, (1230, 25)), (1, None)]), patch.object(
            app, "wait_for_session", side_effect=wait
        ), patch.object(game.desktop, "arm"), patch.object(game.desktop, "move_for_click"), patch.object(
            game.desktop, "click_at"
        ) as click, patch.object(game.desktop, "close"):
            self.assertEqual(app.wait_for_reconnect(
                self.stop, log, self.report, 0, FIRST, self.window, 1,
            ), session)
            click.assert_called_once_with(1230, 25)

    def test_rearms_after_verified_rejoin_and_rebuilds_fishing_state(self):
        log = SimpleNamespace(session=self.original, identity=1)
        args = SimpleNamespace(private_server="valid", log_file="fixture", log_dir=None,
                               vip=False, sell_every=25, hold_biome=())
        fisher = app.fishing.Fisher(say=self.report, sell_on_start=False, sell_limit=2, track_points=True)
        fisher.caught, fisher.since_sell = 100, 7
        fisher.sale_retry_gap, fisher.sale_retry_at = 4, 10
        fisher.at_spot = fisher.line_out = True
        fisher.failure = "stale failure"
        steps = []

        def run(stop, log, report, notifier, fisher, due, restarts, halt, *, anti_afk, visits, held, record,
                finish_batch, keeper, daily_rewards, scenario_goal=None):
            self.assertIsNone(scenario_goal)
            self.assertFalse(daily_rewards)
            self.assertIsNone(keeper)
            steps.append(fisher)
            if len(steps) == 1:
                fisher.unequip_on_spawn = False
                log.session = arrived(self.lost, FIRST)
                self.assertTrue(halt())
                return "stale failure"
            self.assertFalse(halt())
            self.assertFalse(fisher.at_spot or fisher.line_out)
            self.assertFalse(fisher.unequip_on_spawn)
            self.assertFalse(fisher.sell_pending)
            self.assertEqual(fisher.sell_limit, 2)
            self.assertTrue(fisher.track_points)
            self.assertEqual((fisher.caught, fisher.since_sell, fisher.failure), (100, 7, None))
            self.assertEqual((fisher.sale_retry_gap, fisher.sale_retry_at), (4, 10))
            stop.set()
            return None

        with patch.object(app, "RECONNECT_SETTLE", 0), patch.object(app, "run_game_actions", side_effect=run), patch.object(
            game.desktop, "foreground", return_value=self.window,
        ), patch.object(game.desktop, "arm") as arm, patch.object(game.desktop, "close"):
            record = Mock()
            self.assertEqual(app.run_game_session(args, self.stop, log, self.report, None, fisher, {}, 0,
                                                  record=record), 0)
            record.assert_called_once_with("rejoin")
            self.assertIs(steps[-1].record, record)
            self.assertEqual(arm.call_count, 2)
            self.assertEqual(len(steps), 2)


if __name__ == "__main__":
    unittest.main()
