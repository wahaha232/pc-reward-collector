"""BitWalk 1.0.182 (2026-12-15) home page: the ad button became
「250步兌換BTCp【廣告5倍】」 and the bare 兌換 avoid term vetoed it, so
run_20261217_105726 found nothing with 50 stamps waiting. Screens are the real
captures from that run; phone guard 1.2.89 has the same fix (BitWalk1182Test)."""
from __future__ import annotations

import unittest
from pathlib import Path

from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.ui import Bounds, normalize_loose
from tests.test_p1_fixes import H, W, fixture_snapshot, make_app, snap


def label(target):
    return normalize_loose(target.text) if target else None


class BitWalk1182Test(unittest.TestCase):
    def test_real_home_picks_the_ad_button(self):
        target = make_app(BitWalkApp)._pick_reward(fixture_snapshot("app_bitwalk_1182_home", BitWalkApp), {})
        self.assertIsNotNone(target)
        self.assertIn(normalize_loose("兌換BTCp"), label(target))

    def test_real_earn_tab_has_nothing_to_tap(self):
        target = make_app(BitWalkApp)._pick_reward(fixture_snapshot("app_bitwalk_1182_earn", BitWalkApp), {})
        self.assertIsNone(target, target and target.text)

    def test_stamp_line_and_click_cards_are_not_rewards(self):
        lines = [
            ("點 擊 !", 237, 1184, 324, 1214),
            ("可 兌 換 BTCp 的 印 章 : 50 個 即 將 失 效", 315, 1478, 904, 1518),
            ("獲 得 多 量 BTCp", 417, 1660, 725, 1712),
        ]
        self.assertIsNone(make_app(BitWalkApp)._pick_reward(snap(lines), {}))

    def test_used_stamp_get_is_skipped_on_the_new_page(self):
        lines = [
            ("GET", 240, 1080, 330, 1130),
            ("可 兌 換 BTCp 的 印 章 : 49 個 即 將 失 效", 315, 1478, 904, 1518),
        ]
        self.assertIsNone(make_app(BitWalkApp)._pick_reward(snap(lines), {}))

    def test_ocr_bracket_misread_is_still_tapped(self):
        lines = [("250 步 兌 換 BTCp [ 廣 告 5 倍 ]", 344, 1355, 854, 1398)]
        self.assertIsNotNone(make_app(BitWalkApp)._pick_reward(snap(lines), {}))

    def test_the_button_expects_an_ad(self):
        text = normalize_loose("250步兌換BTCp【廣告5倍】")
        self.assertTrue(any(normalize_loose(w) in text for w in BitWalkApp.ad_button_words))


if __name__ == "__main__":
    unittest.main()
