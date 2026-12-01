"""オフラインで動くテスト(ネットワーク不要、既定で実行される)。

実行: python -X utf8 -m unittest        (リポジトリのルートで。pytest でも可)
スコアリングのロジックは変更せず、現行の出力を期待値として固定している。期待値が変わったら、
それはスコアが変わったということ -- CHANGELOG に理由を書いたうえで期待値を更新すること。
"""
import codecs
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import requests

import mountain_terrain as terrain
import mountain_weather_core as core
import mountain_weather_detail as detail
import mountain_weather_mvp as mvp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED_KEYS = {"name": str, "elevation_m": (int, float), "lat": float, "lon": float, "access": str, "region": str}


def run_quietly(func, *args):
    """func(*args) の戻り値と標準出力を返す。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = func(*args)
    return result, out.getvalue()


class TestImports(unittest.TestCase):
    def test_modules_import(self):
        for mod in (core, detail, mvp, terrain):
            self.assertTrue(hasattr(mod, "__name__"))
        self.assertTrue(callable(core.mountain_climb_score))
        self.assertTrue(callable(detail.main))
        self.assertTrue(callable(mvp.main))


class TestMountains(unittest.TestCase):
    def test_required_keys_and_types(self):
        for m in core.MOUNTAINS:
            for key, typ in REQUIRED_KEYS.items():
                self.assertIn(key, m, m.get("name"))
                self.assertIsInstance(m[key], typ, (m.get("name"), key))
            self.assertTrue(30 < m["lat"] < 46 and 128 < m["lon"] < 146, m["name"])   # 日本の範囲
            self.assertTrue(0 < m["elevation_m"] < 4000, m["name"])

    def test_names_unique(self):
        names = [m["name"] for m in core.MOUNTAINS]
        self.assertEqual(len(names), len(set(names)))

    def test_count_matches_terrain_profiles(self):
        # 山数は固定値で書かない: 地形の事前計算 (terrain_profiles.json) と揃っていることを確かめる。
        # 山を追加したら `python precompute_terrain.py 山名` を実行すること(AGENTS.md 参照)。
        with open(os.path.join(ROOT, "terrain_profiles.json"), encoding="utf-8") as f:
            profiles = json.load(f)["profiles"]
        self.assertEqual({m["name"] for m in core.MOUNTAINS}, set(profiles))


class TestScoreFormula(unittest.TestCase):
    # (cloud_pct, ridge_visibility_m, precip_wet_pct, precip_mm) -> 現行の出力 (v1.6.1 時点)
    CASES = [
        ((0, 40000, 0, 0), 100.0),
        ((30, 20000, 20, 2), 81.8),
        ((60, 5000, 50, 8), 56.2),
        ((100, 500, 100, 30), 0.0),
        ((10, None, 0, 0), 97.4),
    ]

    def score(self, cloud, vis, wet, mm):
        return core.mountain_climb_score(cloud_pct=cloud, ridge_visibility_m=vis, precip_wet_pct=wet, precip_mm=mm)

    def test_representative_values(self):
        for args, expected in self.CASES:
            with self.subTest(args=args):
                self.assertEqual(self.score(*args), expected)

    def test_range(self):
        for cloud in (0, 25, 50, 75, 100):
            for wet in (0, 30, 60, 100):
                s = self.score(cloud, 10000, wet, wet / 5)
                self.assertTrue(0.0 <= s <= 100.0, (cloud, wet, s))

    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(core.SCORE_WEIGHTS.values()), 1.0)


class TestCloudCalibrationTable(unittest.TestCase):
    def test_shape(self):
        n_bins = len(core.CLOUD_CALIBRATION_BIN_EDGES)
        self.assertTrue(core.CLOUD_CALIBRATION_TABLE)
        for row in core.CLOUD_CALIBRATION_TABLE:
            with self.subTest(row=row[:3]):
                self.assertEqual(len(row), 5)            # (model, lead_lo, lead_hi, bins, P_ref)
                model, lo, hi, bins, p_ref = row
                self.assertIn(model, ("ecmwf_ifs025", "jma_msm"))
                self.assertLessEqual(lo, hi)
                self.assertEqual(len(bins), n_bins)
                self.assertTrue(all(0.0 <= p <= 1.0 for p in bins))
                self.assertTrue(0.0 < p_ref <= 1.0)

    def test_every_model_has_lead_1(self):
        for model in ("ecmwf_ifs025", "jma_msm"):
            self.assertTrue(any(r[0] == model and r[1] <= 1 <= r[2] for r in core.CLOUD_CALIBRATION_TABLE), model)


class TestDetailCli(unittest.TestCase):
    """診断モードの引数処理 (--list / --mountain)。ネットワークには出ない。"""

    def test_resolve_by_number_and_name(self):
        first = core.MOUNTAINS[0]
        self.assertIs(detail.resolve_mountain("1")[0], first)
        self.assertIs(detail.resolve_mountain(first["name"])[0], first)
        self.assertIsNone(detail.resolve_mountain(str(len(core.MOUNTAINS) + 1))[0])
        self.assertIsNone(detail.resolve_mountain("0")[0])

    def test_ambiguous_name_lists_candidates(self):
        mtn, candidates = detail.resolve_mountain("岳")
        self.assertIsNone(mtn)
        self.assertGreater(len(candidates), 1)

    def test_list_exits_0(self):
        code, out = run_quietly(detail.main, ["--list"])
        self.assertEqual(code, 0)
        self.assertIn(core.MOUNTAINS[0]["name"], out)

    def test_unknown_mountain_exits_2(self):
        code, _ = run_quietly(detail.main, ["--mountain", "存在しない山"])
        self.assertEqual(code, 2)

    def test_fetch_failure_exits_2(self):
        with mock.patch.object(detail, "fetch_forecast", side_effect=requests.exceptions.ConnectionError("offline")):
            code, out = run_quietly(detail.main, ["--mountain", "1"])
        self.assertEqual(code, 2)
        self.assertIn("取得に失敗しました", out)


class TestDetailCustomMountain(unittest.TestCase):
    """診断モードの登録外の山の引数 (--name/--lat/--lon/--elevation)。ネットワークには出ない。"""
    ARGS = ["--name", "テスト山", "--lat", "38.9", "--lon", "140.7", "--elevation", "1600"]

    def test_missing_arguments_exit_2(self):
        code, out = run_quietly(detail.main, ["--name", "テスト山", "--lat", "38.9"])
        self.assertEqual(code, 2)
        self.assertIn("--lon", out)
        self.assertIn("--elevation", out)

    def test_registered_name_is_rejected(self):
        code, out = run_quietly(detail.main, ["--name", core.MOUNTAINS[0]["name"], "--lat", "36", "--lon", "138", "--elevation", "2000"])
        self.assertEqual(code, 2)
        self.assertIn("登録済み", out)

    def test_swapped_lat_lon_exits_2(self):
        code, out = run_quietly(detail.main, ["--name", "テスト山", "--lat", "140.7", "--lon", "38.9", "--elevation", "1600"])
        self.assertEqual(code, 2)
        self.assertIn("範囲外", out)

    def test_cannot_combine_with_mountain_or_list(self):
        self.assertEqual(run_quietly(detail.main, ["--mountain", "1"] + self.ARGS)[0], 2)
        self.assertEqual(run_quietly(detail.main, ["--list"] + self.ARGS)[0], 2)

    def test_runs_with_unregistered_mountain_and_no_terrain(self):
        with mock.patch.object(detail, "fetch_forecast", side_effect=requests.exceptions.ConnectionError("offline")) as fetch:
            code, out = run_quietly(detail.main, self.ARGS)
        self.assertEqual(code, 2)   # 取得失敗(オフライン)。ここでは引数が通って取得まで進むことを見る
        self.assertIn("登録外の山として診断します", out)
        kwargs = fetch.call_args.kwargs
        self.assertIsNone(kwargs["terrain_profile"])
        self.assertEqual((fetch.call_args.args[0], fetch.call_args.args[1]), (38.9, 140.7))

    def test_default_behavior_unchanged(self):
        # 新しい引数を付けないときの --mountain の解決は従来どおり
        self.assertIs(detail.resolve_mountain("1")[0], core.MOUNTAINS[0])


class TestMvpCli(unittest.TestCase):
    """探索モードの山の選別 (--region / --limit)。ネットワークには出ない。"""

    def test_select_pool(self):
        pool, err = mvp.select_pool([], 3)
        self.assertIsNone(err)
        self.assertEqual(pool, core.MOUNTAINS[:3])
        region = core.MOUNTAINS[0]["region"]
        pool, err = mvp.select_pool([region], None)
        self.assertIsNone(err)
        self.assertTrue(pool and all(m["region"] == region for m in pool))

    def test_bad_arguments_exit_2(self):
        for argv in (["--region", "存在しない地域"], ["--limit", "0"]):
            with self.subTest(argv=argv):
                code, _ = run_quietly(mvp.main, argv)
                self.assertEqual(code, 2)

    def test_all_fetches_failed_exits_2(self):
        with mock.patch.object(mvp, "fetch_forecast", side_effect=requests.exceptions.ConnectionError("offline")):
            code, out = run_quietly(mvp.main, ["--limit", "2"])
        self.assertEqual(code, 2)
        self.assertIn("取得失敗", out)
        self.assertNotIn("【対象地域:", out)


class TestOutFile(unittest.TestCase):
    """--out: 出力を UTF-8(BOM付き)でファイルに保存し、画面には1行だけ出す。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "out.txt")

    def read_out(self):
        with open(self.path, "rb") as f:
            raw = f.read()
        self.assertTrue(raw.startswith(codecs.BOM_UTF8), "BOM 付き UTF-8 ではない")
        return raw.decode("utf-8-sig")

    def test_detail_list_to_file(self):
        code, screen = run_quietly(detail.main, ["--list", "--out", self.path])
        self.assertEqual(code, 0)
        self.assertIn(core.MOUNTAINS[0]["name"], self.read_out())
        self.assertEqual(len(screen.strip().splitlines()), 1)
        self.assertTrue(screen.startswith("[OK]"))

    def test_detail_interactive_rejects_out(self):
        code, screen = run_quietly(detail.main, ["--out", self.path])
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.path))
        self.assertIn("--out", screen)

    def test_mvp_failure_to_file(self):
        with mock.patch.object(mvp, "fetch_forecast", side_effect=requests.exceptions.ConnectionError("offline")):
            code, screen = run_quietly(mvp.main, ["--limit", "2", "--out", self.path])
        self.assertEqual(code, 2)
        self.assertIn("取得失敗", self.read_out())
        self.assertEqual(len(screen.strip().splitlines()), 1)
        self.assertTrue(screen.startswith("[NG]"))

    def test_mvp_bad_args_not_written(self):
        code, screen = run_quietly(mvp.main, ["--limit", "0", "--out", self.path])
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.path))
        self.assertIn("--limit", screen)

