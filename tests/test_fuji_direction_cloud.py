"""実験 experiments/fuji_direction_cloud の計算の部分(線の高さ・線の区切り・高さの雲・時刻ごとの線の雲・見込みの分け方)。通信しない。"""
import importlib.util
import math
import os
import unittest

import fuji_view
import mountain_weather_core as core
from biyori_map import base as B

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "fuji_direction_cloud", os.path.join(ROOT, "experiments", "fuji_direction_cloud", "fuji_direction_cloud.py"))
FD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FD)


def hourly(date, values_by_hour, levels=((850, 1500.0), (700, 3000.0), (600, 4200.0))):
    """合成の 1 マスの応答: values_by_hour = {時: {気圧面: 雲量}}(書かない面は 0)。6〜15 時をそろえる。"""
    h = {"time": []}
    for p, _ in levels:
        h[f"cloudcover_{p}hPa"] = []
        h[f"geopotential_height_{p}hPa"] = []
    for hour in range(6, 16):
        h["time"].append(f"{date}T{hour:02d}:00")
        for p, z in levels:
            h[f"cloudcover_{p}hPa"].append(values_by_hour.get(hour, {}).get(p, 0))
            h[f"geopotential_height_{p}hPa"].append(z)
    return h


class RayHeight(unittest.TestCase):
    def test_ends_are_the_two_heights(self):
        self.assertAlmostEqual(FD.ray_height_m(1500.0, 3776.0, 0.0, 80000.0), 1500.0)
        self.assertAlmostEqual(FD.ray_height_m(1500.0, 3776.0, 80000.0, 80000.0), 3776.0)

    def test_middle_drop_by_hand(self):
        # 100 km の真ん中: まっすぐなら 2000 m。丸みと屈折(k=0.13)で 0.87 × 50000² / (2 × 6371000) = 170.7 m 下がる
        self.assertAlmostEqual(FD.ray_height_m(1000.0, 3000.0, 50000.0, 100000.0), 2000.0 - 170.7, places=0)

    def test_zero_distance(self):
        self.assertEqual(FD.ray_height_m(1200.0, 3776.0, 0.0, 0.0), 1200.0)


class LineSamples(unittest.TestCase):
    def test_ends_are_the_viewer_and_target_cells(self):
        view, fuji = (35.6251, 138.5953), (35.3606, 138.7274)
        s = FD.line_samples(view, fuji, 2000.0, 3776.0)
        self.assertEqual(s[0][0], B.cell_id(*view, 0.25))
        self.assertEqual(s[-1][0], B.cell_id(*fuji, 0.25))
        self.assertAlmostEqual(s[0][1], 2000.0)
        self.assertAlmostEqual(s[-1][1], 3776.0)
        self.assertAlmostEqual(s[-1][2], FD.distance_km(*view, *fuji), places=6)
        self.assertEqual(len(s), math.ceil(FD.distance_km(*view, *fuji)) + 1)   # 1 km ごと・両端を含む

    def test_distance_and_bearing_match_fuji_view_json(self):
        # fuji_view.json の距離・方位(地形の実験の値)と、ここでの計算が近いこと(59 座の全部)
        m = {x["id"]: x for x in core.MOUNTAINS}
        fuji = m[FD.FUJI_ID]
        doc = fuji_view.load()["mountains"]
        ids = fuji_view.visible_ids()
        self.assertEqual(len(ids), 59)
        for mid in ids:
            d = FD.distance_km(m[mid]["lat"], m[mid]["lon"], fuji["lat"], fuji["lon"])
            az = FD.bearing_deg(m[mid]["lat"], m[mid]["lon"], fuji["lat"], fuji["lon"])
            self.assertLess(abs(d - doc[mid]["dist_km"]), 1.0, mid)
            self.assertLess(abs((az - doc[mid]["az_deg"] + 180) % 360 - 180), 1.0, mid)


class CloudAtHeight(unittest.TestCase):
    def test_interpolates_between_levels(self):
        h = hourly("2026-12-12", {6: {850: 40, 700: 0}})
        self.assertAlmostEqual(FD.cloud_at_height(h, 0, 2250.0), 20.0)
        self.assertAlmostEqual(FD.cloud_at_height(h, 0, 1500.0), 40.0)

    def test_levels_below_the_ground_are_not_used(self):
        h = hourly("2026-12-12", {6: {850: 90, 700: 10}})
        self.assertAlmostEqual(FD.cloud_at_height(h, 0, 1500.0, ground=2000.0), 10.0)   # 850 hPa(1500 m)は地面より下

    def test_no_levels_is_none(self):
        self.assertIsNone(FD.cloud_at_height({"time": ["2026-12-12T06:00"]}, 0, 1500.0))


