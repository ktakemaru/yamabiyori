"""展望図の実証 段階1.5 の部品のテスト(通信しない)。

- 地名検索の部品(experiments/panorama/gsi_search.py): 応答の読み取り・保存・回数の上限・台帳。偽の通信を使う。
名前・座標は作った値で、実在の山や地点を指すものではない。
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "panorama"))

import gsi_search as gs  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
