"""展望図の実証 段階3.5 第C部(空の 4 段・雲海・途中の雲)と図の重なりの順、facts.md の照合のテスト。通信しない。"""
import os
import re
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402


def hourly_with_levels(clouds: dict, heights: dict = None, n=1):
    """clouds: {hPa: 雲量}。heights: {hPa: 高さ}(無ければ標準大気)。"""
    h = {"time": [f"2000-01-01T{i:02d}:00" for i in range(n)]}
    for hpa in core.LEVEL_STACK_HPA:
        c = clouds.get(hpa)
        h[core.level_var("cloudcover", hpa)] = [c] * n
        z = (heights or {}).get(hpa, core.pressure_level_altitude_m(hpa))
        h[core.level_var(core.GPH_KIND, hpa)] = [z] * n
    return h


class TestSkyGrid(unittest.TestCase):
    def grid(self):
        vals = {("viewer", None): 0.0}
        for a in range(0, 360, 10):
            vals[(20.0, float(a))] = 20.0
            vals[(50.0, float(a))] = 50.0
            vals[(100.0, float(a))] = 100.0
        return vals

    def test_rows_order_and_values(self):
        g = sk.sky_grid(self.grid())
        self.assertEqual(len(g["rows"]), 4)
        self.assertEqual(g["rows"][0][5], 0.0)      # いちばん上 = 視点の真上
        self.assertEqual(g["rows"][3][5], 100.0)    # いちばん下 = 100km
        self.assertAlmostEqual(sk.sky_value_at(g, 45.0, 0.0), 0.0)
        self.assertAlmostEqual(sk.sky_value_at(g, 45.0, 3.0), 100.0)
        self.assertAlmostEqual(sk.sky_value_at(g, 45.0, 2.5), 75.0)          # 50km と 100km の間
        self.assertAlmostEqual(sk.sky_value_at(g, 45.0, -1.0), 0.0)          # 外は端に寄せる

    def test_horizontal_interp_and_wrap(self):
        v = self.grid()
        v[(50.0, 0.0)] = 0.0
        v[(50.0, 10.0)] = 100.0
        g = sk.sky_grid(v)
        self.assertAlmostEqual(sk.sky_value_at(g, 5.0, 2.0), 50.0)
        self.assertAlmostEqual(sk.sky_value_at(g, 2.5, 2.0), 25.0)
        self.assertAlmostEqual(sk.sky_value_at(g, 355.0, 2.0), 25.0)         # 350°(50)と 0°(0)の間

    def test_no_forecast_only_own_cell(self):
        v = self.grid()
        v[(50.0, 90.0)] = None
        g = sk.sky_grid(v)
        self.assertIsNone(sk.sky_value_at(g, 90.0, 2.0))
        self.assertIsNotNone(sk.sky_value_at(g, 96.0, 2.0))    # 隣の点が持ち主の区画は穴にしない
        self.assertAlmostEqual(sk.sky_value_at(g, 96.0, 2.0), 50.0)

    def test_colors(self):
        self.assertEqual(sk.sky_color(0), "hsl(207 72% 74%)")
        self.assertEqual(sk.sky_color(100), "hsl(207 0% 96%)")

    def test_single_candidates(self):
        c = sk.single_sky_candidates(10, [20, None, 40], [10, 30, 50, 90])
        self.assertEqual(c["視点の真上"], 10)
        self.assertEqual(c["山の真上(写真の山の平均)"], 30)
        self.assertEqual(c["その方角の 4 点の平均"], 45)
        self.assertEqual(c["その方角の 4 点の最大"], 90)


