"""Corner templates copied from the phone guard 1.2.64 (assets/templates).

Each glyph is pasted on a plain grey 1220x2712 screen; find_corner_buttons must
report it with the right kind. Thin Mintegral glyphs sit level with the status
bar, so they are searched from y = 0 in the top-right box.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from reward_collector.vision import (
    CORNER_FROM_SCREEN_TOP,
    CORNER_TEMPLATES,
    TEMPLATE_DIR,
    find_corner_buttons,
)

W, H = 1220, 2712


class CornerTemplateTest(unittest.TestCase):
    def _screen_with(self, name: str, x: int, y: int) -> Path:
        screen = Image.new("L", (W, H), 128)
        glyph = Image.open(TEMPLATE_DIR / name).convert("L")
        screen.paste(glyph, (x, y))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "screen.png"
        screen.save(path)
        return path

    def test_all_template_files_exist(self):
        for names in CORNER_TEMPLATES.values():
            for name in names:
                self.assertTrue((TEMPLATE_DIR / name).exists(), name)

    def test_each_template_is_found_top_right(self):
        for kind, names in CORNER_TEMPLATES.items():
            for name in names:
                with self.subTest(name=name):
                    buttons = find_corner_buttons(self._screen_with(name, 1050, 300))
                    self.assertTrue(buttons, name)
                    self.assertEqual(buttons[0].kind, kind)

    def test_thin_glyph_level_with_status_bar_is_found(self):
        self.assertIn("thin_close.png", CORNER_FROM_SCREEN_TOP)
        buttons = find_corner_buttons(self._screen_with("thin_close.png", 1100, 30))
        self.assertTrue(buttons)
        self.assertEqual(buttons[0].kind, "close")
        self.assertLess(buttons[0].center[1], 95)


if __name__ == "__main__":
    unittest.main()
