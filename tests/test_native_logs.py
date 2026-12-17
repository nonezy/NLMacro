import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class NativeNightcapTests(unittest.TestCase):
    def test_native_logs_and_flatpak_coexist(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, XDG_DATA_HOME="", XDG_STATE_HOME="")
            subprocess.run([sys.executable, "-c", """
import os
from pathlib import Path
import biome

rpc = '[BloxstrapRPC] {"command":"SetRichPresence","data":{"largeImage":{"hoverText":"Windy"}}}\\n'
wrapper = Path.home() / ".local/state/mocktail/logs/latest.log"
wrapper.parent.mkdir(parents=True)
wrapper.write_text(rpc)
assert biome.BiomeLog().poll() == "WINDY"
log = biome.BiomeLog(biome.player_sources("nightcap"))
assert log.poll() is None
native = Path.home() / ".local/share/mocktail/android/data/files/appData/logs/2.749_Player_cc0b6_last.log"
flatpak = biome.PLAYER_LOG_SOURCES["nightcap"] / "old_Player_last.log"
for timestamp, path in enumerate((flatpak, native), 100):
    path.parent.mkdir(parents=True)
    path.write_text(rpc)
    os.utime(path, (timestamp, timestamp))
assert log.poll() == "WINDY" and log.path == native
assert biome.BiomeLog(biome.player_sources("sober")).poll() is None
os.utime(flatpak, (200, 200))
assert log.poll() == "WINDY" and log.path == flatpak
"""], env=env, cwd=Path(__file__).resolve().parents[1], check=True)
