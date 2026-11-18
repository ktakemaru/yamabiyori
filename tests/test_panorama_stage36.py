"""展望図の実証 段階3.6(縁のない雲・ひと続きの帯・うすい雲・空の色の元の値・視点の状態)のテスト。通信しない。"""
import os
import re
import statistics
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)

import stage36_clouds as cl  # noqa: E402
import stage36_sky as sk6  # noqa: E402

HPAS = [1000, 925, 900, 850, 800, 700, 600]
ALTS = {1000: 100.0, 925: 800.0, 900: 1000.0, 850: 1500.0, 800: 2000.0, 700: 3100.0, 600: 4400.0}


def levels(cloud: dict):
    """{hPa: 雲量} → levels_at の形(高さ, 雲量, hPa, 標準大気か)。"""
    return [(ALTS[h], float(cloud.get(h, 0.0)), h, False) for h in HPAS]


def profile_from(cols: dict, n_az=36):
    """cols: {方位の番号: {hPa: 雲量}}(無い方位は雲なし)。全周 10° ごと。"""
    pts = {j * 10.0: [(levels(cols.get(j, {})), None)] for j in range(n_az)}
    return cl.level_profile(pts, HPAS)


def y_of_alt(alt):
    return 500.0 - alt * 0.05


def x_of_az(a):
    return 20.0 + a * 24.0


class TestBands(unittest.TestCase):
    def test_continuous_azimuths_make_one_band(self):
        pr = profile_from({j: {850: 60.0} for j in range(3, 9)})
        bands = cl.build_bands(pr)
        self.assertEqual(len(bands), 1)
        self.assertEqual([c["az"] for c in bands[0]["cols"]], [30.0 + 10 * k for k in range(6)])
        self.assertFalse(bands[0]["full"])

    def test_gap_makes_two_bands(self):
        pr = profile_from({1: {850: 60.0}, 2: {850: 60.0}, 5: {850: 60.0}})
        self.assertEqual(len(cl.build_bands(pr)), 2)

    def test_adjacent_levels_merge_into_one_band(self):
        pr = profile_from({j: {850: 60.0, 800: 40.0} for j in range(4)})
        bands = cl.build_bands(pr)
        self.assertEqual(len(bands), 1)
        self.assertEqual(bands[0]["hpas"], [850, 800])
        c = bands[0]["cols"][0]
        self.assertEqual((c["bottom"], c["top"], c["c"]), (1500.0, 2000.0, 60.0))

    def test_separate_levels_are_separate_bands(self):
        pr = profile_from({j: {925: 60.0, 700: 60.0} for j in range(4)})
        self.assertEqual(len(cl.build_bands(pr)), 2)

    def test_clear_level_between_is_not_filled(self):
        # 方位 0 は 925 と 700 に雲(間の 900〜800 は雲なし)、方位 1 は 925〜700 がすべて雲
        pr = profile_from({0: {925: 60.0, 700: 60.0}, 1: {925: 60.0, 900: 60.0, 850: 60.0, 800: 60.0, 700: 60.0}})
        bands = cl.build_bands(pr)
        cols0 = [c for b in bands for c in b["cols"] if c["j"] == 0]
        self.assertEqual(sorted((c["lo"], c["hi"]) for c in cols0), [(1, 1), (5, 5)])   # 2 つの区間のまま
        for b in bands:
            js = [c["j"] for c in b["cols"]]
            self.assertEqual(len(js), len(set(js)))              # 1 本の帯は 1 つの方位に 1 区間
            for c in b["cols"]:
                for q in range(c["lo"], c["hi"] + 1):
                    self.assertGreaterEqual(pr["c"][q][c["j"]], 10.0)   # 雲なしの面を含まない

    def test_wrap_around_north(self):
        pr = profile_from({35: {850: 50.0}, 0: {850: 50.0}, 1: {850: 50.0}})
        bands = cl.build_bands(pr)
        self.assertEqual(len(bands), 1)
        self.assertEqual([c["az"] for c in bands[0]["cols"]], [350.0, 360.0, 370.0])

    def test_full_ring(self):
        pr = profile_from({j: {850: 50.0} for j in range(36)})
        b = cl.build_bands(pr)
        self.assertEqual(len(b), 1)
        self.assertTrue(b[0]["full"])

    def test_below_start_is_not_cloud(self):
        pr = profile_from({j: {850: 9.0} for j in range(5)})
        self.assertEqual(cl.build_bands(pr), [])
        self.assertEqual(len(cl.build_bands(pr, start_pct=5.0)), 1)

    def test_below_ground_level_is_left_out(self):
        pts = {j * 10.0: [(levels({850: 60.0}), 1600.0)] for j in range(36)}
        self.assertEqual(cl.build_bands(cl.level_profile(pts, HPAS)), [])

    def test_out_of_frame_is_left_out(self):
        pr = profile_from({j: {600: 60.0} for j in range(4)})
        self.assertEqual(cl.build_bands(pr, max_bottom_m=4000.0), [])


