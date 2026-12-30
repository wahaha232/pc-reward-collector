"""Grey done buttons and no-reward repeats (S25)."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image, ImageDraw

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp, CollectResult
from reward_collector.grey_buttons import NoRewardTracker, grey_verdict
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds

BUTTON = Bounds(100, 50, 300, 150)


def button_image(color):
    image = Image.new("RGB", (400, 200), (255, 255, 255))
    ImageDraw.Draw(image).rectangle([BUTTON.x1, BUTTON.y1, BUTTON.x2, BUTTON.y2], fill=color)
    return image


class StartupImportTest(unittest.TestCase):
    def test_window_opens_without_numpy(self):
        code = "import sys, reward_collector.gui; sys.exit('numpy' in sys.modules)"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], check=False).returncode, 0)


class GreyVerdictTest(unittest.TestCase):
    def test_grey_button(self):
        self.assertTrue(grey_verdict(button_image((180, 180, 180)), BUTTON).is_grey)

    def test_orange_button(self):
        self.assertFalse(grey_verdict(button_image((255, 140, 0)), BUTTON).is_grey)

    def test_grey_with_black_text(self):
        image = button_image((180, 180, 180))
        text = Bounds(150, 80, 250, 120)
        ImageDraw.Draw(image).rectangle([text.x1, text.y1, text.x2, text.y2], fill=(0, 0, 0))
        self.assertTrue(grey_verdict(image, BUTTON, [text]).is_grey)

    def test_white_only(self):
        verdict = grey_verdict(Image.new("RGB", (400, 200), (255, 255, 255)), BUTTON)
        self.assertEqual(verdict.samples, 0)
        self.assertFalse(verdict.is_grey)

    def test_outside(self):
        self.assertIsNone(grey_verdict(button_image((180, 180, 180)), Bounds(500, 300, 600, 400)))


class TrackerTest(unittest.TestCase):
    def test_tracker(self):
        tracker = NoRewardTracker()
        tracker.record("任務", "簽到", (500, 800))
        self.assertTrue(tracker.is_skipped("任務", "簽到", (520, 830)))
        self.assertFalse(tracker.is_skipped("任務", "簽到", (560, 800)))
        self.assertFalse(tracker.is_skipped("首頁", "簽到", (500, 800)))
        self.assertFalse(tracker.is_skipped("任務", "領取", (500, 800)))
        tracker.record("任務", "", (1, 1))
        self.assertFalse(tracker.is_skipped("任務", "", (1, 1)))


TARGET = "com.example.hahago"


class DeadApp(BaseApp):
    key = "dead"
    name = "測試"
    package = TARGET
    chrome_terms = ()
    reward_terms = ("簽到", "領取")
    skip_no_reward_repeat = True


def snap(lines):
    ocr = OcrResult(width=1220, height=2712, lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines])
    return Snapshot(image=Path("missing.png"), foreground=Foreground(TARGET, "Main"), ocr=ocr, tree=None)


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class IntegrationTest(unittest.TestCase):
    def test_no_change_button_not_tapped_again(self):
        screen = snap([("簽到", (400, 1000, 600, 1080)), ("領取", (400, 1400, 600, 1480))])
        app = DeadApp.__new__(DeadApp)
        app.width, app.height = 1220, 2712
        app.logger = SimpleNamespace(event=lambda name, **kw: None, console=lambda text: None)
        app.control = SimpleNamespace(set_status=lambda text: None, checkpoint=lambda: None)
        taps = []
        app.adb = SimpleNamespace(tap=lambda x, y: taps.append((x, y)) or True, foreground=lambda: Foreground(TARGET, "Main"))
        app.capture = lambda label: screen
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app._recover_main_screen = lambda snapshot: False
        app._last_ad_frame_at = 0.0

        def after_reward(before, label, expect_ad=False):
            app._last_after = None
            return "no_change"

        app.after_reward = after_reward
        result = CollectResult(app="dead", package=TARGET)
        app._collect_tabs(result, dry_run=False, max_rewards=4)
        self.assertEqual(taps, [(500, 1040), (500, 1440)])


if __name__ == "__main__":
    unittest.main()
