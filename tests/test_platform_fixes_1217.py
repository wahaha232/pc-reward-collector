"""Regression tests for 2026-12-17 platform, ADB, OCR, vision, and app fixes."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np
from PIL import Image, ImageDraw

from reward_collector import cashzine_rules as cz
from reward_collector import custom_apps, ocr_corrections, vision
from reward_collector.adb import Adb, AdbError, Foreground
from reward_collector.apps.ahealth import AHealthApp
from reward_collector.apps.base import CollectResult
from reward_collector.apps.cashzine import CashzineApp
from reward_collector.apps.linewalk import LineWalkApp
from reward_collector.cashzine_state import CzState
from reward_collector.control import Control, RunStopped
from reward_collector.ocr import (
    OcrError,
    OcrImageError,
    OcrLine,
    OcrResult,
    OcrWord,
    _OcrWorker,
    _preprocess_image,
    parse_ocr_json,
    run_windows_ocr,
)
from reward_collector.reconnect import CONNECT_TIMEOUT, find_same_device, make_reconnect_handler
from reward_collector.screen import Snapshot
from reward_collector.touch_monitor import TouchMonitor, find_touch_device
from reward_collector.ui import Bounds, UiTree, best_terms_match


def setUpModule():
    # Never send real mDNS queries from these fakes.
    patcher = mock.patch("reward_collector.reconnect.query_mdns", return_value=[])
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def _proc(code: int = 0, out: bytes = b"", err: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=out, stderr=err)


def _bare_adb(serial: str = "192.168.1.5:5555") -> Adb:
    adb = Adb.__new__(Adb)
    adb.path = "adb.exe"
    adb.serial = serial
    adb.reconnect_handler = None
    adb.known_path = None
    return adb


class TouchMonitorFixTest(unittest.TestCase):
    def test_find_touch_device_parses_real_multiline_getevent_pl(self):
        output = """add device 1: /dev/input/event0
  name:     "gpio-keys"
  events:
    KEY (0001): KEY_VOLUMEDOWN        KEY_VOLUMEUP
  input props:
    <none>
add device 2: /dev/input/event3
  name:     "fts_ts"
  events:
    KEY (0001): BTN_TOUCH
    ABS (0003): ABS_MT_SLOT           : value 0, min 0, max 9
                ABS_MT_POSITION_X     : value 0, min 0, max 1219
                ABS_MT_POSITION_Y     : value 0, min 0, max 2711
