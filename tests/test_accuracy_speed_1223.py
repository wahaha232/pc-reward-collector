"""run_20261223_152125: CASHZINE took 7 minutes for 0 rewards on the PC because of
two OCR misreadings and slow scrolling; the phone app collected the same pages."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from reward_collector import cashzine_rules as rules
from reward_collector.action_gate import GatedAdb
from reward_collector.adb import Adb, Foreground
from reward_collector.apps.cashzine import CashzineApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.ocr_corrections import zero_to_o
from reward_collector.screen import Snapshot, correct_ocr
from reward_collector.ui import Bounds

OWN = Foreground("com.sky.sea.cashzine", "com.novelah.page.home.HomeActivity")


def snap(lines):
    """Snapshot as capture() builds it: OCR text after the corrections."""
    ocr = OcrResult(1220, 2712, [OcrLine(text, Bounds(x, y, x + w, y + 40), ()) for text, x, y, w in lines])
    return Snapshot(image=Path("x.png"), foreground=OWN, ocr=correct_ocr(ocr, []), tree=None)


class MisreadingTest(unittest.TestCase):
    def test_zero_inside_words(self):
        for wrong, right in (
            ("Spin t0 win lucky draw", "Spin to win lucky draw"),
            ("T0day's Benefits", "Today's Benefits"),
            ("because 0f what", "because of what"),
        ):
            self.assertEqual(zero_to_o(wrong), right)

    def test_amounts_are_untouched(self):
        for text in ("+ 500000", "10p", "0p", "0 / 600", "20 , 000", "x100", "Lv10", "100Lv", "領取 30p"):
            self.assertEqual(zero_to_o(text), text)

    def test_lucky_draw_entry(self):
        page = snap([
            ("Adjoe: Try new app & game", 90, 873, 600), ("GO get it now", 870, 988, 230),
            ("Spin t0 win lucky draw", 90, 1220, 490), ("GO get it now", 870, 1334, 230),
            ("lnvite friends", 90, 1567, 280), ("GO get it now", 870, 1682, 230),
        ])
        self.assertEqual(rules.lucky_entry(page).center[1], 1354)

    def test_watch_button_with_misread_icon(self):
        page = snap([("Watch videos to get rewards", 320, 920, 580), ("OaWatch videos + 60 coins", 290, 1072, 650)])
        self.assertEqual(rules.watch_videos_button(page).center[1], 1092)

    def test_offer_card_text_is_not_the_button(self):
        page = snap([("Already saved 910 coins. Watch videos to claim all", 90, 1072, 900)])
        self.assertIsNone(rules.watch_videos_button(page))


class ReadingCompleteTest(unittest.TestCase):
    def _run(self, *extra):
        app = CashzineApp.__new__(CashzineApp)
        app.adb, app.logger, app._state = MagicMock(), MagicMock(), MagicMock()
        app.width, app.height = 1220, 2712
        app._state.reading_today.return_value = 0
        app._state.done_today.return_value = False
        app._cz_open_offer = lambda label: object()
        app._cz_tap = MagicMock(return_value=False)
        page = snap([
            ("Earned by Reading", 90, 568, 400), *extra,
            ("Earn extra rewards by reading", 90, 1284, 600), ("Read now", 893, 1594, 177),
        ])
        app.capture = lambda label: page
        app._step_reading()
        return app

    def test_done_for_today_is_not_opened(self):
        app = self._run(("T0day's tasks are complete. Come and continue", 90, 786, 900))
        app._cz_tap.assert_not_called()
        app._state.mark_done.assert_called_once_with("reading")

    def test_unfinished_reading_is_opened(self):
        app = self._run()
        self.assertEqual(app._cz_tap.call_args.args[1], "cz_read_now")
        app._state.mark_done.assert_not_called()


class ScrollTest(unittest.TestCase):
    def _find(self, screens):
        app = CashzineApp.__new__(CashzineApp)
        app.adb, app.logger = MagicMock(), MagicMock()
        app.width, app.height = 1220, 2712
        app._cz_pause = lambda *_: None
        shots = iter(screens)
        app.capture = MagicMock(side_effect=lambda label: next(shots))
        found = app._cz_scroll_find("x", 8, rules.lucky_entry)
        return found, app.capture.call_count

    def test_stops_at_the_bottom(self):
        pages = [snap([("15 : 2%d" % i, 50, 40, 90), ("same", 90, 900, 90)]) for i in range(9)]
        self.assertEqual(self._find(pages), (None, 3))

    def test_one_dropped_swipe_does_not_stop(self):
        def page(text):
            return snap([(text, 90, 900, 90)])
        entry = snap([("Spin t0 win lucky draw", 90, 1220, 490), ("GO get it now", 870, 1334, 230)])
        found, count = self._find([page("a"), page("a"), page("b"), entry])
        self.assertIsNotNone(found)
        self.assertEqual(count, 4)

    def test_repeat_swipe_is_one_gated_adb_call(self):
        adb = Adb.__new__(Adb)
        adb.shell = MagicMock()
        for package, calls in (("com.sky.sea.cashzine", 1), ("jp.naver.line.android", 0)):
            adb.shell.reset_mock()
            adb.foreground = lambda package=package: Foreground(package, "")
            gate = GatedAdb(adb, "com.sky.sea.cashzine", SimpleNamespace(event=MagicMock()), "cashzine", lambda _p: False)
            self.assertEqual(gate.swipe_repeat(850, 800, 850, 2100, 300, 3), bool(calls))
            self.assertEqual(adb.shell.call_count, calls)
            if calls:
                self.assertEqual(adb.shell.call_args.args[0].count("input swipe 850 800 850 2100 300"), 3)


if __name__ == "__main__":
    unittest.main()
