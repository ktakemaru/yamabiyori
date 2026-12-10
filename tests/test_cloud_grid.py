"""地図の全面の雲(下層の雲の格子。cloud_grid.py・探索モード --cloud-grid・レポートの地図)のオフラインテスト。通信しない。"""
import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

import requests

import cloud_grid
import mountain_weather_core as core
import mountain_weather_mvp as mvp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import report_map  # noqa: E402

import tests.test_ranking_order as ranking_tests  # noqa: E402
from tests.test_report import load  # noqa: E402
from tests.test_report_map import DATA, map_data, map_part, page_of_data  # noqa: E402

DATES = ["2026-12-12", "2026-12-13"]


def hourly_doc(value_by_date, missing_hour=None):
    """1 マスの応答の見本。value_by_date: {日: その日の全部の時刻の値}。missing_hour: (日, 時) の値を None にする。"""
    times, values = [], []
    for d, v in value_by_date.items():
        for h in range(24):
            times.append(f"{d}T{h:02d}:00")
            values.append(None if missing_hour == (d, h) else v)
    return {"hourly": {"time": times, cloud_grid.VARIABLE: values}}


class TestCells(unittest.TestCase):
    def test_cells_cover_every_mountain_and_have_unique_ids(self):
        cells = cloud_grid.grid_cells(core.MOUNTAINS)
        ids = [c["id"] for c in cells]
        self.assertEqual(len(ids), len(set(ids)))
        from biyori_map import base as B
        for m in core.MOUNTAINS:
            self.assertIn(B.cell_id(m["lat"], m["lon"]), ids, m["name"])
        self.assertIn(B.cell_id(cloud_grid.MAP_ORIGIN["lat"], cloud_grid.MAP_ORIGIN["lon"]), ids)
        self.assertTrue(200 <= len(cells) <= 320, len(cells))          # 0.25 度で、関東甲信越のあたりを覆う数

    def test_cell_centres(self):
        for c in cloud_grid.grid_cells(core.MOUNTAINS)[:20]:
            j, i = (int(x) for x in c["id"][1:].split("_"))
            self.assertAlmostEqual(c["lat"], (j + 0.5) * 0.25)
            self.assertAlmostEqual(c["lon"], (i + 0.5) * 0.25)


class TestDayMeans(unittest.TestCase):
    def test_mean_of_six_to_fifteen(self):
        times = [f"2026-12-12T{h:02d}:00" for h in range(24)]
        doc = {"time": times, cloud_grid.VARIABLE: [100.0] * 6 + [10.0] * 5 + [30.0] * 5 + [100.0] * 8}   # 6〜10 時 = 10、11〜15 時 = 30
        self.assertEqual(cloud_grid.day_means(doc, {"2026-12-12"}), {"2026-12-12": 20.0})

    def test_day_with_a_missing_hour_has_no_value(self):
        doc = hourly_doc({"2026-12-12": 40.0, "2026-12-13": 50.0}, missing_hour=("2026-12-12", 9))["hourly"]
        self.assertEqual(cloud_grid.day_means(doc, set(DATES)), {"2026-12-13": 50.0})

    def test_missing_hour_outside_the_window_does_not_matter(self):
        doc = hourly_doc({"2026-12-12": 40.0}, missing_hour=("2026-12-12", 20))["hourly"]
        self.assertEqual(cloud_grid.day_means(doc, set(DATES)), {"2026-12-12": 40.0})

    def test_other_dates_are_ignored_and_empty_is_empty(self):
        self.assertEqual(cloud_grid.day_means(hourly_doc({"2026-12-20": 40.0})["hourly"], set(DATES)), {})
        self.assertEqual(cloud_grid.day_means(None, set(DATES)), {})


