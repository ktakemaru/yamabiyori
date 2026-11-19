"""展望図の実証 段階3.8 のテスト(第1部: 雲の境目・近い区切りのうすい雲・縦の範囲。第2部: ボタンの列・方角。
第3部: 共通の格子からの補間・視線に沿った途中の雲)。通信しない。高さ・雲量・図の地形・座標はどれも作った値。"""
import math
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402

import stage36_clouds as c6  # noqa: E402
import stage37_clouds as c7  # noqa: E402
import stage38_clouds as cl  # noqa: E402
from test_panorama_stage37_switch import fake_parts, fake_scene, pats, profile_from, x_of_az, PX  # noqa: E402


def run_of(cs, a0=100.0, nb=(None, None)):
    """方位 a0 から 10° ごとの雲量 cs の雲海の帯(上面 2000m・下面 1500m)。"""
    cols = [{"az": a0 + 10.0 * k, "j": int((a0 / 10 + k) % 36), "c": float(c), "top": 2000.0, "bottom": 1500.0,
             "thin_top": None} for k, c in enumerate(cs)]
    return {"full": False, "cols": cols, "nb": nb}


def y_of_alt(alt):
    return 300.0 - (alt - 1000.0) * 0.05


class TestAlongAzimuth(unittest.TestCase):
    def test_no_jump_between_grid_columns(self):
        run = run_of([80, 20, 60, 90])
        cols = run["cols"]
        vals = [cl.c_along(cols, False, a, None, None) for a in np.arange(100.0, 130.001, 0.5)]
        self.assertLess(max(abs(b - a) for a, b in zip(vals, vals[1:])), 6.0 * 0.5 + 1e-9)   # 60%/10° の傾きまで
        self.assertAlmostEqual(cl.c_along(cols, False, 105.0, None, None), 50.0)

    def test_outside_goes_linearly_to_neighbor(self):
        cols = run_of([80])["cols"]
        self.assertAlmostEqual(cl.c_along(cols, False, 105.0, None, 0.0), 40.0)
        self.assertAlmostEqual(cl.c_along(cols, False, 95.0, 20.0, None), 50.0)
        # 隣の値が大きい(別の種類の雲)ときは上げない
        self.assertAlmostEqual(cl.c_along(cols, False, 105.0, None, 95.0), 80.0)

    def test_crossing_offset(self):
        self.assertAlmostEqual(cl.crossing_offset(80.0, 0.0), 10.0 * 70.0 / 80.0)
        self.assertAlmostEqual(cl.crossing_offset(80.0, None), 10.0 * 70.0 / 80.0)
        self.assertEqual(cl.crossing_offset(80.0, 30.0), 10.0)       # 隣も雲(別の帯)


