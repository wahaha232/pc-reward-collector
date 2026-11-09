import json
import unittest

from reward_collector.ocr import parse_ocr_json
from reward_collector.ui import Bounds


def payload() -> str:
    return json.dumps(
        {
            "engine": "zh-Hant-TW",
            "width": 1220,
            "height": 2712,
            "lines": [
                {
                    "text": "收 看 廣 告 影 片 , 獲 得 5 倍 的 BTC",
                    "x": 100,
                    "y": 1000,
                    "w": 600,
                    "h": 80,
                    "words": [
                        {"text": "收", "x": 100, "y": 1000, "w": 30, "h": 40},
                        {"text": "看", "x": 140, "y": 1000, "w": 30, "h": 40},
                        {"text": "廣", "x": 180, "y": 1000, "w": 30, "h": 40},
                        {"text": "告", "x": 220, "y": 1000, "w": 30, "h": 40},
                    ],
                },
                {
                    "text": "GO",
                    "x": 1000,
                    "y": 200,
                    "w": 80,
                    "h": 60,
                    "words": [{"text": "GO", "x": 1000, "y": 200, "w": 80, "h": 60}],
                },
                {
                    "text": "Your Goal",
                    "x": 900,
                    "y": 400,
                    "w": 200,
                    "h": 60,
                    "words": [{"text": "Your", "x": 900, "y": 400, "w": 80, "h": 60}, {"text": "Goal", "x": 990, "y": 400, "w": 80, "h": 60}],
                },
            ],
        },
        ensure_ascii=False,
    )


class OcrTest(unittest.TestCase):
    def test_parse_result(self):
        result = parse_ocr_json(payload())
        self.assertEqual(result.engine, "zh-Hant-TW")
        self.assertEqual(len(result.lines), 3)
        self.assertEqual(result.lines[0].bounds, Bounds(100, 1000, 700, 1080))

    def test_find_returns_word_bounds_when_keyword_is_a_word(self):
        result = parse_ocr_json(payload())
        match = result.find(["GO"], exact_terms=["GO"])
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.center, (1040, 230))

    def test_exact_term_does_not_match_longer_text(self):
        result = parse_ocr_json(payload())
        matches = result.matches(["GO"], exact_terms=["GO"])
        self.assertEqual([match.text for match in matches], ["GO"])

    def test_chinese_keyword_matches_line(self):
        result = parse_ocr_json(payload())
        match = result.find(["收看廣告影片"])
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.text, "收 看 廣 告 影 片 , 獲 得 5 倍 的 BTC")


if __name__ == "__main__":
    unittest.main()
