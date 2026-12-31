"""Private host samples, passive monitor cadence, scoped launch flags. Never run a client."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import nested_display
import performance_mode as mode
import recovery


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(mode.season, "STAGE", 6))

    def test_only_idle_passive_monitor_is_slower(self):
        self.assertEqual(mode.log_interval(SimpleNamespace(economy=True, track_session=False)), 1.5)
        for log in (SimpleNamespace(economy=False, track_session=False),
                    SimpleNamespace(economy=True, track_session=True),
                    SimpleNamespace(economy=True)):
            self.assertEqual(mode.log_interval(log), .5)

    def test_telemetry_degrades_safely(self):
        mem = self.home / "meminfo"
        self.assertEqual(mode._ram(mem), "RAM —")
        mem.write_text("MemTotal: 10485760 kB\nMemAvailable: 3145728 kB\n")
        self.assertEqual(mode._ram(mem), "RAM 7.0/10.0 GiB")
        mem.write_text("MemTotal: 1 kB\nMemAvailable: 1024 kB\n")
        self.assertEqual(mode._ram(mem), "RAM —")
        chip = self.home / "hwmon0"
        chip.mkdir()
        (chip / "name").write_text("nvme\n")
        (chip / "temp1_input").write_text("76456")
        self.assertEqual(mode._temperature(self.home), "CPU —")
        (chip / "name").write_text("coretemp")
        (chip / "temp2_input").write_text("80000")
        (chip / "temp3_input").write_text("255000")
        (chip / "temp4_input").write_text("bad")
        self.assertEqual(mode._temperature(self.home), "CPU 80 °C")

    def test_rate_limit_sensor_reads(self):
        mode._sample.cache_clear()
        self.addCleanup(mode._sample.cache_clear)
        with patch.object(mode, "_ram", return_value="RAM") as ram, \
                patch.object(mode, "_temperature", return_value="CPU"), \
                patch.object(mode.time, "monotonic", side_effect=[10.0, 10.1, 15.1]):
            self.assertEqual([mode.readout() for _ in range(3)], ["RAM · CPU"] * 3)
            self.assertEqual(ram.call_count, 2)

    def test_no_probing_without_explicit_cap(self):
        with patch.object(mode, "_info") as info:
            self.assertEqual(mode.flatpak_args("app", 0), [])
            for invalid in ("45", True, 30.0, -60, 200):
                with self.assertRaises(ValueError):
                    mode.flatpak_args("app", invalid)
            with patch.object(mode.season, "STAGE", 5):
                self.assertEqual(mode.flatpak_args("app", 60), [])
            info.assert_not_called()

    def test_requires_matching_flatpak_layer(self):
        for failure in ("", "Extension: runtime/" + mode.MANGOHUD + ".other/x86_64/25.08",
                        "Extension: runtime/" + mode.MANGOHUD + "/aarch64/25.08",
                        subprocess.TimeoutExpired("flatpak", 4)):
            with patch.object(mode, "_info", side_effect=["org.gnome.Platform/x86_64/50", failure]), \
                    patch.object(mode, "language", return_value="en"), self.assertRaisesRegex(RuntimeError, "MangoHud"):
                mode.flatpak_args("test", 45)

    def test_extension_is_scoped_to_background_launches(self):
        extension = "    Extension: runtime/" + mode.MANGOHUD + "/x86_64/25.08\n"
        with patch.object(mode, "_info", side_effect=["org.gnome.Platform/x86_64/50", extension]) as info:
            self.assertEqual(mode.flatpak_args("app", 30),
                             ["--env=MANGOHUD=1", "--env=MANGOHUD_CONFIG=no_display,fps_limit=30"])
            self.assertEqual(info.call_args.args, ("--show-extensions", "runtime/org.gnome.Platform/x86_64/50"))

    def test_launch_uses_only_flatpak_flags_and_respects_rejoin(self):
        window = nested_display.GameWindow(fps=45)
        player = Mock()
        player.wait.side_effect = subprocess.TimeoutExpired(["flatpak"], 1)
        player.poll.return_value = None
        window.server = None

        def opened(client, size):
            window.server = Mock()
            window.server.poll.return_value = None
            return {"DISPLAY": ":50"}

        with patch.object(mode, "_supported", return_value=True), \
                patch.object(nested_display.shutil, "which", return_value="/usr/bin/flatpak"), \
                patch.object(nested_display.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="")), \
                patch.object(nested_display.subprocess, "Popen", return_value=player) as spawn, \
                patch.object(window, "open", side_effect=opened), patch.dict(os.environ, MANGOHUD="untouched"):
            window.launch("nightcap", "Auto")
            cmd = spawn.call_args.args[0]
            self.assertEqual(cmd[-1], nested_display.CLIENTS["nightcap"])
            self.assertIn("--env=MANGOHUD_CONFIG=no_display,fps_limit=45", cmd)
            self.assertEqual(os.environ["MANGOHUD"], "untouched")
            self.assertEqual(spawn.call_args.kwargs["env"], {"DISPLAY": ":50"})
            config = {"private_server": "https://roblox.com/games/15532962292/Sols-RNG?privateServerLinkCode=fake-only",
                      "desktop_mode": "kde", "background_fps": 45}
            self.assertIn("--env=MANGOHUD=1", recovery.launch_command("nightcap", config, True))
            self.assertNotIn("--env=MANGOHUD=1", recovery.launch_command("nightcap", config, False))


class AdaptivePollingTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.enterContext(patch.object(mode.time, "perf_counter", side_effect=lambda: self.now))
        self.enterContext(patch.object(mode.season, "STAGE", 6))

    def advance(self, seconds):
        self.now += seconds

    def stop_after(self, count):
        stop = Mock()
        stop.is_set.side_effect = [False] * count + [True]
        stop.wait.side_effect = self.advance
        return stop

    def test_isolated_load_hysteresis_recovery_and_bounded_delay(self):
        cadence = mode.Cadence(3, 4.5, .075)
        def work(cost, *, late=0, urgent=False):
            self.advance(late)
            cadence.begin()
            self.advance(cost)
            delay = cadence.finish(urgent=urgent)
            self.advance(delay)
            return delay

        self.assertEqual(work(.5), 3)
        self.assertEqual(work(.01), 3)
        self.assertEqual(work(.01, late=.1), 3)
        self.assertEqual(work(.01, late=.1), 3.75)
        self.assertEqual([work(.1) for _ in range(4)], [3.75, 4.5, 4.5, 4.5])
        self.assertEqual(work(.1, urgent=True), 3)
        self.assertEqual([work(.005) for _ in range(7)], [4.5, 4.5, 3.75, 3.75, 3.75, 3, 3])

    def test_active_session_and_normal_mode_never_delay_log_processing(self):
        import app
        for economy, active, expected in ((True, True, [.5] * 5), (False, False, [.5] * 5),
                                          (True, False, [1.5, 2.25, 2.25, 3, 3])):
            stop = self.stop_after(5)
            log = SimpleNamespace(auras=None, track_session=active, economy=economy,
                                  poll=lambda _: self.advance(.1))
            with patch.object(app, "say"):
                app.follow(log, stop)
            self.assertEqual([c.args[0] for c in stop.wait.call_args_list], expected)

    def test_passive_poll_reports_biome_end_once_when_log_is_lost(self):
        import app
        stop = self.stop_after(4)
        stats = Mock()
        log = SimpleNamespace(auras=None, track_session=False, economy=True,
                              poll=Mock(side_effect=["NORMAL", None, None, "NORMAL"]))
        with patch.object(app, "say"):
            app.follow(log, stop, stats=stats)
        self.assertEqual([c.args for c in stats.record.call_args_list],
                         [("biome", 1, "NORMAL"), ("biome_end",), ("biome", 1, "NORMAL")])

    def test_eden_confirmation_uses_original_interval_even_under_load(self):
        import eden_watch
        stop = self.stop_after(4)
        watcher = eden_watch.Watcher(stop, SimpleNamespace(economy=True), self.fail, None, None)
        hits = iter([0, 0, 1, 2])
        def slow_check(desktop, now):
            watcher.hits = next(hits)
            self.advance(.15)
        with patch.object(eden_watch, "NestedDesktop"), patch.object(watcher, "tick", side_effect=slow_check):
            watcher.run()
        self.assertEqual([c.args[0] for c in stop.wait.call_args_list], [3, 3.75, 3, 4.5])

    def test_merchant_ocr_adapts_only_for_observation(self):
        import merchant_watch
        for enabled, arrivals, expected in ((True, None, [3, 3.75, 3.75, 4.5]),
                                            (True, Mock(), [3] * 4), (False, None, [3] * 4)):
            watcher = merchant_watch.MerchantWatch({"Mari"}, self.fail, arrivals=arrivals)
            stop = self.stop_after(4)
            with patch.object(merchant_watch, "create_desktop") as desktop:
                desktop.return_value.window.side_effect = lambda: self.advance(.4)
                watcher.follow_chat(stop, self.fail, enabled)
                desktop.return_value.close.assert_called_once()
            self.assertEqual([c.args[0] for c in stop.wait.call_args_list], expected)

    def test_only_unchanged_ui_telemetry_can_wait(self):
        from ui_controller import LogSnapshot
        w = SimpleNamespace(stop_requested=False, child=None, background=SimpleNamespace(host=None, busy=False),
                            session=SimpleNamespace(run=Mock()), feedback=Mock(), log=Mock())
        w.session.run.status.return_value = "Idle"
        w.feedback.get.return_value = ""
        w.log.get.return_value = "Idle"
        previous = dict(running=False, status="Idle", busy=False, background=False, feedback="")
        snap = LogSnapshot()
        snap.read(w)
        self.assertTrue(snap.unchanged(w, previous))
        for changed in (dict(running=True), dict(status="Playing"), dict(busy=True),
                        dict(background=True), dict(feedback="Disconnected")):
            self.assertFalse(snap.unchanged(w, previous | changed))
        w.stop_requested = True
        self.assertFalse(snap.unchanged(w, previous))
        w.stop_requested = False
        w.log_revision = 1
        self.assertFalse(snap.unchanged(w, previous))

    def test_live_updates_can_skip_ticks_only_under_sustained_load(self):
        cadence = mode.Cadence(.24, .72, .024)
        refreshes = []
        for tick in range(10):
            if cadence.due():
                refreshes.append(tick)
                cadence.begin()
                self.advance(.04)
                cadence.finish()
            self.advance(.241)
        self.assertEqual(refreshes, [0, 1, 3, 5, 8])
