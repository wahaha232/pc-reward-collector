"""Cloud update: release parsing, verified download, safe unzip, and the real
PowerShell swap (Windows) that keeps user data."""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from reward_collector import updater

URL = "https://github.com/wahaha232/pc-reward-collector/releases/download/v9.9.9/RewardCollector-portable-v9.9.9.zip"


def release_json(**asset):
    base = {"name": "RewardCollector-portable-v9.9.9.zip", "size": 3, "browser_download_url": URL,
            "digest": "sha256:" + hashlib.sha256(b"abc").hexdigest()}
    base.update(asset)
    return {"tag_name": "v9.9.9", "prerelease": False, "draft": False, "body": "notes", "assets": [base]}


class VersionTest(unittest.TestCase):
    def test_compare(self):
        self.assertTrue(updater.is_newer("0.4.10", "0.4.9"))
        self.assertTrue(updater.is_newer("0.5.0", "0.4.6"))
        self.assertFalse(updater.is_newer("0.4.6", "0.4.6"))
        self.assertFalse(updater.is_newer("0.4.5", "0.4.6"))


class ParseReleaseTest(unittest.TestCase):
    def test_ok(self):
        r = updater.parse_release(release_json())
        self.assertEqual((r.version, r.size, r.url), ("9.9.9", 3, URL))

    def test_rejects_prerelease_missing_zip_or_digest(self):
        data = release_json()
        data["prerelease"] = True
        with self.assertRaises(updater.UpdateError):
            updater.parse_release(data)
        with self.assertRaises(updater.UpdateError):
            updater.parse_release(release_json(name="other.zip"))
        with self.assertRaises(updater.UpdateError):
            updater.parse_release(release_json(digest=None))


class DownloadTest(unittest.TestCase):
    def _download(self, body: bytes, **asset):
        release = updater.parse_release(release_json(**asset))
        tmp = Path(tempfile.mkdtemp())
        with patch.object(updater, "_open", lambda url, timeout: io.BytesIO(body)):
            return tmp, updater.download(release, tmp)

    def test_verified(self):
        tmp, path = self._download(b"abc")
        self.assertEqual(path.read_bytes(), b"abc")

    def test_bad_hash_is_deleted(self):
        with self.assertRaises(updater.UpdateError):
            self._download(b"abd")

    def test_foreign_url_refused(self):
        with self.assertRaises(updater.UpdateError):
            self._download(b"abc", browser_download_url="https://evil.example/x.zip")


class ExtractTest(unittest.TestCase):
    def _zip(self, names):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "u.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name in names:
                z.writestr(name, "x")
        return tmp, path

    def test_portable_layout(self):
        tmp, path = self._zip(["RewardCollector.exe", "_internal/base_library.zip", "run.bat"])
        staging = updater.extract(path, tmp / "new")
        self.assertTrue((staging / "_internal" / "base_library.zip").is_file())

    def test_not_portable(self):
        tmp, path = self._zip(["readme.txt"])
        with self.assertRaises(updater.UpdateError):
            updater.extract(path, tmp / "new")

    def test_path_traversal(self):
        tmp, path = self._zip(["RewardCollector.exe", "_internal/a", "../evil.txt"])
        with self.assertRaises(updater.UpdateError):
            updater.extract(path, tmp / "new")


@unittest.skipUnless(sys.platform == "win32", "PowerShell swap is Windows-only")
class SwapTest(unittest.TestCase):
    def test_swap_after_exit_keeps_user_data(self):
        root = Path(tempfile.mkdtemp())
        install, staging = root / "app", root / "app" / "_update" / "new"
        (install / "_internal").mkdir(parents=True)
        (install / "_internal" / "old_only.txt").write_text("old")
        (install / "RewardCollector.exe").write_text("old exe")
        (install / "runtime").mkdir()
        (install / "runtime" / "keep.txt").write_text("log")
        (install / "known_devices.json").write_text("{}")
        (install / "UI.bat").write_text("old launcher")
        # The app's own adb server is still running after the app exits (2026-12-27).
        adb = install / "_internal" / "platform-tools" / "adb.exe"
        adb.parent.mkdir()
        shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE", adb)
        server = subprocess.Popen([str(adb), "-n", "90", "127.0.0.1"], stdout=subprocess.DEVNULL)
        self.addCleanup(server.kill)
        (staging / "_internal").mkdir(parents=True)
        (staging / "_internal" / "new.txt").write_text("new")
        (staging / "RewardCollector.exe").write_text("new exe")

        waiter = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2)"])
        proc = updater.launch_swap(staging, install, waiter.pid, restart=False)
        time.sleep(0.5)
        self.assertEqual((install / "RewardCollector.exe").read_text(), "old exe")  # still waiting
        waiter.wait()
        proc.wait(timeout=60)

        self.assertEqual((install / "RewardCollector.exe").read_text(), "new exe")
        self.assertTrue((install / "_internal" / "new.txt").is_file())
        self.assertFalse((install / "_internal" / "old_only.txt").exists())
        self.assertEqual((install / "runtime" / "keep.txt").read_text(), "log")
        self.assertTrue((install / "known_devices.json").is_file())
        self.assertFalse(staging.exists())
        self.assertFalse((install / "UI.bat").exists())
        self.assertFalse((install / "_update").exists())  # script + work folder removed
        self.assertIn("updated from", (install / "update.log").read_text(encoding="utf-8-sig"))

    def test_locked_file_leaves_the_old_version_complete(self):
        root = Path(tempfile.mkdtemp())
        install, staging = root / "app", root / "app" / "_update" / "new"
        (install / "_internal").mkdir(parents=True)
        (install / "_internal" / "a.txt").write_text("old")
        locked = install / "_internal" / "z.txt"
        locked.write_text("old")
        (install / "RewardCollector.exe").write_text("old exe")
        (staging / "_internal").mkdir(parents=True)
        (staging / "_internal" / "a.txt").write_text("new")
        (staging / "RewardCollector.exe").write_text("new exe")
        waiter = subprocess.Popen([sys.executable, "-c", ""])
        waiter.wait()
        with locked.open():
            updater.launch_swap(staging, install, waiter.pid, restart=False).wait(timeout=60)
        self.assertEqual((install / "_internal" / "a.txt").read_text(), "old")
        self.assertTrue(locked.is_file())
        self.assertEqual((install / "RewardCollector.exe").read_text(), "old exe")
        self.assertIn("update failed", (install / "update.log").read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
