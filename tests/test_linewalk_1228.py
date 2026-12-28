"""LINE 散步趣 run_20261228_172613: event popup over the home page, misread 「載入中…」."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp
from reward_collector.apps.linewalk import LineLotteryApp, LineWalkApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds
from tests.test_linewalk import HOME, H, W, centered, make_app, snap

POPUP = [
    centered("時 幸 運 獎 勵 機 會 !", 560, 805, 620),
    centered("點 選 馬 上 報 名", 600, 1905, 370),
    centered("立 即 前 往 報 名 >", 600, 2035, 490),
    centered("今 天 不 再 顯 示", 228, 2245, 300),
]
LOADING = HOME + [
    centered("入 中 …", 610, 1500, 200),
    centered("請 嘗 試 重 新 啟 動 應 用 程 式", 610, 1700, 600),
    centered("取 消", 609, 2465, 90),
]
X = (1125, 585)


class EventPopupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        sleep = patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None)
        sleep.start()
        self.addCleanup(sleep.stop)

    def popup(self, with_x=True, lines=POPUP):
        image = np.full((H, W, 3), 60, np.uint8)
        if with_x:
            for dy in (-1, 1):
                cv2.line(image, (X[0] - 22, X[1] - 22 * dy), (X[0] + 22, X[1] + 22 * dy), (255, 255, 255), 7)
        path = self.folder / f"popup_{with_x}.png"
        cv2.imwrite(str(path), image)
        ocr = OcrResult(width=W, height=H, lines=[OcrLine(t, Bounds(*b)) for t, *b in lines])
        return Snapshot(path, Foreground(LineWalkApp.package, "com.linecorp.LGWALK.MainActivity"), ocr)

    def test_popup_is_closed_with_its_x(self):
        for method in ("_clear_overlays", "_recover_main_screen"):
            app = make_app()
            self.assertTrue(getattr(app, method)(self.popup()))
            (x, y), _ = app.adb.tap.call_args
            self.assertLess(abs(x - X[0]) + abs(y - X[1]), 12)
            app.adb.tap.assert_called_once()

    def test_nothing_is_tapped_without_the_x_or_the_popup(self):
        for shot in (self.popup(with_x=False), self.popup(lines=HOME)):
            app = make_app()
            self.assertFalse(app._close_event_popup(shot))
            app.adb.tap.assert_not_called()

    def test_popup_that_will_not_close_is_given_up(self):
        app = make_app()
        closed = [app._close_event_popup(self.popup()) for _ in range(app.max_event_popup_closes + 1)]
        self.assertEqual(closed, [True] * app.max_event_popup_closes + [False])


class LoadingOverlayTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        clock = patch("reward_collector.apps.linewalk.time")
        fake = clock.start()
        self.addCleanup(clock.stop)
        fake.monotonic.side_effect = lambda: self.now
        fake.sleep.side_effect = self.advance

    def advance(self, seconds):
        self.now += seconds

    def test_misread_overlay_is_not_a_finished_ad(self):
        self.assertTrue(make_app()._looks_like_ad(snap(LOADING)))
        self.assertFalse(make_app()._looks_like_ad(snap(HOME)))

    def test_stuck_overlay_is_cancelled_after_the_cap(self):
        app = make_app()
        app.capture = lambda label: snap(LOADING)
        with patch.object(BaseApp, "handle_ad") as watch:
            self.assertEqual(app.handle_ad(assume_ad=True), "ad_ended")
        watch.assert_not_called()
        app.adb.tap.assert_called_once_with(609, 2465)
        self.assertGreaterEqual(self.now, app.loading_max_wait)

    def test_ad_that_loads_in_time_is_watched(self):
        app = make_app()
        app.capture = lambda label: snap(LOADING if self.now < 20 else [])
        with patch.object(BaseApp, "handle_ad", return_value="ad_closed") as watch:
            self.assertEqual(app.handle_ad(assume_ad=True), "ad_closed")
        watch.assert_called_once_with(True)
        app.adb.tap.assert_not_called()

    def test_lottery_never_cancels_it_here(self):
        app = LineLotteryApp.__new__(LineLotteryApp)
        app.capture = MagicMock()
        with patch.object(BaseApp, "handle_ad", return_value="ad_closed"):
            self.assertEqual(app.handle_ad(), "ad_closed")
        app.capture.assert_not_called()


if __name__ == "__main__":
    unittest.main()
