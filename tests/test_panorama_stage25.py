"""展望図の実証 段階2.5 の部品のテスト(通信しない。作った値だけを使い、実在の地点を指さない)。

- stage25_draw: 双線形補間、足もとの壁の幅、図の上端
- stage25_names: 呼び名の決まり
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import numpy as np  # noqa: E402

import stage25_draw as d25  # noqa: E402
import stage25_names as nm  # noqa: E402


class Bilinear(unittest.TestCase):
    def test_plane_is_exact(self):
        yy, xx = np.mgrid[0:6, 0:6]
        grid = 100.0 + 3.0 * (xx + 0.5) + 5.0 * (yy + 0.5)   # マスの中心での値が平面
        gx = np.array([1.0, 2.25, 3.5, 4.9])
        gy = np.array([1.0, 3.75, 2.5, 1.1])
        v = d25.bilinear_from_grid(grid, gx, gy)
        np.testing.assert_allclose(v, 100.0 + 3.0 * gx + 5.0 * gy, atol=1e-9)

    def test_cell_center_returns_cell_value(self):
        grid = np.array([[0.0, 10.0], [20.0, 30.0]])
        np.testing.assert_allclose(d25.bilinear_from_grid(grid, np.array([0.5, 1.5]), np.array([0.5, 1.5])), [0.0, 30.0])
        np.testing.assert_allclose(d25.bilinear_from_grid(grid, np.array([1.0]), np.array([1.0])), [15.0])

    def test_smoother_than_cells(self):
        grid = np.repeat(np.arange(8, dtype=float)[None, :] * 10.0, 4, axis=0)
        gx = np.linspace(0.5, 7.5, 200)
        cell = grid[2, np.floor(gx).astype(int)]
        bil = d25.bilinear_from_grid(grid, gx, np.full_like(gx, 2.5))
        self.assertLess(np.abs(np.diff(bil)).max(), np.abs(np.diff(cell)).max())


class Wall(unittest.TestCase):
    def test_width(self):
        near = np.array([1.0, 2.0, -1.0, np.nan, 0.5])
        far = np.array([0.5, 2.0, 0.0, 0.0, 1.0])
        self.assertAlmostEqual(d25.wall_width(near, far, 0.1), 0.2)

    def test_runs_wrap(self):
        az = np.round(np.arange(0.0, 360.0, 0.1), 4)
        near = np.full(len(az), -1.0)
        far = np.zeros(len(az))
        near[(az >= 350) | (az < 10)] = 1.0
        near[(az >= 100) & (az < 103)] = 1.0
        dist = np.full(len(az), 50.0)
        runs = d25.wall_runs(az, near, far, dist)
        self.assertEqual(len(runs), 2)
        self.assertAlmostEqual(runs[0]["width"], 20.0, places=1)
        self.assertEqual(runs[0]["az_from"], 350.0)

    def test_top_angle(self):
        far = np.array([0.1, 0.4, -0.2])
        self.assertAlmostEqual(d25.top_angle(far, []), 0.4)
        self.assertAlmostEqual(d25.top_angle(far, [{"draw_angle": 0.9}]), 0.9)

    def test_clip_runs(self):
        az = np.arange(0.0, 10.0, 0.1)
        ang = np.where((az >= 2) & (az < 5), 3.0, 0.0)
        runs = d25.clip_runs(az, ang, 1.0)
        self.assertEqual(len(runs), 1)
        self.assertAlmostEqual(runs[0][0], 2.0)


class Names(unittest.TestCase):
    def test_hyakumeizan_rules(self):
        self.assertEqual(nm.hyakumeizan_label("アA岳", "アA岳", 1), ("アA岳", "同じ"))
        self.assertEqual(nm.hyakumeizan_label("イロ岳", "イロ山（別）", 1)[0], "イロ山")          # 共通の 2 文字(イロ)
        self.assertEqual(nm.hyakumeizan_label("北ハニ岳", "ハニ岳", 2)[0], "北ハニ岳")              # 同じ山名が 2 つ以上
        self.assertEqual(nm.hyakumeizan_label("ホヘ岳", "トチ岳（ホヘ岳）", 1)[0], "ホヘ岳")        # 別名の部分
        self.assertEqual(nm.hyakumeizan_label("リヌ山", "ルヲ岳", 1)[0], "リヌ山")                  # 共通の部分が無い
        self.assertEqual(nm.hyakumeizan_label("ワカ山", "ワカ連山＜ヨ岳＞", 1)[0], "ワカ連山")

    def test_m76_rule_and_override(self):
        self.assertEqual(nm.m76_label({"id": "m900", "display": "タレ山", "name": "タレ山(ソ峰)"})[0], "タレ山")
        lab, why = nm.m76_label({"id": "m002", "display": "八ヶ岳", "name": "八ヶ岳(赤岳)"})
        self.assertEqual(lab, "赤岳")
        self.assertIn("八ヶ岳", why)


if __name__ == "__main__":
    unittest.main()
