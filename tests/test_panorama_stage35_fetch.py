"""展望図の実証 段階3.5 第A部(予報の取り方)のテスト。通信しない。座標は作り物(小数 3 桁まで)。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
import stage35_fetch as f  # noqa: E402


class TestGridAndNames(unittest.TestCase):
    def test_grid_108_points(self):
        g = f.grid_points(35.5, 138.5)
        self.assertEqual(len(g), 108)
        self.assertEqual(sorted({p["az"] for p in g})[:3], [0.0, 10.0, 20.0])
        self.assertEqual({p["dist_km"] for p in g}, {20.0, 50.0, 100.0})
        north100 = next(p for p in g if p["az"] == 0.0 and p["dist_km"] == 100.0)
        self.assertAlmostEqual(north100["lon"], 138.5, places=6)
        self.assertAlmostEqual(north100["lat"] - 35.5, 100.0 / 111.0, places=1)

    def test_grid_coarser(self):
        self.assertEqual(len(f.grid_points(35.5, 138.5, az_step=20.0, dists_km=(20.0, 50.0))), 36)

    def test_parse_photo_name(self):
        p = f.parse_photo_name("20000102_031500_35.123_139.456.jpg")
        self.assertEqual(p, {"date": "2000-01-02", "time": "03:15", "lat": 35.123, "lon": 139.456})
        self.assertIsNone(f.parse_photo_name("note.txt"))

    def test_group_viewpoints_100m(self):
        photos = [{"n": 1, "date": "2000-01-01", "lat": 35.0, "lon": 139.0},
                  {"n": 2, "date": "2000-01-01", "lat": 35.0, "lon": 139.001},    # 約 91m
                  {"n": 3, "date": "2000-01-01", "lat": 35.002, "lon": 139.0},    # 約 220m
                  {"n": 4, "date": "2000-01-02", "lat": 35.0, "lon": 139.0}]      # 別の日
        g = f.group_viewpoints(photos)
        self.assertEqual([v["photos"] for v in g], [[1, 2], [3], [4]])

    def test_hours_for(self):
        self.assertEqual(f.hours_for("2000-01-01", ["05:10", "05:43", "11:29", "06:30", "23:50"]),
                         ["2000-01-01T05:00", "2000-01-01T06:00", "2000-01-01T07:00", "2000-01-01T11:00",
                          "2000-01-01T23:00"])


class TestRequest(unittest.TestCase):
    def test_params_one_day(self):
        p = f.params_for(35.0, 139.0, "jma_msm", "2000-01-01")
        self.assertEqual(p["start_date"], p["end_date"])
        self.assertNotIn("past_days", p)
        self.assertNotIn("forecast_days", p)
        self.assertIn("geopotential_height_700hPa", p["hourly"])
        self.assertIn("cloudcover_700hPa", p["hourly"])
        self.assertIn("visibility", p["hourly"])
        self.assertAlmostEqual(core.request_weight(p), 1.9)

    def _msm(self, low=10, lvl=20, n=3):
        h = {"time": [f"2000-01-01T{i:02d}:00" for i in range(n)]}
        for v in f.CLOUD_VARS:
            h[v] = [low] * n
        for v in f.LEVEL_CLOUD_VARS:
            h[v] = [lvl] * n
        return {"hourly": h, "elevation": 500.0, "latitude": 35.0, "longitude": 139.0}

    def test_needs_ecmwf(self):
        m = self._msm()
        self.assertFalse(f.needs_ecmwf(m, ["2000-01-01T01:00"]))
        m["hourly"]["cloudcover_600hPa"][1] = None
        self.assertTrue(f.needs_ecmwf(m, ["2000-01-01T01:00"]))
        self.assertFalse(f.needs_ecmwf(m, ["2000-01-01T00:00"]))
        self.assertTrue(f.needs_ecmwf(m, ["2000-01-01T05:00"]))
        self.assertTrue(f.needs_ecmwf(None, ["2000-01-01T00:00"]))

    def test_merge35_fills_from_ecmwf(self):
        m = self._msm(low=10)
        m["hourly"]["cloudcover_low"][2] = None
        e = self._msm(low=77)
        out = f.merge35(m, e)
        self.assertEqual(out["cloudcover_low"], [10, 10, 77])
        self.assertEqual(out["_model"], ["MSM", "MSM", "ECMWF"])
        self.assertEqual(out["_grid_elevation_m"], 500.0)
        self.assertEqual(out["visibility"], [None, None, None])   # MSM にも ECMWF の作り物にも無い

    def test_merge35_msm_only(self):
        out = f.merge35(self._msm(), None)
        self.assertEqual(out["_model"], ["MSM"] * 3)


if __name__ == "__main__":
    unittest.main()
