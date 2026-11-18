"""展望図の実証 段階3 の天気の重ね合わせの部品のテスト(通信しない。作った値だけを使い、実在の地点・日付を指さない)。

- stage3_weather: 判定の 3 通り、空の背景、雲海、モデルの合わせ方、facts.md と表の一致
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import stage3_weather as w  # noqa: E402


# ---------------------------------------------------------------------------
# stage3_weather
# ---------------------------------------------------------------------------
class Judge(unittest.TestCase):
    def test_three_thresholds(self):
        self.assertEqual([w.judge_peak(49.9, t) for t in w.THRESHOLDS], [w.CLOUDED, w.VISIBLE, w.VISIBLE])
        self.assertEqual([w.judge_peak(50.0, t) for t in w.THRESHOLDS], [w.CLOUDED, w.CLOUDED, w.VISIBLE])
        self.assertEqual([w.judge_peak(70.0, t) for t in w.THRESHOLDS], [w.CLOUDED] * 3)
        self.assertEqual(w.judge_peak(0.0, 30.0), w.VISIBLE)

    def test_unknown(self):
        self.assertEqual(w.judge_peak(None, 50.0), w.UNKNOWN)
        self.assertEqual(w.judge_peak(float("nan"), 50.0), w.UNKNOWN)
        self.assertEqual(w.judge_sky(None, 50.0), w.SKY_UNKNOWN)
        self.assertIsNone(w.viewer_in_cloud(None, 50.0))

    def test_sky(self):
        self.assertEqual(w.sky_cover(10, 65), 65)
        self.assertEqual(w.sky_cover(None, 20), 20)
        self.assertIsNone(w.sky_cover(None, None))
        self.assertEqual(w.judge_sky(65, 50.0), w.SKY_WHITE)
        self.assertEqual(w.judge_sky(0, 30.0), w.SKY_BLUE)

    def test_draw_threshold_is_middle(self):
        self.assertEqual(w.DRAW_THRESHOLD, sorted(w.THRESHOLDS)[1])
        self.assertEqual(w.DRAW_SKY_HALF_WIDTH, sorted(w.SKY_HALF_WIDTHS)[1])


class SkyByAzimuth(unittest.TestCase):
    def test_no_interpolation_and_max_on_overlap(self):
        azs, vals = w.sky_by_azimuth([{"az": 10.0, "sky_cover": 20}, {"az": 13.0, "sky_cover": 70},
                                      {"az": 100.0, "sky_cover": None}], 2.0, step=1.0)
        self.assertEqual(vals[10], 20)
        self.assertEqual(vals[12], 70)          # 両方の範囲 → 大きいほう
        self.assertIsNone(vals[50])            # 山の無い方角
        self.assertIsNone(vals[100])           # 予報の無い山

    def test_wraps_north(self):
        azs, vals = w.sky_by_azimuth([{"az": 359.0, "sky_cover": 40}], 2.0, step=1.0)
        self.assertEqual(vals[0], 40)
        self.assertEqual(vals[1], 40)
        self.assertIsNone(vals[2])


class CloudSea(unittest.TestCase):
    def test_band_below_viewer(self):
        d = w.cloud_sea_decks(2100.0, 10, {1000: 90, 2000: 5, 3000: 0}, 80.0)
        self.assertEqual(d, [("1000m帯", 90)])

    def test_band_not_below_enough_is_ignored(self):
        self.assertEqual(w.cloud_sea_decks(2050.0, None, {1000: 0, 2000: 95, 3000: 0}, 80.0), [])

    def test_low_cloud_guard(self):
        # 視点と 3000m の間の帯が雲の段なら、低層雲は頭上かもしれないので使わない(本体と同じ守り)
        self.assertEqual(w.cloud_sea_decks(2100.0, 90, {1000: 10, 2000: 10, 3000: 85}, 80.0), [])
        self.assertEqual(w.cloud_sea_decks(2100.0, 90, {1000: 10, 2000: 10, 3000: 10}, 80.0), [("低層雲", 90)])


class MergeModels(unittest.TestCase):
    def test_msm_first_then_ecmwf_by_time(self):
        msm = {"hourly": {"time": ["t0", "t1", "t2"], "cloudcover": [10, None, None], "precipitation": [0.0, None, None]}}
        ec = {"hourly": {"time": ["t1", "t2", "t3"], "cloudcover": [40, 50, 60]}}
        m = w.merge_models(msm, ec)
        self.assertEqual(m["time"], ["t0", "t1", "t2"])
        self.assertEqual(m["cloudcover"], [10, 40, 50])
        self.assertEqual(m["precipitation_msm"], [0.0, None, None])


def fake_rows():
    def r(label, raw, mid, high):
        skyc = w.sky_cover(mid, high)
        return {"label": label, "row_id": label, "summit_cloud_raw": raw, "mid": mid, "high": high,
                "judge": {str(int(t)): w.judge_peak(raw, t) for t in w.THRESHOLDS},
                "sky_judge": {str(int(t)): w.judge_sky(skyc, t) for t in w.THRESHOLDS}}
    return [r("山A", 0, 0, 65), r("山B", 72, 10, 0), r("山C", None, None, None)]


class Facts(unittest.TestCase):
    def test_line_format(self):
        rows = fake_rows()
        self.assertEqual(w.fact_line(rows[0]), "山A: 見える見込み(山頂の高さの雲量 0%)。背景は白い見込み(中層雲 0%・高層雲 65%)")
        self.assertIn("分からない", w.fact_line(rows[2]))

    def test_roundtrip_matches_table(self):
        rows = fake_rows()
        text = "## 節\n- 視点: 視点の高さの雲量 0%\n" + "\n".join("- " + w.fact_line(r) for r in rows) + "\n"
        self.assertEqual(w.check_facts(text, {"節": rows}), [])

    def test_detects_mismatch(self):
        rows = fake_rows()
        text = "## 節\n" + "\n".join("- " + w.fact_line(r) for r in rows) + "\n"
        bad = text.replace("雲量 72%", "雲量 27%")
        self.assertTrue(w.check_facts(bad, {"節": rows}))
        missing = "## 節\n- " + w.fact_line(rows[0]) + "\n"
        self.assertTrue(w.check_facts(missing, {"節": rows}))


if __name__ == "__main__":
    unittest.main()
