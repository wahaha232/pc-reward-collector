import unittest

from reward_collector.ui import Bounds, UiTree, best_terms_match, normalize_loose, parse_bounds

SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<hierarchy rotation="0">
  <node text="" class="android.widget.FrameLayout" clickable="false" bounds="[0,0][100,100]">
    <node text="" class="android.widget.LinearLayout" clickable="true" bounds="[10,10][90,90]">
      <node text="補領" class="android.widget.TextView" clickable="false" bounds="[20,20][80,60]" />
    </node>
    <node text="首頁" class="android.widget.TextView" clickable="false" bounds="[0,90][30,100]" />
  </node>
</hierarchy>"""


class BoundsTest(unittest.TestCase):
    def test_parse_bounds(self):
        self.assertEqual(parse_bounds("[10,20][30,40]"), Bounds(10, 20, 30, 40))

    def test_center_and_union(self):
        first = Bounds(0, 0, 10, 10)
        second = Bounds(20, 20, 30, 30)
        self.assertEqual(first.center, (5, 5))
        self.assertEqual(first.union(second), Bounds(0, 0, 30, 30))

    def test_normalize_loose_removes_spaces_and_punctuation(self):
        self.assertEqual(normalize_loose(" 收 看 廣 告 ， 獲 得 "), "收看廣告獲得")


class UiTreeTest(unittest.TestCase):
    def test_parent_clickable_is_used_for_text_node(self):
        tree = UiTree.parse(SAMPLE)
        match = tree.find(["補領"])
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.bounds, Bounds(10, 10, 90, 90))
        self.assertEqual(match.center, (50, 50))

    def test_avoid_terms_filter_candidates(self):
        tree = UiTree.parse(SAMPLE)
        self.assertIsNone(tree.find(["首頁"], avoid=["首頁"]))
        self.assertIsNone(tree.find(["補領"], avoid=["補領"]))

    def test_best_terms_match_exact_only_term(self):
        self.assertEqual(best_terms_match("GO", ["GO"], exact_terms=["GO"]), 100)
        self.assertEqual(best_terms_match("Your Goal", ["GO"], exact_terms=["GO"]), 0)
        self.assertEqual(best_terms_match("Claim day 7", ["Claim"]), 70)


if __name__ == "__main__":
    unittest.main()