class TestEnsembleConfidenceGap(unittest.TestCase):
    def test_hours_without_member_data_are_skipped(self):
        """アンサンブルの全メンバーが空の日は確信度0にせず、結果に含めない。"""
        from datetime import date, timedelta
        d_ok, d_gap = date.today() + timedelta(days=3), date.today() + timedelta(days=4)
        times = [f"{d.isoformat()}T{h:02d}:00" for d in (d_ok, d_gap) for h in range(24)]
        hourly = {"time": times}
        for i in range(1, detail.ENSEMBLE_MEMBER_COUNT + 1):
            for var in ("cloud_x", "temp_x", "precipitation"):
                hourly[f"{var}_member{i:02d}"] = [
                    (10.0 + i % 5 if var != "precipitation" else 0.0) if t.startswith(d_ok.isoformat()) else None
                    for t in times]
        sunrise = {d.isoformat(): f"{d.isoformat()}T05:30" for d in (d_ok, d_gap)}
        with mock.patch.object(detail, "fetch_ensemble", return_value={"hourly": hourly}):
            result = detail.compute_ensemble_confidence_by_day(35.0, 137.0, "cloud_x", "temp_x", sunrise)
        self.assertIn(d_ok.isoformat(), result)
        self.assertNotIn(d_gap.isoformat(), result)


