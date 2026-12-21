"""Exercise the packaged GUI's lifecycle without game input or Discord traffic."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


def verify():
    bundle = Path(os.environ["NLMACRO_BUNDLE_DIR"])
    home = Path.home()
    if (home != Path.cwd() or not home.name.startswith("nlm-test-")
            or bundle != home / "squashfs-root"
            or Path(os.environ["XDG_CONFIG_HOME"]) != home / "config"
            or Path(os.environ["XDG_RUNTIME_DIR"]) != home / "rt"):
        raise RuntimeError("Run the test with an AppImage path to create an isolated profile.")
    sys.path[:0] = [str(bundle / "usr/lib/nlmacro.pyz"), str(bundle / "usr/lib/nlmacro")]
    import tkinter as tk

    import desktop_config
    import live_session
    import session_stats
    from desktop_ui import Window
    from localization import tr

    profile = dict(desktop_config.DEFAULTS, desktop_mode="kde", fishing=False,
                   biome_randomizer=False, strange_controller=False, anti_afk=False,
                   discord=False, merchant_chat_ocr=False)
    desktop_config.save(profile)
    control = Path(os.environ["XDG_RUNTIME_DIR"]) / "mmacro-linux/control.sock"
    log = home / ".var/app/io.github.CoderDayton.nightcap/.local/state/mocktail/logs/latest.log"
    log.parent.mkdir(parents=True)

    def biome(name):
        rpc = {"command": "SetRichPresence", "data": {"largeImage": {"hoverText": name}}}
        with log.open("a", encoding="utf-8") as file:
            print("[BloxstrapRPC]", json.dumps(rpc), file=file)

    root = tk.Tk()
    root.withdraw()
    window = Window(root)
    destroyed = []
    root.bind("<Destroy>", lambda event: destroyed.append(True) if event.widget is root else None)

    def wait_for(condition, message):
        end = time.monotonic() + 10
        while not condition():
            root.update()
            if time.monotonic() > end:
                raise TimeoutError(message)
            time.sleep(0.02)

    def start(name):
        biome(name)
        window.start_button.invoke()
        wait_for(lambda: control.exists() and window.biome.get() == name,
                 "The packaged session did not read the simulated Nightcap log")
        assert all(c.instate(["disabled"]) for c in window.profile_controls)
        return window.child

    def stopped(child):
        wait_for(lambda: window.child is None, "Stop left a running session")
        assert child.poll() is not None and not control.exists()
        assert window.status.get() == tr("Остановлен")
        assert window.start_button.instate(["!disabled"]) and window.stop_button.instate(["disabled"])
        assert all(c.instate(["!disabled"]) for c in window.profile_controls)

    try:
        child = start("RAINY")
        wait_for(lambda: window.session.run.stage == "monitor", "No live events from packaged child")
        assert window.session.run.running and window.session.values["history"].get() == "RAINY"
        biome("STARFALL")
        wait_for(lambda: window.biome.get() == "STARFALL", "The runner stopped reading new events")
        assert window.session.values["history"].get() == "STARFALL  ←  RAINY"
        assert live_session.PREFIX not in window.log.get("1.0", "end")
        window.stop_button.invoke()
        stopped(child)
        assert not window.session.run.running
        path = Path(os.environ["XDG_STATE_HOME"]) / "mmacro-linux/mmacro.log"
        assert live_session.PREFIX not in path.read_text()
        assert child.returncode == 0
        assert session_stats.summary().biomes == {"RAINY": 1, "STARFALL": 1}
        window.show_stats()
        assert window.stats_window.recent.get() == "STARFALL ← RAINY"
        window.stats_window.toggle.invoke()
        window.stats_window.destroy()

        window.show_diagnostics()
        wait_for(lambda: window.diagnostic_refresh.instate(["!disabled"]), "Diagnostics did not finish")
        report = window.diagnostic_text.get()
        assert window.diagnostic_copy.instate(["!disabled"])
        assert "Nightcap wrapper" in report and "Biome RPC 2" in report, report
        assert str(home) not in report and "STARFALL" not in report
        window.diagnostic_window.destroy()

        window.start_button.invoke()
        child = window.child
        window.stop_button.invoke()
        stopped(child)

        child = start("WINDY")
        wait_for(lambda: window.session.run.stage == "monitor", "Local recording off disabled the dashboard")
        assert window.session.values["history"].get() == "WINDY"
        window.close()
        wait_for(lambda: destroyed, "Closing the window left an active session")
        assert child.poll() == 0 and not control.exists()
        assert session_stats.summary("all").runs == 1
        print("Verified packaged Start, biome updates, Stop, diagnostics, immediate Stop, restart and close.")
    finally:
        # A broken AppImage runtime can orphan the runner. Only address this test's socket.
        if control.exists():
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
                try:
                    client.sendto(b"stop", str(control))
                except (FileNotFoundError, ConnectionRefusedError):
                    pass
        if not destroyed:
            root.destroy()


def run(image):
    with tempfile.TemporaryDirectory(prefix="nlm-test-") as directory:
        root = Path(directory)
        bundle = root / "squashfs-root"
        env = dict(os.environ, HOME=directory, XDG_CONFIG_HOME=str(root / "config"),
                   XDG_RUNTIME_DIR=str(root / "rt"), XDG_STATE_HOME=str(root / "state"),
                   XDG_DATA_HOME=str(root / "data"), XDG_CACHE_HOME=str(root / "cache"),
                   APPIMAGE=str(image), NLMACRO_BUNDLE_DIR=str(bundle))
        (root / "rt").mkdir(mode=0o700)
        subprocess.run([image, "--appimage-extract"], cwd=root, env=env, check=True, stdout=subprocess.DEVNULL)
        subprocess.run([bundle / "usr/python/bin/python3.12", "-EsB", Path(__file__).resolve(), "--verify"],
                       env=env, cwd=root, check=True, timeout=70)


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        verify()
    elif len(sys.argv) == 2:
        run(Path(sys.argv[1]).resolve(strict=True))
    else:
        sys.exit("Usage: python3 tests/verify_appimage_session.py /path/to/NLMacro.AppImage")
