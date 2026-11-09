import unittest

from reward_collector.ad_actions import is_next_ad_label
from reward_collector.close_detection import close_token, is_store_cta, score_close
from reward_collector.redirect import classify_destination, should_block_redirect
from reward_collector.ui import Bounds

SCREEN = (1220, 2712)
CORNER = Bounds(1080, 120, 1160, 200)


class CloseDetectionTest(unittest.TestCase):
    def test_exact_x_symbol_scores_as_close(self):
        result = score_close("x", bounds=CORNER, screen_width=SCREEN[0], screen_height=SCREEN[1])
        self.assertTrue(result.matched)
        self.assertGreaterEqual(result.score, 45)

    def test_unicode_symbol_scores_as_close(self):
        result = score_close("×", bounds=CORNER, screen_width=SCREEN[0], screen_height=SCREEN[1])
        self.assertTrue(result.matched)

    def test_localized_close_keywords(self):
        for label in ("關閉", "跳過", "Close", "Skip Ad"):
            result = score_close(label, bounds=CORNER, screen_width=SCREEN[0], screen_height=SCREEN[1])
            self.assertTrue(result.matched, label)

    def test_store_cta_is_rejected_even_in_corner(self):
        for label in ("立即下載", "安裝", "Google Play", "Learn more", "領取"):
            result = score_close(label, bounds=CORNER, screen_width=SCREEN[0], screen_height=SCREEN[1])
            self.assertFalse(result.matched, label)

    def test_full_screen_close_is_rejected(self):
        result = score_close(
            "Close",
            class_name="android.widget.Button",
            bounds=Bounds(0, 0, 1220, 2712),
            screen_width=1220,
            screen_height=2712,
        )
        self.assertFalse(result.matched)

    def test_view_id_hint(self):
        result = score_close(
            "",
            view_id="com.example.ad:id/iv_close",
            bounds=Bounds(20, 20, 90, 90),
            screen_width=SCREEN[0],
            screen_height=SCREEN[1],
        )
        self.assertTrue(result.matched)

    def test_ad_close_token_is_exact(self):
        self.assertTrue(close_token("[close]"))
        self.assertFalse(close_token("[close] (3s)"))
        self.assertFalse(close_token("Tap [close] to dismiss"))

    def test_store_cta_helper(self):
        self.assertTrue(is_store_cta("立即下載"))
        self.assertTrue(is_store_cta("", desc="Open in app"))
        self.assertFalse(is_store_cta("關閉"))


class NextAdTest(unittest.TestCase):
    def test_next_ad_labels(self):
        for label in (
            "NEXT AD ->",
            "Next Ad",
            "NEXT",
            "[>>]",
            "[ >> ]",
            "［>>］",
            "[->]",
            "[→]",
            "下一則廣告",
            "[看下一個]",
            "看下一則",
            "Watch next",
        ):
            self.assertTrue(is_next_ad_label(label), label)

    def test_next_is_not_confused_with_other_text(self):
        for label in (
            "next page",
            "Next stop",
            "立即下載",
            "關閉",
            "下一頁",
            "[Google Play>>]",
            "Google Play",
            "GooglePlay>>",
        ):
            self.assertFalse(is_next_ad_label(label), label)


class RedirectTest(unittest.TestCase):
    def test_browser_and_store_are_blocked(self):
        self.assertTrue(should_block_redirect("com.android.chrome", "com.gimmatek.hahago.aha"))
        self.assertTrue(should_block_redirect("com.android.vending", "com.gimmatek.hahago.aha"))
        self.assertEqual(classify_destination("com.android.chrome", "com.gimmatek.hahago.aha"), "BROWSER")
        self.assertEqual(classify_destination("com.android.vending", "com.gimmatek.hahago.aha"), "STORE")

    def test_system_surface_is_not_a_redirect(self):
        self.assertFalse(should_block_redirect("com.android.systemui", "com.gimmatek.hahago.aha"))
        self.assertFalse(should_block_redirect("com.android.permissioncontroller", "com.gimmatek.hahago.aha"))

    def test_same_package_is_not_a_redirect(self):
        self.assertFalse(should_block_redirect("com.gimmatek.hahago.aha", "com.gimmatek.hahago.aha"))


if __name__ == "__main__":
    unittest.main()
