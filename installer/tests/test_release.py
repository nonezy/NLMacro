"""The offline installer must never launch a downloaded or existing binary."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import tempfile
import threading
import unittest
import zipfile
from unittest.mock import patch

from installer import release
from install_desktop import menu_entry


def image(content):
    return b"\x7fELF\x02\x01\x01\x00AI\x02" + content


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.home / "Data for setup"
        self.source = self.home / "NL 'Beta 6' $app.AppImage"
        self.source.write_bytes(image(b"current" * 170000))
        self.share = self.home / "bundle/usr/share/nlmacro"
        self.share.mkdir(parents=True)
        for asset in ("nlmacro", "mmacro.png"):
            (self.share / asset).write_bytes(asset.encode())
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), APPIMAGE=str(self.source),
                                     XDG_DATA_HOME=str(self.data), NLMACRO_BUNDLE_DIR=str(self.home / "bundle"),
                                     XDG_RUNTIME_DIR=str(self.home / "runtime")))
        self.enterContext(patch.object(release, "resource", side_effect=lambda name: self.share / name))
        self.enterContext(patch.object(os, "geteuid", return_value=1000))
        self.enterContext(patch.object(release.platform, "system", return_value="Linux"))
        self.enterContext(patch.object(release.platform, "machine", return_value="x86_64"))
        self.target = release.installed_image()
        self.root = self.target.parent
        self.entry = menu_entry()
        self.receipt = self.root / "installation.json"
        self.archive = self.root / "previous.zip"
        self.cancel = threading.Event()
        self.events = []

    def progress(self, stage, percent):
        self.events.append((stage, percent))

    def install(self):
        release.install(self.progress, self.cancel)

    def rollback(self):
        return release.install(self.progress, self.cancel, rollback=True)

    def rollback_rejected(self, reason):
        old = {p: p.read_bytes() for p in (*self.root.iterdir(), self.entry) if p.is_file()}
        with self.assertRaises(release.InstallError) as error:
            self.rollback()
        self.assertEqual(error.exception.code, reason)
        self.assertEqual(old, {p: p.read_bytes() for p in (*self.root.iterdir(), self.entry) if p.is_file()})
        self.clean()

    def rejected(self, reason):
        with self.assertRaises(release.InstallError) as error:
            self.install()
        self.assertEqual(error.exception.code, reason)
        self.clean()

    def clean(self):
        self.assertFalse(list(self.data.rglob(".setup-*")))

    def test_from_one_file_offline(self):
        self.assertEqual(release.installation_state(), "absent")
        self.assertFalse(self.data.exists())
        with patch("subprocess.Popen", side_effect=AssertionError):
            self.install()
        self.assertEqual(release.installation_state(), "installed")
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        self.assertTrue(os.access(self.target, os.X_OK))
        self.assertEqual(json.loads(self.receipt.read_text())["sha256"],
                         hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(self.entry.read_text().count("[Desktop Entry]"), 1)
        self.assertIn("[Desktop Action Setup]", self.entry.read_text())
        self.assertEqual(self.events[-1], ("install", 100))
        self.assertEqual([p for _, p in self.events], sorted(p for _, p in self.events))
        self.clean()

    def test_command_roundtrips_special_path(self):
        self.assertEqual(shlex.split(release.command()),
                         [str(self.source), "--appimage-extract-and-run", "--install"])

    def test_missing_image_never_installs_a_fallback(self):
        for variable in ("APPIMAGE", "NLMACRO_BUNDLE_DIR"):
            with self.subTest(variable=variable), patch.dict(os.environ, {variable: ""}):
                self.assertEqual(release.installation_state(), "source")
                self.assertFalse(release.command())
                self.rejected("source")
        self.source.write_bytes(b"not an AppImage")
        self.rejected("source")
        self.assertFalse(self.target.exists())

    def test_wrong_platform_root_and_relative_data_are_rejected(self):
        with patch.object(os, "geteuid", return_value=0):
            self.rejected("root")
        with patch.object(release.platform, "machine", return_value="aarch64"):
            self.rejected("platform")
        with patch.dict(os.environ, XDG_DATA_HOME="relative"):
            self.rejected("storage")
        self.assertFalse(self.target.exists())

    def test_mismatching_companion_never_overwrites(self):
        self.install()
        previous = self.target.read_bytes()
        self.source.write_bytes(image(b"new"))
        checksum = Path(str(self.source) + ".sha256")
        checksum.write_text(hashlib.sha256(previous).hexdigest())
        self.rejected("checksum")
        self.assertEqual(self.target.read_bytes(), previous)
        checksum.write_text(hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.install()
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())

    def test_existing_unmanaged_or_redirected_paths_do_not_get_replaced(self):
        self.root.mkdir(parents=True)
        self.entry.parent.mkdir()
        foreign = self.home / "unrelated"
        foreign.write_bytes(b"hello")
        for path in (self.entry, self.root / "nlmacro", self.root / "nlmacro.png", self.target, self.receipt):
            with self.subTest(file=path):
                path.symlink_to(foreign)
                self.assertEqual(release.installation_state(), "conflict")
                self.rejected("conflict")
                self.assertTrue(path.is_symlink())
                path.unlink()
                path.write_bytes(b"foreign")
                self.rejected("conflict")
                self.assertEqual(path.read_bytes(), b"foreign")
                path.unlink()
        self.root.rmdir()
        self.root.symlink_to(self.home, target_is_directory=True)
        self.rejected("conflict")
        self.assertEqual(foreign.read_bytes(), b"hello")

    def test_cancel_before_or_during_copy_or_verification(self):
        for when in (0, 1, 10, 88):
            with self.subTest(when=when):
                self.cancel.clear()
                if not when:
                    self.cancel.set()

                def stop_at(stage, percent):
                    if percent >= when:
                        self.cancel.set()

                with self.assertRaises(release.Cancelled):
                    release.install(stop_at, self.cancel)
                self.assertFalse(self.target.exists() or self.entry.exists())
                self.clean()

    def test_copy_corruption_is_detected_before_activation(self):
        real_digest = release._digest

        def corrupt(path):
            if path.parent.name.startswith(".setup-"):
                path.write_bytes(b"changed")
            return real_digest(path)

        with patch.object(release, "_digest", side_effect=corrupt):
            self.rejected("checksum")
        self.assertFalse(self.target.exists() or self.entry.exists())

    def test_idempotent_install_and_local_repair(self):
        self.install()
        inode = self.target.stat().st_ino
        self.install()
        self.source.unlink()
        with patch.dict(os.environ, APPIMAGE=str(self.target)):
            for path in (self.entry, self.root / "nlmacro", self.root / "nlmacro.png", self.receipt):
                with self.subTest(file=path):
                    path.unlink()
                    self.assertEqual(release.installation_state(), "repair")
                    self.install()
                    self.assertEqual(self.target.stat().st_ino, inode)
                    self.assertEqual(release.installation_state(), "installed")

    def previous_beta(self, number=2):
        self.install()
        self.assertEqual(self.root.name, "nlmacro-016-beta2")
        self.assertEqual(self.entry.name, "nlmacro-016-beta2.desktop")
        old = f"0.1.6-beta-{number}"
        self.entry.write_text(self.entry.read_text().replace(release.VERSION, old)
                              .replace(release.APP_ID, f"io.nlmacro.Beta016v{number}"))
        self.receipt.write_text(json.dumps(dict(version=old, sha256=release._digest(self.target))) + "\n")
        self.source.write_bytes(image(b"beta six"))

    def test_current_release_updates_managed_beta_two_in_place(self):
        self.previous_beta()
        self.assertEqual(release.installation_state(), "update")
        self.install()
        self.assertEqual(release.installation_state(), "installed")
        self.assertIn(f"Name=NLMacro {release.VERSION}\n", self.entry.read_text())
        self.assertIn(f"StartupWMClass={release.APP_ID}\n", self.entry.read_text())
        self.assertEqual(json.loads(self.receipt.read_text())["version"], release.VERSION)
        self.assertEqual(list(self.data.rglob("*.desktop")), [self.entry])
        self.assertEqual(list(self.data.rglob("*.AppImage")), [self.target])
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())

    def test_current_release_accepts_beta_three_and_keeps_the_same_shortcut(self):
        self.previous_beta(3)
        self.assertEqual(release.installation_state(), "update")
        self.install()
        self.assertIn(f"StartupWMClass={release.APP_ID}\n", self.entry.read_text())
        self.assertEqual(release.installation_state(), "installed")
        self.assertEqual(list(self.data.rglob("*.desktop")), [self.entry])
        self.assertEqual(list(self.data.rglob("*.AppImage")), [self.target])
        self.assertEqual(json.loads(self.receipt.read_text())["version"], release.VERSION)

    def test_current_release_replaces_beta_four_in_place(self):
        self.previous_beta(4)
        self.assertEqual(release.installation_state(), "update")
        self.install()
        self.assertEqual(release.installation_state(), "installed")
        self.assertIn(f"StartupWMClass={release.APP_ID}\n", self.entry.read_text())
        self.assertEqual(list(self.data.rglob("*.desktop")), [self.entry])
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        self.assertFalse(self.archive.exists())
        self.rollback_rejected("no-rollback")

    def test_cli_restores_beta_five_without_launching_or_copying_user_data(self):
        from installer.__main__ import main
        self.previous_beta(5)
        before = {p: p.read_bytes() for p in (*self.root.iterdir(), self.entry)}
        private = [self.root / "token", self.home / "scenarios.json", self.data / "history.sqlite3"]
        for p in private:
            p.write_bytes(b"private")
        self.install()
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(set(archive.namelist()), {p.name for p in before})
            for p in before:
                self.assertEqual(archive.read(p.name), before[p])
        self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(release._digest(self.archive), json.loads(self.receipt.read_bytes())["previous_sha256"])
        self.entry.unlink()
        self.install()  # A repair must not replace the previous version.
        self.install()
        for p in private:
            p.write_bytes(b"new settings")
        with (patch("subprocess.Popen", side_effect=AssertionError),
              patch("sys.stdout", new_callable=io.StringIO) as output,
              patch.dict(os.environ, APPIMAGE=str(self.target))):
            self.assertEqual(main(["--rollback"]), 0)
            self.assertIn("0.1.6-beta-5", output.getvalue())
        self.assertFalse(self.archive.exists())
        self.assertEqual(list(self.data.rglob("*.AppImage")), [self.target])
        self.assertTrue(os.access(self.target, os.X_OK))
        for p in before:
            self.assertEqual(p.read_bytes(), before[p])
        for p in private:
            self.assertEqual(p.read_bytes(), b"new settings")
        self.clean()

    def test_only_latest_managed_build_is_kept(self):
        self.previous_beta(5)
        self.install()
        previous = self.target.read_bytes()
        self.source.write_bytes(image(b"newer beta six"))
        self.install()
        self.assertEqual(self.rollback(), release.VERSION)
        self.assertEqual(self.target.read_bytes(), previous)
        self.assertFalse(self.archive.exists())
        self.assertNotIn("previous_sha256", json.loads(self.receipt.read_bytes()))

    def test_rejects_unknown_or_damaged_archive_and_modified_current_install(self):
        self.install()
        self.rollback_rejected("no-rollback")
        self.source.write_bytes(image(b"replacement"))
        self.archive.write_bytes(b"unmanaged")
        self.rejected("conflict")
        self.archive.unlink()
        self.install()
        data = self.archive.read_bytes()
        self.archive.write_bytes(data[:-1])
        self.rollback_rejected("checksum")
        self.archive.write_bytes(data)
        self.archive.chmod(0o644)
        self.rollback_rejected("conflict")
        self.archive.chmod(0o600)
        self.target.write_bytes(image(b"wrong"))
        self.rollback_rejected("conflict")
        self.target.write_bytes(self.source.read_bytes())
        self.archive.unlink()
        self.archive.symlink_to(self.source)
        self.rollback_rejected("conflict")
        self.assertTrue(self.archive.is_symlink())

    def test_archive_cannot_supply_paths_even_with_updated_checksum(self):
        self.previous_beta(5)
        self.install()
        with zipfile.ZipFile(self.archive, "a") as archive:
            archive.writestr("../unexpected", b"evil")
        record = json.loads(self.receipt.read_bytes())
        self.receipt.write_text(json.dumps(dict(record, previous_sha256=release._digest(self.archive))))
        self.rollback_rejected("conflict")
        self.assertFalse((self.data / "unexpected").exists())

    def test_rejects_active_session_and_other_installed_launchers(self):
        self.previous_beta(5)
        self.install()
        lock = self.home / "runtime/mmacro-linux/instance.lock"
        with lock.open("rb") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.rollback_rejected("busy")
        run = self.root / ".run.example/squashfs-root"
        run.mkdir(parents=True)
        self.rollback_rejected("busy")
        with patch.dict(os.environ, NLMACRO_BUNDLE_DIR=str(run)):
            self.assertEqual(self.rollback(), "0.1.6-beta-5")

    def test_failed_rollback_restores_archive_together_with_active_install(self):
        self.previous_beta(5)
        self.install()
        with patch.object(release, "_state", side_effect=["installed", "installed", "repair"]):
            self.rollback_rejected("install")
        self.assertEqual(self.rollback(), "0.1.6-beta-5")

    def test_rollback_restores_previous_beta_and_shortcut(self):
        self.previous_beta()
        before = {p: p.read_bytes() for p in (*self.root.iterdir(), self.entry)}
        with patch.object(release, "_state", side_effect=["update", "update", "repair"]):
            self.rejected("install")
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(release.installation_state(), "update")

    def test_beta_cannot_overwrite_stable_and_stable_can_update_beta(self):
        self.assertIn(release.VERSION, ("0.1.6-beta-6", "0.2.2"))
        if release.VERSION == "0.2.2":
            self.previous_beta(6)
            previous = self.target.read_bytes()
            self.assertEqual(release.installation_state(), "update")
            self.install()
            self.assertIn("StartupWMClass=io.nlmacro.NLMacro020", self.entry.read_text())
            self.assertEqual(self.rollback(), "0.1.6-beta-6")
            self.assertIn("StartupWMClass=io.nlmacro.Beta016v6", self.entry.read_text())
            self.assertEqual(self.target.read_bytes(), previous)
        else:
            self.install()
            self.assertIn("StartupWMClass=io.nlmacro.Beta016v6", self.entry.read_text())
            receipt = json.loads(self.receipt.read_text())
            self.source.write_bytes(image(b"older beta"))
            for stable in ("0.2.0", "0.2.1", "0.2.2"):
                self.receipt.write_text(json.dumps(dict(receipt, version=stable)))
                self.rejected("conflict")

    def test_upgrade_from_first_stable_and_restore_its_shortcut(self):
        self._upgrade_from_stable("0.2.0")

    def test_upgrade_from_previous_patch_and_restore_its_shortcut(self):
        self._upgrade_from_stable("0.2.1")

    def _upgrade_from_stable(self, version):
        self.install()
        old_image = self.target.read_bytes()
        old_entry = self.entry.read_text().replace(release.VERSION, version).replace(
            release.APP_ID, "io.nlmacro.NLMacro020")
        self.entry.write_text(old_entry)
        self.receipt.write_text(json.dumps(dict(version=version, sha256=release._digest(self.target))))
        self.source.write_bytes(image(b"patch"))
        if not release.RELEASE:
            self.rejected("conflict")
        else:
            self.assertEqual(release.installation_state(), "update")
            self.install()
            self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
            self.assertIn("Name=NLMacro 0.2.2\n", self.entry.read_text())
            self.assertEqual(self.rollback(), version)
        self.assertEqual(self.target.read_bytes(), old_image)
        self.assertEqual(self.entry.read_text(), old_entry)
        self.assertEqual(json.loads(self.receipt.read_text())["version"], version)

    def test_reject_foreign_versions_and_modified_beta_two(self):
        self.previous_beta()
        original = self.receipt.read_bytes()
        record = json.loads(original)
        for version in ("0.1.6-beta-7", "0.1.6-beta-1", "0.1.5", "0.2.3", None, []):
            self.receipt.write_text(json.dumps(dict(record, version=version)))
            self.rejected("conflict")
        self.receipt.write_bytes(original)
        self.target.write_bytes(b"not the recorded build")
        self.rejected("conflict")

    def test_update_preserves_stable_and_beta_one(self):
        previous = {self.data / "nlmacro/user": b"stable", self.data / "nlmacro-016-beta1/nlmacro": b"beta one",
                    self.data / "applications/mmacro-linux.desktop": b"shortcut"}
        for path, contents in previous.items():
            path.parent.mkdir(parents=True)
            path.write_bytes(contents)
        self.assertTrue(release.alongside())
        self.install()
        self.source.write_bytes(image(b"new version"))
        self.assertEqual(release.installation_state(), "update")
        self.install()
        self.assertEqual(release.installation_state(), "installed")
        for path, contents in previous.items():
            self.assertEqual(path.read_bytes(), contents)

    def test_modified_managed_copy_is_never_silently_trusted(self):
        self.install()
        self.target.write_bytes(image(b"changed by another program"))
        self.rejected("conflict")
        with patch.dict(os.environ, APPIMAGE=str(self.target)):
            self.rejected("checksum")

    def test_concurrent_install_does_not_interleave_files(self):
        self.root.mkdir(parents=True)
        fd = os.open(self.root, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.rejected("busy")
        finally:
            os.close(fd)
        self.install()
        self.assertEqual(release.installation_state(), "installed")

    def test_failed_post_install_check_restores_the_original_files(self):
        self.install()
        old = {file: file.read_bytes() for file in (*self.root.iterdir(), self.entry)}
        self.source.write_bytes(image(b"upgraded"))
        with patch.object(release, "_state", side_effect=["update", "update", "repair"]):
            self.rejected("install")
        for file, contents in old.items():
            self.assertEqual(file.read_bytes(), contents)

    def test_menu_write_error_rolls_back_previous_build(self):
        self.install()
        old = {file: file.read_bytes() for file in (*self.root.iterdir(), self.entry)}
        self.source.write_bytes(image(b"next build"))
        original = Path.replace

        def replace(path, target):
            if target == self.entry and not path.name.endswith(".previous"):
                raise OSError("no space")
            return original(path, target)

        with patch.object(Path, "replace", new=replace):
            self.rejected("storage")
        self.assertEqual(old, {file: file.read_bytes() for file in old})
        self.assertEqual(release.installation_state(), "update")
