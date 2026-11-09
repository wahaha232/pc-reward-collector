import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from reward_collector.vision import _synthetic_next, _synthetic_x, find_next_arrows, find_x_close


class XCloseTest(unittest.TestCase):
    def test_finds_white_x_near_corner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "screen.png"
            image = Image.new("RGB", (400, 800), (40, 40, 40))
            draw = ImageDraw.Draw(image)
            draw.line((330, 50, 370, 90), fill=(255, 255, 255), width=8)
            draw.line((370, 50, 330, 90), fill=(255, 255, 255), width=8)
            image.save(path)
            matches = find_x_close(path, 400, 800)
            self.assertTrue(matches)
            self.assertLess(abs(matches[0].center[0] - 350), 30)
            self.assertLess(abs(matches[0].center[1] - 70), 30)

    def test_x_outside_top_corners_is_ignored(self):
        # Mid-screen / bottom X shapes are ad content; tapping them is a click-through.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "screen.png"
            image = Image.new("RGB", (400, 800), (40, 40, 40))
            draw = ImageDraw.Draw(image)
            for cx, cy in ((50, 420), (350, 720)):
                draw.line((cx - 20, cy - 20, cx + 20, cy + 20), fill=(255, 255, 255), width=8)
                draw.line((cx + 20, cy - 20, cx - 20, cy + 20), fill=(255, 255, 255), width=8)
            image.save(path)
            self.assertEqual(find_x_close(path, 400, 800), [])

    def test_finds_next_arrows_near_bottom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "screen.png"
            image = Image.new("RGB", (400, 800), (40, 40, 40))
            draw = ImageDraw.Draw(image)
            for offset in (0, 20):
                draw.line((320 + offset, 700, 340 + offset, 720), fill=(255, 255, 255), width=7)
                draw.line((340 + offset, 720, 320 + offset, 740), fill=(255, 255, 255), width=7)
            image.save(path)
            matches = find_next_arrows(path, 400, 800)
            self.assertTrue(matches)

    def test_synthetic_templates_are_cached_and_read_only(self):
        first = _synthetic_x(40, 5)
        second = _synthetic_x(40, 5)
        self.assertIs(first, second)
        self.assertFalse(first.flags.writeable)
        self.assertIs(_synthetic_next(40, 4), _synthetic_next(40, 4))

    def test_ignores_empty_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "screen.png"
            Image.new("RGB", (400, 800), (40, 40, 40)).save(path)
            self.assertEqual(find_x_close(path, 400, 800), [])


if __name__ == "__main__":
    unittest.main()
