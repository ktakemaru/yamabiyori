"""展望図の実証 段階3.7(雲海を山並みの層の間に・影・雲の奥の稜線・名前のうすさ・空の分からない範囲・時刻と「地形だけ」の
切り替え)のテスト(このファイルは雲の直し: 3 章)。通信しない。高さ・雲量・図の地形はどれも作った値。"""
import math
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import stage2_common as c2  # noqa: E402
import stage36_clouds as c6  # noqa: E402
import stage37_clouds as cl  # noqa: E402

HPAS = [1000, 925, 900, 850, 800, 700, 600]
ALTS = {1000: 100.0, 925: 800.0, 900: 1000.0, 850: 1500.0, 800: 2000.0, 700: 3100.0, 600: 4400.0}


def levels(cloud: dict):
    return [(ALTS[h], float(cloud.get(h, 0.0)), h, False) for h in HPAS]


def profile_from(cols: dict, n_az=36):
    pts = {j * 10.0: [(levels(cols.get(j, {})), None)] for j in range(n_az)}
    return c6.level_profile(pts, HPAS)


def x_of_az(a):
    return 20.0 + a * 24.0


PX = 24.0
PERIOD = 360.0 * PX


def pats(seed=1, scale=1.0):
    k = cl.ARC_W_SCALE * scale
    return {"up": cl.ArcPattern(seed, cl.UP_ARC_PX, cl.UP_ARC_H, PERIOD, scale=k),
            "lo": cl.ArcPattern(seed + 1, cl.LO_ARC_PX, cl.LO_ARC_H, PERIOD, scale=k),
            "thin": cl.ArcPattern(seed + 2, cl.THIN_ARC_PX, cl.UP_ARC_H, PERIOD, scale=k, dip_ratio=0.45),
            "shadow": cl.ArcPattern(seed + 3, cl.UP_ARC_PX, cl.UP_ARC_H, PERIOD, scale=k)}


class TestSeaRuns(unittest.TestCase):
    def test_only_segments_below_viewer(self):
        # 方位 0〜4: 850・800hPa(1500〜2000m)に雲。視点 2500m → 雲海。方位 10: 800〜700hPa(視点をまたぐ)→ 雲海ではない
        cols = {j: {850: 60, 800: 70} for j in range(5)}
        cols[10] = {800: 80, 700: 80}
        p = profile_from(cols)
        runs = cl.sea_runs(p, 2500.0)
        self.assertEqual(len(runs), 1)
        self.assertEqual([c["j"] for c in runs[0]["cols"]], [0, 1, 2, 3, 4])
        self.assertTrue(all(c["top"] == 2000.0 for c in runs[0]["cols"]))
        up = cl.build_bands_filtered(p, cl.START_PCT, None, cl.upper_segments_filter(2500.0))
        self.assertEqual(len(up), 1)
        self.assertEqual(up[0]["cols"][0]["j"], 10)

    def test_highest_sea_segment_is_used(self):
        p = profile_from({0: {1000: 50, 850: 40}})    # 1000hPa と 850hPa の 2 つの区間(間に雲なし)
        col = cl.sea_column(p, 0, 2500.0)
        self.assertEqual(col["top"], 1500.0)

    def test_wrap_around_and_gap(self):
        cols = {j: {850: 50} for j in (34, 35, 0, 1)}
        cols.update({j: {850: 50} for j in (10, 11)})
        runs = cl.sea_runs(profile_from(cols), 2500.0)
        self.assertEqual(sorted(len(r["cols"]) for r in runs), [2, 4])
        ring = cl.sea_runs(profile_from({j: {850: 50} for j in range(36)}), 2500.0)
        self.assertTrue(ring[0]["full"])

    def test_no_band_where_no_cloud(self):
        self.assertEqual(cl.sea_runs(profile_from({}), 2500.0), [])

    def test_interp_profile_between_distances(self):
        p20 = profile_from({0: {850: 40}})
        p50 = profile_from({0: {850: 100}})
        p0 = profile_from({})
        mid = cl.interp_profile({0.0: p0, 20.0: p20, 50.0: p50}, 35.0)
        k = mid["hpas"].index(850)
        self.assertAlmostEqual(mid["c"][k][0], 70.0)
        far = cl.interp_profile({0.0: p0, 20.0: p20, 50.0: p50}, 150.0)
        self.assertAlmostEqual(far["c"][k][0], 100.0)
        # 片方が無い(None)ときはもう片方
        p50["c"][k][0] = None
        self.assertAlmostEqual(cl.interp_profile({20.0: p20, 50.0: p50}, 35.0)["c"][k][0], 40.0)


