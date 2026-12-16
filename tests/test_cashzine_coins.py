"""CASHZINE floating home coins with double ad (S32)."""
from __future__ import annotations

import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

from reward_collector import cashzine_rules as cz
from reward_collector.apps.base import CollectResult
from reward_collector.ui import Bounds
from tests.test_cashzine_app import at, make_app, snap

GOLD = (0, 190, 255)


def canvas():
    return np.full((2712, 1220, 3), 255, np.uint8)


class FindCoinsTest(unittest.TestCase):
    def test_one_coin(self):
        img = canvas()
        cv2.circle(img, (610, 1300), 60, GOLD, -1)
        coins = cz.find_coins(img)
        self.assertEqual(len(coins), 1)
        cx, cy = coins[0].center
        self.assertLess(abs(cx - 610), 10)
        self.assertLess(abs(cy - 1300), 10)

    def test_two_coins_sorted(self):
        img = canvas()
        cv2.circle(img, (400, 1600), 60, GOLD, -1)
        cv2.circle(img, (800, 800), 60, GOLD, -1)
        coins = cz.find_coins(img)
        self.assertEqual(len(coins), 2)
        self.assertLess(coins[0].center[1], coins[1].center[1])

    def test_ring(self):
        img = canvas()
        cv2.circle(img, (610, 1300), 70, GOLD, 15)
        self.assertEqual(cz.find_coins(img), [])

    def test_sizes(self):
        small = canvas()
        cv2.circle(small, (610, 1300), 20, GOLD, -1)
        self.assertEqual(cz.find_coins(small), [])
        big = canvas()
        cv2.circle(big, (610, 1300), 150, GOLD, -1)
        self.assertEqual(cz.find_coins(big), [])

    def test_edges(self):
        img = canvas()
        cv2.circle(img, (610, 70), 60, GOLD, -1)
        cv2.circle(img, (610, 2600), 60, GOLD, -1)
        self.assertEqual(cz.find_coins(img), [])

    def test_blue_and_none(self):
        img = canvas()
        cv2.circle(img, (610, 1300), 60, (255, 0, 0), -1)
        self.assertEqual(cz.find_coins(img), [])
        self.assertEqual(cz.find_coins(None), [])


@mock.patch("reward_collector.apps.cashzine.time.sleep", lambda s: None)
@mock.patch("reward_collector.apps.cashzine.random.uniform", lambda a, b: a)
class StepCoinsTest(unittest.TestCase):
    def test_coin_then_double(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = snap([])
            award = snap([("Awarded", at(600, 1000)), ("+20 coins", at(600, 1100)), ("Win double rewards", at(600, 1500, 500))])
            app = make_app(tmp, [award])
            app._cz_home = lambda label: True
            screens = [home, home]
            app._cz_screen = lambda label: screens.pop(0)
            found = [[Bounds(560, 1250, 660, 1350)], []]
            app._read_bgr = lambda image: None
            extras = []
            app._cz_ad_reward = lambda label, before, depth=0, extra=False: extras.append(extra) or True
            app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
            with mock.patch("reward_collector.apps.cashzine.rules.find_coins", side_effect=lambda img: found.pop(0)):
                app._step_coins()
            self.assertEqual(app._result.rewards, 1)
            self.assertEqual(extras, [True])
            self.assertIn((610, 1300), app.adb.taps)


if __name__ == "__main__":
    unittest.main()
