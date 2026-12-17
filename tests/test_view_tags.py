"""切り口の札「見える山」の試作(experiments/view_tags。2026-12-17)の判定のテスト。通信しない。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "view_tags"))
import view_tags as VT  # noqa: E402


class Judge(unittest.TestCase):
    def test_three_or_more(self):
        self.assertEqual([VT.judge(n) for n in (0, 2, 3, 9)], ["見えない", "見えない", "見える", "見える"])

    def test_missing_tiles_are_not_called_invisible(self):
        self.assertEqual(VT.judge(2, 1), "判定できない")
        self.assertEqual(VT.judge(1, 1), "見えない")

    def test_own_mountain_is_not_counted(self):
        self.assertEqual(VT.judge(2, members=2), "見える")       # 木曽駒ヶ岳から見る中央アルプス(残り 2 座)
        self.assertEqual(VT.judge(1, members=2), "見えない")


if __name__ == "__main__":
    unittest.main()