class TestFetch(unittest.TestCase):
    POOL = [m for m in core.MOUNTAINS if m["name"] in ("谷川岳", "高尾山", "大菩薩嶺")]

    def test_all_cells(self):
        calls = []

        def fake(lat, lon, hourly=None, days=None, model=None):
            calls.append((lat, lon, tuple(hourly), days, model))
            return hourly_doc({"2026-12-12": 20.0, "2026-12-13": 70.0})

        grid = cloud_grid.fetch(self.POOL, DATES, forecast_days=15, fetcher=fake)
        n = len(cloud_grid.grid_cells(self.POOL))
        self.assertEqual(len(calls), n)
        self.assertEqual(calls[0][2:], (cloud_grid.HOURLY, 15, "ecmwf_ifs025"))      # 2026-12-11: 高さ別の雲の項目も同じ 1 回で取る
        self.assertEqual(calls[0][2][0], "cloud_cover_low")
        self.assertEqual(grid["height_fetched"], 0)                                   # 気圧面の値が無い応答 → 高さ別の値なし(落ちない)
        self.assertEqual(grid["height_days"], {d: {} for d in DATES})
        self.assertEqual((grid["status"], grid["requested"], grid["fetched"], grid["stopped"]), ("ok", n, n, None))
        self.assertEqual(grid["schema"], "biyori-cloud-grid/1")
        self.assertEqual(set(grid["days"]), set(DATES))
        self.assertEqual(set(grid["days"]["2026-12-12"].values()), {20.0})
        self.assertEqual(set(grid["days"]["2026-12-13"]), {c["id"] for c in grid["cells"]})
        self.assertEqual((grid["cell_deg"], grid["hours"], grid["low_pct"], grid["many_pct"]), (0.25, [6, 15], 30, 60))

    def test_rate_limit_stops_and_keeps_what_it_has(self):
        calls = []

        def fake(lat, lon, **k):
            calls.append(1)
            if len(calls) == 6:
                raise core.OpenMeteoRateLimitError("daily", "Daily API request limit exceeded.")
            return hourly_doc({"2026-12-12": 20.0})

        grid = cloud_grid.fetch(self.POOL, DATES, fetcher=fake)
        self.assertEqual(len(calls), 6)                                   # 残りのマスは取りに行かない
        self.assertEqual((grid["status"], grid["fetched"]), ("partial", 5))
        self.assertIn("429", grid["stopped"])
        self.assertIn("daily", grid["stopped"])

    def test_rate_limit_at_the_first_cell_is_failed(self):
        def fake(lat, lon, **k):
            raise core.OpenMeteoRateLimitError("hourly", "x")

        grid = cloud_grid.fetch(self.POOL, DATES, fetcher=fake)
        self.assertEqual((grid["status"], grid["fetched"]), ("failed", 0))
        self.assertEqual(grid["days"], {d: {} for d in DATES})

    def test_single_failure_is_skipped_but_three_in_a_row_stop(self):
        calls = []

        def one_bad(lat, lon, **k):
            calls.append(1)
            if len(calls) == 2:
                raise requests.exceptions.ConnectionError("x")
            return hourly_doc({"2026-12-12": 20.0})

        grid = cloud_grid.fetch(self.POOL, DATES, fetcher=one_bad)
        n = len(grid["cells"])
        self.assertEqual((len(calls), grid["status"], grid["fetched"], grid["failed"], grid["stopped"]), (n, "partial", n - 1, 1, None))

        calls.clear()

        def all_bad(lat, lon, **k):
            calls.append(1)
            raise requests.exceptions.ConnectionError("x")

        grid = cloud_grid.fetch(self.POOL, DATES, fetcher=all_bad)
        self.assertEqual((len(calls), grid["status"]), (cloud_grid.MAX_CONSECUTIVE_FAILURES, "failed"))
        self.assertIn("続いた", grid["stopped"])


