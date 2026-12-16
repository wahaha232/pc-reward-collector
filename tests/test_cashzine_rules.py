"""CASHZINE screen rules (S28 / S29)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from reward_collector import cashzine_rules as cz
from reward_collector.adb import Foreground
from reward_collector.ocr import OcrLine
from reward_collector.ui import Bounds

W, H = 1220, 2712
OWN = Foreground(cz.PACKAGE, "com.novelah.page.main.HomeActivity")


def snap(lines, foreground=OWN):
    return SimpleNamespace(
        ocr=SimpleNamespace(lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines], width=W, height=H),
        foreground=foreground,
    )


def at(x, y, w=120, h=50):
    return (x - w // 2, y - h // 2, x + w // 2, y + h // 2)


class Part1Test(unittest.TestCase):
    def test_bottom_bar(self):
        self.assertTrue(cz.has_bottom_bar(snap([("Home", at(150, 2600)), ("Shorts", at(450, 2600)), ("Invite", at(750, 2600))])))
        self.assertFalse(cz.has_bottom_bar(snap([("Home", at(150, 2600))])))
        self.assertFalse(cz.has_bottom_bar(snap([("Home", at(150, 1300)), ("Shorts", at(450, 2600))])))

    def test_invite_offer(self):
        lines = [("Invitation", at(300, 150)), ("Offer", at(800, 150))]
        self.assertTrue(cz.on_invite_page(snap(lines)))
        self.assertFalse(cz.on_offer_page(snap(lines)))
        self.assertTrue(cz.on_offer_page(snap(lines + [("Today's benefits", at(400, 600, 400))])))

    def test_watch_state(self):
        state, button, _ = cz.watch_state(snap([("+60", at(1100, 150))]))
        self.assertEqual(state, "ready")
        self.assertIsNotNone(button)
        self.assertEqual(cz.watch_state(snap([("59:52", at(1100, 150))])), ("cooldown", None, 3592.0))
        self.assertEqual(cz.watch_state(snap([("1:02:03", at(1100, 150))])), ("cooldown", None, 3723.0))
        self.assertEqual(cz.watch_state(snap([("+60", at(100, 150))]))[0], "unknown")

    def test_video_unavailable(self):
        msg = ("Video is not available currently", at(600, 1200, 800))
        self.assertEqual(cz.video_unavailable(snap([msg, ("Confirm", at(600, 1500))])).text, "Confirm")
        self.assertEqual(cz.video_unavailable(snap([msg])).text, "[back]")
        self.assertIsNone(cz.video_unavailable(snap([("Home", at(150, 2600))])))

    def test_check_in(self):
        self.assertEqual(cz.check_in(snap([("Receive another 20 coins tomorrow", at(600, 1200, 900))]))[0], "done")
        state, button = cz.check_in(snap([("Check-in", at(600, 1200))]))
        self.assertEqual(state, "ready")
        self.assertEqual(button.text, "Check-in")
        self.assertEqual(cz.check_in(snap([("Home", at(150, 2600))])), ("not_found", None))

    def test_awarded_amount(self):
        self.assertEqual(cz.awarded_amount(snap([("Awarded", at(600, 900)), ("+36 coins", at(600, 1000))])), 36)
        self.assertIsNone(cz.awarded_amount(snap([("+36 coins", at(600, 1000))])))

    def test_extra_ad_offer(self):
        offer = ("Watch videos + 26 coins", at(600, 1500, 600))
        self.assertIsNotNone(cz.extra_ad_offer(snap([("Awarded", at(600, 900)), offer])))
        self.assertIsNone(cz.extra_ad_offer(snap([offer])))

    def test_extra_cards(self):
        title = ("Complete reading tasks to earn extra rewards", at(600, 1000, 1000))
        cards = cz.extra_cards(snap([title, ("210/600", at(300, 1200)), ("Claim", at(1000, 1200))]))
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["kind"], "reading")
        self.assertEqual(cards[0]["saved"], 210)
        self.assertEqual(cards[0]["button"].text, "Claim")
        cards = cz.extra_cards(snap([title, ("210/600", at(300, 1200)), ("Read now", at(1000, 1200))]))
        self.assertIsNone(cards[0]["button"])

    def test_play_mini_card(self):
        ad = Foreground(cz.PACKAGE, "com.google.android.gms.ads.AdActivity")
        lines = [("Google Play", at(700, 800, 300)), ("安裝", at(1000, 900))]
        self.assertIsNotNone(cz.play_mini_card(snap(lines, ad)))
        self.assertIsNone(cz.play_mini_card(snap(lines, Foreground(cz.PACKAGE, "com.novelah.xxx.HomeActivity"))))

    def test_close_regions(self):
        regions = cz.mini_card_close_regions(Bounds(500, 700, 1200, 1000), W, H)
        self.assertEqual(len(regions), 2)
        for x1, y1, x2, y2 in regions:
            self.assertTrue(0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H)

    def test_avoided(self):
        self.assertTrue(cz.is_avoided("Download now"))
        self.assertFalse(cz.is_avoided("Check-in"))

    def test_own_page(self):
        self.assertTrue(cz.is_own_page(cz.PACKAGE, "com.novelah.page.Main"))
        self.assertFalse(cz.is_own_page(cz.PACKAGE, "com.google.android.gms.ads.AdActivity"))


if __name__ == "__main__":
    unittest.main()
