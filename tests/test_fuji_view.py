"""富士山が見える山(--fuji-view。2026-12-11)のテスト。通信しない。

- 事実のファイル fuji_view.json は、実験の結果(experiments/fuji_visible/results.json)から scripts/build_fuji_view.py で作ったものと同じ。
- 探索の山は「見える」だけ(「きわどい」「見えない」は入れない)。MOUNTAINS は変えない。
- 引数を付けないときは、画面・--json-out とも今までどおり(富士山の項目は出ない)。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date
from unittest import mock

import fuji_view
import mountain_weather_core as core
import mountain_weather_mvp as mvp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_fuji_view  # noqa: E402

import tests.test_ranking_order as ranking_tests  # noqa: E402


class FactsFile(unittest.TestCase):
    def test_same_as_rebuilt_from_the_experiment(self):
        with open(os.path.join(ROOT, build_fuji_view.SRC), encoding="utf-8") as f:
            body = build_fuji_view.text(build_fuji_view.build(json.load(f)))
        with open(fuji_view.PATH, encoding="utf-8") as f:   # 改行は読み替える(Windows の取り出しは CRLF)
            self.assertEqual(f.read(), body)

    def test_counts_and_ids(self):
        ms = fuji_view.load()["mountains"]
        self.assertEqual(Counter(m["result"] for m in ms.values()), {"見える": 59, "きわどい": 4, "見えない": 12})
        ids = {m["id"] for m in core.MOUNTAINS}
        self.assertLessEqual(set(ms), ids)
        self.assertEqual(ids - set(ms), {"m012"})                                    # 富士山そのものは実験の対象外
        for mid, m in ms.items():
            self.assertTrue({"result", "dist_km", "az_deg", "az_name", "certainty", "viewer"} <= set(m), mid)
            self.assertNotIn("photo", json.dumps(m))                                 # 写真の位置・日付は入れない

    def test_note_and_not_judged(self):
        d = fuji_view.load()
        self.assertIn("地形の上では見える位置です。樹林で見えない山頂もあり、その日に見えるかは雲と視程によります", d["note"])
        self.assertIn("まだ判定していません", d["not_judged"])


class Pool(unittest.TestCase):
    def test_parse_args(self):
        self.assertFalse(mvp.parse_args([]).fuji_view)
        self.assertTrue(mvp.parse_args(["--fuji-view"]).fuji_view)

    def test_only_visible_in_mountains_order(self):
        pool, err = mvp.select_pool([], None, True)
        self.assertIsNone(err)
        self.assertEqual([m["id"] for m in pool], [m["id"] for m in core.MOUNTAINS if m["id"] in fuji_view.visible_ids()])
        self.assertEqual(len(pool), 59)
        ids = {m["id"] for m in pool}
        for mid in ("m013", "m016", "m018", "m041", "m003", "m073", "m012"):       # きわどい・見えない・富士山は入らない
            self.assertNotIn(mid, ids)

    def test_with_region_and_limit(self):
        region = core.MOUNTAINS[0]["region"]
        pool, err = mvp.select_pool([region], 2, True)
        self.assertIsNone(err)
        self.assertEqual(len(pool), 2)
        self.assertTrue(all(m["region"] == region and m["id"] in fuji_view.visible_ids() for m in pool))

    def test_default_unchanged(self):
        self.assertEqual(mvp.select_pool([], None)[0], list(core.MOUNTAINS))
        self.assertEqual(mvp.select_pool([], None, False)[0], list(core.MOUNTAINS))

    def test_mountains_not_changed(self):
        before = json.dumps(core.MOUNTAINS, ensure_ascii=False)
        mvp.select_pool([], None, True)
        self.assertEqual(json.dumps(core.MOUNTAINS, ensure_ascii=False), before)


class Explore(unittest.TestCase):
    """本物の main → run_ranking を通す(予報は作った値。tests/test_cloud_grid.py と同じ形)。"""

    NAMES = ("谷川岳", "高尾山", "天上山(カチカチ山)", "安達太良山")            # 見える 2・きわどい 1・見えない 1

    def run_explore(self, argv):
        helper = ranking_tests.TestExploreOutput("test_screen_and_json_order")
        pool = [m for m in core.MOUNTAINS if m["name"] in self.NAMES]
        self.assertEqual(len(pool), 4)
        today = str(date.today())
        seen = []

        def fetch(lat, lon, **k):
            m = next(x for x in pool if (x["lat"], x["lon"]) == (lat, lon))
            seen.append(m["name"])
            return m["name"]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(mvp, "MOUNTAINS", pool), \
                mock.patch.object(mvp, "fetch_forecast", side_effect=fetch), \
                mock.patch.object(mvp, "window_scores_by_day", side_effect=lambda n: {today: helper.windows(20.0, 40.0)}):
            path = os.path.join(d, "e.json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = mvp.main(["--json-out", path, *argv])
            with open(path, encoding="utf-8") as f:
                return code, out.getvalue(), json.load(f), seen

    def test_with_option(self):
        code, out, data, seen = self.run_explore(["--fuji-view"])
        self.assertEqual(code, 0)
        self.assertEqual(seen, ["谷川岳", "高尾山"])                                    # 予報も「見える」の山だけ取る
        self.assertIn(f"【対象地域: 全地域 / {fuji_view.CONDITION} 2座 / ", out)
        self.assertIn("(富士山: 地形の上では見える位置です。", out)
        self.assertEqual([m["name"] for m in data["mountains"]], ["谷川岳", "高尾山"])
        self.assertEqual(data["mountains"][0]["fuji_view"]["result"], "見える")
        self.assertEqual(data["mountains"][0]["fuji_view"]["az_name"], "南")
        self.assertEqual(set(data["fuji_view"]), {"condition", "note", "not_judged", "source", "experiment_generated_at", "attribution"})

    def test_without_option_only_mountain_facts_are_added(self):
        # 2026-12-11 わざと変えた: 引数なしでも、山の項目には富士山の事実を足す(利用者の決定)。画面と最上位は前のまま
        code, out, data, seen = self.run_explore([])
        self.assertEqual(code, 0)
        self.assertEqual(len(seen), 4)
        self.assertNotIn("富士山", out)
        self.assertNotIn("fuji_view", data)
        for m in data["mountains"]:
            self.assertEqual(set(m) - {"fuji_view"}, {"id", "name", "lat", "lon", "elevation_m", "region", "access"})
            self.assertEqual(m["fuji_view"], fuji_view.facts(m["id"]))
        self.assertEqual({m["name"]: m["fuji_view"]["result"] for m in data["mountains"]},
                         {"谷川岳": "見える", "高尾山": "見える", "天上山(カチカチ山)": "きわどい", "安達太良山": "見えない"})

    def test_without_option_mountain_not_in_experiment_has_no_item(self):
        with mock.patch.object(fuji_view, "facts", side_effect=lambda mid: None if mid == "m029" else {"result": "見える"}):
            _c, _o, data, _s = self.run_explore([])
        by = {m["id"]: m for m in data["mountains"]}
        self.assertNotIn("fuji_view", by["m029"])
        self.assertEqual(by["m001"]["fuji_view"], {"result": "見える"})

    def test_facts_none_for_unknown(self):
        self.assertIsNone(fuji_view.facts("m999"))

    def test_scores_and_rows_are_the_same(self):
        _c, _o, with_opt, _s = self.run_explore(["--fuji-view"])
        _c, _o, base, _s = self.run_explore([])
        keep = {"m001", "m029"}                                                         # 谷川岳・高尾山
        self.assertTrue(with_opt["days"][0]["rows"])                                      # 今日の行がある(作った予報は今日だけ)
        for a, b in zip(with_opt["days"], base["days"]):
            self.assertEqual([{k: v for k, v in r.items() if k != "rank"} for r in a["rows"]],
                             [{k: v for k, v in r.items() if k != "rank"} for r in b["rows"] if r["id"] in keep])



if __name__ == "__main__":
    unittest.main()