if __name__ == "__main__":
    unittest.main()


class TestHttpSessionReuse(unittest.TestCase):
    """get_with_retry が 1 つの requests.Session を使い回し、再試行の動きは従来どおりであること(通信しない)。"""

    def setUp(self):
        patcher = mock.patch.object(core, "_HTTP_SESSION", None)
        patcher.start()
        self.addCleanup(patcher.stop)
        sleep_patcher = mock.patch.object(core.time_module, "sleep")
        self.sleep = sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)

    def _fake_session(self, side_effect):
        session = mock.MagicMock(spec=requests.Session)
        session.get.side_effect = side_effect
        return session

    def test_same_session_reused_across_calls(self):
        resp = mock.MagicMock()
        session = self._fake_session([resp, resp, resp])
        with mock.patch.object(core.requests, "Session", return_value=session) as ctor, \
                mock.patch.object(core.requests, "get", side_effect=AssertionError("requests.get は使わない")):
            for _ in range(3):
                self.assertIs(core.get_with_retry(core.OPEN_METEO_URL, {"latitude": 35.0}), resp)
        ctor.assert_called_once_with()
        self.assertEqual(session.get.call_count, 3)
        self.assertIs(core._http_session(), session)
        for call in session.get.call_args_list:
            self.assertEqual(call.args, (core.OPEN_METEO_URL,))
            self.assertEqual(call.kwargs, {"params": {"latitude": 35.0}, "timeout": 20})
        self.assertEqual(resp.raise_for_status.call_count, 3)
        self.sleep.assert_not_called()

    def test_retry_then_success(self):
        resp = mock.MagicMock()
        err = requests.exceptions.ConnectTimeout("timeout")
        session = self._fake_session([err, err, resp])
        with mock.patch.object(core.requests, "Session", return_value=session):
            result, out = run_quietly(core.get_with_retry, core.OPEN_METEO_URL, {"a": 1})
        self.assertIs(result, resp)
        self.assertEqual(session.get.call_count, 3)
        self.assertEqual([c.args for c in self.sleep.call_args_list], [(2,), (4,)])
        self.assertIn("2秒後にリトライ 1/3", out)
        self.assertIn("4秒後にリトライ 2/3", out)

    def test_all_retries_fail_raises_last_error(self):
        errs = [requests.exceptions.ConnectionError(f"e{i}") for i in range(3)]
        session = self._fake_session(errs)
        with mock.patch.object(core.requests, "Session", return_value=session):
            with self.assertRaises(requests.exceptions.ConnectionError) as ctx:
                run_quietly(core.get_with_retry, core.OPEN_METEO_URL, {"a": 1})
        self.assertIs(ctx.exception, errs[2])
        self.assertEqual(session.get.call_count, 3)
        self.assertEqual([c.args for c in self.sleep.call_args_list], [(2,), (4,)])

    def test_http_error_from_raise_for_status_is_retried(self):
        bad = mock.MagicMock()
        bad.raise_for_status.side_effect = requests.exceptions.HTTPError("503")
        good = mock.MagicMock()
        session = self._fake_session([bad, good])
        with mock.patch.object(core.requests, "Session", return_value=session):
            result, _ = run_quietly(core.get_with_retry, core.OPEN_METEO_URL, {"a": 1})
        self.assertIs(result, good)
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual([c.args for c in self.sleep.call_args_list], [(2,)])


