"""展望図の実証 段階3.7(雲海を山並みの層の間に・影・雲の奥の稜線・名前のうすさ・空の分からない範囲・時刻と「地形だけ」の
切り替え)のテスト(このファイルは切り替え: 4 章)。通信しない。高さ・雲量・図の地形はどれも作った値。"""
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


# ---------------------------------------------------------------------------
# 切り替え(作った地形と予報で render37 を通す)
# ---------------------------------------------------------------------------
def fake_parts():
    import stage2_draw as dw
    az = np.round(np.arange(0.0, 360.01, 0.5), 4)
    n_b = len(dw.DEFAULT_BANDS)
    ang = np.stack([-1.5 + 0.12 * b + 0.25 * np.sin(np.radians(az * (b + 2))) for b in range(n_b)], axis=1)
    sky = {"az": az, "ang": ang, "far_top": ang[:, -1].copy()}
    peaks, points = [], {}
    for k, (az0, tier, nm) in enumerate(((40.0, "大", "東の山"), (130.0, "中", "南の山"), (250.0, "大", "西の山"),
                                         (300.0, "小", "北の小山"))):
        rid = f"m{k}"
        ridge = [(a, 0.2) for a in np.arange(az0 - 3, az0 + 3.01, 0.5)] if k == 1 else None
        peaks.append({"row_id": rid, "label": nm, "tier": tier, "az": az0, "draw_angle": 0.35, "prio": 1.0,
                      "marginal": False, "title": nm, "band": 6, "ridge": ridge, "dist_km": 90.0})
        points[rid] = {"lat": 35.0, "lon": 138.0, "elev_m": 2600.0}
    return {"sky": sky, "peaks": peaks, "points": points, "v": {"osm_used": False}, "viewer": {"ele_m": 2498.5}}


def fake_scene(c_sea, summit):
    import stage35_sky as sk
    obs = 2500.0
    prof = profile_from({j: {850: c_sea, 800: c_sea} for j in range(36)} if c_sea else {})
    sea = [{"bi": bi, "D_m": D, "runs": cl.sea_runs(prof, obs)} for bi, D in enumerate(cl.SEA_BOUNDARIES_M)]
    vals = {("viewer", None): 30.0}
    for d in (20.0, 50.0, 100.0):
        for j in range(36):
            vals[(d, j * 10.0)] = 40.0
    rows = []
    for k, az0 in enumerate((40.0, 130.0, 250.0, 300.0)):
        rows.append({"key": f"m{k}", "label": ("東の山", "南の山", "西の山", "北の小山")[k], "az": az0, "dist_km": 90.0,
                     "elev_m": 2600.0, "summit_cloud": summit, "levels": levels({850: c_sea}), "upper_cover": [],
                     "sea_cover": [], "name_opacity": cl.name_opacity(summit), "path": {"max": None, "used": []},
                     "under_sea": False})
    return {"grid": sk.sky_grid(vals), "profile": prof, "sea_bands": sea, "rows": rows,
            "viewer_state": {"code": "below", "text": "眼下に雲海の見込み"}}


