"""--json-out の取得の時刻 oldest_fetched_at(2026-12-07)のオフラインテスト。通信しない(get_with_retry をまねる)。"""
import os
import tempfile
import time
import unittest
from unittest import mock

import mountain_weather_core as core
import mountain_weather_detail as detail


class FakeResp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return {k: (dict(v) if isinstance(v, dict) else v) for k, v in self._data.items()}


HOURLY = {"hourly": {"time": ["2026-12-07T00:00"], "a": [1], "b": [2]}, "daily": {}}


class OldestFetchedAt(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        for p in (mock.patch.object(core, "CACHE_DIR", self._tmp.name), mock.patch.object(detail, "CACHE_DIR", self._tmp.name)):
            p.start()
            self.addCleanup(p.stop)
        core.reset_fetched_at()
        self.addCleanup(core.reset_fetched_at)

    def fetch(self, hourly, now):
        def answer(url, params):                                  # 頼まれた変数だけを返す
            return FakeResp({"hourly": {k: v for k, v in HOURLY["hourly"].items() if k == "time" or k in params.get("hourly", [])},
                             "daily": {}})
        with mock.patch.object(core, "get_with_retry", side_effect=answer) as g, \
                mock.patch.object(core.time_module, "time", return_value=now):
            core.fetch_open_meteo(35.0, 139.0, hourly=hourly, days=3, model="jma_msm")
        return g.call_count

    def test_new_fetch_and_cache_hit(self):
        t0 = time.time()
        self.assertEqual(self.fetch(["a"], t0 - 600), 1)          # 取った: その時刻
        core.reset_fetched_at()
        self.assertEqual(self.fetch(["a"], t0), 0)                # 保存から読んだ: 保存の _fetched_at(10 分前)
        self.assertEqual(core.oldest_fetched_at(), t0 - 600)

    def test_topped_up_cache_keeps_the_older_time(self):
        t0 = time.time()
        self.fetch(["a"], t0 - 900)
        core.reset_fetched_at()
        self.assertEqual(self.fetch(["a", "b"], t0), 1)           # 足りない b だけ取り足す
        self.assertEqual(core.oldest_fetched_at(), t0 - 900)      # 前からある a の時刻(古いほう)

    def test_nothing_used_is_none(self):
        self.assertIsNone(core.oldest_fetched_at())
        self.assertIsNone(core.fetched_at_iso(None))
        core.note_fetched_at(None)
        core.note_fetched_at(0)
        self.assertIsNone(core.oldest_fetched_at())

    def test_iso_is_japan_time(self):
        self.assertEqual(core.fetched_at_iso(1796600000), "2026-12-07T08:33:20+09:00")

    def test_ensemble_cache_hit_is_counted(self):
        t0 = time.time()
        with mock.patch.object(detail, "get_with_retry", return_value=FakeResp({"hourly": {"time": ["x"], "a_member01": [1]}})), \
                mock.patch.object(detail.time_module, "time", return_value=t0 - 300):
            detail.fetch_ensemble(35.0, 139.0, ["a"], days=3)
        core.reset_fetched_at()
        with mock.patch.object(detail, "get_with_retry") as g:
            detail.fetch_ensemble(35.0, 139.0, ["a"], days=3)
        self.assertEqual(g.call_count, 0)
        self.assertEqual(core.oldest_fetched_at(), t0 - 300)


if __name__ == "__main__":
    unittest.main()
