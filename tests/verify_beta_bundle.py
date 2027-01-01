"""Read the actual packed source, start its hidden UI controller and save a temporary preset."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile


def check(image):
    image = image.resolve(strict=True)
    number = 6
    version = re.fullmatch(r"NLMacro-(0\.2\.2|0\.1\.6-beta-6)-x86_64\.AppImage", image.name)[1]
    project = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="nlm-test-") as directory:
        root = Path(directory)
        env = dict(os.environ, HOME=directory, XDG_CONFIG_HOME=str(root / "config"),
                   XDG_RUNTIME_DIR=str(root / "rt"), XDG_STATE_HOME=str(root / "state"),
                   XDG_DATA_HOME=str(root / "data"), XDG_CACHE_HOME=str(root / "cache"))
        for k in ("NLMACRO_DISCORD_BOT_TOKEN", "NLMACRO_DISCORD_OWNER_ID", "NLMACRO_SCENARIO"):
            env.pop(k, None)
        (root / "rt").mkdir(mode=0o700)
        subprocess.run([image, "--appimage-extract"], cwd=root, env=env, check=True, stdout=subprocess.DEVNULL)
        bundle = root / "squashfs-root"
        runner = bundle / "AppRun"
        with zipfile.ZipFile(bundle / "usr/lib/nlmacro.pyz") as code:
            assert {"buttons_data.py", "labels_data.py", "sober_launch.py", "sober_proxy.py"}.isdisjoint(code.namelist())
            assert {"nightcap_launch.py", "nightcap_proxy.py"}.issubset(code.namelist())
            assert not any(name.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".mp4", ".log"))
                           for name in code.namelist())
            for src in [*project.glob("*.py"), project / "packaging/__main__.py"]:
                expected = src.read_bytes()
                assert code.read(src.name) == expected, src
            for src in (project / "installer").iterdir():
                if src.suffix in {".py", ".js", ".css", ".html"}:
                    assert code.read("installer/" + src.name) == src.read_bytes(), src
            assert not any(name.startswith(("installer/tests/", "installer/dist/")) for name in code.namelist())
        for src in (project / "ui").iterdir():
            if src.is_file():
                expected = src.read_bytes()
                assert (bundle / "usr/share/nlmacro/ui" / src.name).read_bytes() == expected, src
        assert version in subprocess.check_output([runner, "--version"], env=env, text=True)
        help_text = subprocess.check_output([runner, "--help"], env=env, text=True)
        assert all(flag in help_text for flag in ("--stop-after", "--setup", "--install"))
        assert "Nightcap" in help_text and "Sober" not in help_text
        retired = subprocess.run([runner, "sober"], cwd=root, env=env, timeout=8, capture_output=True)
        assert retired.returncode == 2, retired.returncode
        setup_help = subprocess.check_output([runner, "--setup", "--help"], env=env, text=True)
        assert version in setup_help and all(arg in setup_help for arg in ("--check", "--install", "--rollback"))
        share = bundle / "usr/share/nlmacro"
        assert (share / "gui_points.json").read_bytes() == (project / "gui_points.json").read_bytes()
        profiles = json.loads((share / "gui_points.json").read_bytes())["sizes"]
        retired = {"collectionLeftScroll", "collectionLeftExitButton", "loadingPlayButton",
                   "dialogueChoice[1 of 1]", "fishingShopSellConfirmSellButton",
                   "fishingShopBuyPageFrame", "fishingShopBuyItem[1,1]", "fishingShopBuyPurchaseButton"}
        assert len(profiles) == 53
        assert all(not (retired & row.keys()) and not any(k.startswith("merchantShop") for k in row)
                   for row in profiles.values())
        for src in (project / "LICENSE", project / "NOTICE", *(project / "LICENSES").iterdir()):
            assert (share / src.relative_to(project)).read_bytes() == src.read_bytes(), src
        for src, dst in (("installer/README.md", "NL-Setup.md"), ("BETA-016.md", "BETA-016.md"),
                         ("VISION.md", "VISION.md"), ("RELEASE-020.md", "RELEASE-020.md"),
                         ("RELEASE-021.md", "RELEASE-021.md"), ("RELEASE-022.md", "RELEASE-022.md"),
                         ("packaging/nlmacro", "nlmacro")):
            assert (share / dst).read_bytes() == (project / src).read_bytes(), src
        no_display = dict(env)
        no_display.pop("DISPLAY", None)
        missing = subprocess.run([runner, "--ui-controller"], cwd=root, env=no_display, timeout=8,
                                 stdin=subprocess.DEVNULL, capture_output=True)
        assert missing.returncode == 78, missing.returncode
        proc = subprocess.Popen([runner, "--ui-controller"], cwd=root, env=env, text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            print(json.dumps({"action": "init"}), file=proc.stdin, flush=True)
            data = json.loads(proc.stdout.readline())
            assert data["beta"] == number and data["stage"] == 6 and data["version"] == version
            assert re.fullmatch(r"(?:[0-9a-f]{7,40}(?:-dirty)?)?", data["revision"])
            assert data["heavenly_order"] == {"count": 250, "unit": 25}
            info = data["desktop"]
            for mode in ("gnome", "xfce", "lxqt", "cinnamon", "cosmic", "mangowm", "niri", "sway"):
                assert mode in info["modes"] and info["backends"][mode] in ("X11", "XWayland")
            keys = data["features"]
            assert {"clip_aura", "auto_play", "auto_pop", "auto_craft", "auto_delivery", "memory_skip",
                    "performance_mode", "auto_selector", "selector_snowy", "eden_watch", "daily_rewards",
                    "auto_heavenly_fp"}.issubset(keys)
            settings = data["settings"]
            assert settings["selector_snowy"] is False
            assert settings["auto_heavenly_fp"] is False and "auto_heavenly" not in keys
            settings.update(desktop_mode="mangowm", keep_aura=7, aura_floor=10000, notify_aura=True, stop_minutes=20, memory_skip="Coins")
            invalid = dict(settings, auto_pop=True, pop_rules="invalid")
            for _ in range(2):
                print(json.dumps({"action": "save", "settings": invalid}), file=proc.stdin, flush=True)
                while True:
                    data = json.loads(proc.stdout.readline())
                    if data.get("notice"):
                        assert "pop_rules" in data["notice"], data
                        break
            print(json.dumps({"action": "save", "settings": settings}), file=proc.stdin, flush=True)
            print(json.dumps({"action": "stats", "period": "all", "order": "seen"}), file=proc.stdin, flush=True)
            while True:
                result = json.loads(proc.stdout.readline())
                assert "error" not in result, result
                if "stats" in result:
                    assert result["stats"]["runs"] == 0
                    break
            database = root / "state/mmacro-linux/stats-016-beta2.sqlite3"
            database.parent.mkdir(parents=True, exist_ok=True)
            for corrupt in (True, False):
                if corrupt:
                    database.write_bytes(b"corrupt" * 100)
                else:
                    assert database.read_bytes() == b"corrupt" * 100
                    database.unlink()
                print(json.dumps({"action": "stats", "period": "all", "order": "seen"}), file=proc.stdin, flush=True)
                while True:
                    result = json.loads(proc.stdout.readline())
                    if "stats" in result:
                        assert bool(result["stats"].get("error")) == corrupt, result
                        break
            proc.stdin.close()
            assert proc.wait(timeout=10) == 0
            saved = root / "config/mmacro-linux/desktop-016-beta2.json"
            actual = json.loads(saved.read_text())
            assert actual["desktop_mode"] == "mangowm"
            for key in keys:
                assert settings[key] == actual[key], (key, actual[key])
            for previous in ("desktop-016-beta1.json", "desktop-016-beta3.json", "desktop-016-beta4.json"):
                assert not (saved.parent / previous).exists()
            print(f"{version} · source, controls, settings, stats OK", flush=True)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)


if __name__ == "__main__":
    for filename in sys.argv[1:]:
        check(Path(filename))