class TestSwitch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import stage37_run as r7
        cls.r7 = r7
        cls.states = [(r7.TERRAIN, "地形だけ", None), ("h06", "6 時", "D T06:00"), ("h08", "8 時", "D T08:00")]
        cls.svg, cls.ch, cls.stats = r7.render37(fake_parts(), {"h06": fake_scene(40.0, 20.0), "h08": fake_scene(80.0, 61.0)},
                                                 cls.states, "h08", "題", seed_key="T")

    def groups(self, st):
        return re.findall(r'<g class="wx[^"]*" data-st="%s"([^>]*)>' % st, self.svg)

    def test_groups_by_state_and_default_visible(self):
        for st in ("terrain", "h06", "h08"):
            self.assertTrue(self.groups(st), st)
        self.assertTrue(all('display="none"' not in g for g in self.groups("h08")))
        self.assertTrue(all('display="none"' in g for g in self.groups("h06")))
        self.assertTrue(all('display="none"' in g for g in self.groups("terrain")))

    def visible_svg(self, st):
        """その状態で見える部分だけ(ほかの状態のグループを外す)。"""
        out = self.svg
        for other in ("terrain", "h06", "h08"):
            if other == st:
                continue
            out = _remove_groups(out, other)
        return out

    def test_terrain_only_has_no_weather(self):
        v = self.visible_svg("terrain")
        self.assertNotIn('class="cloud', v)
        self.assertNotRegex(v, r">[^<]*雲 \d+%")
        self.assertNotIn("opacity:", re.sub(r"<style.*?</style>", "", v))
        self.assertNotIn("雲海の見込み", v)
        self.assertNotIn("真上", v)
        h8 = self.visible_svg("h08")
        self.assertIn("cloud-sea", h8)
        self.assertRegex(h8, r">東の山 雲 61%")

    def test_terrain_layer_same_in_every_state(self):
        base = _remove_groups(_remove_groups(_remove_groups(self.svg, "terrain"), "h06"), "h08")
        # 最初に押す状態を変えても、天気の層の外(地形の層)は 1 文字も変わらない
        svg2, _, _ = self.r7.render37(fake_parts(), {"h06": fake_scene(40.0, 20.0), "h08": fake_scene(80.0, 61.0)},
                                      self.states, "h06", "題", seed_key="T")
        base2 = _remove_groups(_remove_groups(_remove_groups(svg2, "terrain"), "h06"), "h08")
        self.assertEqual(base, base2)
        self.assertIn("<polygon", base)
        self.assertIn('class="tick"', base)

    def test_polygons_and_ticks_same_as_render_v2(self):
        import stage25_draw as d25
        import stage25_summits as s25
        p = fake_parts()
        ref, _ = d25.render_v2(p["sky"], [dict(q, label=q["label"] + " 雲 61%") for q in p["peaks"]], az0=0.0, az1=360.0,
                               px_per_deg=s25.PX360, v_exag=1.5, title="題")
        for pat in (r"<polygon [^>]*/>", r'<line [^>]*class="tick"/>', r'<text [^>]*class="tickt[^"]*"[^>]*>[^<]*</text>'):
            self.assertEqual(re.findall(pat, ref), re.findall(pat, self.svg), pat)

    def test_name_positions_same_in_every_state(self):
        pos = {}
        for st in ("terrain", "h06", "h08"):
            m = re.search(r'<g class="wx wxn" data-st="%s"[^>]*>(.*?)</g>' % st, self.svg, re.S)
            pos[st] = re.findall(r'<text x="([\d.]+)" y="([\d.]+)" text-anchor="start"', m.group(1))
        self.assertTrue(pos["terrain"])
        self.assertEqual(pos["terrain"], pos["h06"])
        self.assertEqual(pos["terrain"], pos["h08"])

    def test_sea_band_between_every_pair_of_layers(self):
        # 区切り D の雲海の帯は、D より遠い層の多角形の後・D より近い層の多角形の前(7 つの区切り = 8 つの層の間すべて)
        v = self.visible_svg("h08")
        polys = [m.start() for m in re.finditer(r"<polygon ", v)]
        seas = [m.start() for m in re.finditer(r'class="cloud-band cloud-sea"', v)]
        self.assertEqual(len(polys), len(cl.SEA_BOUNDARIES_M) + 1)
        for a, b in zip(polys, polys[1:]):
            self.assertTrue(any(a < s < b for s in seas), (a, b))

    def test_name_opacity_follows_cloud(self):
        m = re.search(r'<g class="wx wxn" data-st="h08"[^>]*>(.*?)</g>', self.svg, re.S)
        self.assertIn(f"opacity:{cl.name_opacity(61.0):.3f}", m.group(1))

    def test_cloud_shape_seed_has_no_time(self):
        # 同じ予報を別の時刻の名前で描いても、雲の形(path)は同じ
        sc = fake_scene(60.0, 20.0)
        a, _, _ = self.r7.render37(fake_parts(), {"h06": sc}, self.states[:2], "h06", "題", seed_key="T")
        b, _, _ = self.r7.render37(fake_parts(), {"h10": sc}, [self.states[0], ("h10", "10 時", "D T10:00")], "h10", "題",
                                   seed_key="T")
        pa = re.findall(r'class="cloud-band-body" d="([^"]+)"', a)
        pb = re.findall(r'class="cloud-band-body" d="([^"]+)"', b)
        self.assertTrue(pa)
        self.assertEqual(pa, pb)

    def test_no_stroke_and_no_question_mark(self):
        for g in re.findall(r'<g class="cloud[^"]*".*?</g></g>', self.svg, re.S):
            self.assertNotIn("stroke", g)
        self.assertEqual(self.stats["_question_marks"], 0)

    def test_page_has_no_external_loads_and_default_button(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.html")
            self.r7.write_page37(p, "題", self.states, "h08", {"h08": "・8 時"}, "<p>説明</p>", self.svg, "",
                                 {"h06": "日の出前"})
            with open(p, encoding="utf-8") as fh:
                s = fh.read()
        self.assertNotRegex(s, r'<script[^>]+src=')
        self.assertNotRegex(s, r'<link[^>]+href=')
        self.assertNotRegex(s, r'@import|url\(http')
        self.assertIn('data-st="h08" aria-pressed="true"', s)
        self.assertIn('data-st="h06" aria-pressed="false">6 時<small>日の出前</small>', s)
        self.assertIn("min-height:44px", s)

    def test_no_forecast_button_is_disabled(self):
        bar = self.r7.button_bar(self.states, "h08", {"h06": "予報なし"})
        self.assertIn('data-st="h06" aria-pressed="false" disabled>6 時<small>予報なし</small>', bar)


def _remove_groups(svg, st):
    """data-st="st" のグループ(入れ子の <g> を数えて閉じる所まで)を外す。"""
    out, i = [], 0
    pat = re.compile(r'<g class="wx[^"]*" data-st="%s"[^>]*>' % st)
    while True:
        m = pat.search(svg, i)
        if not m:
            out.append(svg[i:])
            return "".join(out)
        out.append(svg[i:m.start()])
        depth, j = 1, m.end()
        while depth:
            o = svg.find("<g", j)
            c = svg.find("</g>", j)
            if o != -1 and o < c and svg[o + 2] in " >":
                depth += 1
                j = o + 2
            else:
                depth -= 1
                j = c + 4
        i = j


class TestFacts(unittest.TestCase):
    def test_facts_match_table(self):
        import stage35_run as r
        import stage37_report as rp
        rows = [{"label": "山 A", "az": 10.0, "summit_cloud": 42.0, "path": {"max": 30.0, "used": [1]},
                 "under_sea": False, "hide_amount": 42.0, "name_opacity": cl.name_opacity(42.0)},
                {"label": "山 B", "az": 20.0, "summit_cloud": None, "path": {"max": None, "used": []},
                 "under_sea": True, "hide_amount": 0.0, "name_opacity": 1.0}]
        sc = {"viewer": {"cloud": 12.0}, "sea": {}, "rows": rows, "viewer_state": {"text": "なし"},
              "sea_bands": [{"D_m": 20000.0, "runs": [{"cols": [1, 2]}]}, {"D_m": 35000.0, "runs": []}]}
        text = "\n".join(rp.facts37(sc, "見出し 8 時")) + "\n"
        self.assertEqual(r.check_facts(text, {"見出し 8 時": sc}), [])
        self.assertIn("山 A 42%", text)
        self.assertIn("20km 2 区画", text)
        bad = text.replace("山頂の高さの雲量 42%", "山頂の高さの雲量 41%")
        self.assertTrue(r.check_facts(bad, {"見出し 8 時": sc}))

    def test_states_order_and_photo_hour(self):
        import stage37_report as rp
        st = rp.make_states("D", (6, 8, 10, 12), ["DT09:00"])
        self.assertEqual([s for s, _, _ in st], ["terrain", "h06", "h08", "h09", "h10", "h12"])
        self.assertEqual(st[0][1], "地形だけ")

if __name__ == "__main__":
    unittest.main()
