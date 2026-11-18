"""展望図の実証 段階3.5 第B部(記号的な雲の絵)のテスト。通信しない。"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))
sys.path.insert(0, ROOT)

import stage2_common as c2  # noqa: E402
import stage35_clouds as cl  # noqa: E402


class TestCloudShape(unittest.TestCase):
    def test_same_input_same_svg(self):
        a = cl.cloud_svg(100, 50, 40, 60, cl.seed_of("m001", 800))
        b = cl.cloud_svg(100, 50, 40, 60, cl.seed_of("m001", 800))
        self.assertEqual(a, b)
        c = cl.cloud_svg(100, 50, 40, 60, cl.seed_of("m002", 800))
        self.assertNotEqual(a, c)

    def test_opacity_only_on_group(self):
        s = cl.cloud_svg(0, 0, 55, 80, 1)
        self.assertEqual(s.count("opacity="), 1)
        self.assertTrue(s.startswith('<g class="cloud" opacity="'))
        self.assertNotIn("fill-opacity", s)
        self.assertNotIn("filter", s)
        self.assertNotIn("Gradient", s)
        n = len(re.findall(r"<circle ", s))
        self.assertTrue(4 <= n <= 6)
        self.assertEqual(len(re.findall(r"<rect [^>]*rx=", s)), 1)

    def test_shape_fits_width(self):
        sh = cl.cloud_shape(7, 100.0)
        xs = [cx - r for cx, cy, r in sh["circles"]] + [cx + r for cx, cy, r in sh["circles"]]
        self.assertLess(max(xs) - min(xs), 100.0 * 1.15)


class TestProportional(unittest.TestCase):
    def test_opacity_linear(self):
        self.assertAlmostEqual(cl.opacity(0), 0.15)
        self.assertAlmostEqual(cl.opacity(100), 0.95)
        self.assertAlmostEqual(cl.opacity(50) - cl.opacity(25), cl.opacity(75) - cl.opacity(50))
        self.assertAlmostEqual(cl.opacity(150), 0.95)

    def test_width_linear_in_cloud(self):
        d = 30.0
        mn, mx = cl.size_bounds_deg(d)
        self.assertAlmostEqual(cl.width_deg(0, d), mn)
        self.assertAlmostEqual(cl.width_deg(100, d), mx)
        self.assertAlmostEqual(cl.width_deg(50, d), (mn + mx) / 2)

    def test_width_smaller_far_but_floor(self):
        self.assertGreater(cl.width_deg(80, 60), cl.width_deg(80, 150))
        for d in (5, 30, 100, 300, 1000):
            mn, mx = cl.size_bounds_deg(d)
            self.assertGreaterEqual(mn, cl.MIN_DEG_FLOOR)
            self.assertLessEqual(mx, cl.MAX_DEG_CAP)
            self.assertGreaterEqual(mx, mn)

    def test_start_threshold(self):
        self.assertFalse(cl.should_draw(9.99))
        self.assertTrue(cl.should_draw(10.0))
        self.assertFalse(cl.should_draw(None))
        self.assertTrue(cl.should_draw(5.0, 5.0))
        self.assertFalse(cl.should_draw(19.0, 20.0))


class TestHeight(unittest.TestCase):
    def angle_fn(self, alt, d_m):
        return float(c2.angle_deg(1000.0, alt, d_m))

    def test_levels_to_angle_and_hidden(self):
        peak = {"row_id": "x", "dist_km": 50.0}
        levels = [(800.0, 5.0, 925), (1500.0, 30.0, 850), (2000.0, 80.0, 800), (3000.0, 60.0, 700)]
        occ = self.angle_fn(1700.0, 50000.0)
        items = cl.cloud_items(peak, levels, 1000.0, self.angle_fn, occ)
        self.assertEqual([it["hpa"] for it in items], [850, 800, 700])     # 5% は描かない
        self.assertEqual([it["hidden"] for it in items], [True, False, False])
        self.assertLess(items[1]["angle"], items[2]["angle"])               # 高い雲ほど上
        self.assertAlmostEqual(items[1]["angle"], self.angle_fn(2000.0, 50000.0))
        self.assertGreater(items[1]["width_px"], items[0]["width_px"])     # 雲量に比例

    def test_no_occlusion(self):
        items = cl.cloud_items({"row_id": "x", "dist_km": 2.0}, [(500.0, 50.0, 925)], 1000.0, self.angle_fn, None)
        self.assertFalse(items[0]["hidden"])


if __name__ == "__main__":
    unittest.main()
