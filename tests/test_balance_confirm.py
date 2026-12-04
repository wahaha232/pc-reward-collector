"""BITWALK: an ad counts as a reward only if the mBTC balance rose (phone RewardConfirmation)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from tests.test_p0_fixes import BITWALK_TABS, make_bitwalk, snap


def screen(balance_text):
    return snap(BITWALK_TABS + [(balance_text, 400, 600, 820, 680)])


class BalanceConfirmTest(unittest.TestCase):
    def setUp(self):
        self.app = make_bitwalk()
        self.events = []
        self.app.logger = SimpleNamespace(
            event=lambda name, **k: self.events.append(name), console=lambda *a, **k: None
        )

    def test_reads_balance(self):
        self.assertEqual(self.app._balance(screen("0.1234 mBTC")), 0.1234)
        self.assertEqual(self.app._balance(screen("0 . 1234 mBTC")), 0.1234)
        self.assertIsNone(self.app._balance(screen("步數 5000")))

    def test_rise_confirms(self):
        self.app.capture = lambda label: screen("0.1300 mBTC")
        self.assertTrue(self.app._ad_reward_confirmed(screen("0.1234 mBTC"), "confirm"))

    def test_same_balance_is_not_a_reward(self):
        self.app.capture = lambda label: screen("0.1234 mBTC")
        self.assertFalse(self.app._ad_reward_confirmed(screen("0.1234 mBTC"), "confirm"))
        self.assertIn("reward_unconfirmed", self.events)

    def test_unreadable_balance_keeps_old_behaviour(self):
        self.app.capture = lambda label: screen("步數 5000")
        self.assertTrue(self.app._ad_reward_confirmed(screen("0.1234 mBTC"), "confirm"))
        self.assertTrue(self.app._ad_reward_confirmed(screen("步數 5000"), "confirm"))


if __name__ == "__main__":
    unittest.main()
