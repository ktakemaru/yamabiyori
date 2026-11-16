"""展望図の実証 段階2 第2部・第3部の部品のテスト(通信しない。作った値だけを使い、実在の地点を指さない)。

- stage2_view: 3 条件と 2 つの測り方による区分の決まり
- stage2_draw: 名前の置き方(大・中は削らない・小は削ってよい)、層の色の濃さの順
- stage2_place: 小の山の選び方(案1: 名前の無い区間を埋める)
- stage2_common: 大円の上の位置(端の点が山頂に一致する)
- peak_dictionary: 呼び名の重なりの直し方(76 座は MOUNTAINS の name)
"""
import math
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import numpy as np  # noqa: E402

import peak_dictionary as pd  # noqa: E402
import stage2_common as c  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_place as pl  # noqa: E402
import stage2_view as sv  # noqa: E402


class Classify(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(sv.classify([0.2, 0.3, 0.1], [0, 0, 0]), "見える")
        self.assertEqual(sv.classify([0.2, 0.04, 0.1], [0, 0, 0]), "きわどい")
        self.assertEqual(sv.classify([-0.1, -0.2, 0.0], [0, 0, 0]), "隠れる")
        self.assertEqual(sv.classify([0.1, -0.1, 0.2], [0, 0, 0]), "きわどい")
        # 2 つの測り方で割れたら、3 条件で見えても・隠れてもきわどい
        self.assertEqual(sv.classify([0.2, 0.3, 0.1], [0, 0, 0], split=True), "きわどい")
        self.assertEqual(sv.classify([-0.2, -0.3, -0.1], [0, 0, 0], split=True), "きわどい")
        # 標本が欠けたら「さえぎるものが無い」とは数えない
        self.assertEqual(sv.classify([0.2, 0.3, 0.1], [0, 3, 0]), "判定できない")
        self.assertEqual(sv.classify([float("nan"), 0.3, 0.1], [0, 0, 0]), "判定できない")


class Positions(unittest.TestCase):
    def test_slerp_endpoints(self):
        la, lo = c.slerp_points(10.0, 120.0, 11.0, 121.5, np.array([0.0, 0.5, 1.0]))
        self.assertAlmostEqual(la[0], 10.0, places=9)
        self.assertAlmostEqual(lo[2], 121.5, places=9)
        self.assertAlmostEqual(la[2], 11.0, places=9)
        self.assertTrue(10.0 < la[1] < 11.0)

    def test_angle_matches_scalar(self):
        import mountain_terrain as mt
        a = c.angle_deg(1000.0, np.array([1500.0]), np.array([20000.0]))[0]
        self.assertAlmostEqual(a, mt.apparent_elevation_angle_deg(1000.0, 1500.0, 20000.0), places=12)


class Layout(unittest.TestCase):
    def test_big_mid_never_dropped_small_may_be(self):
        # 同じ位置に 6 つ。段が 1 つしか無い狭い図: 小は落ちてよいが、大・中は落とさず unplaced として返す
        items = [{"label": f"テ{i}山", "x": 100.0, "tier": t, "prio": 0.0}
                 for i, t in enumerate(["大", "大", "中", "中", "小", "小"])]
        placed, unplaced, dropped = dw.layout(items, 220.0, [40.0])
        names_placed = {p["label"] for p in placed}
        for it in items:
            self.assertTrue(it["label"] in names_placed or it in unplaced or it in dropped)
        self.assertTrue(all(it["tier"] == "小" for it in dropped))
        self.assertTrue(all(it["tier"] in ("大", "中") for it in unplaced))
        # 段を増やせば大・中は全部入る
        placed2, unplaced2, _ = dw.layout(items, 220.0, [40.0, 16.0, -8.0, -32.0])
        self.assertEqual(unplaced2, [])

    def test_no_overlap(self):
        items = [{"label": "テスト山", "x": 50.0 + 10 * i, "tier": "大", "prio": 0.0} for i in range(5)]
        placed, _, _ = dw.layout(items, 600.0, [60.0, 36.0, 12.0])
        self.assertEqual(dw.d15.count_overlaps([p["box"] for p in placed]), 0)


class BandColors(unittest.TestCase):
    def test_near_is_darker_in_light_theme(self):
        lums = [float(re.search(r"(\d+)%\)$", dw.band_color(i, 8, False)).group(1)) for i in range(8)]
        self.assertEqual(lums, sorted(lums))
        self.assertLess(lums[0], lums[-1])


class Minor(unittest.TestCase):
    def _row(self, i, az, tier=None, vh=0.3, cls="見える"):
        return {"id": f"x{i}", "az": az, "tier": tier, "vh_deg": vh, "class": cls, "dist_km": 50.0,
                "summit_angle": 0.0, "display": f"テ{i}"}

    def test_scheme1_fills_gaps(self):
        named = [self._row(0, 100.0, "大"), self._row(1, 130.0, "大")]
        pool = [self._row(2, 110.0, vh=0.2), self._row(3, 115.0, vh=0.5), self._row(4, 128.0, vh=0.9),
                self._row(5, 105.0, vh=0.4, cls="きわどい")]
        rows = named + pool
        chosen = pl.choose_minor(rows, named, 100.0, 130.0, sky=None, scheme=1)
        ids = [r["id"] for r in chosen]
        self.assertEqual(ids[0], "x4")          # 30° の区間で、いちばん大きく見える山
        self.assertNotIn("x5", ids)             # きわどい山は小にしない
        azs = sorted([100.0, 130.0] + [r["az"] for r in chosen])
        gaps = [b - a for a, b in zip(azs, azs[1:])]
        # 残る 8° 以上の区間には、もう候補が無い
        for (a, b), gp in zip(zip(azs, azs[1:]), gaps):
            if gp >= pl.GAP_DEG:
                self.assertFalse(any(a < r["az"] < b and r not in chosen for r in pool if r["class"] == "見える"))


class Dedupe(unittest.TestCase):
    def test_m76_uses_full_mountains_name(self):
        labs = [{"display": "黒テ岳", "tier": "大", "own_name": "水テ岳", "alt_name": None, "ele_m": 2986},
                {"display": "黒テ岳", "tier": "中", "own_name": "黒テ岳", "alt_name": "黒テ岳(テ山地)", "ele_m": 1793}]
        out = pd.dedupe_labels(labs)
        self.assertEqual([x["display"] for x in out], ["黒テ岳(水テ岳)", "黒テ岳(テ山地)"])


class BandOrder(unittest.TestCase):
    def test_band_order_check(self):
        ang = np.array([[-5.0, -1.0, 0.5], [-5.0, -6.0, 0.5]])   # 2 行目は累積が崩れている(作った値)
        dist = np.array([[1000.0, 5000.0, 20000.0], [1000.0, 1000.0, 20000.0]])
        r = pl.band_order_check({"ang": ang, "dist": dist}, bands=[3000.0, 10000.0, 30000.0])
        self.assertEqual(r["az_with_nonmonotonic_bands"], 1)


if __name__ == "__main__":
    unittest.main()