class TestExploreOption(unittest.TestCase):
    """本物の run_ranking を通す(予報は作った値)。--cloud-grid を付けたときだけ格子を取る。"""

    def run_explore(self, argv, grid_fetcher):
        helper = ranking_tests.TestExploreOutput("test_screen_and_json_order")
        pool = [m for m in core.MOUNTAINS if m["name"] in ("谷川岳", "高尾山", "大菩薩嶺")]
        today = str(date.today())
        by_name = {"谷川岳": (20.0, 40.0), "高尾山": (4.0, 1.0), "大菩薩嶺": (2.0, 1.0)}
        names = iter(m["name"] for m in pool)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(mvp, "MOUNTAINS", pool), \
                mock.patch.object(mvp, "fetch_forecast", side_effect=lambda *a, **k: next(names)), \
                mock.patch.object(mvp, "window_scores_by_day", side_effect=lambda n: {today: helper.windows(*by_name[n])}), \
                mock.patch.object(core, "fetch_open_meteo", side_effect=grid_fetcher) as grid_calls:
            path = os.path.join(d, "e.json")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = mvp.main(["--json-out", path, *argv])
            with open(path, encoding="utf-8") as f:
                return code, out.getvalue(), json.load(f), grid_calls.call_count, pool

    def good(self, lat, lon, **k):
        today = date.today()
        return hourly_doc({str(today + timedelta(days=i)): 10.0 + i for i in range(15)})

    def test_default_does_not_fetch_the_grid(self):
        code, out, data, calls, _ = self.run_explore([], self.good)
        self.assertEqual((code, calls), (0, 0))
        self.assertNotIn("cloud_grid", data)
        self.assertNotIn("雲の格子", out)

    def test_with_option_the_grid_is_in_the_json(self):
        code, out, data, calls, pool = self.run_explore(["--cloud-grid"], self.good)
        n = len(cloud_grid.grid_cells(pool))
        self.assertEqual((code, calls), (0, n))
        grid = data["cloud_grid"]
        self.assertEqual((grid["status"], grid["fetched"]), ("ok", n))
        self.assertEqual(sorted(grid["days"]), [d["date"] for d in data["days"]])            # 探索と同じ 15 日
        self.assertEqual(set(grid["days"][str(date.today())].values()), {10.0})
        self.assertIn(f"雲の格子(下層の雲・0.25 度): {n} マスのうち {n} マスを取得(状態 ok)", out)
        self.assertLess(out.index("雲の格子"), out.index("実行時間の内訳"))
        self.assertIn("oldest_fetched_at", data)
        self.assertEqual(len(data["days"][0]["rows"]), 3)                                     # 山の結果はそのまま

    def test_rate_limit_in_the_grid_does_not_change_the_result(self):
        def limited(lat, lon, **k):
            raise core.OpenMeteoRateLimitError("daily", "Daily API request limit exceeded.")

        code, out, data, calls, _ = self.run_explore(["--cloud-grid"], limited)
        self.assertEqual((code, calls), (0, 1))
        self.assertEqual(data["cloud_grid"]["status"], "failed")
        self.assertEqual(len(data["days"][0]["rows"]), 3)
        base_code, _, base, _, _ = self.run_explore([], self.good)
        self.assertEqual(base_code, 0)
        self.assertEqual([d["rows"] for d in data["days"]], [d["rows"] for d in base["days"]])


def level_doc(by_date, ground=None, low=None, missing_hour=None):
    """高さ別の雲の応答の見本。by_date: {日: {hPa: (雲 %, 高さ m)}}(その日の全部の時刻で同じ値)。missing_hour: (日, 時) は気圧面を全部 None。"""
    times = []
    cols = {v: [] for v in cloud_grid.LEVEL_CLOUD + cloud_grid.LEVEL_HEIGHT}
    cols[cloud_grid.VARIABLE] = []
    for d, levels in by_date.items():
        for h in range(24):
            times.append(f"{d}T{h:02d}:00")
            cols[cloud_grid.VARIABLE].append(low)
            for p, cv, hv in zip(cloud_grid.LEVELS_HPA, cloud_grid.LEVEL_CLOUD, cloud_grid.LEVEL_HEIGHT):
                c, z = levels.get(p, (None, None))
                gone = missing_hour == (d, h)
                cols[cv].append(None if gone else c)
                cols[hv].append(None if gone else z)
    doc = {"hourly": {"time": times, **cols}}
    if ground is not None:
        doc["elevation"] = ground
    return doc


CLEAR = {1000: (0.0, 100.0), 925: (0.0, 750.0), 850: (0.0, 1450.0), 700: (0.0, 3000.0), 600: (0.0, 4200.0), 500: (0.0, 5600.0)}


def with_levels(**changes):
    out = dict(CLEAR)
    for k, c in changes.items():
        p = int(k[1:])
        out[p] = (c, CLEAR[p][1])
    return out