class TestCloudSeaLowCloud(unittest.TestCase):
    """雲海判定は総雲量(cloudcover)ではなく低層雲(cloudcover_low)で「下の雲」を見る(2026-11-14 大菩薩嶺)。"""

    DAY = "2026-11-14"

    def _forecast(self, low, mid, high, total, bands=None, summit_cloud=0.0):
        times = [f"{self.DAY}T{h:02d}:00" for h in (6, 7)]   # 日の出06:00 → 05:30〜07:30 の窓に2時間とも入る
        n = len(times)
        hourly = {"time": times, "cloudcover": [total] * n, "cloudcover_low": [low] * n,
                  "cloudcover_mid": [mid] * n, "cloudcover_high": [high] * n,
                  detail.SUMMIT_VARS["cloudcover"]: [summit_cloud] * n}
        for alt, var in detail.BAND_VARS.items():
            hourly[var] = [(bands or {}).get(alt, 0.0)] * n
        for alt, var in detail.HUMIDITY_VARS.items():
            hourly[var] = [50.0] * n
        return {"hourly": hourly, "_daily_sunrise": {self.DAY: f"{self.DAY}T06:00"}}

    def test_high_cloud_only_is_not_a_cloud_sea(self):
        """山頂は晴れ、高層雲だけ80%以上、下層0% → チャンスなし(旧方式では総雲量で出ていた)。"""
        fc = self._forecast(low=0.0, mid=0.0, high=90.0, total=90.0)
        self.assertEqual(detail.detect_cloud_sea_opportunity(fc, 2057), [])

    def test_low_cloud_deck_is_a_cloud_sea(self):
        fc = self._forecast(low=95.0, mid=0.0, high=0.0, total=95.0)
        got = detail.detect_cloud_sea_opportunity(fc, 2057)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["deck_band"], detail.CLOUD_SEA_LOW_CLOUD_LABEL)
        self.assertEqual(got[0]["deck_cloud_pct"], 95.0)

    def test_low_summit_still_detects(self):
        """山頂より低い固定帯が無い山(筑波山877m)でも、低層雲で判定できる(surface 候補をやめる案では出なくなる)。"""
        fc = self._forecast(low=100.0, mid=0.0, high=0.0, total=100.0)
        self.assertEqual(len(detail.detect_cloud_sea_opportunity(fc, 877)), 2)

    def test_low_cloud_above_summit_is_ignored_below_3000m(self):
        """3000m未満の山で山頂〜3000mの帯が80%以上なら、低層雲は山頂より上の雲かもしれないので使わない。"""
        fc = self._forecast(low=90.0, mid=0.0, high=0.0, total=90.0, bands={3000: 85.0})
        self.assertEqual(detail.detect_cloud_sea_opportunity(fc, 2057), [])
        # 3000m以上の山では山頂より上の固定帯が無いので、この除外はかからない(3000m帯は山頂より下の雲として数える)
        got = detail.detect_cloud_sea_opportunity(fc, 3776)
        self.assertEqual([o["deck_band"] for o in got], ["3000m帯", "3000m帯"])
        # 山頂より上の帯が80%未満なら、3000m未満の山でも低層雲で判定する
        fc = self._forecast(low=90.0, mid=0.0, high=0.0, total=90.0, bands={3000: 40.0})
        self.assertEqual(len(detail.detect_cloud_sea_opportunity(fc, 2057)), 2)