class TestSeaGeometry(unittest.TestCase):
    OBS = 2500.0
    TOP = 2000.0

    def geom(self, D_m, c=70.0, top=None):
        top = self.TOP if top is None else top
        run = {"full": False, "cols": [{"az": 100.0 + 10 * k, "j": 10 + k, "top": top, "bottom": 1500.0, "c": c,
                                        "thin_top": None} for k in range(5)]}

        def y_of_alt(alt):
            return 300.0 - float(c2.angle_deg(self.OBS, alt, D_m)) * PX * 1.5
        return cl.sea_band_geometry(run, y_of_alt, x_of_az, PX, 900.0, pats()), y_of_alt

    def test_crest_reaches_cloud_top_exactly(self):
        g, yf = self.geom(35000.0)
        ys = [y for x, y in g["upper"] if x_of_az(110) <= x <= x_of_az(140)]
        self.assertAlmostEqual(min(ys), yf(self.TOP), delta=0.15)

    def test_summit_above_cloud_top_is_above_band(self):
        # 区切りの両端(手前の区切り D・その層の奥の端)の山で、雲の上面より 20m 高い山頂は帯の上、20m 低い山頂は帯の中
        Y = lambda alt, d: 300.0 - float(c2.angle_deg(self.OBS, alt, d)) * PX * 1.5  # noqa: E731
        for D, d_far in ((10000.0, 20000.0), (20000.0, 35000.0), (35000.0, 60000.0)):
            g, _ = self.geom(D)
            for dm in (D + 1.0, d_far):
                for x in (x_of_az(115), x_of_az(125), x_of_az(135)):
                    y_edge = cl._y_on(g["upper"], x)
                    self.assertLess(Y(self.TOP + 20.0, dm), y_edge, (D, dm))
                    self.assertGreater(Y(self.TOP - 20.0, D + 1.0), self.geom(D)[1](self.TOP), (D, dm))

    def test_nearer_boundary_is_lower_in_figure(self):
        tops = [self.geom(D)[1](self.TOP) for D in (3000.0, 10000.0, 20000.0, 35000.0)]
        self.assertEqual(tops, sorted(tops, reverse=True))

    def test_bottom_is_flat_frame_bottom(self):
        g, _ = self.geom(20000.0)
        self.assertEqual(cl.lower_edge(g), [(g["x1"], 900.0), (g["x0"], 900.0)])

    def test_ends_fade_out(self):
        g, _ = self.geom(20000.0)
        self.assertEqual(g["stops"][0][1:], (0.0, 0.0, 0.0))
        self.assertEqual(g["stops"][-1][1:], (0.0, 0.0, 0.0))

    def test_shadow_only_in_lower_part(self):
        for g in (self.geom(20000.0)[0], self.upper_geom()):
            for x, ys in g["shadow_upper"]:
                self.assertGreaterEqual(ys + 1e-6, cl._y_on(g["upper"], x))
            svg = cl.band_svg37(g, "t")
            self.assertNotIn("stroke", svg)
            self.assertNotIn("filter", svg)
            self.assertIn('class="cloud-shadow"', svg)
            self.assertIn(f'fill="{cl.SHADOW_FILL}"', svg)

    def upper_geom(self, c=70.0):
        band = {"full": False, "cols": [{"az": 100.0 + 10 * k, "j": 10 + k, "lo": 0, "hi": 1, "bottom": 1500.0, "top": 2000.0,
                                         "c": c, "thin_top": 3100.0 if k == 2 else None} for k in range(5)]}
        return cl.upper_band_geometry(band, lambda alt: 600.0 - alt * 0.1, x_of_az, PX, pats())

    def test_upper_shadow_below_body_top_and_above_bottom(self):
        g = self.upper_geom()
        lo = sorted(g["lower"])
        for x, ys in g["shadow_upper"]:
            self.assertLessEqual(ys, cl._y_on(lo, x) + 1e-6)

    def test_shape_does_not_follow_cloud_amount(self):
        # 時刻で雲量が変わっても、弧の切れ目(x)は同じ。高さだけ変わる
        a, _ = self.geom(20000.0, c=30.0)
        b, _ = self.geom(20000.0, c=90.0)
        self.assertEqual([x for x, _ in a["upper"]], [x for x, _ in b["upper"]])
        self.assertNotEqual([y for _, y in a["upper"]], [y for _, y in b["upper"]])
        u1, u2 = self.upper_geom(30.0), self.upper_geom(90.0)
        self.assertEqual([x for x, _ in u1["upper"]], [x for x, _ in u2["upper"]])

    def test_far_boundary_has_smaller_arcs(self):
        self.assertEqual(cl.sea_scale(20.0), 1.0)
        self.assertLess(cl.sea_scale(100.0), cl.sea_scale(60.0))
        self.assertEqual(cl.sea_scale(1000.0), cl.SEA_ARC_MIN_SCALE)