class TestSeaAndPath(unittest.TestCase):
    def test_levels_at_std_fallback(self):
        h = hourly_with_levels({850: 60, 700: 10})
        h[core.level_var(core.GPH_KIND, 850)] = [None]
        lv = sk.levels_at(h, 0)
        self.assertEqual([x[2] for x in lv], [850, 700])
        self.assertTrue(lv[0][3])
        self.assertAlmostEqual(lv[0][0], core.pressure_level_altitude_m(850))
        self.assertFalse(lv[1][3])

    def test_sea_levels(self):
        lv = [(400.0, 90.0, 925, False), (1000.0, 80.0, 900, False), (1500.0, 60.0, 850, False),
              (2000.0, 5.0, 800, False), (3000.0, 70.0, 700, False)]
        d = sk.sea_levels(lv, viewer_m=2100.0, ground_m=700.0, start_pct=10.0)
        self.assertEqual([x["hpa"] for x in d], [925, 900, 850])
        self.assertEqual([x["below_ground"] for x in d], [True, False, False])
        self.assertEqual(sk.sea_top(d), 1500.0)
        self.assertTrue(sk.under_sea(1400.0, sk.sea_top(d)))
        self.assertFalse(sk.under_sea(1600.0, sk.sea_top(d)))
        self.assertIsNone(sk.sea_top([x for x in d if x["below_ground"]]))
        self.assertEqual(sk.sea_top([x for x in d if x["below_ground"]], include_below_ground=True), 400.0)

    def test_los_altitude(self):
        self.assertAlmostEqual(sk.los_altitude(1000.0, 3000.0, 20.0, 80.0), 1500.0)
        self.assertAlmostEqual(sk.los_altitude(1000.0, 3000.0, 0.0, 80.0), 1000.0)
        self.assertAlmostEqual(sk.los_altitude(2000.0, 1000.0, 50.0, 100.0), 1500.0)

    def test_path_cloud(self):
        h = hourly_with_levels({1000: 0, 925: 0, 900: 0, 850: 80, 800: 80, 700: 0, 600: 0},
                               heights={1000: 100, 925: 700, 900: 1000, 850: 1400, 800: 1900, 700: 3000, 600: 4300})
        dry = hourly_with_levels({hp: 0 for hp in core.LEVEL_STACK_HPA})
        # 視点 1000m → 山頂 3000m・80km。20km の視線の高さ 1500m(雲 80)、50km は 2250m(800 と 700 の間)
        pc = sk.path_cloud(1000.0, 3000.0, 80.0, [(20.0, h, 0), (50.0, dry, 0), (100.0, h, 0)])
        self.assertEqual([u[0] for u in pc["used"]], [20.0, 50.0])     # 山より先(100km)は使わない
        self.assertAlmostEqual(pc["used"][0][1], 1500.0)
        self.assertAlmostEqual(pc["max"], 80.0)
        near = sk.path_cloud(1000.0, 3000.0, 15.0, [(20.0, h, 0)])
        self.assertIsNone(near["max"])
        self.assertEqual(near["used"], [])    # 20km 未満の山は途中の点なし

    def test_nearest_grid_az(self):
        self.assertEqual(sk.nearest_grid_az(354.0), 350.0)
        self.assertEqual(sk.nearest_grid_az(356.0), 0.0)
        self.assertEqual(sk.nearest_grid_az(44.9), 40.0)


def synthetic_parts(near_deg=None):
    """near_deg: 10km までの層(0・1)の輪郭の見上げ角(既定は全部 0.5°)。"""
    az = np.round(np.arange(0.0, 360.0 + 1e-9, 0.5), 4)
    ang = np.full((len(az), 8), 0.5)
    if near_deg is not None:
        ang[:, :2] = near_deg
    sky = {"az": az, "ang": ang, "far_top": ang[:, -1].copy()}
    peak = {"label": "A山", "tier": "大", "az": 100.0, "draw_angle": 1.0, "title": "A山", "row_id": "x1",
            "marginal": False, "ridge": None, "prio": 1.0, "dist_km": 50.0}
    return {"sky": sky, "peaks": [peak], "points": {"x1": {"lat": 35.0, "lon": 139.0, "elev_m": 1800.0}},
            "viewer": {"ele_m": 1000.0 - 1.6}, "v": {"osm_used": False}}


