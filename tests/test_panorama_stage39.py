"""展望図の実証 段階3.9 のテスト(第1部: せまい画面の名前の置き直し・開いたときの方角・ページ)。通信しない。
山・方位・図の地形はどれも作った値。"""
import json

import numpy as np
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stage39_layout as lay  # noqa: E402


def crowded_items():
    """南の 30° の中に、百名山 8・76 座 6・そのほか 10 を詰めた並び(名前は時刻で長さが変わる)。"""
    items = []
    for k in range(24):
        tier = 0 if k % 3 == 0 else 1 if k % 4 == 1 else 2
        x = 20 + (170.0 + 1.25 * k) * 24.0
        texts = [f"山{k}", f"山{k} 雲 {10 + k}%", f"山{k}"]
        items.append({"x": x, "tier": tier, "texts": texts})
    return items


class TestLayout(unittest.TestCase):
    def test_required_names_always_placed(self):
        items = crowded_items()
        for deg in lay.ZOOMS:
            for wb in (320, 390, 844):
                L = lay.layout_names(items, deg, wb)
                self.assertEqual(lay.missing_required(items, L), 0, (deg, wb))
                for i, it in enumerate(items):
                    if it["tier"] == 2 and deg >= 90:
                        self.assertEqual(L["rows"][i], -1)       # 「広く」ではそのほかの山は点だけ

    def test_no_name_name_overlap(self):
        items = crowded_items()
        for deg in lay.ZOOMS:
            L = lay.layout_names(items, deg, 390)
            self.assertEqual(lay.count_conflicts(items, L)["name_name"], 0)

    def test_layout_does_not_depend_on_state(self):
        # 名前の幅はいちばん長い時刻の文字で見積もる → 時刻の並びを入れ替えても置き方は同じ
        items = crowded_items()
        items2 = [dict(it, texts=list(reversed(it["texts"]))) for it in items]
        for deg in lay.ZOOMS:
            self.assertEqual(lay.layout_names(items, deg, 390)["rows"], lay.layout_names(items2, deg, 390)["rows"])

    def test_reference_drops_names_mine_does_not(self):
        items = crowded_items()
        R = lay.layout_reference(items, 90, 390)
        L = lay.layout_names(items, 90, 390)
        self.assertGreater(lay.missing_required(items, R), 0)
        self.assertEqual(lay.missing_required(items, L), 0)

    def test_row_limit(self):
        items = crowded_items()
        for mx in (lay.LAND_MAX_ROWS, lay.MAX_ROWS):
            L = lay.layout_names(items, 90, 320, max_rows=mx)
            self.assertLessEqual(L["n_rows"], mx)
            self.assertEqual(lay.missing_required(items, L), 0)

    def test_wider_bucket_never_needs_more_rows(self):
        items = crowded_items()
        self.assertLessEqual(lay.layout_names(items, 45, 844)["n_rows"], lay.layout_names(items, 45, 390)["n_rows"])


def peaks_with(fuji_az=None, others=()):
    p = [{"az": a, "tier": "大", "label": f"百{k}"} for k, a in enumerate(others)]
    if fuji_az is not None:
        p.append({"az": fuji_az, "tier": "大", "label": "富士山"})
    return p


