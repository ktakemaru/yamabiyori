"""展望図の実証 段階3.7 6 章の後半(古い写真の答え合わせの読み方)のテスト。通信しない。値はどれも作ったもの。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)

import stage37_old as o7  # noqa: E402


def row(summit, path):
    return {"summit_cloud": summit, "path": {"max": path, "used": [1] if path is not None else []}}


class TestJudge(unittest.TestCase):
    def test_visible_needs_low_summit_and_low_path(self):
        self.assertEqual(o7.judge2(row(10, 5), "見える", 50)[0], True)
        self.assertEqual(o7.judge2(row(10, 60), "見える", 50)[0], False)
        self.assertEqual(o7.judge2(row(10, None), "見える", 50)[0], True)
        self.assertIsNone(o7.judge2(row(None, 5), "見える", 50)[0])

    def test_hidden_by_cloud_says_which(self):
        self.assertEqual(o7.judge2(row(60, 10), "雲で見えない", 50), (True, "山頂"))
        self.assertEqual(o7.judge2(row(10, 60), "雲で見えない", 50), (True, "途中"))
        self.assertEqual(o7.judge2(row(60, 70), "雲で見えない", 50), (True, "山頂・途中"))
        self.assertEqual(o7.judge2(row(10, 20), "雲で見えない", 50)[0], False)

    def test_clouded(self):
        self.assertEqual(o7.judge2(row(55, 0), "雲がかかる", 50)[0], True)
        self.assertEqual(o7.judge2(row(45, 0), "雲がかかる", 50)[0], False)

    def test_haze_and_unknown_states_are_not_counted(self):
        self.assertIsNone(o7.judge2(row(90, 90), "かすみで見えない", 50)[0])
        self.assertIsNone(o7.judge2(row(90, 90), "判別できない", 50)[0])
        self.assertNotIn("かすみで見えない", o7.COUNTED)

    def test_haze_rule_is_never_scored(self):
        res, why = o7.run_rule2({"type": "haze"}, {"scene": {"rows": []}, "visibility": [("20km", None)]}, 50)
        self.assertEqual(res, "確かめられない")
        self.assertIn("値なし", why)
        res, why = o7.run_rule2({"type": "haze"}, {"scene": {"rows": []}, "visibility": [("20km", 12000.0)]}, 50)
        self.assertEqual(res, "確かめられない")
        self.assertIn("12000m", why)

    def test_counts(self):
        out = {"photos": {"1": {"mountains": [{"match": {"30": [True, ""], "50": [False, ""], "70": [None, ""]}}],
                                "checks": [{"by_T": {"30": ["合った", ""], "50": ["確かめられない", ""], "70": ["合わなかった", ""]}}]}}}
        c = o7.counts(out)
        self.assertEqual((c["30"]["mountains_ok"], c["30"]["mountains_counted"]), (1, 1))
        self.assertEqual((c["50"]["mountains_ok"], c["50"]["mountains_counted"]), (0, 1))
        self.assertEqual(c["70"]["mountains_counted"], 0)
        self.assertEqual((c["50"]["checks_unknown"], c["70"]["checks_ng"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