def synthetic_scene(sky_none_at=None, cloud=80.0, sea_alt=500.0):
    vals = {("viewer", None): 10.0}
    for a in range(0, 360, 10):
        for d in (20.0, 50.0, 100.0):
            vals[(d, float(a))] = 30.0
    if sky_none_at is not None:
        vals[sky_none_at] = None
    alt = 1824.0
    row = {"key": "x1", "label": "A山", "az": 100.0, "dist_km": 50.0, "elev_m": 1800.0, "summit_cloud": cloud,
           "path": {"max": 60.0, "used": [(20.0, 1300.0, 60.0)]}, "under_sea": False,
           "levels": [(alt, cloud, 800, False)], "sea_top": None}
    sea = {(20.0, 0.0): {"decks": [{"alt_m": sea_alt, "c": 90.0, "hpa": 925, "std": False, "below_ground": False}],
                         "ground_m": 100.0, "levels": []}}
    return {"hour": "2000-01-01T08:00", "viewer": {"elev_m": 1000.0, "summary": None, "cloud": 5.0},
            "grid": sk.sky_grid(vals), "sea": sea, "sea_any": True, "rows": [row]}


class TestRenderOrder(unittest.TestCase):
    def test_marks_above_clouds_and_sky_behind(self):
        svg, ch, st = r.render(synthetic_parts(), synthetic_scene(), "t")
        i_sky = svg.find('<rect x="20.0"')
        i_terrain = svg.find("<polygon")
        i_cloud = svg.find('<g class="cloud"')
        i_dot = svg.find('class="dot 大"')
        i_lead = svg.find('class="lead 大"')
        self.assertTrue(0 <= i_sky < i_terrain < i_cloud < i_lead < i_dot, (i_sky, i_terrain, i_cloud, i_lead, i_dot))
        self.assertEqual(st["drawn"], 1)
        self.assertIn("A山 雲 80% " + r.PATH_MARK, svg)        # 名前の横の雲量と途中の雲の印

    def test_cloud_vertical_position(self):
        svg, ch, st = r.render(synthetic_parts(), synthetic_scene(), "t")
        amin, amax = ch["angle_range"]
        top_sky = 24 * ch["rows"] + 14 + 8
        ang = float(c2.angle_deg(1000.0, 1824.0, 50000.0))
        y_exp = top_sky + (amax - ang) * 24.0 * 1.5
        m = re.search(r'<g class="cloud"[^>]*><title>A山[^<]*</title>(.*?)</g>', svg)
        rect = re.search(r'<rect x="([\d.-]+)" y="([\d.-]+)" width="([\d.]+)" height="([\d.]+)"', m.group(1))
        x0, w_ = float(rect.group(1)), float(rect.group(3))
        self.assertAlmostEqual(x0 + w_ / 2, 20 + 100.0 * 24.0, delta=1.0)
        circles = [float(cy) for cy in re.findall(r'cy="([\d.-]+)"', m.group(1))]
        self.assertTrue(min(circles) < y_exp + 1 and float(rect.group(2)) > y_exp - 20)

    def test_sky_no_forecast_cell(self):
        svg, ch, st = r.render(synthetic_parts(), synthetic_scene(sky_none_at=(50.0, 180.0)), "t")
        self.assertIn(r.NO_FORECAST_COLOR, svg)
        self.assertGreater(st["sky_cells_no_forecast"], 0)
        svg2, _, st2 = r.render(synthetic_parts(), synthetic_scene(), "t")
        self.assertEqual(st2["sky_cells_no_forecast"], 0)

    def test_sea_cloud_hidden_by_nearer_terrain(self):
        svg, ch, st = r.render(synthetic_parts(), synthetic_scene(), "t")
        # 視点 1000m から 20km 先の 500m の雲は、手前(10km まで)の地形 0.5° より下なので描かない
        self.assertEqual(st["sea_drawn"], 0)
        self.assertEqual(st["sea_hidden"], 1)

    def test_sea_cloud_position(self):
        # 手前(10km まで)の地形を -2° に下げると、20km 先・999m の雲(視点 1000m より下)は見える
        svg, ch, st = r.render(synthetic_parts(near_deg=-2.0), synthetic_scene(sea_alt=999.0), "t")
        self.assertEqual(st["sea_drawn"], 1)
        amin, amax = ch["angle_range"]
        top_sky = 24 * ch["rows"] + 14 + 8
        ang = float(c2.angle_deg(1000.0, 999.0, 20000.0))
        self.assertLess(ang, 0.0)                      # 視点より下(山並みの下のほう)
        y_exp = top_sky + (amax - ang) * 24.0 * 1.5
        groups = re.findall(r'<g class="cloud"[^>]*><title>雲海[^<]*</title>(.*?)</g>', svg)
        self.assertEqual(len(groups), 3)               # 1 区画に 3 つ
        xs = []
        for gtext in groups:
            rect = re.search(r'<rect x="([\d.-]+)" y="([\d.-]+)" width="([\d.]+)"', gtext)
            xs.append(float(rect.group(1)) + float(rect.group(3)) / 2)
            cys = [float(v) for v in re.findall(r'cy="([\d.-]+)"', gtext)]
            self.assertTrue(min(cys) < y_exp + 1 and float(rect.group(2)) > y_exp - 20)
        xs.sort()   # 方位 0°・3.3°・356.7°(左隣は図の右端に回る)
        self.assertAlmostEqual(xs[0], 20 + 0.0 * 24.0, delta=1.0)
        self.assertAlmostEqual(xs[1], 20 + 3.3 * 24.0, delta=1.0)
        self.assertAlmostEqual(xs[2], 20 + 356.7 * 24.0, delta=1.0)
        self.assertIn("雲海 方位 0° 20km", svg)
        self.assertLess(svg.find("雲海 方位"), svg.find('class="dot 大"'))

    def test_below_start_not_drawn(self):
        svg, ch, st = r.render(synthetic_parts(), synthetic_scene(cloud=8.0), "t")
        self.assertEqual(st["drawn"], 0)
        self.assertNotIn("A山 雲", svg)