class TestEdgeFade(unittest.TestCase):
    def test_fade_spans_at_least_15_degrees_and_reaches_zero(self):
        run = run_of([90, 90, 90, 90, 90])
        cols = run["cols"]
        a_l, a_r = cl.run_ends(cols, False, None, None)
        x0, x1 = cl.extent(a_l, a_r)
        self.assertGreaterEqual(cl.FADE_DEG, 15.0)
        self.assertEqual(cl.edge_factor(x1, a_l, a_r), 0.0)
        self.assertEqual(cl.edge_factor(x0, a_l, a_r), 0.0)
        self.assertEqual(cl.edge_factor(x1 - cl.FADE_DEG, a_l, a_r), 1.0)
        # 右端: 係数 1 の所から 0 の所まで 15° 以上、濃さは単調に下がる
        al = [cl.alpha_along(cols, False, a, None, None, a_l, a_r) for a in np.arange(x1 - cl.FADE_DEG, x1 + 1e-9, 0.25)]
        self.assertTrue(all(b <= a + 1e-12 for a, b in zip(al, al[1:])))
        self.assertAlmostEqual(al[-1], 0.0)
        # 1° あたりの濃さの下がり方は、5° で 0 にしていた段階3.7 より小さい
        steps = [cl.alpha_along(cols, False, a, None, None, a_l, a_r) - cl.alpha_along(cols, False, a + 1, None, None, a_l, a_r)
                 for a in np.arange(x1 - cl.FADE_DEG, x1 - 1 + 1e-9, 1.0)]
        self.assertLess(max(steps), c6.opacity(90) / 5.0)

    def test_stops_end_at_zero_and_have_fade_nodes(self):
        run = run_of([60, 70])
        cols = run["cols"]
        a_l, a_r = cl.run_ends(cols, False, None, None)
        st = cl.stops38(cols, False, None, None, a_l, a_r)
        self.assertEqual(st[0][0], 0.0)
        self.assertEqual(st[-1][0], 1.0)
        self.assertEqual(st[0][3], 0.0)
        self.assertEqual(st[-1][3], 0.0)
        self.assertGreaterEqual(len(st), 2 * 14)
        offs = [s[0] for s in st]
        self.assertEqual(offs, sorted(offs))

    def test_band_end_is_not_a_vertical_line(self):
        run = run_of([90, 90, 90, 90, 90])
        g = cl.sea_band_geometry38(run, y_of_alt, x_of_az, PX, 400.0, pats(3))
        up = g["upper"]
        ys_end = [y for x, y in up if x > g["x1"] - cl.FADE_DEG * PX]
        # 上の縁は、端の幅の中で少しずつ下がる(縦の 1 本の線で下の端まで落ちない)
        xs = [x for x, _ in up]
        self.assertEqual(xs, sorted(xs))
        ys_mid = [y for x, y in up if g["x0"] + cl.FADE_DEG * PX < x < g["x1"] - cl.FADE_DEG * PX]
        self.assertLess(max(ys_end), 400.0 - 1.0)                       # 図の下の端まで落ちない
        self.assertLessEqual(max(ys_end) - min(ys_mid), cl.SEA_END_DROP_PX + 30.0)
        self.assertGreater(max(ys_end), max(ys_mid))                   # 端では下がる(厚みが細くなる)
        # もこもこ(弧)は端でも残る
        self.assertGreater(len(set(round(y) for y in ys_end)), 3)

    def test_upper_band_fades_too(self):
        prof = profile_from({j: {850: 70.0, 800: 70.0} for j in range(10, 16)})
        bands = c7.build_bands_filtered(prof, 10.0, None, lambda s: True)
        cl.attach_neighbors_band(bands, prof)
        g = cl.upper_band_geometry38(bands[0], y_of_alt, x_of_az, PX, pats(5))
        self.assertEqual(g["stops"][0][3], 0.0)
        self.assertEqual(g["stops"][-1][3], 0.0)
        self.assertGreaterEqual(g["a1"] - g["a_r"], cl.FADE_DEG / 2 - 1e-9)


class TestNearThin(unittest.TestCase):
    def test_near_boundaries_are_thin(self):
        run = run_of([90, 90, 90])
        dense = cl.sea_band_geometry38(run, y_of_alt, x_of_az, PX, 400.0, pats(3))
        thin = cl.sea_band_geometry38(run_of([90, 90, 90]), y_of_alt, x_of_az, PX, 400.0, pats(3), near_thin=True)
        self.assertAlmostEqual(max(s[3] for s in thin["stops"]), max(s[3] for s in dense["stops"]) * cl.NEAR_THIN_RATIO,
                               places=2)
        self.assertLess(max(s[3] for s in thin["stops"]), c7.RIDGE_HIDE_ALPHA)   # 手前の山並みの線は消えない
        self.assertTrue(all(y == 400.0 for _, y in thin["shadow_upper"]))       # 影なし

    def test_render_has_no_dense_band_at_near_boundaries(self):
        import stage38_run as r8
        states = [(r8.TERRAIN, "地形だけ", None), ("h08", "8 時", "D T08:00")]
        svg, ch, stats, banners = r8.render38(fake_parts(), {"h08": fake_scene(80.0, 61.0)}, states, "h08", "題", seed_key="T")
        for t in re.findall(r"<title>雲海 ([\d.]+)km の区切り([^ ]*) ", svg):
            if float(t[0]) <= cl.NEAR_THIN_KM:
                self.assertIn("うすい雲", t[1])
            else:
                self.assertNotIn("うすい雲", t[1])
        self.assertEqual(stats["h08"]["sea_bands_thin"], 2)          # 3km と 10km
        self.assertEqual(banners["h08"], "眼下に雲海の見込み")
        self.assertNotIn("眼下に雲海の見込み", svg)                   # 視点の状態は図の外(HTML)へ