class TestHeightStages(unittest.TestCase):
    """2026-12-11: 高さ別の雲の段階(雲の中・頭の上・足もと・雲なし)。"""

    def codes(self, levels, ground=None, missing_hour=None):
        doc = level_doc({"2026-12-12": levels}, ground=ground, missing_hour=missing_hour)
        return cloud_grid.height_codes(doc["hourly"], {"2026-12-12"}, doc.get("elevation"))

    def test_settings(self):
        self.assertEqual(cloud_grid.LEVELS_HPA, (1000, 925, 850, 700, 600, 500))
        self.assertEqual(cloud_grid.HEIGHTS_M, (500, 1000, 1500, 2000, 2500, 3000))
        self.assertEqual(cloud_grid.LEVEL_CLOUD[0], core.level_var("cloudcover", 1000))
        self.assertEqual(cloud_grid.LEVEL_HEIGHT[-1], core.level_var("geopotential_height", 500))
        self.assertNotIn(core.level_var("cloudcover", 900), cloud_grid.HOURLY)
        self.assertNotIn("cloud_cover_mid", cloud_grid.HOURLY)

    def test_no_cloud(self):
        self.assertEqual(self.codes(CLEAR), {"2026-12-12": "000000"})

    def test_in_cloud_above_and_below(self):
        # 850 hPa(1450 m)だけに 80 %: 1500 m は雲の中、500・1000 m は頭の上、2500・3000 m は足もと
        code = self.codes(with_levels(p850=80.0))["2026-12-12"]
        self.assertEqual(code[0], "4")          # 500 m: 補間で 0 %、上に 80 % → 頭の上(多い)
        self.assertEqual(code[2], "2")          # 1500 m: 1450〜3000 m の間で 77 % → 雲の中(多い)
        self.assertEqual(code[5], "6")          # 3000 m: 足もとに 80 %
        self.assertEqual(code, "442166")        # 2000 m は補間で 52 % → 雲の中(半分ほど)

    def test_half_values(self):
        self.assertEqual(self.codes(with_levels(p500=45.0))["2026-12-12"], "333333")       # 頭の上に半分ほど
        self.assertEqual(self.codes(with_levels(p1000=40.0))["2026-12-12"], "555555")      # 100 m に 40 %: 500 m は補間で 15 % → どの高さも足もと(半分ほど)

    def test_order_in_cloud_first_then_above_then_below(self):
        self.assertEqual(cloud_grid.stage(35.0, 90.0, 90.0), "1")
        self.assertEqual(cloud_grid.stage(10.0, 30.0, 90.0), "3")
        self.assertEqual(cloud_grid.stage(10.0, 29.9, 60.0), "6")
        self.assertEqual(cloud_grid.stage(29.9, 29.9, 29.9), "0")

    def test_levels_below_ground_are_dropped(self):
        # 地面 1200 m: 1000・925 hPa(100・750 m)の 90 % は地面の下なので「足もと」に数えない
        levels = with_levels(p1000=90.0, p925=90.0)
        self.assertEqual(self.codes(levels)["2026-12-12"][5], "6")
        self.assertEqual(self.codes(levels, ground=1200.0), {"2026-12-12": "000000"})

    def test_day_with_a_missing_hour_has_no_value(self):
        self.assertEqual(self.codes(CLEAR, missing_hour=("2026-12-12", 9)), {})
        self.assertEqual(self.codes(CLEAR, missing_hour=("2026-12-12", 20)), {"2026-12-12": "000000"})   # 時間帯の外は構わない

    def test_interpolation(self):
        st = [(100.0, 0.0), (1100.0, 100.0)]
        self.assertEqual(cloud_grid.at_above_below(st, 600), (50.0, 100.0, 0.0))
        self.assertEqual(cloud_grid.at_above_below(st, 50), (0.0, 100.0, 0.0))
        self.assertEqual(cloud_grid.at_above_below(st, 3000), (100.0, 0.0, 100.0))
        self.assertIsNone(cloud_grid.at_above_below([], 1000))

    def test_fetch_fills_height_days(self):
        pool = [m for m in core.MOUNTAINS if m["name"] in ("高尾山",)]

        def fake(lat, lon, hourly=None, days=None, model=None):
            return level_doc({"2026-12-12": with_levels(p850=80.0), "2026-12-13": CLEAR}, low=50.0)

        grid = cloud_grid.fetch(pool, DATES, fetcher=fake)
        n = len(grid["cells"])
        self.assertEqual((grid["fetched"], grid["height_fetched"]), (n, n))
        self.assertEqual((grid["heights_m"], grid["levels_hpa"]), ([500, 1000, 1500, 2000, 2500, 3000], [1000, 925, 850, 700, 600, 500]))
        self.assertTrue(grid["height_rule"])
        self.assertEqual(set(grid["height_days"]["2026-12-12"].values()), {"442166"})
        self.assertEqual(set(grid["height_days"]["2026-12-13"].values()), {"000000"})
        self.assertEqual(set(grid["days"]["2026-12-12"].values()), {50.0})              # 下層の雲は今までどおり
        self.assertIn(f"高さ別の雲 {n} マス", cloud_grid.summary_line(grid))
        json.dumps(grid)