class TestTerrainMajorityWind(unittest.TestCase):
    """活動時間の風向の多数派(terrain.summarize_lift の "from")。同数なら先に出たほう(2026-11-24)。

    set の並びは実行ごと(PYTHONHASHSEED)に変わるので、set から選ぶと同じ予報でも表示が変わっていた。"""

    # 16方位のうち同数の風向がたくさんある並び(西→…の順に各2時間)。set から選べば種によって変わる。
    TIED = [270.0, 0.0, 90.0, 180.0, 45.0, 315.0] * 2

    @staticmethod
    def _lifts(degs):
        return [{"w_ms": 0.1, "slope": 0.1, "drop_m": 100.0, "rel_drop": 1.0, "from_deg": d, "label": "並"} for d in degs]

    def test_single_majority_unchanged(self):
        s = terrain.summarize_lift(self._lifts([0.0, 0.0, 270.0, 270.0, 270.0, 90.0]))
        self.assertEqual(s["from"], "西")

    def test_tie_takes_first_seen(self):
        self.assertEqual(terrain.summarize_lift(self._lifts([0.0, 270.0, 270.0, 0.0]))["from"], "北")
        self.assertEqual(terrain.summarize_lift(self._lifts([270.0, 0.0, 0.0, 270.0]))["from"], "西")
        # 先に出ても数の少ない風向は選ばない。欠けた時間(None)は飛ばす
        self.assertEqual(terrain.summarize_lift(
            [None] + self._lifts([90.0, 180.0, 180.0, 0.0, 0.0]))["from"], "南")

    def test_tie_same_for_every_hash_seed(self):
        code = ("import mountain_terrain as t; "
                f"print(t.COMPASS_16.index(t.summarize_lift([dict(w_ms=0.1, from_deg=d, label='並') for d in {self.TIED}])['from']))")
        got = []
        for seed in ("0", "1", "2", "3"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONUTF8="1")
            proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, capture_output=True,
                                  env=env, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
            got.append(proc.stdout.decode("utf-8").strip())
        self.assertEqual(got, [str(terrain.COMPASS_16.index("西"))] * 4)


