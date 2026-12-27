"""Check the AppImage's local UI protocol on an X display with no game or network access."""
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic


def verify(launcher, home):
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
               XDG_CACHE_HOME=str(home / "cache"), XDG_DATA_HOME=str(home / "data"),
               XDG_STATE_HOME=str(home / "state"), XDG_RUNTIME_DIR=str(home / "rt"))
    env.pop("NLMACRO_LANG", None)
    (home / "rt").mkdir(mode=0o700)
    folder = home / "config/mmacro-linux"
    folder.mkdir(parents=True)
    path = folder / "desktop.json"
    # Start with a pre-hotfix configuration in observation mode.
    path.write_text(json.dumps(dict(language="en", desktop_mode="kde", pc_speed=1.4,
                                    fishing=False, biome_randomizer=False, strange_controller=False,
                                    merchant_chat_ocr=False, discord=False)))
    log = home / ".var/app/io.github.CoderDayton.nightcap/.local/state/mocktail/logs/latest.log"
    log.parent.mkdir(parents=True)
    log.write_text('[BloxstrapRPC] {"command":"SetRichPresence","data":{"largeImage":{"hoverText":"Windy"}}}\n')
    proc = subprocess.Popen([launcher, "--ui-controller"], env=env, cwd=home, encoding="utf-8",
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    events = Queue()

    def listen():
        for line in proc.stdout:
            events.put(json.loads(line))

    def send(action, **extra):
        print(json.dumps(dict(action=action, **extra)), file=proc.stdin, flush=True)

    def receive(key, condition=bool):
        end = monotonic() + 10
        while True:
            data = events.get(timeout=max(0, end - monotonic()))
            assert "error" not in data, data.get("error")
            if key in data and condition(data[key]):
                return data[key]

    Thread(target=listen, daemon=True).start()
    try:
        send("init")
        settings = receive("settings")
        keys = ("pace_aura", "pace_memory", "pace_board", "pace_fishing", "pace_sale", "pace_controllers")
        assert settings["pc_speed"] == 1.4 and all(settings[k] == 0 for k in keys)
        settings.update(zip(keys, (.5, .8, 1, 1.3, 2, 0)))
        send("save", settings=settings)
        receive("live", lambda state: state["feedback"] and not state["running"])
        assert json.loads(path.read_text()) == settings
        send("profile", mode="create", name="Test", settings=settings)
        profile = receive("profiles")["Test"]
        assert not set(keys).intersection(profile) and "webhook_url" not in profile
        send("start", settings=settings)
        receive("live", lambda state: state["running"] and state["biome"] == "WINDY")
        send("stop")
        receive("live", lambda state: not state["running"])
        send("stats", period="all", order="seen")
        assert receive("stats")["runs"] == 1
        send("start", settings=settings)
        receive("live", lambda state: state["running"] and state["biome"] == "WINDY")
    finally:
        proc.stdin.close()  # Closing the view also stops an active runner.
        assert proc.wait(timeout=12) == 0
    assert not (home / "rt/mmacro-linux/control.sock").exists()
    print("Verified UI settings, profiles, Start, Stop, statistics, restart and close.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="nlmacro-ui-") as directory:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(directory))