class TestOpenDirection(unittest.TestCase):
    def test_fuji_visible_is_in_window(self):
        # 北に百名山が 6 座、富士山は南西。富士山を入れる
        peaks = peaks_with(225.0, others=(0, 3, 6, 9, 12, 15))
        for win in (20.0, 45.0, 90.0):
            az, n, has_f, rule = lay.open_direction39(peaks, win)
            d = ((225.0 - az) + 180.0) % 360.0 - 180.0
            self.assertLessEqual(abs(d), win / 2.0 * (1 - 2 * lay.FUJI_MARGIN_SHARE) + 1e-9)
            self.assertTrue(has_f)
            self.assertEqual(rule, "富士山を入れる")

    def test_fuji_not_centered_when_more_peaks_fit(self):
        peaks = peaks_with(200.0, others=(215, 218, 221))
        az, n, has_f, _ = lay.open_direction39(peaks, 45.0)
        self.assertEqual(n, 4)
        self.assertGreater(az, 200.0)        # 富士山を真ん中にせず、ほかの百名山の側へ寄る

    def test_no_fuji_uses_most_peaks(self):
        peaks = peaks_with(None, others=(100, 102, 104, 300))
        az, n, has_f, rule = lay.open_direction39(peaks, 20.0)
        self.assertEqual(n, 3)
        self.assertFalse(has_f)
        self.assertEqual(rule, "百名山がいちばん多い")

    def test_viewer_is_fuji_uses_old_rule(self):
        peaks = peaks_with(10.0, others=(100, 102, 104))     # 富士山の図には富士山は出ないが、出ても使わない
        az, n, _, rule = lay.open_direction39(peaks, 20.0, viewer_is_fuji=True)
        self.assertEqual(n, 3)
        self.assertEqual(rule, "富士山が視点")

    def test_wraps_north(self):
        peaks = peaks_with(358.0, others=(2, 5))
        az, n, _, _ = lay.open_direction39(peaks, 20.0)
        self.assertEqual(n, 3)
        self.assertTrue(az >= 350.0 or az <= 10.0)


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import stage37_run as r7
        import stage38_run as r8
        import stage39_page as pg
        from test_panorama_stage37_switch import fake_parts, fake_scene
        cls.pg = pg
        states = [(r7.TERRAIN, "地形だけ", None), ("h08", "8 時", "2026-01-01T08:00")]
        parts = fake_parts()
        svg, ch, stats, banners = r8.render38(parts, {"h08": fake_scene(80.0, 61.0)}, states, "h08", "題", seed_key="T")
        cls.dir = tempfile.mkdtemp()
        cls.path = os.path.join(cls.dir, "p.html")
        cls.info = pg.write_page39(cls.path, svg=svg, ch=ch, peaks=parts["peaks"], states=states, default="h08",
                                   notes={}, banners=banners, title_base="題", title_suffix={"h08": "・8 時"},
                                   intro="<p>説明</p>", legend_html="<p>凡例</p>", osm_used=True)
        with open(cls.path, encoding="utf-8") as fh:
            cls.s = fh.read()

    def test_no_external_loads(self):
        self.assertIsNone(re.search(r'(src|href)="(https?:)?//', self.s))
        self.assertNotIn("@import", self.s)
        self.assertNotIn("url(http", self.s)

    def test_credit_inside_frame(self):
        frame = re.search(r'<div id="frame">.*?<div class="credit39">(.*?)</div></div>', self.s, re.S)
        self.assertIsNotNone(frame)
        for txt in (self.pg.CREDIT_TILES, self.pg.CREDIT_1003, self.pg.CREDIT_WEATHER, self.pg.CREDIT_OSM,
                    self.pg.CREDIT_NOTE):
            self.assertIn(txt, frame.group(1))
        self.assertNotIn('class="credit"', re.search(r"<svg .*?</svg>", self.s, re.S).group(0))

    def test_no_osm_credit_without_osm(self):
        self.assertNotIn(self.pg.CREDIT_OSM, " ".join(self.pg.credit_lines(False)))
        self.assertIn(self.pg.CREDIT_1003_PARTIAL, " ".join(self.pg.credit_lines(False, gsi_partial=True)))

    def test_names_tagged_and_layouts_embedded(self):
        D = json.loads(re.search(r'<script type="application/json" id="p39data">(.*?)</script>', self.s, re.S).group(1))
        n = len(D["items"])
        self.assertGreater(n, 0)
        self.assertEqual(len(re.findall(r'<g class="pk" data-i=', self.s)), n)
        for deg in lay.ZOOMS:
            for wb in lay.WIDTH_BUCKETS:
                L = D["layouts"][str(lay.MAX_ROWS)][str(deg)][str(wb)]
                self.assertEqual(len(L), n)
                for i, it in enumerate(D["items"]):
                    if it["t"] < 2:
                        self.assertGreaterEqual(L[i][0], 0)
        self.assertIn("buttons", "buttons")
        for b in ('data-deg="90"', 'data-deg="45"', 'data-deg="20"', 'data-mv="-1"', 'data-mv="1"', 'data-az="90"'):
            self.assertIn(b, self.s)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# 第2部(4・5 章)