class TestVerticalRange(unittest.TestCase):
    def test_near_peak_does_not_stretch(self):
        peaks = [{"label": "近い山", "dist_km": 2.5, "draw_angle": 9.0}, {"label": "遠い山", "dist_km": 40.0, "draw_angle": 1.0}]
        out, top, clamped = cl.clamp_near_peaks(peaks, 0.5)
        self.assertEqual(top, 1.0)
        self.assertEqual(clamped, ["近い山"])
        self.assertEqual(out[0]["draw_angle"], 1.0)
        out, top, clamped = cl.clamp_near_peaks(peaks, 3.0)
        self.assertEqual(top, 3.0)

    def test_render_height_ignores_near_terrain_and_marks_it(self):
        import stage38_run as r8
        p = fake_parts()
        p["sky"]["ang"] = p["sky"]["ang"].copy()
        p["sky"]["ang"][100:140, -1] = 8.0            # 足もとの尾根(図の上の端を超える)
        p["peaks"].append({"row_id": "near", "label": "近い尾根", "tier": "小", "az": 60.0, "draw_angle": 8.0, "prio": 1.0,
                           "marginal": False, "title": "近い尾根", "band": 0, "ridge": None, "dist_km": 1.5})
        states = [(r8.TERRAIN, "地形だけ", None)]
        svg, ch, _, _ = r8.render38(p, {}, states, r8.TERRAIN, "題")
        self.assertLess(ch["angle_range"][1], 1.0)
        self.assertIn(cl.NEAR_CLIP_TEXT, svg)
        self.assertEqual(ch["near_peaks_clamped"], ["近い尾根"])


class TestEdgeCounter(unittest.TestCase):
    def test_counts_vertical_cut_not_gradient(self):
        import stage38_edges as ed
        g = np.zeros((200, 20 + 24 * 30))
        g[50:200, 20 + 24 * 5: 20 + 24 * 10] = 0.8            # 5〜10°: 縦に切った帯
        for k in range(15):                                   # 15〜30°: 15° かけて下がる帯
            g[50:200, 20 + 24 * (15 + k): 20 + 24 * (16 + k)] = 0.8 * (1 - k / 15)
        e = ed.count_edges(g, 0, 200, n_deg=30)
        self.assertEqual([x["az"] for x in e], [5, 10, 15])  # 15° の所は帯の左の端(縦の切れ目)


class TestPhonePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        import stage38_run as r8
        cls.r8 = r8
        states = [(r8.TERRAIN, "地形だけ", None), ("h08", "8 時", "D T08:00")]
        svg, ch, stats, banners = r8.render38(fake_parts(), {"h08": fake_scene(80.0, 61.0)}, states, "h08", "題", seed_key="T")
        cls.dir = tempfile.mkdtemp()
        p = os.path.join(cls.dir, "x.html")
        r8.write_page38(p, "題", states, "h08", {"h08": "・8 時", r8.TERRAIN: "・地形だけ"}, "<p>説明</p>", svg,
                        "<p>凡例</p>", "", {}, banners, 250.0, "開いたときの方角: 西")
        cls.html = open(p, encoding="utf-8").read()

    def test_bars_are_sticky_and_outside_the_scrolling_figure(self):
        h = self.html
        i_sticky, i_fig = h.index('<div class="sticky">'), h.index('<div class="scroll" id="fig"')
        self.assertLess(i_sticky, i_fig)
        sticky = h[i_sticky:i_fig]
        self.assertIn('class="stbar"', sticky)
        self.assertIn('class="dirbar"', sticky)
        self.assertIn("視点の状態:", sticky)
        self.assertIn("眼下に雲海の見込み", sticky)
        self.assertIn(".sticky{position:sticky;top:0", h)
        self.assertRegex(h, r"\.dirbar button\{min-height:4\dpx")
        self.assertRegex(h, r"\.stbar button\{min-height:4\dpx")

    def test_direction_buttons_and_open_direction(self):
        h = self.html
        for name, az in (("北", "360"), ("東", "90"), ("南", "180"), ("西", "270")):
            self.assertIn(f'data-az="{az}">{name}</button>', h)
        self.assertIn('data-open-az="250"', h)
        self.assertIn("開いたときの方角: 西", h)
        self.assertIn("details", h)

    def test_no_external_loads(self):
        self.assertNotRegex(self.html, r'(src|href)="(https?:)?//')
        self.assertNotIn("@import", self.html)

    def test_open_direction_counts_hyakumeizan_with_wrap_and_fuji(self):
        r8 = self.r8
        pk = [{"az": a, "label": f"山{k}", "tier": "大"} for k, a in enumerate((355.0, 2.0, 5.0, 100.0, 104.0))]
        pk += [{"az": 200.0, "label": "小山", "tier": "小"}, {"az": 201.0, "label": "小山2", "tier": "小"}]
        az, n, f = r8.open_direction(pk, 15.0)
        self.assertEqual(n, 3)                                  # 355・2・5 は北をまたいで 1 つの範囲
        self.assertTrue(az >= 355.0 or az <= 5.0)
        pk2 = [{"az": 10.0, "label": "甲", "tier": "大"}, {"az": 200.0, "label": "富士山", "tier": "大"}]
        az, n, f = r8.open_direction(pk2, 10.0)
        self.assertEqual((n, f), (1, True))
        self.assertTrue(195.0 <= az <= 205.0)
        self.assertEqual(r8.dir_name(250.0), "西")
        self.assertEqual(r8.dir_name(359.0), "北")


def fake_hourly(c, alt_shift=0.0, elev=500.0, model="MSM"):
    """全部の面の雲量 c・高さは標準大気 + alt_shift の 1 時刻の hourly(merge35 の形)。"""
    import mountain_weather_core as core
    import stage35_fetch as f
    h = {"time": ["D T08:00"], "_model": [model], "_grid_elevation_m": elev}
    for var in f.CLOUD_VARS:
        h[var] = [c]
    for hp in core.LEVEL_STACK_HPA:
        h[core.level_var("cloudcover", hp)] = [c]
        h[core.level_var(core.GPH_KIND, hp)] = [core.pressure_level_altitude_m(hp) + alt_shift]
    return h


