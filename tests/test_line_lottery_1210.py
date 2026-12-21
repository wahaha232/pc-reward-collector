"""LINE 散步趣 1.21.0 抽抽樂 (phone 1.2.85-1.2.88, f058df3 / aebd056 / 19a413f / 8e2e44a).

The sheet opens slowly behind 「載入中…」 and an entry ad; the title may carry
extra glyphs or be misread; the home page is never an entry ad; a lost entry
tap is repeated; the sheet's prize boxes (printed 抽抽樂) are not the entry.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from reward_collector.adb import Foreground
from reward_collector.apps.linewalk import LineLotteryApp, LineWalkApp
from reward_collector.screen import Snapshot
from tests.test_linewalk import NAV, TABS, centered, make_app, snap

HOME = TABS + NAV + [centered("抽 抽 樂", 900, 1500, 160)]
SHEET = [
    centered("抽 抽 樂 >", 600, 300, 200),
    centered("BIG 抽 抽 樂", 300, 1400, 240),
    centered("▶ 50 張 抽 1 次", 300, 1700, 260),
    centered("5 張 抽 1 次", 900, 1700, 220),
    centered("▶ 免 費 抽 1 次", 600, 2000, 260),
]
MISREAD = [
    centered("抽 抽 栗", 600, 300, 200),  # title misread
    centered("▶ 50 張 抽 1 次", 300, 1700, 260),
    centered("▶ 免 費 抽 1 次", 600, 2000, 260),
]


class SheetRuleTest(unittest.TestCase):
    def test_title_with_extra_glyph(self):
        buttons = make_app()._lottery_buttons(snap(SHEET))
        self.assertEqual(set(buttons), {"big", "normal", "free"})

    def test_misread_title_two_marker_kinds(self):
        self.assertIsNotNone(make_app()._lottery_buttons(snap(MISREAD)))

    def test_misread_title_one_marker_kind_is_not_enough(self):
        self.assertIsNone(make_app()._lottery_buttons(snap([MISREAD[0], MISREAD[1]])))

    def test_home_is_not_the_sheet_and_sheet_is_not_the_entry(self):
        app = make_app()
        self.assertIsNone(app._lottery_buttons(snap(HOME)))
        self.assertIsNotNone(app._lottery_entry(snap(HOME)))
        boxes = SHEET[1:] + [centered("抽 抽 樂", 300, 1300, 160)]
        self.assertIsNone(app._lottery_entry(snap(boxes)))

    def test_entry_label_missed_by_ocr_uses_bingo_candy_row(self):
        # run_20261221_173700 步數 page: 賓果 (199,1221) and 糖果 (746,1221) read,
        # 抽抽樂 (≈473) missing.
        app = make_app()
        page = TABS + NAV + [centered("賓 果", 199, 1221, 53), centered("糖 果", 746, 1221, 53)]
        entry = app._lottery_entry(snap(page))
        self.assertIsNotNone(entry)
        self.assertEqual(entry.center, (472, 1221))
        self.assertIsNone(app._lottery_entry(snap(TABS + NAV + [centered("賓 果", 199, 1221, 53)])))
        self.assertIsNone(app._lottery_entry(snap(SHEET + [centered("賓 果", 199, 1221, 53),
                                                           centered("糖 果", 746, 1221, 53)])))


def ad_snap(lines):
    from reward_collector.ocr import OcrLine, OcrResult
    from reward_collector.ui import Bounds
    from pathlib import Path

    ocr = OcrResult(width=1220, height=2712, lines=[OcrLine(t, Bounds(*b)) for t, *b in lines])
    return Snapshot(Path("missing.png"), Foreground("com.facebook.katana", "com.facebook.ads.AudienceNetworkActivity"), ocr)


@patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None)
class OpenLotteryTest(unittest.TestCase):
    def run_open(self, frames, clock_step=2.0, **attrs):
        app = make_app()
        for key, value in attrs.items():
            setattr(app, key, value)
        queue = list(frames)
        app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
        ads = []
        app.handle_ad = lambda assume_ad=False: ads.append(1) or "ad_ended"
        clock = [100.0]

        def monotonic():
            clock[0] += clock_step
            return clock[0]

        with patch("reward_collector.apps.linewalk.time.monotonic", monotonic):
            sheet = app._open_lottery()
        events = [c.args[0] for c in app.logger.event.call_args_list]
        return app, sheet, ads, events

    def test_waits_through_loading_and_entry_ad(self):
        loading = snap(TABS + [centered("載 入 中 …", 600, 1300, 200), centered("取 消", 600, 1500, 90)])
        ad = ad_snap([centered("Sponsored", 300, 200, 200)])
        app, sheet, ads, events = self.run_open([snap(HOME), loading, loading, ad, snap(SHEET)])
        self.assertIsNotNone(sheet)
        self.assertEqual(len(ads), 1)
        self.assertIn("lottery_entry_ad", events)
        self.assertIn("lottery_open_late", events)
        # 載入中 is never cancelled.
        self.assertNotIn((600, 1500), [c.args for c in app.adb.tap.call_args_list])

    def test_lost_tap_is_repeated_and_home_is_not_an_ad(self):
        app, sheet, ads, events = self.run_open([snap(HOME)] * 4 + [snap(SHEET)], clock_step=4.0)
        self.assertIsNotNone(sheet)
        self.assertEqual(ads, [])
        self.assertIn("lottery_open_retap", events)
        self.assertLessEqual(events.count("lottery_open_retap"), 2)

    def test_gives_up_after_60_seconds_and_logs_the_screen(self):
        other = snap(TABS + [centered("說 明", 600, 1300)])
        app, sheet, ads, events = self.run_open([snap(HOME), other], clock_step=5.0)
        self.assertIsNone(sheet)
        self.assertIn("lottery_open_failed_screen", events)


class ProfileTest(unittest.TestCase):
    def test_lottery_profile_has_no_info_dialog(self):
        self.assertEqual(LineLotteryApp.info_dialog_terms, ())
        self.assertEqual(LineWalkApp.info_dialog_terms, ("無法載入廣告", "請稍後再試"))


if __name__ == "__main__":
    unittest.main()
