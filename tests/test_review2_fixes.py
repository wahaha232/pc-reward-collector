"""Fixes from the 2026-11-10 review of 0868076: next-arrow search area, screenshot
cleanup, OCR single-image errors, adb parsing."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

from reward_collector.adb import Adb, Foreground, parse_devices
from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.control import Control
from reward_collector.ocr import OcrImageError, _OcrWorker
from reward_collector.runlog import prune_old_runs
from reward_collector.screen import Snapshot
from reward_collector.ocr import OcrResult
from reward_collector.vision import find_next_arrows

W, H = 1220, 2712


def draw_arrows(path: Path, cx: int, cy: int, size=(400, 800)) -> None:
    image = Image.new("RGB", size, (40, 40, 40))
    draw = ImageDraw.Draw(image)
    for offset in (0, 20):
        draw.line((cx - 20 + offset, cy - 20, cx + offset, cy), fill=(255, 255, 255), width=7)
        draw.line((cx + offset, cy, cx - 20 + offset, cy + 20), fill=(255, 255, 255), width=7)
    image.save(path)


class NextArrowAreaTest(unittest.TestCase):
    def test_mid_screen_chevrons_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.png"
            draw_arrows(path, 200, 400)  # middle of a 400x800 screen
            self.assertEqual(find_next_arrows(path, 400, 800), [])

    def test_top_and_bottom_bands_are_searched(self):
        with tempfile.TemporaryDirectory() as tmp:
            for cy in (100, 700):
                path = Path(tmp) / f"s{cy}.png"
                draw_arrows(path, 300, cy)
                self.assertTrue(find_next_arrows(path, 400, 800), cy)


def make_app(tmp: Path) -> BitWalkApp:
    app = BitWalkApp.__new__(BitWalkApp)
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=MagicMock(), console=lambda *a, **k: None)
    app.control = Control(enabled=False)
    app.out_dir = tmp
    return app


class AdShotPruneTest(unittest.TestCase):
    def _shots(self, tmp: Path, n: int) -> list[Path]:
        shots = []
        for i in range(n):
            image = tmp / f"{i:03d}_ad_{i:02d}.png"
            image.write_bytes(b"png")
            image.with_name(image.stem + ".ocr.json").write_text("{}", encoding="utf-8")
            shots.append(image)
        return shots

    def _run(self, outcome: str, keep: bool = False):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in tmp.iterdir()] and tmp.rmdir())
        app = make_app(tmp)
        app.keep_screenshots = keep
        shots = self._shots(tmp, 5)
        frames = iter(shots)

        def fake_capture_inner(label):
            image = next(frames)
            app._ad_shots.append(image)
            return Snapshot(image, Foreground(BitWalkApp.package, "Main"), OcrResult(width=W, height=H))

        def fake_handle(assume_ad=False):
            for _ in range(5):
                fake_capture_inner("ad")
            return outcome

        app._handle_ad = fake_handle
        self.assertEqual(app.handle_ad(), outcome)
        return sorted(p.name for p in tmp.iterdir())

    def test_successful_ad_keeps_first_and_last(self):
        left = self._run("ad_ended")
        self.assertEqual(left, ["000_ad_00.ocr.json", "000_ad_00.png", "004_ad_04.ocr.json", "004_ad_04.png"])

    def test_timed_out_ad_keeps_everything(self):
        self.assertEqual(len(self._run("ad_timeout")), 10)

    def test_keep_screenshots_option(self):
        self.assertEqual(len(self._run("ad_closed", keep=True)), 10)

    def test_nested_handle_ad_prunes_once_at_the_outer_level(self):
        tmp = Path(tempfile.mkdtemp())
        app = make_app(tmp)
        shots = self._shots(tmp, 4)
        outer_shots = []

        def inner(assume_ad=False):
            app._ad_shots.extend(shots[:2])
            return "ad_ended"

        def outer(assume_ad=False):
            app._ad_shots.append(shots[2])
            app._handle_ad = inner
            app.handle_ad()  # nested: must not delete anything yet
            outer_shots.extend(p for p in shots if p.exists())
            app._ad_shots.append(shots[3])
            return "ad_closed"

        app._handle_ad = outer
        app.handle_ad()
        self.assertEqual(len(outer_shots), 4)
        self.assertEqual(sorted(p.name for p in tmp.iterdir() if p.suffix == ".png"), ["002_ad_02.png", "003_ad_03.png"])


class PruneOldRunsTest(unittest.TestCase):
    def test_only_old_collector_folders_are_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            for name, age_days in (("run_old", 10), ("run_new", 1), ("doctor_old", 8), ("my_notes", 30)):
                folder = root / name
                folder.mkdir()
                (folder / "a.png").write_bytes(b"x" * 1000)
                os.utime(folder, (now - age_days * 86400, now - age_days * 86400))
            removed, freed = prune_old_runs(root, days=7, now=now)
            self.assertEqual(removed, 2)
            self.assertEqual(freed, 2000)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["my_notes", "run_new"])

    def test_missing_folder(self):
        self.assertEqual(prune_old_runs(Path(tempfile.gettempdir()) / "no_such_runtime_dir"), (0, 0))


class OcrImageErrorTest(unittest.TestCase):
    def test_single_image_error_does_not_restart_daemon(self):
        worker = _OcrWorker.__new__(_OcrWorker)
        worker.timeout = 5
        worker._lock = __import__("threading").RLock()
        worker._stderr = []
        process = MagicMock()
        process.poll.return_value = None
        worker._process = process
        worker._queue = MagicMock()
        worker._queue.get.return_value = '{"error": "The image format is not supported"}'
        worker._start = MagicMock()
        worker._restart = MagicMock()
        with self.assertRaises(OcrImageError):
            worker.run(Path("bad.png"))
        worker._restart.assert_not_called()
        self.assertEqual(process.stdin.write.call_count, 1)


class AdbParsingTest(unittest.TestCase):
    def test_daemon_status_line_is_not_a_device(self):
        output = (
            "* daemon not running; starting now at tcp:5037\n"
            "* daemon started successfully\n"
            "List of devices attached\n"
            "192.168.137.219:5555 device product:duchamp_global model:2311DRK48G\n"
        )
        self.assertEqual([d.serial for d in parse_devices(output)], ["192.168.137.219:5555"])

    def test_mdns_services_uses_shared_parser(self):
        adb = Adb.__new__(Adb)
        adb.path, adb.serial, adb.reconnect_handler = "adb", None, None
        out = b"List of discovered mdns services\nadb-XYZ\t_adb-tls-connect._tcp\t192.168.137.219:41235\n"
        adb.run = lambda args, timeout=30: SimpleNamespace(stdout=out, stderr=b"", returncode=0)
        self.assertEqual(adb.mdns_services(), ["192.168.137.219:41235"])


if __name__ == "__main__":
    unittest.main()
