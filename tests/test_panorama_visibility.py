"""展望図の実証 段階1.5 の「見えている高さ」(experiments/panorama/visibility.py)のテスト。通信しない。

地形は作ったもの(平地に円すいの山)。座標は作った値で、実在の地点ではない。
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "panorama"))

import geometry as g  # noqa: E402
import visibility as vis  # noqa: E402
from mountain_terrain import vincenty_direct  # noqa: E402

LAT0, LON0 = 36.0, 138.0
VIEWER = {"lat": LAT0, "lon": LON0, "ele_m": 0.0}
AZ = 90.0


def cone_fn(cones):
    """cones: [(lat, lon, 高さ m, 半径 m)]。平地(0m)に円すいを足した標高関数(重なりは大きい方)。"""
    def fn(lat, lon):
        h = 0.0
        for la, lo, height, radius in cones:
            d, _ = g.vincenty_inverse(la, lo, lat, lon)
            h = max(h, height * (1 - d / radius))
        return h
    return fn


def point_at(d_m):
    return vincenty_direct(LAT0, LON0, AZ, d_m)


def summit(d_m, ele):
    lat, lon = point_at(d_m)
    return {"lat": lat, "lon": lon, "ele_m": ele}


class TestOneBigMountain(unittest.TestCase):
    """平地に大きな円すいが 1 つだけ: 自分の斜面で「見えている高さ」が小さくならない。"""

    def setUp(self):
        self.d = 20000.0
        self.h = 2000.0
        lat, lon = point_at(self.d)
        self.fn = cone_fn([(lat, lon, self.h, 6000.0)])
        self.prof = vis.ray_profile(VIEWER, summit(self.d, self.h), self.fn)
        self.geom_deg = math.degrees(math.atan(self.h / self.d))   # 平らな地球での目安 約 5.7°

    def test_saddle_method_sees_whole_mountain(self):
        r = vis.visible_height(self.prof, vis.METHODS["saddle_20m"])
        self.assertEqual(r["stop"], "viewer")          # 視点まで下り続けた(ほかの山が無い)
        self.assertIsNone(r["visible_deg"])            # 外した残りに地形が無い → 判定できない
        r = vis.visible_height(self.prof, vis.METHODS["fixed_5km"])
        self.assertTrue(r["visible"])
        # 5km 外すと、手前に残るのは山すその低いところだけ。見えている高さは山の高さの大半
        self.assertGreater(r["visible_deg"], 0.6 * self.geom_deg)
        self.assertGreater(r["visible_m"], 0.6 * self.h)

    def test_stage1_margin_is_small_for_same_mountain(self):
        # 段階1と同じ外し方(300m)では、自分の斜面と比べるので小さい。新しい外し方より桁違いに小さい
        old = vis.visible_height(self.prof, vis.METHODS["stage1_300m"])
        new = vis.visible_height(self.prof, vis.METHODS["fixed_5km"])
        self.assertTrue(old["visible"])
        self.assertLess(old["visible_deg"], 0.2 * new["visible_deg"])
        # 段階1の geometry.target_visibility と同じ値になる(外し方 300m・同じ刻み)
        s1 = g.target_visibility(VIEWER, summit(self.d, self.h), self.fn)
        self.assertAlmostEqual(old["visible_deg"], s1["margin_deg"], places=6)

    def test_saddle_with_flat_plain_in_front(self):
        # 平地の上の視点からだと「ほかの山」が無いので、視点を少し高い台地に置いて比べる
        fn = cone_fn([(point_at(self.d)[0], point_at(self.d)[1], self.h, 6000.0),
                      (LAT0, LON0, 50.0, 3000.0)])
        v = {"lat": LAT0, "lon": LON0, "ele_m": 50.0}
        prof = vis.ray_profile(v, summit(self.d, self.h), fn)
        r = vis.visible_height(prof, vis.METHODS["saddle_20m"])
        self.assertEqual(r["stop"], "saddle")
        self.assertTrue(r["visible"])
        self.assertGreater(r["visible_deg"], 0.8 * self.geom_deg)


class TestHillInFront(unittest.TestCase):
    """手前に別の山を置くと、その分だけ見えている高さが減る。高くすると隠れる。"""

    def run_case(self, front_h):
        d, h = 30000.0, 2000.0
        big = (*point_at(d), h, 2500.0)              # 裾の半径 2.5km(手前 3km を外せば斜面は残らない)
        cones = [big, (LAT0, LON0, 80.0, 2000.0)]          # 視点は低い台地(80m)の上
        if front_h:
            cones.append((*point_at(12000.0), front_h, 3000.0))
        fn = cone_fn(cones)
        v = {"lat": LAT0, "lon": LON0, "ele_m": 80.0}
        prof = vis.ray_profile(v, summit(d, h), fn)
        return {k: vis.visible_height(prof, m) for k, m in vis.METHODS.items()}, prof

    def test_front_hill_reduces_and_hides(self):
        base, _ = self.run_case(0)
        low, prof_low = self.run_case(400.0)
        high, _ = self.run_case(1500.0)
        for name in ("fixed_3km", "fixed_5km", "frac_10pct", "saddle_20m", "saddle_50m"):
            self.assertTrue(base[name]["visible"], name)
            self.assertTrue(low[name]["visible"], name)
            self.assertLess(low[name]["visible_deg"], base[name]["visible_deg"] - 0.5, name)
            # 減った分は、手前の山の見上げ角とおおむね同じ
            front_ang = low[name]["other_max_angle_deg"]
            self.assertAlmostEqual(low[name]["visible_deg"], prof_low["summit_angle_deg"] - front_ang, places=9)
            self.assertAlmostEqual(low[name]["other_at_km"], 12.0, delta=0.3, msg=name)
            self.assertFalse(high[name]["visible"], name)       # 高い手前の山で隠れる
            self.assertLess(high[name]["visible_m"], 0.0, name)


class TestTwoSummits(unittest.TestCase):
    """2 つの頂を持つ山: 主峰の手前 2km に低い肩(前衛峰)があり、その間に鞍部がある。

    距離で外す測り方(手前 3km)は肩を「その山自身」として外す。
    形で外す測り方(最初の鞍部まで)は、肩を「ほかの山」として残すので、見えている高さが小さくなる。
    """

    def test_shoulder_kept_by_saddle_removed_by_distance(self):
        d, h = 25000.0, 2000.0
        cones = [(*point_at(d), h, 2500.0), (*point_at(d - 2000.0), 1700.0, 2000.0),
                 (LAT0, LON0, 20.0, 2000.0)]
        fn = cone_fn(cones)
        v = {"lat": LAT0, "lon": LON0, "ele_m": 20.0}
        prof = vis.ray_profile(v, summit(d, h), fn)
        by_dist = vis.visible_height(prof, vis.METHODS["fixed_3km"])
        by_shape = vis.visible_height(prof, vis.METHODS["saddle_20m"])
        self.assertEqual(by_shape["stop"], "saddle")
        # 形の測り方は鞍部(主峰の手前 約 1.1〜1.3km)で止まり、肩が「ほかの山」になる
        self.assertLess(by_shape["excluded_m"], 2000.0)
        self.assertAlmostEqual(by_shape["other_at_km"], (d - 2000.0) / 1000.0, delta=0.2)
        # 距離の測り方は肩を外すので、手前は平地だけ
        self.assertGreater(by_dist["visible_deg"], by_shape["visible_deg"] + 0.5)
        self.assertTrue(by_shape["visible"])

    def test_tolerance_skips_small_bumps(self):
        # 斜面の途中の小さなこぶ(10m)は、遊び 20m なら鞍部と見なさない
        d, h = 25000.0, 2000.0

        def fn(lat, lon):
            base = cone_fn([(*point_at(d), h, 5000.0), (LAT0, LON0, 20.0, 2000.0)])(lat, lon)
            dd, _ = g.vincenty_inverse(*point_at(d - 2000.0), lat, lon)
            return base + (10.0 if dd < 150.0 else 0.0)
        v = {"lat": LAT0, "lon": LON0, "ele_m": 20.0}
        prof = vis.ray_profile(v, summit(d, h), fn)
        sd20, how20 = vis.saddle_distance(prof, 20.0)
        sd0, how0 = vis.saddle_distance(prof, 0.0)
        self.assertGreater(sd0, sd20)                         # 遊び 0 はこぶで止まる(山頂に近い)
        self.assertLess(sd20, d - 4500.0)                     # 遊び 20m は山すそまで下る


class TestCrater(unittest.TestCase):
    """山頂の手前 150〜450m に火口(くぼみ 60m。いちばん低いところで山頂より約 170m 低い)がある山:
    遊びだけの鞍部たどりは火口で止まり、深さの条件つき(200m)は山すそまで下る。"""

    def test_depth_condition_passes_crater(self):
        d, h = 30000.0, 2000.0
        big = cone_fn([(*point_at(d), h, 8000.0), (LAT0, LON0, 80.0, 2000.0)])

        def fn(lat, lon):
            dd, _ = g.vincenty_inverse(*point_at(d - 300.0), lat, lon)
            return big(lat, lon) - (60.0 if dd < 150.0 else 0.0)
        v = {"lat": LAT0, "lon": LON0, "ele_m": 80.0}
        prof = vis.ray_profile(v, summit(d, h), fn)
        shallow = vis.visible_height(prof, vis.METHODS["saddle_20m"])
        deep = vis.visible_height(prof, vis.METHODS["saddle_d200"])
        self.assertLess(shallow["excluded_m"], 800.0)             # 火口で止まる
        self.assertGreater(deep["excluded_m"], 5000.0)            # 山すそ(手前の台地との境)まで
        self.assertGreater(deep["visible_deg"], shallow["visible_deg"] + 1.0)


class TestClassify(unittest.TestCase):
    def test_three_levels(self):
        self.assertEqual(vis.classify(-0.01, 0.05), "隠れる")
        self.assertEqual(vis.classify(0.0, 0.05), "隠れる")
        self.assertEqual(vis.classify(0.02, 0.05), "きわどい")
        self.assertEqual(vis.classify(0.2, 0.05), "見える")
        self.assertEqual(vis.classify(None, 0.05), "判定できない")


class TestNearBlock(unittest.TestCase):
    def test_ridge_on_one_side(self):
        # 東 100m に高さ 30m の尾根(南北に長い)。東は高い角度でさえぎられ、西は開けている
        def fn(lat, lon):
            dx = (lon - LON0) * 111320 * math.cos(math.radians(LAT0))
            return 1000.0 + (30.0 if 80.0 < dx < 120.0 else 0.0)
        v = {"lat": LAT0, "lon": LON0, "ele_m": 1000.0}
        rows = vis.near_block_by_azimuth(v, fn, az_step=90.0)
        by = {r["azimuth_deg"]: r for r in rows}
        self.assertGreater(by[90.0]["angle_deg"], 10.0)
        self.assertLess(by[270.0]["angle_deg"], 0.0)


if __name__ == "__main__":
    unittest.main()
