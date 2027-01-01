"""No network or binary launches. All staged files stay in a private temporary directory."""
import hashlib
from http.client import IncompleteRead
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import beta_updates as up


IMAGE = b"\x7fELF\x02\x01\x01\0AI\x02" + bytes(7) + b"\x3e\0" + b"test"
NAME = "NLMacro-Beta-x86_64.AppImage"


def release(version, data=IMAGE, name=NAME):
    return {"draft": False, "prerelease": True, "tag_name": "v" + version,
            "body": "unexpected text",
            "assets": [{"name": name, "state": "uploaded", "size": len(data),
                        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                        "browser_download_url": "https://example.invalid/injected"},
                       {"name": name + ".sha256", "state": "uploaded", "size": 128}]}


def response(data, status=200, location=""):
    result = BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    result.status = status
    result.getheader = lambda _: location
    return result


def responses(version, data=IMAGE, image=None, checksum=None):
    sha = hashlib.sha256(data).hexdigest()
    return [response([release(version, data)]), response(checksum or f"{sha}  {NAME}\n".encode()),
            response(image if image is not None else data)]


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(up, "install_dir", return_value=self.home))
        self.enterContext(patch.object(up, "language", return_value="en"))
        self.enterContext(patch.object(up, "VERSION", "0.1.6-beta-6"))
        self.connect = self.enterContext(patch.object(up, "HTTPSConnection"))
        self.server = self.connect.return_value
        self.current = self.home / "public-updates/current.AppImage"

    def test_numeric_paging_complete_public_builds_only(self):
        self.server.getresponse.side_effect = [
            response([release("0.1.6-beta.9"), release("0.1.6-beta.9.1")] + [None] * 98),
            response([dict(release("4.1.6-beta-8"), draft=True), dict(release("3.4.5"), prerelease=False),
                      release("0.1.6-beta-12", name="NLMacro-0.1.6-beta-12-x86_64.AppImage")])]
        self.assertEqual(up.check()[1], "0.1.6-beta-12")
        self.assertFalse(self.current.parent.exists())
        for call in self.connect.call_args_list:
            self.assertEqual(call.args, ("api.github.com",))
        for i, call in enumerate(self.server.request.call_args_list, 1):
            self.assertEqual(call.args, ("GET", f"/repos/nonezy/NLMacro/releases?per_page=100&page={i}"))
            self.assertEqual(set(call.kwargs["headers"]), {"User-Agent", "Accept"})
            self.assertNotIn(up.VERSION, str(call))

    def test_older_versions_not_offered(self):
        for version in ("0.1.5-beta.30.1", "0.1.6-beta-1", "0.1.6-beta.6"):
            self.server.getresponse.return_value = response([release(version)])
            self.assertIsNone(up.check()[1])

    def test_stable_build_is_never_offered_beta(self):
        with patch.object(up, "VERSION", "0.2.0"):
            for version in ("0.1.6-beta-9", "0.2.0-beta-1"):
                self.server.getresponse.return_value = response([release(version)])
                self.assertIsNone(up.check()[1])
            self.server.getresponse.return_value = response([release("0.2.1-beta-1")])
            self.assertIsNone(up.check()[1])
            self.assertIn("cancelled", up.install("0.2.1-beta-1"))

    @patch.object(up, "VERSION", "0.2.0")
    def test_stable_update_requires_stable_tag_artifact_and_checksums(self):
        def stable(version):
            return dict(release(version, name=f"NLMacro-{version}-x86_64.AppImage"), prerelease=False)
        self.server.getresponse.return_value = response([stable("0.2.0"), stable("0.2.1"), release("0.2.2-beta-1")])
        self.assertEqual(up.check()[1], "0.2.1")
        with patch.object(up, "VERSION", "0.2.1"):
            self.server.getresponse.return_value = response([stable("0.2.1"), release("0.2.2-beta-1")])
            self.assertIsNone(up.check()[1])
            self.server.getresponse.return_value = response([stable("0.2.2"), stable("0.2.1")])
            self.assertEqual(up.check()[1], "0.2.2")
        with patch.object(up, "VERSION", "0.2.2"):
            self.server.getresponse.return_value = response([stable("0.2.2"), release("0.2.3-beta-1")])
            self.assertIsNone(up.check()[1])
        for bad in (stable("0.1.9"), stable("0.2.0"), stable("0.3.0-beta-1"),
                    dict(stable("0.2.1"), draft=True), dict(stable("0.2.1"), prerelease=True),
                    dict(release("0.2.1"), prerelease=False), dict(stable("0.2.1"), assets=[])):
            self.server.getresponse.return_value = response([bad])
            self.assertIsNone(up.check()[1])
        self.server.getresponse.return_value = response([stable("0.2.9"), stable("0.2.10"), release("0.3.0-beta-1")])
        self.assertEqual(up.check()[1], "0.2.10")
        self.current.parent.mkdir()
        self.current.write_bytes(b"beta channel")
        target = self.home / "public-updates-stable/current.AppImage"
        for version in ("0.2.1", "0.2.2"):
            row = stable(version)
            name = row["assets"][0]["name"]
            checksum = f"{hashlib.sha256(IMAGE).hexdigest()}  {name}\n".encode()
            self.server.getresponse.side_effect = [response([row]), response(b"invalid")]
            self.assertIn("cancelled", up.install(version))
            self.server.getresponse.side_effect = [response([row]), response(checksum), response(IMAGE)]
            self.assertIn("Installed", up.install(version))
            self.assertEqual(target.read_bytes(), IMAGE)
            self.assertIn(f"v{version}-", os.readlink(target))
        self.assertIn("Restored", up.rollback())
        self.assertIn("v0.2.1-", os.readlink(target))
        self.assertEqual(self.current.read_bytes(), b"beta channel")

    def test_stable_release_not_offered_to_public_beta(self):
        row = dict(release("0.2.1", name="NLMacro-0.2.1-x86_64.AppImage"), prerelease=False)
        self.server.getresponse.return_value = response([row])
        self.assertIsNone(up.check()[1])
        self.assertIn("cancelled", up.install("0.2.1"))

    def test_bad_rows_do_not_offer_an_upgrade(self):
        for bad in ({"state": "new"}, {"size": 0}, {"size": True}, {"name": []},
                    {"size": up._IMAGE_LIMIT + 1}, {"name": "unknown"}, {"digest": "md5:abc"}):
            item = release("0.1.6-beta-7")
            item["assets"][0].update(bad)
            self.assertIsNone(up.Release.parse(item))
        for version in (None, 42, "", "0.1.6", "0.1.6-beta.11/other", "0.1.5-beta.11\n",
                        "0.1.5-beta.١", "0.1.5-beta.09", "0.1.5-beta." + "9" * 8000, "0.1.5-alpha.4"):
            self.assertFalse(up.version_key(version))
            self.assertIn("cancelled", up.install(version))
        self.connect.assert_not_called()

    def test_bounded_checks_and_errors(self):
        for issue in (TimeoutError(), IncompleteRead(b"bad"), OSError("private"), response([], 403),
                      response({}, 200), response(b"{"), response(b"x" * (up._PAGE_LIMIT + 1)),
                      response([None] * 101), response([], 302, "https://example.invalid")):
            self.server.getresponse.side_effect = [issue]
            message, version = up.check()
            self.assertIsNone(version)
            self.assertNotIn("private", message)
        self.server.getresponse.side_effect = [response([None] * 100) for _ in range(5)]
        self.assertIsNone(up.check()[1])

    def test_install_offline_rollback_and_private_build_isolation(self):
        private = self.home / "NLMacro-x86_64.AppImage"
        private.write_bytes(b"untouched")
        self.assertFalse(up.rollback_available())
        for version in ("0.1.6-beta-7", "0.1.6-beta-8"):
            data = IMAGE + version.encode()
            self.server.getresponse.side_effect = responses(version, data)
            self.assertIn("Installed", up.install(version))
            self.assertEqual(self.current.read_bytes(), data)
            self.assertTrue(os.access(self.current, os.X_OK))
            self.assertTrue(up.rollback_available())
        self.assertEqual(private.read_bytes(), b"untouched")
        self.connect.reset_mock()
        self.assertIn("Restored", up.rollback())
        self.assertEqual(self.current.read_bytes(), IMAGE + b"0.1.6-beta-7")
        self.assertIn("disabled", up.rollback())
        self.assertFalse(up.rollback_available())
        self.assertEqual(private.read_bytes(), b"untouched")
        self.connect.assert_not_called()

    def test_reject_corrupt_old_copy(self):
        for version in ("0.1.6-beta-7", "0.1.6-beta-8"):
            self.server.getresponse.side_effect = responses(version)
            up.install(version)
        (self.current.parent / "previous.AppImage").write_bytes(b"bad")
        self.assertIn("Could not", up.rollback())
        self.assertEqual(self.current.read_bytes(), IMAGE)

    def test_hash_and_framing_failures_keep_current(self):
        self.server.getresponse.side_effect = responses("0.1.6-beta-7")
        up.install("0.1.6-beta-7")
        old = os.readlink(self.current)
        for kwargs in (dict(image=b"X" * len(IMAGE)), dict(image=IMAGE + b"X"), dict(image=b"X"),
                       dict(checksum=b"bad"), dict(data=b"wrong format"),
                       dict(checksum=b"1" * 64 + b"  " + NAME.encode() + b"\n")):
            self.server.getresponse.side_effect = responses("0.1.6-beta-8", **kwargs)
            self.assertIn("cancelled", up.install("0.1.6-beta-8"))
            self.assertEqual(os.readlink(self.current), old)

    def test_github_asset_redirects_only(self):
        for url in ("http://objects.githubusercontent.com/file", "https://github.com.evil.invalid/file",
                    "https://release-assets.githubusercontent.com:443/file", "https://someone@github.com/file"):
            self.server.getresponse.side_effect = [response([release("0.1.6-beta-7")]), response([], 302, url)]
            self.assertIn("cancelled", up.install("0.1.6-beta-7"))
        pages = responses("0.1.6-beta-7")
        pages.insert(2, response([], 302, "https://release-assets.githubusercontent.com/image?id=x"))
        self.server.getresponse.side_effect = pages
        self.assertIn("Installed", up.install("0.1.6-beta-7"))
        self.assertEqual(self.connect.call_args.args, ("release-assets.githubusercontent.com",))
        self.assertNotIn("injected", str(self.server.request.call_args_list))

    def test_foreign_file_and_changed_offer_stay_untouched(self):
        self.current.parent.mkdir()
        self.current.write_bytes(b"foreign")
        self.server.getresponse.side_effect = responses("0.1.6-beta-7")
        self.assertIn("cancelled", up.install("0.1.6-beta-7"))
        self.assertEqual(self.current.read_bytes(), b"foreign")
        self.current.unlink()
        self.server.getresponse.side_effect = responses("0.1.6-beta-8")
        self.assertIn("cancelled", up.install("0.1.6-beta-7"))
        self.assertFalse(self.current.exists())