class TestMapWithCloud(unittest.TestCase):
    def data_with_grid(self, status="ok", drop=()):
        data = load(DATA)
        cells = cloud_grid.grid_cells(data["mountains"])
        days = {}
        for k, d in enumerate(data["days"]):
            days[d["date"]] = {c["id"]: (10.0, 45.0, 80.0)[(n + k) % 3] for n, c in enumerate(cells) if c["id"] not in drop}
        data["cloud_grid"] = {"schema": cloud_grid.SCHEMA, "variable": cloud_grid.VARIABLE, "model": cloud_grid.MODEL, "cell_deg": 0.25,
                              "hours": [6, 15], "low_pct": 30, "many_pct": 60, "status": status, "stopped": None,
                              "requested": len(cells), "fetched": len(cells) - len(drop), "failed": 0, "fetched_at": None,
                              "cells": cells, "days": days}
        return data

    def test_cloud_layers_per_day(self):
        data = self.data_with_grid()
        code, err, page = page_of_data(data, ["--map"])
        self.assertEqual(code, 0, err)
        part = map_part(page)
        self.assertEqual(part.count('<g data-d="'), len(data["days"]))
        self.assertIn('<g data-d="0">', part)                               # 最初の日だけ出ている
        self.assertIn('<g data-d="1" style="display:none">', part)
        self.assertIn('fill="#F1EFE8" fill-opacity="0.55"', part)          # 2026-12-11: 古い数値データは「この高さは雲の中」の色
        self.assertIn('fill="#F1EFE8" fill-opacity="0.9"', part)
        self.assertNotIn('class="ymap-hv"', part)                           # 高さ別の値が無い → つまみなし
        self.assertNotIn('class="bm-hx"', part)                             # 全部のマスに値がある → 斜線なし
        self.assertIn('class="ymap-cc" checked', part)
        self.assertIn("下層の雲(山を隠す低い雲)の予報を、6〜15 時で平均", part)
        self.assertIn("雲は予報です(今の観測ではありません)。", part)
        self.assertIn("雲は Open-Meteo(ECMWF IFS 0.25 度)の下層の雲の予報。", part)
        self.assertEqual(map_data(page)["cnote"], [""] * len(data["days"]))

    def test_partial_has_hatch_and_note(self):
        first = cloud_grid.grid_cells(load(DATA)["mountains"])[0]["id"]
        data = self.data_with_grid("partial", drop={first})
        _, _, page = page_of_data(data, ["--map"])
        self.assertIn('class="bm-hx"', map_part(page))
        self.assertEqual(set(map_data(page)["cnote"]), {report_map.CLOUD_PARTIAL})

    def test_failed_or_missing_grid_draws_no_cloud(self):
        data = self.data_with_grid("failed")
        data["cloud_grid"]["days"] = {d: {} for d in data["cloud_grid"]["days"]}
        data["cloud_grid"]["stopped"] = "利用上限(429、種類=daily)で、残りのマスは取りに行きませんでした"
        _, _, page = page_of_data(data, ["--map"])
        part = map_part(page)
        self.assertNotIn('class="ymap-cw"', part)
        self.assertIn(report_map.CLOUD_FAILED, part)
        self.assertIn("429", part)
        _, _, page = page_of_data(load(DATA), ["--map"])
        self.assertIn(report_map.CLOUD_NONE, map_part(page))
        self.assertNotIn('class="ymap-cc"', map_part(page))

    def test_without_map_the_grid_changes_nothing(self):
        data = self.data_with_grid()
        _, _, with_grid = page_of_data(data)
        _, _, without = page_of_data(load(DATA))
        self.assertEqual(with_grid, without)


class TestGoMountainLevels(unittest.TestCase):
    def test_counts(self):
        data = load(DATA)
        from biyori_map import base as B
        cells = cloud_grid.grid_cells(data["mountains"])
        takao = next(m for m in data["mountains"] if m["name"] == "高尾山")
        days = {d["date"]: {c["id"]: 45.0 for c in cells} for d in data["days"]}
        days["2026-12-12"][B.cell_id(takao["lat"], takao["lon"])] = 5.0
        data["cloud_grid"] = {"cell_deg": 0.25, "low_pct": 30, "many_pct": 60, "days": days, "cells": cells}
        rows = {r["date"]: r for r in cloud_grid.go_mountain_levels(data)}
        self.assertEqual(rows["2026-12-12"], {"date": "2026-12-12", "go": 6, "少ない": 1, "半分ほど": 5, "多い": 0, "値なし": 0})
        self.assertEqual(rows["2026-12-10"]["go"], 0)
        del data["cloud_grid"]["days"]["2026-12-13"]
        self.assertEqual(cloud_grid.go_mountain_levels(data)[3]["値なし"], 8)

    def test_level_names(self):
        self.assertEqual([cloud_grid.level(v) for v in (None, 0, 29.9, 30, 59.9, 60, 100)],
                         ["値なし", "少ない", "少ない", "半分ほど", "半分ほど", "多い", "多い"])


if __name__ == "__main__":
    unittest.main()
