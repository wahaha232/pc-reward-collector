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


class Part2Test(unittest.TestCase):
    def test_lucky_session(self):
        for hour in (5, 14, 23):
            self.assertTrue(cz.lucky_session_open(hour))
        for hour in (4, 15, 19):
            self.assertFalse(cz.lucky_session_open(hour))

    def test_lucky_entry(self):
        title = ("Spin to win Lucky Draw", at(500, 1000, 600))
        self.assertEqual(cz.lucky_entry(snap([title, ("Go get it now", at(600, 1200, 300))])).text, "Go get it now")
        self.assertIsNone(cz.lucky_entry(snap([title])))

    def test_remaining_chances(self):
        self.assertEqual(cz.remaining_chances(snap([("Remaining Chances: 10", at(600, 900, 600))])), 10)
        self.assertIsNone(cz.remaining_chances(snap([("Remaining Chances for Doubling: 0", at(600, 900, 600))])))
        self.assertEqual(cz.remaining_chances(snap([("Remaining Chances", (200, 880, 600, 920)), ("7", (620, 880, 660, 920))])), 7)

    def test_go_button(self):
        self.assertEqual(cz.go_button(snap([("GO", at(610, 1640))])).source, "go")
        fallback = cz.go_button_fallback(snap([("Remaining Chances: 3", at(600, 900, 600))]))
        self.assertEqual(fallback.center[0], W // 2)
        self.assertIsNone(cz.go_button_fallback(snap([("Home", at(150, 2600))])))

    def test_draw_result(self):
        empty = cz.draw_result(snap([("the gift package is empty", at(600, 1200, 700)), ("Try Again", at(600, 1500))]))
        self.assertEqual((empty[0], empty[1], empty[3].text), (True, False, "Try Again"))
        won = cz.draw_result(snap([("Congratulations", at(600, 1100)), ("+25 coins", at(600, 1200)), ("Collect", at(600, 1500))]))
        self.assertTrue(won[1])
        self.assertEqual(won[3].text, "Collect")
        self.assertEqual(cz.draw_result(snap([("Awarded", at(600, 1100)), ("+25 coins", at(600, 1200))])), (True, True, "+25 coins", None))
        self.assertIsNone(cz.draw_result(snap([("Home", at(150, 2600))])))

    def test_book_covers_order(self):
        lines = [
            ("Editor's Choice", at(200, 800, 300)),
            ("Left Book", at(200, 1300, 300)),
            ("Middle Book", at(610, 1300, 300)),
            ("Right Book", at(1000, 1300, 300)),
        ]
        self.assertEqual([t.text for t in cz.book_cover_candidates(snap(lines))], ["Middle Book", "Right Book", "Left Book"])

    def test_reader(self):
        self.assertIsNotNone(cz.reader_claim(snap([("Claim", at(1100, 100))])))
        self.assertIsNone(cz.reader_claim(snap([("Claim", at(100, 2500))])))
        self.assertEqual(cz.reader_coins(snap([("640", at(1000, 120))])), 640)
        self.assertEqual(cz.reader_plus(snap([("+12", at(1000, 300))])), 12)

    def test_shorts_candidates(self):
        lines = [("Continue", at(600, 600)), ("Hot drama recommendations", at(400, 900, 600)), ("Drama A", at(610, 1400, 300))]
        self.assertEqual(cz.shorts_play_candidates(snap(lines))[0].text, "Continue")

    def test_panel_all_claimed(self):
        base = [("Earn coins daily", at(600, 400, 500))] + [(f"line {i}", at(600, 900 + i * 100, 300)) for i in range(9)]
        self.assertTrue(cz.panel_all_claimed(snap(base)))
        self.assertFalse(cz.panel_all_claimed(snap(base + [("Earn 59 more coins to claim 60 coins", at(600, 2000, 900))])))
        self.assertFalse(cz.panel_all_claimed(snap(base[:3])))
        self.assertTrue(cz.panel_all_claimed(snap(base + [("keep watching videos to claim all", at(600, 2100, 900))])))
        self.assertFalse(cz.panel_all_claimed(snap(base + [("Claim", at(900, 1500))])))
