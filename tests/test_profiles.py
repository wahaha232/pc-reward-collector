import unittest

from reward_collector.apps import all_apps, resolve_apps
from reward_collector.ocr import parse_ocr_json
from reward_collector.ui import Bounds

import json


def make_result(lines):
    return parse_ocr_json(
        json.dumps(
            {
                "engine": "test",
                "width": 1220,
                "height": 2712,
                "lines": [
                    {
                        "text": text,
                        "x": x,
                        "y": y,
                        "w": 200,
                        "h": 40,
                        "words": [{"text": text, "x": x, "y": y, "w": 200, "h": 40}],
                    }
                    for text, x, y in lines
                ],
            },
            ensure_ascii=False,
        )
    )


class ProfilesTest(unittest.TestCase):
    def test_apps_have_packages(self):
        self.assertEqual(
            {app.key: app.package for app in all_apps()},
            {
                "cashzine": "com.sky.sea.cashzine",
                "hahago": "com.gimmatek.hahago.aha",
                "bitwalk": "jp.paddleinc.walk",
                "ahealth": "com.tracerofficial",
                "walkearn": "com.walkearn.stepscash",
                "linewalk": "com.linecorp.LGWKTW",
                "linelottery": "com.linecorp.LGWKTW",
            },
        )

    def test_resolve_aliases(self):
        self.assertEqual([app.key for app in resolve_apps("hahago,walk-earn")], ["hahago", "walkearn"])
        self.assertEqual([app.key for app in resolve_apps("line")], ["linewalk"])
        self.assertEqual(len(resolve_apps("all")), 6)  # S30 added CASHZINE
        self.assertEqual([app.key for app in resolve_apps("cz")], ["cashzine"])
        self.assertNotIn("linelottery", [app.key for app in resolve_apps("all")])
        self.assertEqual([app.key for app in resolve_apps("抽抽樂")], ["linelottery"])
        with self.assertRaises(ValueError):
            resolve_apps("unknown")

    def test_hahago_claim_button(self):
        app = next(app for app in all_apps() if app.key == "hahago")
        result = make_result(
            [
                ("領 取", 980, 180),
                ("HAHAGO Premium 一鍵領取當日哈幣獎勵", 50, 2000),
                ("> 去除廣告 (不影響挖礦獎勵)", 50, 2200),
            ]
        )
        matches = result.matches(app.reward_terms, avoid=app.avoid_terms, exact_terms=app.exact_terms)
        self.assertEqual([match.text for match in matches], ["領 取"])

    def test_bitwalk_ad_button_does_not_match_bonus_button(self):
        app = next(app for app in all_apps() if app.key == "bitwalk")
        result = make_result(
            [
                ("收 看 廣 告 影 片 , 獲 得 5 倍 的 BTC", 100, 1600),
                ("獲 得 多 量 BTCp", 100, 1800),
            ]
        )
        matches = result.matches(app.reward_terms, avoid=app.avoid_terms, exact_terms=app.exact_terms)
        self.assertEqual([match.text for match in matches], ["收 看 廣 告 影 片 , 獲 得 5 倍 的 BTC"])

    def test_walkearn_go_is_exact(self):
        app = next(app for app in all_apps() if app.key == "walkearn")
        result = make_result([("GO", 1000, 200), ("Your Goal", 900, 400), ("Claim", 600, 1500)])
        matches = result.matches(app.reward_terms, avoid=app.avoid_terms, exact_terms=app.exact_terms)
        texts = [match.text for match in matches]
        self.assertIn("GO", texts)
        self.assertIn("Claim", texts)
        self.assertNotIn("Your Goal", texts)

    def test_bitwalk_status_sentences_are_skipped(self):
        from pathlib import Path
        from types import SimpleNamespace

        from reward_collector.adb import Foreground
        from reward_collector.apps.base import BaseApp
        from reward_collector.screen import Snapshot

        app_cls = next(app for app in all_apps() if app.key == "bitwalk")
        # The first is a real button, the other two are status sentences.
        result = make_result(
            [
                ("領 取", 300, 350),
                ("今 天 還 可 以 領 取 4 次 。", 450, 820),
                ("距 離 下 次 領 取 還 有 46 分 鐘 。", 450, 1500),
            ]
        )
        snapshot = Snapshot(Path("screen.png"), Foreground(app_cls.package, "MainActivity"), result, None)

        class FakeLog:
            def event(self, *args, **kwargs):
                pass

        app = SimpleNamespace(
            reward_terms=app_cls.reward_terms,
            avoid_terms=app_cls.avoid_terms,
            exact_terms=app_cls.exact_terms,
            unavailable_pairs=app_cls.unavailable_pairs,
            status_terms=app_cls.status_terms,
            max_repeat_per_target=2,
            _attempt_key=BaseApp._attempt_key,
            _valid_tap_bounds=lambda bounds, **kwargs: True,
            _dims=lambda snapshot: (1220, 2712),
            _term_priority=lambda candidate: 0,
            use_nodes=False,
            width=1220,
            height=2712,
            key=app_cls.key,
            logger=FakeLog(),
        )
        target = BaseApp._pick_reward(app, snapshot, {})
        self.assertIsNotNone(target)
        self.assertEqual(target.text, "領 取")

    def test_bitwalk_history_terms_cover_ocr_variants(self):
        app = next(app for app in all_apps() if app.key == "bitwalk")
        for term in ("步驟歷史紀錄", "步驟歷史記錄"):
            self.assertIn(term, app.avoid_terms)
            self.assertIn(term, app.chrome_terms)

    def test_bitwalk_lottery_actions_are_removed(self):
        app_cls = next(app for app in all_apps() if app.key == "bitwalk")
        for term in ("抽獎", "幸運轉盤", "轉盤", "SPIN"):
            self.assertNotIn(term, app_cls.reward_terms)
            self.assertNotIn(term, app_cls.exact_terms)

    def test_repeat_limit_per_target(self):
        from pathlib import Path
        from types import SimpleNamespace

        from reward_collector.adb import Foreground
        from reward_collector.apps.base import BaseApp
        from reward_collector.screen import Snapshot

        app_cls = next(app for app in all_apps() if app.key == "bitwalk")
        result = make_result([("領 取", 300, 350)])
        snapshot = Snapshot(Path("screen.png"), Foreground(app_cls.package, "MainActivity"), result, None)

        class FakeLog:
            def event(self, *args, **kwargs):
                pass

        app = SimpleNamespace(
            reward_terms=app_cls.reward_terms,
            avoid_terms=app_cls.avoid_terms,
            exact_terms=app_cls.exact_terms,
            unavailable_pairs=app_cls.unavailable_pairs,
            status_terms=app_cls.status_terms,
            max_repeat_per_target=2,
            _attempt_key=BaseApp._attempt_key,
            _valid_tap_bounds=lambda bounds, **kwargs: True,
            _dims=lambda snapshot: (1220, 2712),
            _term_priority=lambda candidate: 0,
            use_nodes=False,
            width=1220,
            height=2712,
            key=app_cls.key,
            logger=FakeLog(),
        )
        target = BaseApp._pick_reward(app, snapshot, {})
        self.assertIsNotNone(target)
        key = BaseApp._attempt_key(target)
        self.assertIsNotNone(BaseApp._pick_reward(app, snapshot, {key: 1}))
        self.assertIsNone(BaseApp._pick_reward(app, snapshot, {key: 2}))

    def test_ahealth_claim(self):
        app = next(app for app in all_apps() if app.key == "ahealth")
        result = make_result([("0 領 取", 380, 1100)])
        matches = result.matches(app.reward_terms, avoid=app.avoid_terms, exact_terms=app.exact_terms)
        self.assertEqual(matches[0].text, "0 領 取")
        self.assertEqual(matches[0].bounds, Bounds(380, 1100, 580, 1140))

    def test_ahealth_game_description_is_not_a_reward(self):
        app = next(app for app in all_apps() if app.key == "ahealth")
        result = make_result([("遊戲很簡單, 廣告也不長, 所以我會", 100, 1900)])
        matches = result.matches(app.reward_terms, avoid=app.avoid_terms, exact_terms=app.exact_terms)
        self.assertEqual(matches, [])


if __name__ == "__main__":
    unittest.main()