class TestThin(unittest.TestCase):
    def test_thin_only_when_upper_level_is_clear(self):
        pr = profile_from({0: {850: 60.0}})
        s = cl.segments_at(pr, 0)
        self.assertEqual(s[0]["thin_top"], 2000.0)          # 800hPa は雲なし → うすい雲は 800hPa の高さまで
        pr = profile_from({0: {850: 60.0, 800: 50.0, 700: 30.0, 600: 30.0}})
        s = cl.segments_at(pr, 0)
        self.assertEqual(len(s), 1)
        self.assertIsNone(s[0]["thin_top"])                  # いちばん上の面まで雲 → 上の面が無いので出さない

    def test_thin_at_summit(self):
        lv = [(a, c, h) for a, c, h, _ in levels({800: 60.0, 700: 1.0})]
        self.assertIsNotNone(cl.thin_at_summit(lv, 2900.0, all_hpas=HPAS))
        self.assertIsNone(cl.thin_at_summit(lv, 1900.0, all_hpas=HPAS))   # 山頂が雲の面より低い
        lv2 = [(a, c, h) for a, c, h, _ in levels({800: 60.0, 700: 40.0})]
        self.assertIsNone(cl.thin_at_summit(lv2, 2900.0, all_hpas=HPAS))  # 上の面も雲 → 分からない範囲ではない