class ActivityPeakWording(unittest.TestCase):
    """2026-12-01: 強風の危険信号のもとの風速は「行動時間帯のピーク」と呼ぶ(「日中ピーク」をやめた)。
    稜線帯の古い説明「8-11」は、歴史の記録(「当時は」と書いた所)のほかに残さない。値・定数・`--json-out` の項目は変えない。"""

    def _read(self, rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return fh.read()

    def test_readme_uses_activity_peak(self):
        t = self._read("README.md")
        self.assertNotIn("日中ピーク", t)
        self.assertIn("稜線の強風(行動時間帯のピーク: 日の出の1時間前〜日没の30分後", t)
        self.assertIn("| 強風 | 山頂風速の行動時間帯のピーク | ○ |", t)
        self.assertIn("風は総合スコアに入らない", t)
        self.assertIn("強風の危険信号は、行動時間帯のピークの風速から作る", t)
        self.assertIn("同点のときの並びには稜線風速を使う", t)      # 2026-12-01 返事 1 ウ: 点数ではないが並びには効く
        self.assertIn("`report_data.py` の `rank_key`", t)

    def test_no_old_ridge_window_explanation(self):
        for rel in ("skills/yamabiyori/SKILL.md", "README.md", "AGENTS.md"):
            t = self._read(rel)
            self.assertNotIn("日中ピーク", t, rel)
            self.assertNotIn("稜線帯(8-11時)", t, rel)
        for rel in ("mountain_weather_mvp.py", "mountain_weather_detail.py"):
            t = self._read(rel)
            for old in ("8-11 average", "8-11 ridge", "ridge window (8-11h)"):
                self.assertNotIn(old, t, rel)

    def test_json_field_names_unchanged(self):
        for rel in ("report_data.py", "mountain_weather_mvp.py"):
            t = self._read(rel)
            self.assertIn('"day_peak_wind_ms"', t, rel)
            self.assertIn('"day_peak_wind_hour"', t, rel)



class TestPanoramaTemporaryPoint(unittest.TestCase):
    """一時的な地点の地形だけの展望図(実験 2026-12-01)。76 座の図の既定は変えない。"""

    def test_credit_lines_default_unchanged(self):
        from panorama import draw
        self.assertEqual(draw.credit_lines(False), [" / ".join([draw.CREDIT_TILES, draw.CREDIT_1003, draw.CREDIT_WEATHER]),
                                                    draw.CREDIT_NOTE])

    def test_credit_lines_terrain_only(self):
        from panorama import draw
        lines = draw.credit_lines(False, weather=False, extra=("地形だけの計算。木や建物は入っていない",))
        joined = "\n".join(lines)
        self.assertNotIn("Open-Meteo", joined)
        self.assertNotIn("予報", joined)
        self.assertEqual(lines[-1], "地形だけの計算。木や建物は入っていない")

    def test_local_names_not_in_dictionary_version(self):
        """一時的な地点の辞書は data/local/ にあり、76 座の図の地形の保存の条件(辞書の版)を変えない。"""
        import glob
        from panorama import config
        top = [os.path.basename(p) for p in glob.glob(os.path.join(config.DATA_DIR, "*.json"))]
        self.assertNotIn("temporary_point_names.json", top)
        self.assertTrue(os.path.exists(os.path.join(config.DATA_DIR, "local", "temporary_point_names.json")))

    def test_forced_ids_matches_name_ele_pref(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "experiments", "panorama_adhoc"))
        import adhoc_point
        mats = [{"src": "gsi1003", "id": "gsi359", "name": "武甲山", "ele_m": 1304.0, "pref": "埼玉県"},
                {"src": "gsi1003", "id": "gsi999", "name": "武甲山", "ele_m": 900.0, "pref": "埼玉県"},
                {"src": "MOUNTAINS", "id": "m001", "name": "武甲山", "ele_m": 1304.0}]
        self.assertEqual(adhoc_point.forced_ids(mats, adhoc_point.load_local_names()), {"gsi359": "武甲山"})


