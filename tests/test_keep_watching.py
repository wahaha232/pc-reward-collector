"""继续观看 prompt: an ad X tapped too early asks to close and lose the reward."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from reward_collector.ad_rules import find_keep_watching
from tests.test_p0_fixes import BITWALK_TABS, FakeAdb, make_bitwalk, snap

MBRIDGE = "com.mbridge.msdk.reward.player.MBRewardVideoActivity"
PROMPT_CN = [
    ("确认关闭？", 400, 1100, 820, 1160),
    ("关闭后将不会获得任何奖励", 300, 1200, 920, 1250),
    ("确认关闭", 250, 1400, 550, 1460),
    ("继续观看", 670, 1400, 970, 1460),
]


class FindKeepWatchingTest(unittest.TestCase):
    def test_simplified_prompt(self):
        target = find_keep_watching(snap(PROMPT_CN, activity=MBRIDGE))
        self.assertIsNotNone(target)
        self.assertEqual(target.center, (820, 1430))

    def test_traditional_prompt(self):
        lines = [("確認關閉？", 400, 1100, 820, 1160), ("繼 續 觀 看", 670, 1400, 970, 1460)]
        self.assertIsNotNone(find_keep_watching(snap(lines, activity=MBRIDGE)))

    def test_pangle_idle_dialog_asks_for_a_new_ad(self):
        lines = [  # as Windows OCR read it, 2026-12-29
            ("換 個 新 廣 告", 468, 1272, 753, 1350),
            ("您 在 這 裡 停 留 有 一 會 兒 啦 , 要 看 看", 237, 1383, 984, 1450),
            ("新 推 薦 嗎 ?", 480, 1450, 740, 1518),
            ("保 持 當 前", 516, 1611, 705, 1674),
            ("看 看 新 的", 516, 1761, 705, 1824),
        ]
        self.assertEqual(find_keep_watching(snap(lines, activity=MBRIDGE)).center, (610, 1792))
        self.assertIsNone(find_keep_watching(snap(lines[-1:], activity=MBRIDGE)))

    def test_button_without_prompt_is_ignored(self):
        lines = [("繼續觀看", 670, 1400, 970, 1460)]
        self.assertIsNone(find_keep_watching(snap(lines, activity=MBRIDGE)))

    def test_prompt_without_keep_button(self):
        lines = [("确认关闭？", 400, 1100, 820, 1160), ("确认关闭", 250, 1400, 550, 1460)]
        self.assertIsNone(find_keep_watching(snap(lines, activity=MBRIDGE)))


class HandleAdKeepWatchingTest(unittest.TestCase):
    def test_keep_watching_is_tapped_first(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        frames = [snap(PROMPT_CN, activity=MBRIDGE), snap(BITWALK_TABS)]
        app.capture = lambda label: frames.pop(0) if len(frames) > 1 else frames[0]
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        self.assertTrue(app.adb.taps)
        self.assertEqual(app.adb.taps[0], (820, 1430))


if __name__ == "__main__":
    unittest.main()