class TestShapes(unittest.TestCase):
    def band(self, cloud=70.0, n=8):
        pr = profile_from({j: {850: cloud} for j in range(2, 2 + n)})
        return cl.build_bands(pr)[0]

    def test_no_stroke_anywhere(self):
        g = cl.band_geometry(self.band(), y_of_alt, x_of_az, 24.0, 1)
        svgs = [cl.band_svg(g, "0", [8640.0], "t", "cloudclip"),
                cl.clump_svg(10, 10, 50, 60, 30, 2), cl.thin_clump_svg(10, 10, 50, 60, 30, 3)]
        for s in svgs:
            self.assertNotIn("stroke", s)
            self.assertNotIn("filter", s)

    def test_one_band_is_one_group(self):
        g = cl.band_geometry(self.band(), y_of_alt, x_of_az, 24.0, 1)
        s = cl.band_svg(g, "0")
        self.assertEqual(s.count('<g class="cloud-band"'), 1)
        self.assertEqual(s.count('class="cloud-band-body"'), 1)
        self.assertEqual(s.count('class="cloud-thin"'), 1)

    def test_edges_are_not_straight(self):
        g = cl.band_geometry(self.band(), y_of_alt, x_of_az, 24.0, 7)
        xs = [x for x, _ in g["body"]]
        i_turn = xs.index(max(xs))
        upper = [y for _, y in g["body"][:i_turn]]
        lower = [y for _, y in g["body"][i_turn + 1:]]
        mid_u = upper[len(upper) // 5: -len(upper) // 5]
        mid_l = lower[len(lower) // 5: -len(lower) // 5]
        self.assertGreater(statistics.pstdev(mid_u), 1.0)    # 高さが一定の面でも、上の縁は弧の連なり
        self.assertGreater(statistics.pstdev(mid_l), 0.3)

    def test_arcs_are_not_evenly_spaced(self):
        g = cl.band_geometry(self.band(), y_of_alt, x_of_az, 24.0, 11)
        xs = [x for x, _ in g["body"]]
        upper = g["body"][:xs.index(max(xs))]
        joints = [upper[k][0] for k in range(0, len(upper), cl.ARC_SAMPLES)]
        widths = [round(b - a, 1) for a, b in zip(joints, joints[1:])][1:-1]
        self.assertGreater(len(set(widths)), len(widths) // 2)

    def test_same_input_same_shape_different_seed_differs(self):
        b = self.band()
        a1 = cl.band_svg(cl.band_geometry(b, y_of_alt, x_of_az, 24.0, cl.seed_of("x", 1)), "0")
        a2 = cl.band_svg(cl.band_geometry(self.band(), y_of_alt, x_of_az, 24.0, cl.seed_of("x", 1)), "0")
        a3 = cl.band_svg(cl.band_geometry(self.band(), y_of_alt, x_of_az, 24.0, cl.seed_of("x", 2)), "0")
        self.assertEqual(a1, a2)
        self.assertNotEqual(a1, a3)

    def test_clumps_do_not_repeat(self):
        shapes = {tuple(cl.clump_shape(cl.seed_of("clump", "m", k), 60.0, 30.0)) for k in range(30)}
        self.assertEqual(len(shapes), 30)

    def test_opacity_and_thickness_follow_cloud(self):
        thin = cl.band_geometry(self.band(20.0), y_of_alt, x_of_az, 24.0, 5)
        thick = cl.band_geometry(self.band(90.0), y_of_alt, x_of_az, 24.0, 5)

        def span(g):
            ys = [y for _, y in g["body"]]
            return max(ys) - min(ys)
        self.assertGreater(span(thick), span(thin))
        t_op = [s[1] + s[2] - s[1] * s[2] for s in thick["stops"]]
        n_op = [s[1] + s[2] - s[1] * s[2] for s in thin["stops"]]
        self.assertAlmostEqual(t_op[0], cl.opacity(90.0), places=2)   # 帯とうすい雲を重ねると帯の濃さ
        self.assertGreater(min(t_op), max(n_op))


class TestClumps(unittest.TestCase):
    def lv(self, cloud):
        return [(a, c, h) for a, c, h, _ in levels(cloud)]

    def test_only_above_summit_minus_300(self):
        g = cl.clump_levels(self.lv({850: 80.0, 700: 50.0}), 1900.0, all_hpas=HPAS)
        self.assertEqual([x["hpas"] for x in g], [[700]])             # 1500m は 1900 − 300 より低い
        g = cl.clump_levels(self.lv({850: 80.0}), 1700.0, all_hpas=HPAS)
        self.assertEqual([x["hpas"] for x in g], [[850]])

    def test_adjacent_levels_one_clump(self):
        g = cl.clump_levels(self.lv({800: 50.0, 700: 70.0}), 2000.0, all_hpas=HPAS)
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["bottom"], g[0]["top"], g[0]["c"]), (2000.0, 3100.0, 70.0))

    def test_not_doubled_with_band(self):
        cover = [(1500.0, 2000.0, 3100.0)]
        self.assertEqual(cl.clump_levels(self.lv({800: 50.0}), 2000.0, cover=cover, all_hpas=HPAS), [])
        self.assertEqual(len(cl.clump_levels(self.lv({600: 50.0}), 4000.0, cover=cover, all_hpas=HPAS)), 1)

    def test_one_clump_per_mountain_and_height_cap(self):
        g = cl.clump_levels(self.lv({800: 50.0, 600: 60.0}), 2000.0, all_hpas=HPAS)
        self.assertEqual(len(g), 2)
        ab, h, gp = cl.clump_box(g, lambda alt, d: alt / 100.0, 1000.0, 40.0, 36.0)
        self.assertEqual(gp["hpas"], [800])
        self.assertLessEqual(h, 40.0 * cl.CLUMP_MAX_ASPECT)

    def test_hidden_by_band(self):
        cover = [(1500.0, 2000.0, 3100.0)]
        self.assertTrue(cl.hidden_by_band(cover, 1800.0, 1000.0))     # 帯の中
        self.assertTrue(cl.hidden_by_band(cover, 1200.0, 2500.0))     # 視点が帯の上、山頂が帯の上面より低い
        self.assertFalse(cl.hidden_by_band(cover, 1200.0, 1000.0))    # 視点も山頂も帯の下
        self.assertFalse(cl.hidden_by_band(cover, 2500.0, 2600.0))    # うすい雲の範囲は数えない


class TestSkyAndViewer(unittest.TestCase):
    def test_sky_value_uses_all_cloud_above_viewer(self):
        lv = levels({850: 90.0, 800: 70.0, 700: 20.0})
        self.assertEqual(sk6.sky_value_above(lv, 10.0, 5.0, 1800.0), 70.0)    # 800hPa(2000m)は視点より上
        self.assertEqual(sk6.sky_value_above(lv, 10.0, 5.0, 2500.0), 20.0)    # 850・800 は視点より下
        self.assertEqual(sk6.sky_value_above(lv, 30.0, 5.0, 2500.0), 30.0)    # 中層雲の値も入れる
        self.assertIsNone(sk6.sky_value_above([], None, None, 100.0))

    def test_viewer_states(self):
        st = sk6.viewer_state(levels({800: 50.0, 700: 50.0}), 2500.0, None, 10.0)
        self.assertEqual((st["code"], st["text"]), ("in", sk6.TEXT_IN))
        st = sk6.viewer_state(levels({800: 50.0}), 2050.0, None, 10.0)
        self.assertEqual((st["code"], st["text"]), ("near_top", sk6.TEXT_NEAR))
        st = sk6.viewer_state(levels({850: 50.0}), 2500.0, None, 10.0)
        self.assertEqual((st["code"], st["text"]), ("below", sk6.TEXT_BELOW))
        st = sk6.viewer_state(levels({}), 2500.0, None, 10.0)
        self.assertIsNone(st["code"])
        st = sk6.viewer_state(levels({700: 50.0}), 2500.0, None, 10.0)      # 上にだけ雲 → 何も出さない
        self.assertIsNone(st["code"])

    def test_compare_grids(self):
        old = {"rows": [[10.0] * 3, [10.0] * 3, [10.0] * 3, [10.0] * 3], "azs": [0, 10, 20]}
        new = {"rows": [[10.0] * 3, [50.0, 10.0, 10.0], [10.0] * 3, [None, 10.0, 10.0]], "azs": [0, 10, 20]}
        c = sk6.compare_grids(old, new)
        self.assertEqual((c["cells"], c["changed"], c["no_value"], c["changed_ge_30"]), (10, 1, 1, 1))


class TestFigureText(unittest.TestCase):
    def setUp(self):
        import stage36_run as r6
        self.r6 = r6

    def test_label_short_and_no_question_mark(self):
        lab = self.r6.label36({"label": "某山", "summit_cloud": 61.4, "under_sea": True,
                               "path": {"max": 80.0}}, 10.0)
        self.assertEqual(lab, "某山 雲 61%")
        self.assertEqual(self.r6.label36({"label": "某山", "summit_cloud": None}, 10.0), "某山")
        self.assertEqual(self.r6.label36({"label": "某山", "summit_cloud": 5.0}, 10.0), "某山")

    def test_clouds_before_dots_and_names(self):
        svg = ('<svg><defs></defs><polygon points="0,0" class="B2"/><polygon points="0,0" class="B1"/>'
               '<polygon points="0,0" class="near"/><polyline points="0,0" class="ridge R1"/>'
               '<g><title>山 A(雲の帯の下) #1</title><line class="lead"/><circle class="dot"/>'
               '<text class="nm" style="font-size:12px">山 A</text></g>'
               '<g><title>山 B #2</title><text class="nm" style="font-size:12px">山 B</text></g></svg>')
        out = self.r6.insert_by_depth(svg, [(1, "<g class='cloud-band'/>"), (-1, "<g class='cloud-clump'/>")],
                                      n_b=3)
        out = self.r6.fade_labels(out)
        i_dot = out.index("<g><title>")
        self.assertLess(out.index("cloud-band"), out.index('class="B1"'))
        self.assertGreater(out.index("cloud-band"), out.index('class="B2"'))
        self.assertLess(out.index("cloud-clump"), i_dot)
        self.assertIn(f'style="opacity:{self.r6.FADE_OPACITY};font-size:12px">山 A', out)
        self.assertIn('style="font-size:12px">山 B', out)

    def test_depth_index(self):
        self.assertEqual(self.r6.depth_index(50000.0), 3)     # 35km の層の前 = 35〜60km の層の奥
        self.assertEqual(self.r6.depth_index(2000.0), -1)

    def test_facts_match_table(self):
        import stage35_run as r
        import stage36_report as rp
        rows = [{"label": "山 A", "az": 10.0, "summit_cloud": 42.0, "path": {"max": 30.0, "used": [1]},
                 "under_sea": False, "hidden_by_band": True},
                {"label": "山 B", "az": 20.0, "summit_cloud": None, "path": {"max": None, "used": []},
                 "under_sea": True, "hidden_by_band": False}]
        sc = {"viewer": {"cloud": 12.0}, "sea": {}, "rows": rows,
              "viewer_state": {"text": sk6.TEXT_NEAR}}
        text = "\n".join(rp.facts36(sc, "見出し")) + "\n"
        self.assertEqual(r.check_facts(text, {"見出し": sc}), [])
        self.assertIn("- 雲の帯の下に隠れる見込みの山: 山 A", text)
        bad = text.replace("山頂の高さの雲量 42%", "山頂の高さの雲量 41%")
        self.assertTrue(r.check_facts(bad, {"見出し": sc}))
        self.assertNotIn("?", text)


if __name__ == "__main__":
    unittest.main()