class TestPanoramaMustName(unittest.TestCase):
    """一時的な地点の辞書の山(must)は「広く」でも名前を置く。印の無い「そのほか」は従来どおり出さない。"""

    def test_wide_zoom_places_must_only(self):
        from panorama import draw
        items = [{"x": 100.0, "y": 50.0, "tier": 2, "texts": ["武甲山"], "label": "武甲山", "ele_m": 1304.0,
                  "dist_km": 4.4, "must": True},
                 {"x": 900.0, "y": 50.0, "tier": 2, "texts": ["白石山"], "label": "白石山", "ele_m": 1523.0,
                  "dist_km": 22.7}]
        L = draw.layout_names(items, 90, 390)
        self.assertGreaterEqual(L["rows"][0], 0)
        self.assertEqual(L["rows"][1], -1)


class TestPanoramaVExag(unittest.TestCase):
    """縦の強調は既定 1.5 のまま(76 座の図)。1.0 を渡したときだけ「強調なし」の文になる。"""

    def test_default_text_unchanged(self):
        from panorama import draw
        self.assertEqual(draw.credit_lines(False)[1], draw.CREDIT_NOTE)
        self.assertEqual(draw.credit_lines(False, weather=False)[1], draw.CREDIT_NOTE_TERRAIN)

    def test_no_exaggeration_text(self):
        from panorama import draw
        self.assertIn("縦と横は同じ縮尺(強調なし)", draw.credit_lines(False, v_exag=1.0)[1])
        self.assertNotIn("1.5", draw.credit_lines(False, v_exag=1.0)[1])

    def test_render_figure_default_is_1_5(self):
        import inspect
        from panorama import draw
        self.assertEqual(inspect.signature(draw.render_figure).parameters["v_exag"].default, 1.5)