"""
        self.assertEqual(find_touch_device(output), "/dev/input/event3")

    def test_touch_monitor_has_no_utf8_bom_and_uses_pick_device(self):
        path = Path("reward_collector/touch_monitor.py")
        raw = path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8")
        self.assertIn("adb_inst.pick_device()", text)
        self.assertNotIn("adb_inst.connect()", text)

    def test_start_uses_devnull_stop_closes_stdout_and_restart_works(self):
        adb = _bare_adb()
        adb.shell = mock.MagicMock(
            return_value="add device 1: /dev/input/event4\n  events:\n    ABS (0003): ABS_MT_POSITION_X\n"
        )
        procs = []

        def fake_popen(cmd, **kwargs):
            self.assertEqual(kwargs.get("stderr"), subprocess.DEVNULL)
            proc = mock.MagicMock()
            proc.stdout = mock.MagicMock()
            proc.stdout.__iter__.return_value = iter([])
            procs.append(proc)
            return proc

        tm = TouchMonitor(adb)
        with mock.patch("reward_collector.touch_monitor.subprocess.Popen", side_effect=fake_popen):
            self.assertTrue(tm.start())
            self.assertTrue(tm.restart())
            tm.stop()

        self.assertEqual(len(procs), 2)
        for proc in procs:
            proc.terminate.assert_called_once()
            proc.stdout.close.assert_called_once()


class OcrFixTest(unittest.TestCase):
    def test_target_bounds_cross_word_only_unions_overlapping_words(self):
        line = OcrLine(
            text="請點擊 免費 領 取 獎勵",
            bounds=Bounds(100, 500, 900, 560),
            words=(
                OcrWord("請點擊", Bounds(100, 500, 260, 560)),
                OcrWord("免費", Bounds(280, 500, 400, 560)),
                OcrWord("領", Bounds(500, 500, 560, 560)),
                OcrWord("取", Bounds(570, 500, 630, 560)),
                OcrWord("獎勵", Bounds(700, 500, 900, 560)),
            ),
        )
        result = OcrResult(width=1220, height=2712, lines=[line])
        match = result.find(["領取"])
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.bounds, Bounds(500, 500, 630, 560))

    def test_parse_ocr_json_distinguishes_fatal_from_image_error(self):
        with self.assertRaises(OcrError) as ctx:
            parse_ocr_json(json.dumps({"fatal": "No Windows OCR engine"}))
        self.assertNotIsInstance(ctx.exception, OcrImageError)
        with self.assertRaises(OcrImageError):
            parse_ocr_json(json.dumps({"error": "Image not found"}))

    def test_ocr_ps1_uses_fatal_in_outer_catch(self):
        text = Path("scripts/ocr.ps1").read_text(encoding="utf-8")
        self.assertIn("function Write-JsonFatal", text)
        self.assertIn("Write-JsonFatal $_.Exception.Message", text)

    def test_run_windows_ocr_resolves_relative_path(self):
        rel = Path("relative_shot_test.png")
        seen: list[Path] = []
        worker = mock.MagicMock()
        worker.run.side_effect = lambda p, timeout=None: seen.append(p) or OcrResult(20, 20, [])
        with mock.patch("reward_collector.ocr.platform.system", return_value="Windows"), mock.patch(
            "reward_collector.ocr._get_worker", return_value=worker
        ):
            run_windows_ocr(rel, scale=1.0)
        self.assertEqual(seen, [rel.resolve()])

    def test_worker_clears_stderr_on_start(self):
        worker = _OcrWorker()
        worker._stderr.append("stale error")
        fake_proc = mock.MagicMock()
        fake_proc.stdout = iter([])
        fake_proc.stderr = iter([])
        with mock.patch("reward_collector.ocr.platform.system", return_value="Windows"), mock.patch(
            "reward_collector.ocr._powershell", return_value="powershell.exe"
        ), mock.patch("reward_collector.ocr.subprocess.Popen", return_value=fake_proc):
            worker._start()
        with worker._stderr_lock:
            self.assertEqual(list(worker._stderr), [])

    def test_preprocess_image_uses_unique_temp_filenames(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "shot.png"
            Image.new("RGB", (40, 40), (120, 120, 120)).save(img)
            p1, _, _ = _preprocess_image(img, 2.0)
            p2, _, _ = _preprocess_image(img, 2.0)
            try:
                self.assertNotEqual(p1, p2)
                self.assertTrue(p1.exists())
                self.assertTrue(p2.exists())
            finally:
                p1.unlink(missing_ok=True)
                p2.unlink(missing_ok=True)


class AdbFixTest(unittest.TestCase):
    def test_package_installed_uses_exact_line_match(self):
        adb = _bare_adb()
        adb.shell = mock.MagicMock(return_value="package:com.example.app.pro\npackage:com.example.other\n")
        self.assertFalse(adb.package_installed("com.example.app"))
        self.assertTrue(adb.package_installed("com.example.app.pro"))

    def test_is_keyguard_locked_raises_and_wait_until_usable_retries(self):
        adb = _bare_adb()
        adb.is_screen_on = mock.MagicMock(return_value=True)
        calls = {"n": 0}

        def fake_shell(*args, **kwargs):
            if args[:2] == ("dumpsys", "window"):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise AdbError("transient dumpsys failure")
                if calls["n"] == 2:
                    return "isKeyguardShowing=true"
                return "isKeyguardShowing=false"
            return ""

        adb.shell = fake_shell
        adb.screen_size = lambda: (1220, 2712)
        adb.swipe = lambda *a, **k: None
        with self.assertRaises(AdbError):
            adb.is_keyguard_locked()
        calls["n"] = 0
        with mock.patch("reward_collector.adb.time.sleep", lambda *_: None):
            adb.wait_until_usable(lambda: None, lambda _msg: None, poll=0.01)
        self.assertGreaterEqual(calls["n"], 3)

    def test_ui_dump_xml_keeps_xml_when_rm_fails(self):
        adb = _bare_adb()

        def fake_shell(*args, **kwargs):
            if args and args[0] == "rm":
                raise AdbError("rm failed")
            return ""

        adb.shell = fake_shell
        adb.exec_out = mock.MagicMock(return_value=b'<?xml version="1.0"?><hierarchy/>')
        self.assertEqual(adb.ui_dump_xml(retries=0), '<?xml version="1.0"?><hierarchy/>')

    def test_input_text_escapes_shell_metacharacters(self):
        adb = _bare_adb()
        adb.shell = mock.MagicMock(return_value="")
        adb.input_text("hi there; rm -rf / & $HOME")
        adb.shell.assert_called_once()
        args = adb.shell.call_args[0]
        self.assertEqual(args[:2], ("input", "text"))
        self.assertEqual(args[2], "'hi%sthere;%srm%s-rf%s/%s&%s$HOME'")

    def test_connect_known_uses_short_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            known = Path(tmp) / "known.json"
            known.write_text(json.dumps({"wireless": ["192.168.1.9:5555"]}), encoding="utf-8")
            adb = _bare_adb()
            adb.known_path = known
            timeouts: list[float] = []

            def fake_run(args, timeout=30):
                timeouts.append(timeout)
                return _proc(0, out=b"cannot connect")

            adb.run = fake_run  # type: ignore[method-assign]
            self.assertEqual(adb.connect_known(), [])
            self.assertEqual(timeouts, [5])


class ReconnectFixTest(unittest.TestCase):
    def test_on_reconnected_callback_and_short_connect_timeout(self):
        adb = _bare_adb("192.168.1.10:5555")
        adb.wait_until_usable = mock.MagicMock()
        called: list[str] = []
        handler = make_reconnect_handler(
            Control(enabled=False),
            None,
            sleep=lambda _s: None,
            on_reconnected=lambda: called.append("reconnected"),
        )
        with mock.patch("reward_collector.reconnect.find_same_device", return_value="192.168.1.10:5555"):
            handler(adb)
        self.assertEqual(called, ["reconnected"])

        timeouts: list[float] = []

        def fake_raw(args, timeout=15):
            if args[0] == "connect":
                timeouts.append(timeout)
                return _proc(0)
            if args[0] == "mdns":
                return _proc(0, out=b"")
            if args[0] == "devices":
                return _proc(0, out=b"List of devices attached\n192.168.1.10:5555 device\n")
            return _proc(1)

        adb.raw = fake_raw  # type: ignore[method-assign]
        self.assertEqual(find_same_device(adb), "192.168.1.10:5555")
        self.assertEqual(timeouts, [CONNECT_TIMEOUT])
        self.assertLessEqual(CONNECT_TIMEOUT, 5.0)


class CashzineFixTest(unittest.TestCase):
    def _make_cz(self, tmp: str) -> CashzineApp:
        app = CashzineApp.__new__(CashzineApp)
        app.width, app.height = 1220, 2712
        app.out_dir = Path(tmp)
        app.adb = mock.MagicMock()
        app.logger = SimpleNamespace(event=mock.MagicMock(), console=lambda *a, **k: None)
        app.control = Control(enabled=False)
        app._init_cz(CzState(Path(tmp) / "state.json"))
        app.ad_trapped = False
        app._reward_target = None
        return app

    def test_read_bgr_supports_chinese_windows_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            cn_dir = Path(tmp) / "中文目錄"
            cn_dir.mkdir()
            img_path = cn_dir / "測試截圖.png"
            img = np.full((60, 80, 3), (10, 20, 30), dtype=np.uint8)
            ok, buf = cv2.imencode(".png", img)
            self.assertTrue(ok)
            img_path.write_bytes(buf.tobytes())
            app = self._make_cz(tmp)
            loaded = app._read_bgr(img_path)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.shape, (60, 80, 3))

    def test_step_reading_and_read_nodes_call_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_cz(tmp)
            app.control.stop()
            with self.assertRaises(RunStopped):
                app._cz_read_nodes("test_node")

            app2 = self._make_cz(tmp)
            app2._cz_open_offer = lambda label: SimpleNamespace()
            app2._cz_scroll_find = lambda label, pages, finder: (
                SimpleNamespace(),
                cz.Target("Read now", Bounds(500, 900, 700, 960), 100, "x"),
            )
            app2._cz_tap = lambda target, ev: True
            app2._cz_enter_reader = lambda label: SimpleNamespace()

            def stop_on_checkpoint():
                raise RunStopped("stopped")

            app2.control.checkpoint = stop_on_checkpoint  # type: ignore[method-assign]
            with mock.patch("reward_collector.apps.cashzine.time.sleep", lambda *_: None):
                with self.assertRaises(RunStopped):
                    app2._step_reading()

    def test_step_reading_resets_lost_after_ad_and_return_to_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_cz(tmp)
            app._cz_open_offer = lambda label: SimpleNamespace()
            app._cz_scroll_find = lambda label, pages, finder: (
                SimpleNamespace(),
                cz.Target("Read now", Bounds(500, 900, 700, 960), 100, "x"),
            )
            app._cz_tap = lambda target, ev: True
            reader_fg = Foreground(cz.PACKAGE, "com.novelah.page.read.ReadActivity")
            ad_fg = Foreground(cz.PACKAGE, "com.google.android.gms.ads.AdActivity")
            reader_screen = Snapshot(
                Path("r.png"),
                reader_fg,
                OcrResult(1220, 2712, [OcrLine("12s", Bounds(1050, 100, 1150, 150))]),
            )
            ad_screen = Snapshot(Path("a.png"), ad_fg, OcrResult(1220, 2712, []))
            app._cz_enter_reader = lambda label: reader_screen
            # 4 interstitial ads interleaved with reader screens should NOT stop at lost >= 3
            sequence = [ad_screen, reader_screen, ad_screen, reader_screen, ad_screen, reader_screen, ad_screen, reader_screen]
            reads = iter(sequence)
            app._cz_read_nodes = lambda label: next(reads, None)
            ads_handled = []
            app.handle_ad = lambda assume_ad=True: ads_handled.append(assume_ad) or "ad_ended"
            with mock.patch("reward_collector.apps.cashzine.time.sleep", lambda *_: None), mock.patch(
                "reward_collector.apps.cashzine.random.uniform", lambda a, b: a
            ):
                app._step_reading()
            self.assertEqual(len(ads_handled), 4)

    def test_limit_reached_respects_reward_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_cz(tmp)
            app._result = CollectResult(app="cashzine", package=cz.PACKAGE, rewards=5)
            app._reward_limit = 5
            self.assertTrue(app._limit_reached())
            app._reward_limit = 6
            self.assertFalse(app._limit_reached())

    def test_step_extra_adds_skipped_cards_to_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_cz(tmp)
            app._cz_claim_offer_tiers = lambda kind, label: 0
            app._cz_open_offer = lambda label: SimpleNamespace()
            screen = Snapshot(Path("s.png"), Foreground(cz.PACKAGE, "Main"), OcrResult(1220, 2712, []))
            app.capture = lambda label: screen
            cards = [
                {"kind": "reading", "saved": 0, "total": 600, "button": None, "row": ["0/600"]},
                {"kind": "shorts", "saved": 100, "total": 600, "button": None, "row": ["100/600"]},
            ]
            with mock.patch("reward_collector.apps.cashzine.rules.extra_cards", return_value=cards), mock.patch(
                "reward_collector.apps.cashzine.time.sleep", lambda *_: None
            ):
                app._step_extra()
            # Both cards were marked seen on page 0, so it broke out without swiping all 7 pages.
            self.assertEqual(app.adb.swipe.call_count, 0)

    def test_reader_coins_ignores_status_bar_and_find_coins_scales(self):
        status_only = Snapshot(
            Path("s.png"),
            Foreground(cz.PACKAGE, "Main"),
            OcrResult(1220, 2712, [OcrLine("98", Bounds(1050, 20, 1120, 60))]),
        )
        self.assertIsNone(cz.reader_coins(status_only))
        with_coins = Snapshot(
            Path("s.png"),
            Foreground(cz.PACKAGE, "Main"),
            OcrResult(
                1220,
                2712,
                [OcrLine("98", Bounds(1050, 20, 1120, 60)), OcrLine("640", Bounds(960, 100, 1080, 150))],
            ),
        )
        self.assertEqual(cz.reader_coins(with_coins), 640)

        # 720x1600 phone: coin radius scales proportionally from 60px@1220 to ~35px@720
        img_720 = np.full((1600, 720, 3), 255, dtype=np.uint8)
        cv2.circle(img_720, (360, 800), 35, (0, 190, 255), -1)
        coins = cz.find_coins(img_720)
        self.assertEqual(len(coins), 1)

    def test_cashzine_state_atomic_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cashzine_state.json"
            state = CzState(path)
            with mock.patch("reward_collector.cashzine_state.os.replace", wraps=os.replace) as rep:
                state.add_reading(50)
            rep.assert_called_once()
            self.assertEqual(CzState(path).reading_today(), 50)
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])


class LineWalkAndAHealthFixTest(unittest.TestCase):
    def test_open_lottery_deducts_ad_time_and_recaptures_immediately(self):
        app = LineWalkApp.__new__(LineWalkApp)
        app.width, app.height = 1220, 2712
        app.adb = mock.MagicMock()
        app.logger = SimpleNamespace(event=mock.MagicMock(), console=lambda *a, **k: None)
        app.control = Control(enabled=False)
        app.lottery_open_wait = 60.0

        home = Snapshot(
            Path("h.png"),
            Foreground(LineWalkApp.package, "Main"),
            OcrResult(1220, 2712, [OcrLine("抽抽樂", Bounds(800, 1000, 960, 1060))]),
        )
        ad = Snapshot(
            Path("a.png"),
            Foreground(LineWalkApp.package, "com.google.android.gms.ads.AdActivity"),
            OcrResult(1220, 2712, []),
        )
        sheet = Snapshot(
            Path("s.png"),
            Foreground(LineWalkApp.package, "Main"),
            OcrResult(
                1220,
                2712,
                [
                    OcrLine("抽抽樂", Bounds(500, 200, 700, 260)),
                    OcrLine("5張 抽1次", Bounds(800, 1200, 1000, 1260)),
                    OcrLine("免費抽1次", Bounds(800, 1400, 1000, 1460)),
                ],
            ),
        )
        clock = {"t": 100.0}

        def fake_monotonic():
            return clock["t"]

        def fake_sleep(sec):
            clock["t"] += sec

        def fake_handle_ad(assume_ad=True):
            # Ad takes 75s (> 60s lottery_open_wait)
            clock["t"] += 75.0
            return "ad_ended"

        captures = iter([home, ad, sheet])
        app.capture = lambda label: next(captures)
        app.handle_ad = fake_handle_ad

        with mock.patch("reward_collector.apps.linewalk.time.monotonic", side_effect=fake_monotonic), mock.patch(
            "reward_collector.apps.linewalk.time.sleep", side_effect=fake_sleep
        ):
            result = app._open_lottery()
        self.assertIs(result, sheet)

    def test_linewalk_coin_balance_excludes_status_bar_time_and_scales(self):
        # Status bar time "14:35" and status bar number "98" ignored; scaled 1080x2400 works
        snap = Snapshot(
            Path("s.png"),
            Foreground(LineWalkApp.package, "Main"),
            OcrResult(
                1080,
                2400,
                [
                    OcrLine("14:35", Bounds(200, 30, 320, 65)),
                    OcrLine("98", Bounds(200, 40, 260, 70)),
                    OcrLine("14:35", Bounds(200, 150, 320, 190)),
                    OcrLine("750", Bounds(250, 160, 330, 200)),
                ],
            ),
        )
        self.assertEqual(LineWalkApp._coin_balance(snap), 750)

    def test_linewalk_wait_lottery_result_tried_close_uses_distance(self):
        app = LineWalkApp.__new__(LineWalkApp)
        app.width, app.height = 1220, 2712
        app.adb = mock.MagicMock()
        app.logger = SimpleNamespace(event=mock.MagicMock(), console=lambda *a, **k: None)
        app.control = Control(enabled=False)
        app.ad_min_watch = 0.0
        app.lottery_result_timeout = 10.0

        blank = Snapshot(Path("b.png"), Foreground(LineWalkApp.package, "Main"), OcrResult(1220, 2712, []))
        done = Snapshot(
            Path("d.png"),
            Foreground(LineWalkApp.package, "Main"),
            OcrResult(
                1220,
                2712,
                [OcrLine("60枚金幣中獎囉！", Bounds(300, 1000, 900, 1060)), OcrLine("關閉", Bounds(500, 2000, 700, 2060))],
            ),
        )
        frames = iter([blank, blank, done])
        app.capture = lambda label: next(frames)
        # Second frame's close button jittered by 5px (< 30px): should NOT be tapped again
        close_seq = iter(
            [
                [cz.Target("x", Bounds(1100, 180, 1140, 220), 100, "image_x")],
                [cz.Target("x", Bounds(1104, 183, 1144, 223), 100, "image_x")],
            ]
        )
        app._find_close_targets = lambda snap: next(close_seq, [])
        with mock.patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            res = app._wait_lottery_result("test")
        self.assertIs(res, done)
        self.assertEqual(app.adb.tap.call_count, 1)

    def test_ahealth_balance_excludes_clock_and_status_bar(self):
        app = AHealthApp.__new__(AHealthApp)
        app.width, app.height = 1220, 2712
        clock_only = Snapshot(
            Path("s.png"),
            Foreground(AHealthApp.package, "Main"),
            OcrResult(
                1220,
                2712,
                [
                    OcrLine("98", Bounds(1050, 20, 1120, 60)),
                    OcrLine("14:35", Bounds(900, 150, 1050, 200)),
                    OcrLine("P 14 : 35", Bounds(900, 210, 1100, 260)),
                ],
            ),
        )
        self.assertIsNone(app._balance(clock_only))
        real = Snapshot(
            Path("s.png"),
            Foreground(AHealthApp.package, "Main"),
            OcrResult(1220, 2712, [OcrLine("P 80,983", Bounds(900, 150, 1150, 210))]),
        )
        self.assertEqual(app._balance(real), 80983.0)


class VisionScreenUiFixTest(unittest.TestCase):
    def test_vision_uses_image_shape_for_landscape_and_supports_rectangular_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Landscape 800x400 image with an X in top-right corner, while caller passes portrait (400, 800)
            path = Path(tmp) / "land.png"
            image = Image.new("RGB", (800, 400), (40, 40, 40))
            draw = ImageDraw.Draw(image)
            draw.line((730, 30, 770, 70), fill=(255, 255, 255), width=8)
            draw.line((770, 30, 730, 70), fill=(255, 255, 255), width=8)
            image.save(path)
            matches = vision.find_x_close(path, 400, 800)
            self.assertTrue(matches)
            self.assertGreater(matches[0].center[0], 700)

            # Rectangular template (60x20) must not be squashed into 60x60
            tmpl = np.full((20, 60), 20, dtype=np.uint8)
            cv2.rectangle(tmpl, (5, 4), (54, 15), 240, -1)
            canvas = np.full((200, 200), 20, dtype=np.uint8)
            canvas[80:100, 70:130] = tmpl
            rect_path = Path(tmp) / "rect.png"
            ok, buf = cv2.imencode(".png", canvas)
            self.assertTrue(ok)
            rect_path.write_bytes(buf.tobytes())
            with mock.patch("reward_collector.vision._load_template", return_value=tmpl):
                found = vision.find_template(rect_path, "rect.png", (0, 0, 200, 200), threshold=0.9, scales=(1.0,))
            self.assertIsNotNone(found)
            assert found is not None
            self.assertEqual(found[0], (100, 90))

    def test_snapshot_find_passes_exact_terms_and_candidates_dedup_by_distance(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<hierarchy rotation="0">
  <node text="Your Goal" class="android.widget.TextView" clickable="true" bounds="[100,100][300,160]" />
  <node text="領取" class="android.widget.TextView" clickable="true" bounds="[100,400][300,460]" />
  <node text="領取" class="android.widget.TextView" clickable="true" bounds="[100,700][300,760]" />
  <node text="領取" content-desc="已領取" class="android.widget.TextView" clickable="true" bounds="[100,1000][300,1060]" />
</hierarchy>"""
        tree = UiTree.parse(xml)
        snap = Snapshot(Path("s.png"), Foreground("com.test", "Main"), OcrResult(1220, 2712, []), tree=tree)
        self.assertIsNone(snap.find(["GO"], exact_terms=["GO"]))
        cands = snap.candidates(["領取"], avoid=["已領取"])
        # Two distinct "領取" buttons kept; third with content-desc="已領取" excluded
        self.assertEqual(len(cands), 2)
        self.assertEqual({c.center[1] for c in cands}, {430, 730})

    def test_best_terms_match_punctuation_only_avoid_does_not_block(self):
        self.assertEqual(best_terms_match("領取", ["領取"], avoid=["...", "---", "，。"]), 100)