class LineHoursAndClassify(unittest.TestCase):
    def setUp(self):
        self.date = "2026-12-12"
        # 2 マス。g1 は 6〜9 時に 3000 m の雲 80 %、g2 はずっと雲なし
        self.docs = {"g1": {"hourly": hourly(self.date, {k: {700: 80} for k in range(6, 10)}), "elevation": 500.0},
                     "g2": {"hourly": hourly(self.date, {}), "elevation": 500.0}}
        self.samples = [("g2", 2000.0, 0.0), ("g1", 3000.0, 10.0), ("g1", 3500.0, 20.0)]

    def test_max_over_the_line_for_each_hour(self):
        per = FD.line_hours(self.samples, self.docs, self.date)
        self.assertEqual(len(per), 10)
        self.assertEqual(per[:4], [80.0] * 4)
        self.assertEqual(per[4:], [0.0] * 6)
        self.assertEqual(FD.classify(per), (FD.LIKELY, 6))
        self.assertEqual(FD.clear_hours_text(per), "10・11・12・13・14・15 時")

    def test_missing_cell_or_hour_is_unknown(self):
        self.assertIsNone(FD.line_hours(self.samples + [("g9", 3600.0, 30.0)], self.docs, self.date))
        short = {"g1": {"hourly": {k: v[:5] for k, v in self.docs["g1"]["hourly"].items()}}, "g2": self.docs["g2"]}
        self.assertIsNone(FD.line_hours(self.samples, short, self.date))
        self.assertEqual(FD.classify(None), (FD.UNKNOWN, None))
        self.assertEqual(FD.classify([0.0] * 9 + [None]), (FD.UNKNOWN, None))

    def test_band_counts_cloud_anywhere_between_the_two_heights(self):
        # 線の高さ(2000・3000・3500 m)では g2 に雲は無いが、g2 の 850 hPa(1500 m)は帯 1400〜3776 m の中
        docs = dict(self.docs)
        docs["g2"] = {"hourly": hourly(self.date, {k: {850: 50} for k in range(6, 16)}), "elevation": 500.0}
        self.assertEqual(FD.line_hours(self.samples, docs, self.date)[4:], [33.3] * 6)       # 線の高さ 2000 m の補間は 50 × (1 − 500/1500) = 33.3 %
        band = FD.band_hours(self.samples, docs, self.date, 1400.0, 3776.0)
        self.assertEqual(band[:4], [80.0] * 4)
        self.assertEqual(band[4:], [50.0] * 6)
        self.assertEqual(FD.classify(band), (FD.UNLIKELY, 0))
        self.assertIsNone(FD.band_hours(self.samples + [("g9", 3600.0, 30.0)], docs, self.date, 1400.0))

    def test_band_cloud_uses_the_two_ends_and_the_levels_inside(self):
        h = hourly(self.date, {6: {850: 20, 700: 70, 600: 10}})
        self.assertAlmostEqual(FD.band_cloud(h, 0, 1600.0, 2800.0), 20 + 50 * 1300 / 1500)   # 上の端の補間(帯の中に面が無い)
        self.assertEqual(FD.band_cloud(h, 0, 1600.0, 3776.0), 70)                            # 700 hPa(3000 m)が帯の中
        self.assertIsNone(FD.band_cloud({"time": [f"{self.date}T06:00"]}, 0, 1000.0, 3776.0))

    def test_points_below_the_lowest_level_are_counted(self):
        # 地面 1600 m のマスでは 850 hPa(1500 m)を使えず、いちばん下は 700 hPa(3000 m)。2000 m の点は測れない
        docs = {"g1": {"hourly": hourly(self.date, {}), "elevation": 1600.0}}
        self.assertTrue(FD.below_lowest_level(docs["g1"]["hourly"], 0, 2000.0, 1600.0))
        self.assertFalse(FD.below_lowest_level(docs["g1"]["hourly"], 0, 3200.0, 1600.0))
        self.assertEqual(FD.clamped_points([("g1", 2000.0, 0.0), ("g1", 3200.0, 1.0), ("g9", 100.0, 2.0)], docs, self.date), 1)

    def test_thresholds(self):
        clear, cloudy = 0.0, 90.0
        self.assertEqual(FD.classify([clear] * 10)[0], FD.LIKELY)
        self.assertEqual(FD.classify([clear] * 5 + [cloudy] * 5)[0], FD.LIKELY)
        self.assertEqual(FD.classify([clear] * 4 + [cloudy] * 6)[0], FD.MAYBE)
        self.assertEqual(FD.classify([clear] + [cloudy] * 9)[0], FD.MAYBE)
        self.assertEqual(FD.classify([cloudy] * 10), (FD.UNLIKELY, 0))
        self.assertEqual(FD.classify([29.9] * 10)[0], FD.LIKELY)     # 30 % 未満が「少ない」
        self.assertEqual(FD.classify([30.0] * 10)[0], FD.UNLIKELY)


if __name__ == "__main__":
    unittest.main()