class TestPanoramaOpenDeg(unittest.TestCase):
    """open_deg を省いたときは、ページのデータに openDeg が入らない(76 座の図の開き方は従来どおり)。"""

    def test_js_falls_back_without_open_deg(self):
        from panorama import draw
        self.assertIn("deg=D.openDeg||(W>=D.openWideZoom?90:45)", draw.JS39)

    def test_auto_rule_threshold(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "experiments", "panorama_adhoc"))
        import adhoc_point
        self.assertEqual(adhoc_point.STEEP_DEG, 8.0)

    def test_steep_max_uses_open_window(self):
        """案 A は開く方角 ±45° のいちばん高い所で決める(2026-12-02 利用者の決定)。後ろの足もとの高い所は数えない。"""
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "experiments", "panorama_adhoc"))
        import numpy as np
        import adhoc_point
        az = np.arange(0.0, 360.1, 0.1)
        top = np.full(az.shape, 2.0)
        top[np.abs(az - 180.0) < 1.0] = 16.0      # 後ろ(南)の足もと
        top[np.abs(az - 20.0) < 1.0] = 5.0        # 開く方角(北 0°)の ±45° の中
        self.assertEqual(adhoc_point.STEEP_HALF_DEG, 45.0)
        deg, where = adhoc_point.steep_max(az, top, 0.0)
        self.assertAlmostEqual(deg, 5.0)
        self.assertLess(abs(where - 20.0), 1.0)
        deg, _ = adhoc_point.steep_max(az, top, 350.0)   # 0° をまたぐ範囲
        self.assertAlmostEqual(deg, 5.0)
        deg, _ = adhoc_point.steep_max(az, top, 180.0)
        self.assertAlmostEqual(deg, 16.0)


class TestPanoramaLocalPoint(unittest.TestCase):
    """一時的な辞書の、表に無い山(point を持つ山。例: 雨ヶ岳)は、材料に足したときだけ名前を必ず出す山になる。"""

    def _mod(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "experiments", "panorama_adhoc"))
        import adhoc_point
        return adhoc_point

    def test_point_entry_becomes_material(self):
        ap = self._mod()
        local = [{"display": "雨ヶ岳", "point": {"lat": 35.434, "lon": 138.5588, "ele_m": 1771.5}}]
        mats = ap.local_materials(local, [])
        self.assertEqual(len(mats), 1)
        self.assertEqual(mats[0]["id"], "local:雨ヶ岳")
        self.assertEqual(ap.forced_ids(mats, local), {"local:雨ヶ岳": "雨ヶ岳"})

    def test_point_entry_ignored_without_material(self):
        ap = self._mod()
        local = [{"display": "雨ヶ岳", "point": {"lat": 35.434, "lon": 138.5588, "ele_m": 1771.5}}]
        self.assertEqual(ap.forced_ids([], local), {})


class TestPanoramaLineOfSight(unittest.TestCase):
    """一時的な地点の図の、視線の途中の雲(段ごとの最大を重ね合わせる)と判定(2026-12-02 の決まり)。"""

    def _mod(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "experiments", "panorama_adhoc"))
        import adhoc_point
        return adhoc_point

    def test_overlay_by_interval(self):
        ap = self._mod()
        lv = [(800.0, 50.0), (1500.0, 50.0), (3100.0, 50.0)]
        r = ap.los_clouds(lv, lv, 900.0, 3000.0, fracs=(0.1, 0.9))
        # 2 点とも同じ段のあいだ(1500〜3100)にあれば 1 つにまとめる(50%)。別の段なら 1 −(0.5 × 0.5)= 75%
        self.assertEqual(len(r["groups"]), 2)
        self.assertEqual(r["combined"], 75.0)

    def test_below_ground_levels_dropped(self):
        ap = self._mod()
        hourly = {"cloudcover_1000hPa": [90], "geopotential_height_1000hPa": [140],
                  "cloudcover_925hPa": [10], "geopotential_height_925hPa": [800]}
        self.assertEqual(ap.valid_levels(hourly, 0, 507.0), [(800.0, 10.0)])

    def test_judge_uses_low_cloud_only_across_layer(self):
        ap = self._mod()
        los = {"combined": 40.0}
        self.assertEqual(ap.judge(los, 96, 839.0, 3776.0)["class"], "隠れる")
        self.assertEqual(ap.judge(los, 96, 839.0, 1997.0)["class"], "かすむ")

