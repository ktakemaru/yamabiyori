"""実験 experiments/fuji_visible の計算の部分(丸みと屈折の式・見通しの判定・粗い見込み)。通信しない・標高タイルを読まない。"""
import importlib.util
import math
import os
import unittest

import mountain_terrain as mt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("fuji_visible", os.path.join(ROOT, "experiments", "fuji_visible", "fuji_visible.py"))
FV = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FV)


class CurvatureAndRefraction(unittest.TestCase):
    def test_same_formula_as_the_terrain_module(self):
        for obs, tgt, d in ((1000.0, 3776.0, 60000.0), (2800.0, 3776.0, 150000.0), (0.0, 0.0, 1000.0)):
            self.assertAlmostEqual(FV.apparent_angle_deg(obs, tgt, d), mt.apparent_elevation_angle_deg(obs, tgt, d), places=12)

    def test_drop_by_hand(self):
        # 100km 先・同じ高さ: 丸みで下がる高さ d²/2R = 784.8m、屈折 k=0.13 で 0.87 倍 = 682.8m
        d = 100000.0
        drop = 0.87 * d * d / (2 * 6371000.0)
        self.assertAlmostEqual(drop, 682.8, places=1)
        self.assertAlmostEqual(FV.apparent_angle_deg(0.0, 0.0, d), math.degrees(math.atan2(-drop, d)), places=12)
        self.assertLess(FV.apparent_angle_deg(0.0, 0.0, d, k=0.0), FV.apparent_angle_deg(0.0, 0.0, d))     # 屈折が無いと、もっと下がる

    def test_far_low_target_goes_below_the_horizon(self):
        self.assertLess(FV.apparent_angle_deg(1000.0, 3776.0, 300000.0), FV.apparent_angle_deg(1000.0, 3776.0, 100000.0))


class LineOfSight(unittest.TestCase):
    def test_flat_ground_is_clear(self):
        c = FV.clearance_deg(1000.0, 3776.0, 50000.0, [10000.0, 20000.0, 30000.0], [500.0, 500.0, 500.0])
        self.assertGreater(c, 0)

    def test_a_ridge_blocks(self):
        # 視点 1000m・2km 先に 1300m の尾根: 尾根の見かけの仰角 約 8.5° > 富士山(60km 先)約 2.4°
        c = FV.clearance_deg(1000.0, 3776.0, 60000.0, [2000.0, 30000.0], [1300.0, 500.0])
        self.assertLess(c, 0)

    def test_the_target_slope_is_not_an_obstacle(self):
        # 的の手前 5% より奥(的そのものの斜面)は数えない
        c = FV.clearance_deg(1000.0, 3776.0, 20000.0, [10000.0, 19500.0], [800.0, 3770.0])
        self.assertGreater(c, 0)

    def test_missing_height_is_undecided(self):
        self.assertTrue(math.isnan(FV.clearance_deg(1000.0, 3776.0, 50000.0, [10000.0, 20000.0], [500.0, float("nan")])))


class Rough(unittest.TestCase):
    AZ = [i * 22.5 for i in range(16)]

    def test_horizon_is_interpolated(self):
        h = [float(i) for i in range(16)]
        self.assertAlmostEqual(FV.horizon_at(self.AZ, h, 11.25), 0.5)
        self.assertAlmostEqual(FV.horizon_at(self.AZ, h, 348.75), 7.5)       # 337.5°(15)と 0°(0)のあいだ
        self.assertIsNone(FV.horizon_at(self.AZ, [None] + h[1:], 10.0))

    def test_rough_labels(self):
        self.assertEqual(FV.rough(1.0, -2.0), "見える見込み")
        self.assertEqual(FV.rough(1.0, 0.98), "隠れる見込み")                # 余裕 0.05° に届かない
        self.assertEqual(FV.rough(1.0, None), "未確認")


if __name__ == "__main__":
    unittest.main()
