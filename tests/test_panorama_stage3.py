"""展望図の実証 段階3 の部品のテスト(通信しない。作った値だけを使い、実在の地点・日付を指さない)。

- stage3_draw: 3km より先の補間、稜線の標本、輪郭の跳びの数え方
- stage3_names: 図に出す名前の表、括弧の付け方
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import numpy as np  # noqa: E402

import stage3_draw as d3  # noqa: E402
import stage3_names as n3  # noqa: E402


# ---------------------------------------------------------------------------
# stage3_draw
# ---------------------------------------------------------------------------
class _Store:
    def __init__(self, grid):
        self.grid = grid

    def get_tile(self, x, y):
        return self.grid


class FakeDem:
    """1 枚のタイル (0, 0) だけを持つ標高。経度・緯度をそのままタイルの座標として使う(0〜1 で 1 枚)。"""

    def __init__(self, grid):
        self.store = _Store(grid)
        self.zoom = 0

    def tile_ids(self, lats, lons):
        return np.asarray(lons, dtype=float), np.asarray(lats, dtype=float)

    def have(self, x, y):
        return (x, y) == (0, 0)

    def sample(self, lats, lons, fetch=False):
        x = np.minimum((np.asarray(lons) * 256).astype(int), 255)
        y = np.minimum((np.asarray(lats) * 256).astype(int), 255)
        return self.store.grid[y, x]


def plane_grid():
    yy, xx = np.mgrid[0:256, 0:256]
    return 1000.0 + 2.0 * (xx + 0.5) + 3.0 * (yy + 0.5)


class FarBilinear(unittest.TestCase):
    def setUp(self):
        self.dem = FakeDem(plane_grid())
        self.lats = np.array([0.30, 0.41, 0.5537])
        self.lons = np.array([0.20, 0.6631, 0.47])

    def test_far_uses_bilinear(self):
        e = d3.DrawElev3(self.dem, self.dem, near_max_m=3000.0)
        v = e.at(self.lats, self.lons, np.full(3, 5000.0))
        expect = 1000.0 + 2.0 * self.lons * 256 + 3.0 * self.lats * 256
        np.testing.assert_allclose(v, expect, atol=1e-6)
        self.assertEqual(e.fallback_far, 0)

    def test_far_cell_when_switched_off(self):
        e = d3.DrawElev3(self.dem, self.dem, near_max_m=3000.0, far_bilinear=False)
        v = e.at(self.lats, self.lons, np.full(3, 5000.0))
        np.testing.assert_allclose(v, self.dem.sample(self.lats, self.lons))

    def test_missing_neighbour_tile_falls_back_to_cell(self):
        e = d3.DrawElev3(self.dem, self.dem, near_max_m=3000.0)
        lat, lon = np.array([0.999]), np.array([0.5])        # 下のタイル (0, 1) は無い
        v = e.at(lat, lon, np.array([5000.0]))
        np.testing.assert_allclose(v, self.dem.sample(lat, lon))
        self.assertEqual(e.fallback_far, 1)


class RecElev:
    """呼ばれた距離を記録し、距離に比例した高さを返す。"""

    def __init__(self):
        self.ds = []

    def at(self, lats, lons, d):
        self.ds.extend(np.asarray(d).ravel().tolist())
        return np.asarray(d) * 0.1


class RidgeSamples(unittest.TestCase):
    def test_ridge_uses_outline_distances_and_azimuth_grid(self):
        e = RecElev()
        viewer = {"lat": 35.0, "lon": 138.0, "ele_m": 1000.0}
        ds_all = d3.sky_distances()
        rl = d3.ridge_line_v3(viewer, e, 123.456, 8000.0, ds_all=ds_all)
        self.assertTrue(rl)
        self.assertTrue(set(np.round(e.ds, 6)) <= set(np.round(ds_all, 6)))
        for a, _ in rl:
            self.assertAlmostEqual(a * 10, round(a * 10), places=6)     # 0.1° の格子の上

    def test_ridge_window(self):
        e = RecElev()
        viewer = {"lat": 35.0, "lon": 138.0, "ele_m": 1000.0}
        d3.ridge_line_v3(viewer, e, 10.0, 8000.0)
        self.assertGreaterEqual(min(e.ds), 8000.0 * 0.85 - 1e-6)
        self.assertLessEqual(max(e.ds), 8000.0 * 1.05 + 1e-6)

    def test_ridge_excess_counts_only_above_outline(self):
        sky = {"az": np.array([0.0, 0.1, 0.2]), "ang": np.array([[0.0, 1.0], [0.0, 1.0], [0.0, 1.0]])}
        peaks = [{"label": "A", "ridge": [(0.0, 0.9), (0.1, 1.2)]}, {"label": "B", "ridge": None}]
        r = d3.ridge_excess(peaks, sky)
        self.assertAlmostEqual(r["max_deg"], 0.2, places=6)
        self.assertEqual(r["n_points_over_0.01deg"], 1)
        self.assertEqual([p["label"] for p in r["peaks"]], ["A"])


class StepStats(unittest.TestCase):
    def test_steps(self):
        s = d3.step_stats([1.0, 1.0, 1.0, 2.0, 2.5])
        self.assertAlmostEqual(s["share_zero"], 0.5)
        self.assertAlmostEqual(s["max"], 1.0)

    def test_empty(self):
        self.assertIsNone(d3.step_stats([np.nan])["max"])


# ---------------------------------------------------------------------------
# stage3_names
# ---------------------------------------------------------------------------
def row(display, tier="大", own=None, alt=None, ele=1000.0):
    return {"display": display, "tier": tier, "own_name": own, "alt_name": alt, "ele_m": ele}


class Names(unittest.TestCase):
    def test_override_table_has_one_entry_for_ontake(self):
        self.assertEqual(n3.DISPLAY_OVERRIDE_M76, {"m055": "御嶽山"})
        marks = {"gsi1": {"display": "木曽御嶽山", "m76_ids": ["m055"]}, "gsi2": {"display": "北岳", "m76_ids": ["m046"]}}
        out, changed = n3.apply_overrides(marks)
        self.assertEqual(out["gsi1"]["display"], "御嶽山")
        self.assertEqual(out["gsi2"]["display"], "北岳")
        self.assertEqual(len(changed), 1)

    def test_no_bracket_when_alone_in_figure(self):
        self.assertEqual(n3.figure_labels([row("男体山", tier="小", own="男体山", ele=654.0), row("北岳")]), ["男体山", "北岳"])

    def test_bracket_when_two_in_figure(self):
        labs = n3.figure_labels([row("男体山", tier="中", ele=2486.0), row("男体山", tier="小", own="男体山", ele=654.0)])
        self.assertEqual(labs, ["男体山", "男体山(654m)"])

    def test_bracket_uses_alt_name_for_m76(self):
        labs = n3.figure_labels([row("黒岳", tier="大", own="水晶岳", ele=2986.0), row("黒岳", tier="中", alt="黒岳(御坂山地)", ele=1793.0)])
        self.assertEqual(labs, ["黒岳(水晶岳)", "黒岳(御坂山地)"])

    def test_bracket_check(self):
        self.assertEqual(n3.bracket_check(["男体山(654m)", "男体山", "北岳"])["without_pair"], [])
        self.assertEqual(n3.bracket_check(["大山(193m)", "北岳"])["without_pair"], ["大山(193m)"])


if __name__ == "__main__":
    unittest.main()
