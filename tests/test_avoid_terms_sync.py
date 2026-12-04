"""Avoid words the phone guard added after 11-13 (BITWALK gift card, LINE invite/help text)."""
from __future__ import annotations

import unittest

from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.apps.linewalk import LineWalkApp


class AvoidTermsSyncTest(unittest.TestCase):
    def test_bitwalk(self):
        for term in ("禮物卡", "物卡"):
            self.assertIn(term, BitWalkApp.avoid_terms)

    def test_linewalk(self):
        for term in ("可獲得", "雙方都", "邀請", "最高可獲", "快來領取", "的流程", "說明", "如何"):
            self.assertIn(term, LineWalkApp.avoid_terms)

    def test_reward_words_are_not_avoided(self):
        from reward_collector.ui import normalize_loose

        for label in ("獲得金幣", "獲得票券"):
            hits = [t for t in LineWalkApp.avoid_terms if normalize_loose(t) in normalize_loose(label)]
            self.assertEqual(hits, [], label)


if __name__ == "__main__":
    unittest.main()