class TestGridInterp(unittest.TestCase):
    def grid(self, vals):
        import stage38_grid as g8
        lats, lons = [35.0, 35.25], [138.0, 138.25]
        return g8.Grid("D", lats, lons, loader=lambda la, lo: vals.get((la, lo)))

    def test_four_point_bilinear(self):
        import mountain_weather_core as core
        vals = {(35.0, 138.0): fake_hourly(0.0, 0.0, 0.0), (35.25, 138.0): fake_hourly(40.0, 40.0, 400.0),
                (35.0, 138.25): fake_hourly(80.0, 80.0, 800.0), (35.25, 138.25): fake_hourly(100.0, 100.0, 1200.0)}
        g = self.grid(vals)
        out = g.interp(35.125, 138.125)
        self.assertAlmostEqual(out["cloudcover"][0], 55.0)
        self.assertAlmostEqual(out["_grid_elevation_m"], 600.0)
        z = out[core.level_var(core.GPH_KIND, 700)][0]
        self.assertAlmostEqual(z, core.pressure_level_altitude_m(700) + 55.0)     # 気圧面の高さも補間
        corner = g.interp(35.0, 138.0)
        self.assertAlmostEqual(corner["cloudcover"][0], 0.0)

    def test_missing_corner_reweights(self):
        vals = {(35.0, 138.0): fake_hourly(20.0), (35.25, 138.0): None, (35.0, 138.25): fake_hourly(60.0), (35.25, 138.25): None}
        g = self.grid(vals)
        out = g.interp(35.125, 138.125)
        self.assertAlmostEqual(out["cloudcover"][0], 40.0)
        self.assertIsNone(self.grid({}).interp(35.1, 138.1))

    def test_box_and_nodes(self):
        import stage38_grid as g8
        box = g8.grid_box([{"lat": 35.0, "lon": 138.0}, {"lat": 36.0, "lon": 139.0}], 100.0)
        self.assertAlmostEqual(box[0], 35.0 - 100.0 / 111.0)
        lats, lons = g8.grid_nodes(box, 0.25)
        self.assertLessEqual(lats[0], box[0])
        self.assertGreaterEqual(lats[-1], box[1])
        self.assertAlmostEqual(lats[1] - lats[0], 0.25)
        self.assertTrue(all(abs(x / 0.25 - round(x / 0.25)) < 1e-6 for x in lats + lons))


class TestLineOfSight(unittest.TestCase):
    def test_altitude_includes_earth_curvature(self):
        import mountain_terrain as mt
        import stage38_grid as g8
        self.assertAlmostEqual(g8.los_altitude_curved(2000.0, 3000.0, 0.0, 100.0), 2000.0)
        self.assertAlmostEqual(g8.los_altitude_curved(2000.0, 3000.0, 100.0, 100.0), 3000.0)
        mid = g8.los_altitude_curved(2000.0, 3000.0, 50.0, 100.0)
        drop = (1 - mt.REFRACTION_K) * 50000.0 * 50000.0 / (2 * mt.EARTH_RADIUS_M)
        self.assertAlmostEqual(mid, 2500.0 - drop)
        self.assertGreater(drop, 100.0)

    def test_path_cloud_every_10km_before_the_summit(self):
        import stage38_grid as g8
        fc_clear, fc_cloud = fake_hourly(0.0), fake_hourly(70.0)
        res = g8.path_cloud_los(2000.0, 2500.0, 35.0, lambda x: fc_cloud if x == 20.0 else fc_clear, lambda fc: 0)
        self.assertEqual([u[0] for u in res["used"]], [10.0, 20.0, 30.0])
        self.assertAlmostEqual(res["max"], 70.0)
        res = g8.path_cloud_los(2000.0, 2500.0, 8.0, lambda x: fc_cloud, lambda fc: 0)
        self.assertIsNone(res["max"])                        # 10km より近い山は途中の点なし

    def test_polar_sampler_interpolates_azimuth_and_distance(self):
        import stage38_grid as g8
        gfc = {}
        for d in (20.0, 50.0, 100.0):
            for k in range(36):
                gfc[(d, k * 10.0)] = (fake_hourly(10.0 if k == 1 else 50.0), 0)
        s = g8.polar_sampler(gfc, fake_hourly(0.0), 15.0)
        self.assertAlmostEqual(s(20.0)["cloudcover"][0], 30.0)        # 10° と 20° の真ん中
        self.assertAlmostEqual(s(10.0)["cloudcover"][0], 15.0)        # 視点(0)と 20km の真ん中
        self.assertAlmostEqual(s(150.0)["cloudcover"][0], 30.0)       # 100km より遠い所は 100km の値