class CustomAppsOcrCorrectionsToastFixTest(unittest.TestCase):
    def test_custom_apps_oserror_preserves_file_and_save_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom_apps.json"
            app = custom_apps.CustomApp(1, "A", "com.a", ["領取"])
            with mock.patch("reward_collector.custom_apps.os.replace", wraps=os.replace) as rep:
                custom_apps.save(set(), [app], path)
            rep.assert_called_once()
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

            with mock.patch.object(Path, "read_text", side_effect=PermissionError("locked")):
                self.assertEqual(custom_apps.load(path), (set(), []))
            self.assertTrue(path.exists())
            self.assertFalse(path.with_name("custom_apps.json.bad").exists())

    def test_ocr_corrections_single_pass_avoids_chained_overwrite(self):
        pairs = [("AB", "BC"), ("BC", "CD"), ("A", "B")]
        self.assertEqual(ocr_corrections.apply("AB", pairs), "BC")
        self.assertEqual(ocr_corrections.apply("A", pairs), "B")

    def test_toast_ps1_allows_empty_strings(self):
        text = Path("scripts/toast.ps1").read_text(encoding="utf-8")
        self.assertIn("[AllowEmptyString()]", text)
        proc = subprocess.run(
            [
                "powershell",
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(Path("scripts/toast.ps1").resolve()),
                "-Title",
                "",
                "-Message",
                "",
            ],
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))


if __name__ == "__main__":
    unittest.main()