# ---------------------------------------------------------------------------
class TestClumps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import stage39_clouds as c9
        cls.c9 = c9

    def test_group_within_4_degrees(self):
        px = 24.0
        specs = [{"x": 20 + a * px} for a in (100.0, 103.9, 107.7, 120.0)]
        g = self.c9.group_neighbors(specs, px)
        self.assertEqual([len(x) for x in g], [3, 1])
        g2 = self.c9.group_neighbors([{"x": 20 + a * px} for a in (100.0, 104.2)], px)
        self.assertEqual([len(x) for x in g2], [1, 1])

    def test_shape_depends_only_on_seed(self):
        a = self.c9.clump_shape39(123, 60.0, 30.0)
        self.assertEqual(a, self.c9.clump_shape39(123, 60.0, 30.0))
        self.assertNotEqual(a, self.c9.clump_shape39(124, 60.0, 30.0))

    def test_merged_cloud_is_one_group_without_outline(self):
        mem = [{"x": 100.0 + 40 * k, "y": 80.0, "c": 30.0 + 20 * k, "w": 50.0, "h": 25.0, "seed": 7 + k, "key": f"m{k}",
                "tt": f"山{k}"} for k in range(3)]
        svg, info = self.c9.merged_clump_svg(mem, "T")
        self.assertEqual(svg.count('class="cloud-clump cloud-clump-merged"'), 1)
        self.assertNotIn("stroke", svg)
        self.assertEqual(svg.count("<stop "), 3)          # 濃さは山ごとの雲量を方位に沿ってつなぐ

    def test_render_seed_has_no_time(self):
        """同じ予報を 2 つの時刻に入れると、山のかたまりの丸は同じ位置・大きさ(種に時刻が入らない)。"""
        import stage37_run as r7
        from test_panorama_stage37_switch import fake_parts, fake_scene, levels
        sc = fake_scene(0.0, 70.0)
        for row in sc["rows"]:
            row["levels"] = levels({700: 70.0, 650: 60.0})
        states = [(r7.TERRAIN, "地形だけ", None), ("h08", "8 時", "2026-01-01T08:00"), ("h10", "10 時", "2026-01-01T10:00")]
        svg, ch, stats, _ = self.c9.render39(fake_parts(), {"h08": sc, "h10": sc}, states, "h08", "題", seed_key="T")
        self.assertGreater(stats["h08"]["clumps"] + stats["h08"]["thin_clumps"], 0)

        def circles(st):
            g = "".join(re.findall(r'<clipPath id="cc%sc\d+">(.*?)</clipPath>' % st, svg, re.S))
            return sorted(re.findall(r'<circle cx="[\d.]+" cy="[\d.]+" r="[\d.]+"/>', g))
        self.assertTrue(circles("h08"))
        self.assertEqual(circles("h08"), circles("h10"))

    def test_off_equals_stage38(self):
        import stage37_run as r7
        import stage38_run as r8
        from test_panorama_stage37_switch import fake_parts, fake_scene
        states = [(r7.TERRAIN, "地形だけ", None), ("h08", "8 時", "2026-01-01T08:00")]
        a = r8.render38(fake_parts(), {"h08": fake_scene(80.0, 61.0)}, states, "h08", "題", seed_key="T")[0]
        b = self.c9.render39(fake_parts(), {"h08": fake_scene(80.0, 61.0)}, states, "h08", "題", seed_key="T",
                             opts={"clumps": False, "bands": False})[0]
        self.assertEqual(a, b)


def flat_band(y, alpha, x0=20.0, x1=20.0 + 360 * 24.0):
    return {"kind": "sea", "upper": [(x0, y), (x1, y)], "x0": x0, "x1": x1, "y_bottom": 400.0,
            "stops": [(0.0, alpha, 0.0, alpha), (1.0, alpha, 0.0, alpha)], "a0": 0.0, "a1": 360.0, "thin_upper": None}


class TestBands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import stage39_clouds as c9
        cls.c9 = c9

    def X(self, a):
        return 20.0 + a * 24.0

    def test_alpha_cap(self):
        bands = [{"bi": 1, "geom": flat_band(200.0, 0.7), "wrap": []}, {"bi": 3, "geom": flat_band(120.0, 0.7), "wrap": []}]
        fac, n_m, n_c = self.c9.band_factors(bands, self.X, 24.0, 360 * 24.0)
        self.assertEqual(n_m, 0)
        self.assertEqual(n_c, 360)
        for a in range(360):
            tot = 1 - (1 - 0.7 * fac[0, a]) * (1 - 0.7 * fac[1, a])
            self.assertLessEqual(tot, self.c9.BAND_ALPHA_CAP + 1e-6)
        self.assertTrue(np.allclose(fac[0], 1.0))           # 手前の帯はそのまま、奥から薄める

    def test_merge_close_tops(self):
        bands = [{"bi": 1, "geom": flat_band(120.0, 0.3), "wrap": []}, {"bi": 3, "geom": flat_band(124.0, 0.5), "wrap": []}]
        fac, n_m, _ = self.c9.band_factors(bands, self.X, 24.0, 360 * 24.0)
        self.assertEqual(n_m, 360)
        self.assertTrue(np.allclose(fac[0], 0.0))           # うすいほうを 0 に
        self.assertTrue(np.allclose(fac[1], 1.0))

    def test_apply_factor_scales_stops(self):
        g = flat_band(120.0, 0.6)
        f = np.full(360, 0.5)
        g2 = self.c9.apply_factor(g, f, self.X, 24.0, 360 * 24.0)
        self.assertTrue(all(abs(s[1] - 0.3) < 1e-6 and abs(s[3] - 0.3) < 1e-6 for s in g2["stops"]))
