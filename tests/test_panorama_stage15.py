"""展望図の実証 段階1.5 の部品のテスト(通信しない)。

- 地名検索の部品(experiments/panorama/gsi_search.py): 応答の読み取り・保存・回数の上限・台帳。偽の通信を使う。
- 展望図の試作の部品(stage15_draw.py): 名前の幅の見積もり・重なりの数え方・段のずらし方。
- 案内文の突き合わせ(stage15_guide.py): 主張ごとの判定。
名前・座標は作った値で、実在の山や地点を指すものではない。
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "panorama"))

import gsi_search as gs  # noqa: E402
import stage15_draw as dr  # noqa: E402
import stage15_guide as gd  # noqa: E402

SAMPLE = [
    {"geometry": {"coordinates": [138.5, 35.5], "type": "Point"}, "type": "Feature",
     "properties": {"addressCode": "", "title": "テスト山", "dataSource": "4"}},
    {"geometry": {"coordinates": [139.0, 36.0], "type": "Point"}, "type": "Feature",
     "properties": {"addressCode": "1", "title": "どこか県テスト山"}},
    {"type": "Feature", "properties": {"title": "座標なし"}},
]


class FakeResp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, status=200, data=None):
        self.headers = {}
        self.calls = []
        self.status = status
        self.data = SAMPLE if data is None else data

    def get(self, url, params=None, timeout=None):
        self.calls.append(params["q"])
        return FakeResp(self.status, self.data)


class TestParse(unittest.TestCase):
    def test_parse_features(self):
        out = gs.parse_results(SAMPLE)
        self.assertEqual(len(out), 2)                       # 座標の無い候補は捨てる
        self.assertEqual(out[0]["name"], "テスト山")
        self.assertAlmostEqual(out[0]["lat"], 35.5)
        self.assertAlmostEqual(out[0]["lon"], 138.5)
        self.assertEqual(gs.parse_results({"unexpected": 1}), [])


class TestSearchBudget(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        gs.DELAY_SEC = 0.0

    def tearDown(self):
        self.tmp.cleanup()
        gs.DELAY_SEC = 1.2

    def test_cache_and_ledger(self):
        s = gs.GsiSearch(max_calls=5, cache_dir=self.tmp.name, session=FakeSession())
        self.assertEqual(len(s.search("テスト山")), 2)
        self.assertEqual(len(s.search("テスト山")), 2)       # 2 回目は保存から読む(通信しない)
        self.assertEqual(s.session.calls, ["テスト山"])
        with open(os.path.join(self.tmp.name, "_ledger.json"), encoding="utf-8") as fh:
            self.assertEqual(len(json.load(fh)), 1)
        # 台帳は次の実行にも引き継ぐ(合計で数える)
        s2 = gs.GsiSearch(max_calls=5, cache_dir=self.tmp.name, session=FakeSession())
        self.assertEqual(s2.calls, 1)

    def test_max_calls_total(self):
        sess = FakeSession()
        s = gs.GsiSearch(max_calls=2, cache_dir=self.tmp.name, session=sess)
        s.search("一")
        s.search("二")
        self.assertIsNone(s.search("三"))                     # 上限を超えたら引かない
        self.assertEqual(len(sess.calls), 2)

    def test_failures_counted_and_per_name_limit(self):
        sess = FakeSession(status=500)
        s = gs.GsiSearch(max_calls=10, cache_dir=self.tmp.name, session=sess, max_per_name=2)
        for _ in range(4):
            self.assertIsNone(s.search("失敗山"))
        self.assertEqual(len(sess.calls), 2)                  # 1 つの名前は 2 回まで(失敗も数える)
        self.assertEqual(s.calls, 2)

    def test_stop_on_429(self):
        sess = FakeSession(status=429)
        s = gs.GsiSearch(max_calls=10, cache_dir=self.tmp.name, session=sess)
        s.search("一")
        self.assertEqual(s.stopped_reason, "HTTP 429")
        self.assertIsNone(s.search("二"))
        self.assertEqual(len(sess.calls), 1)


class TestLabels(unittest.TestCase):
    def test_text_width(self):
        self.assertEqual(dr.text_width("山山山", 10), 30)
        self.assertAlmostEqual(dr.text_width("A1", 10), 12)

    def test_overlap_count(self):
        a = {"x0": 0, "x1": 10, "y0": 0, "y1": 10}
        b = {"x0": 5, "x1": 15, "y0": 5, "y1": 15}
        c_ = {"x0": 20, "x1": 30, "y0": 0, "y1": 10}
        self.assertEqual(dr.count_overlaps([a, b, c_]), 1)

    def test_layout_moves_lower_tier_up_then_shrinks_then_drops(self):
        rows = [100.0, 74.0]
        items = [{"text": "主役山", "x": 100, "tier": "主役", "font": 18},
                 {"text": "準山", "x": 110, "tier": "準主役", "font": 14},
                 {"text": "脇役の山です", "x": 105, "tier": "脇役", "font": 11}]
        placed, dropped = dr.layout_labels(items, 400, rows)
        by = {p["text"]: p for p in placed}
        self.assertEqual(by["主役山"]["row"], 0)            # 格の高い順に下の段から
        self.assertEqual(by["準山"]["row"], 1)              # 重なるので 1 段上へ
        self.assertEqual([d["text"] for d in dropped], ["脇役の山です"])   # 段が尽き、小さくしても置けない
        self.assertEqual(dr.count_overlaps([p["box"] for p in placed]), 0)

    def test_layout_keeps_inside_frame(self):
        placed, _ = dr.layout_labels([{"text": "端の山", "x": 1, "tier": "主役", "font": 18}], 300, [50.0])
        self.assertGreaterEqual(placed[0]["box"]["x0"], 0)


class TestGuideClaims(unittest.TestCase):
    T = {"甲": {"az": 200.0, "dist": 40.0, "angle": 1.0, "visible": True, "visible_deg": 0.5, "blocker_km": None},
         "乙": {"az": 210.0, "dist": 60.0, "angle": 0.2, "visible": False, "visible_deg": -0.1, "blocker_km": 30.0}}

    def test_claims(self):
        ok = [["right_of", "乙", "甲"], ["left_of", "甲", "乙"], ["nearer", "甲", "乙"], ["dist", "甲", 40, 0.6],
              ["farthest", "乙", ["甲", "乙"]], ["highest_angle", "甲", ["甲", "乙"]], ["hidden", "乙"],
              ["visible", "甲"], ["az_diff", "乙", "甲", 10.0, 0.1], ["blocker_at", "乙", 30, 1],
              ["dir16", "甲", "南南西"], ["order_right", ["甲", "乙"]], ["outside", "甲", 250, 300]]
        for cl in ok:
            self.assertTrue(gd.check_claim(cl, self.T)[0], cl)
        ng = [["right_of", "甲", "乙"], ["dist", "甲", 45, 0.6], ["hidden", "甲"], ["dir16", "乙", "西"],
              ["dist", "丙", 1, 1]]
        for cl in ng:
            self.assertFalse(gd.check_claim(cl, self.T)[0], cl)


if __name__ == "__main__":
    unittest.main()