class TestFacts(unittest.TestCase):
    def test_round_trip_and_mismatch(self):
        sc = synthetic_scene()
        scenes = {"見出し": sc}
        text = "\n".join(r.fact_lines(sc, "見出し")) + "\n"
        self.assertEqual(r.check_facts(text, scenes), [])
        self.assertIn("- 視点: 視点の高さの雲量 5%", text)
        self.assertIn("- 雲海: 見込みあり(方位 1 区画)", text)
        self.assertIn("- A山: 山頂の高さの雲量 80%。途中の雲 60%", text)
        bad = text.replace("山頂の高さの雲量 80%", "山頂の高さの雲量 81%")
        self.assertTrue(r.check_facts(bad, scenes))
        bad_v = text.replace("視点の高さの雲量 5%", "視点の高さの雲量 6%")
        self.assertTrue(any("視点" in p for p in r.check_facts(bad_v, scenes)))
        bad_s = text.replace("見込みあり(方位 1 区画)", "見込みなし")
        self.assertTrue(any("雲海" in p for p in r.check_facts(bad_s, scenes)))
        missing = "\n".join(l for l in text.splitlines() if not l.startswith("- A山")) + "\n"
        self.assertTrue(any("行の数" in p for p in r.check_facts(missing, scenes)))


class TestJudge(unittest.TestCase):
    def test_judge_state(self):
        row = {"summit_cloud": 40.0, "elev_m": 1500.0,
               "_sea_point_data": {"decks": [{"alt_m": 1800.0, "c": 60.0, "below_ground": False}]}}
        self.assertTrue(r.judge_state(row, "見える", 50.0))
        self.assertFalse(r.judge_state(row, "見える", 30.0))
        self.assertTrue(r.judge_state(row, "雲がかかる", 30.0))
        self.assertTrue(r.judge_state(row, "雲の下", 50.0))
        self.assertFalse(r.judge_state(row, "雲の下", 70.0))
        self.assertIsNone(r.judge_state(row, "手前に隠れる", 50.0))
        self.assertIsNone(r.judge_state({"summit_cloud": None}, "見える", 50.0))

    def test_circ_mean(self):
        self.assertAlmostEqual(r.circ_mean([350.0, 10.0]) % 360.0, 0.0, places=6)
        self.assertAlmostEqual(r.circ_mean([80.0, 100.0]), 90.0, places=6)


if __name__ == "__main__":
    unittest.main()
