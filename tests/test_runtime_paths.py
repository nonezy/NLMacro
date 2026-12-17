"""Verify which process the desktop window owns in each installation mode."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import runtime_paths as paths


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.bundle = Path("/tmp/extracted NLMacro")
        self.image = "/home/test/Applications/NLMacro Beta.AppImage"
        self.enterContext(patch.object(paths, "BUNDLE_DIR", str(self.bundle)))
        self.enterContext(patch.dict(os.environ, APPIMAGE=self.image))

    def test_appimage_session_uses_the_open_bundle(self):
        # A second AppImage runtime would swallow SIGTERM and orphan the runner.
        self.assertEqual(paths.launcher_command("run", "--desktop-config"),
                         [str(self.bundle / "AppRun"), "run", "--desktop-config"])

    def test_installed_shortcut_still_points_to_the_persistent_appimage(self):
        self.assertEqual(paths.launcher_path(), Path(self.image))
        self.assertEqual(paths.launcher_options(), ("--appimage-extract-and-run",))

    def test_independent_client_launchers_keep_their_own_lifetime(self):
        for mode in ("nightcap", "sober"):
            self.assertEqual(paths.launcher_command(mode, "--proxy", "2080"),
                             [self.image, "--appimage-extract-and-run", mode, "--proxy", "2080"])

    def test_installed_launchers_use_private_extractions_and_keep_runner_attached(self):
        root = Path(self.enterContext(TemporaryDirectory())) / "data with spaces"
        folder = root / "nlmacro-beta"
        folder.mkdir(parents=True)
        runner = folder / "nlmacro-beta"
        image = str(folder / "NLMacro-Beta-x86_64.AppImage")
        with patch.dict(os.environ, XDG_DATA_HOME=str(root), APPIMAGE=image):
            self.assertEqual(paths.launcher_command("sober"), [image, "--appimage-extract-and-run", "sober"])
            runner.touch()
            self.assertEqual(paths.launcher_command("nightcap"), [str(runner), "nightcap"])
            self.assertEqual(paths.launcher_options(), ())
            for mode in ("run", "diagnostics"):
                self.assertEqual(paths.launcher_command(mode), [str(self.bundle / "AppRun"), mode])

    def test_unpacked_directory(self):
        os.environ.pop("APPIMAGE")
        self.assertEqual(paths.launcher_command("run"), [str(self.bundle / "AppRun"), "run"])
        self.assertEqual(paths.launcher_options(), ())

    def test_source_checkout(self):
        with patch.object(paths, "BUNDLE_DIR", None):
            self.assertEqual(paths.launcher_command("run", "--desktop-config"),
                             [str(paths.SOURCE_DIR / "mmacro"), "run", "--desktop-config"])