class TestArcPattern(unittest.TestCase):
    def test_periodic_and_seeded(self):
        p = cl.ArcPattern(5, cl.UP_ARC_PX, cl.UP_ARC_H, PERIOD)
        q = cl.ArcPattern(5, cl.UP_ARC_PX, cl.UP_ARC_H, PERIOD)
        self.assertEqual(p.x0s, q.x0s)
        self.assertAlmostEqual(sum(p.ws), PERIOD)
        for x in (3.0, 777.7, 4000.0):
            self.assertAlmostEqual(p.bump(x), p.bump(x + PERIOD))
            self.assertAlmostEqual(p.bump(x), p.bump(x - PERIOD))
        other = cl.ArcPattern(6, cl.UP_ARC_PX, cl.UP_ARC_H, PERIOD)
        self.assertNotEqual(p.x0s[:10], other.x0s[:10])

    def test_widths_vary(self):
        p = cl.ArcPattern(5, cl.UP_ARC_PX, cl.UP_ARC_H, PERIOD)
        self.assertGreater(len(set(round(w, 1) for w in p.ws)), len(p.ws) // 2)


class TestRidgeHiding(unittest.TestCase):
    def test_hidden_only_where_band_is_dense(self):
        run = {"full": False, "cols": [{"az": 100.0 + 10 * k, "j": k, "top": 2000.0, "bottom": 1500.0, "c": c,
                                        "thin_top": None} for k, c in enumerate((100, 100, 100, 0, 0))]}
        g = cl.sea_band_geometry(run, lambda alt: 600.0 - alt * 0.1, x_of_az, PX, 900.0, pats())
        fn = cl.band_alpha_fn(g)
        pts = [(x_of_az(a), 700.0) for a in range(96, 145)]     # 帯の中(上の縁 400 より下)
        vis = cl.visible_ridge_runs(pts, [fn])
        xs = [x for run_ in vis for x, _ in run_]
        # 雲量 100% の所(不透明度 0.95)は消える。帯の端の 5° は濃さが 0 まで下がるので残ってよい
        self.assertFalse([x for x in xs if x_of_az(101) <= x <= x_of_az(118)])
        self.assertTrue(any(x < x_of_az(98) for x in xs))
        self.assertTrue(any(x > x_of_az(135) for x in xs))       # 雲量 0%(不透明度 0.15)の所は残る
        above = [(x_of_az(a), 300.0) for a in range(100, 140)]   # 帯より上
        self.assertEqual(cl.visible_ridge_runs(above, [fn]), [above])

    def test_two_thin_bands_add_up(self):
        f1 = lambda x, y: 0.3  # noqa: E731
        pts = [(0.0, 0.0), (1.0, 0.0)]
        self.assertEqual(cl.visible_ridge_runs(pts, [f1]), [pts])
        self.assertEqual(cl.visible_ridge_runs(pts, [f1, f1]), [])    # 1 − 0.7 × 0.7 = 0.51


class TestNamesAndSky(unittest.TestCase):
    def test_name_opacity_proportional(self):
        self.assertEqual(cl.name_opacity(0), 1.0)
        self.assertEqual(cl.name_opacity(10), 0.94)
        self.assertEqual(cl.name_opacity(50), 0.7)
        self.assertEqual(cl.name_opacity(100), 0.4)
        self.assertEqual(cl.hide_amount(12.0, [40.0, 30.0]), 40.0)
        self.assertEqual(cl.hide_amount(55.0, [40.0]), 55.0)
        self.assertEqual(cl.hide_amount(None, []), 0.0)

    def test_unknown_range_added_to_sky(self):
        lv = levels({800: 60, 700: 0})       # 視点 2500m: すぐ下 800hPa(2000m)が雲・すぐ上 700hPa が雲なし
        self.assertAlmostEqual(cl.unknown_add(lv, 2500.0), 60 * cl.SKY_UNKNOWN_RATIO)
        self.assertAlmostEqual(cl.sky_with_unknown(25.0, lv, 2500.0), 25.0 + 21.0)
        self.assertEqual(cl.sky_with_unknown(95.0, lv, 2500.0), 100.0)
        self.assertEqual(cl.unknown_add(levels({800: 60, 700: 50}), 2500.0), 0.0)     # 上も雲(視点は雲の中)
        self.assertEqual(cl.unknown_add(levels({800: 5, 700: 0}), 2500.0), 0.0)       # 下が描き始め未満
        self.assertIsNone(cl.sky_with_unknown(None, lv, 2500.0))


class TestClumpShadow(unittest.TestCase):
    def test_clump_has_clipped_shadow_and_no_stroke(self):
        s = cl.clump_svg37(100, 100, 60, 40, 25, 7, "t", "x1")
        self.assertIn('clip-path="url(#ccx1)"', s)
        self.assertIn(f'fill="{cl.SHADOW_FILL}"', s)
        self.assertNotIn("stroke", s)
        self.assertIn(f'opacity="{c6.opacity(60):.3f}"', s)
        thin = cl.clump_svg37(100, 100, 60, 40, 25, 7, "t", "x2", thin=True)
        self.assertIn(f'opacity="{c6.opacity(60) * c6.THIN_RATIO:.3f}"', thin)

if __name__ == "__main__":
    unittest.main()
