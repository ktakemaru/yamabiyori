"""地図を描く部品(biyori_map)の確かめ(通信なし)。

fingerprint: マークの絵・色・縦横の比を 1 つの文字列にした sha256。ビヨリコンシェルの正本(791061d の concierge/map.py・map_html.py)から
同じ手順で取った値と同じ。ヤマビヨリとホシビヨリの写しは、この値が同じでなければならない(正本を変えたら、両方の写しとこの値を直す)。"""
import math
import unittest

from biyori_map import base as B

CANONICAL_FINGERPRINT = "56571ccf7730c827db0b66334bca19af19627b838b0d2d6236ee17561d48c938"


class Copy(unittest.TestCase):
    def test_fingerprint_matches_canonical(self):
        self.assertEqual(B.fingerprint(), CANONICAL_FINGERPRINT)

    def test_fingerprint_changes_with_a_mark(self):
        self.assertNotEqual(B.fingerprint(marks=dict(B.MARKS, mountain=B.MARKS["mountain"] + " ")), CANONICAL_FINGERPRINT)

    def test_data_is_present_and_wide_enough(self):
        land = B.load_land()
        self.assertIsNotNone(land)
        self.assertEqual(land["bbox"], [135.5, 32.8, 142.8, 39.0])
        self.assertTrue(any(c["name"] == "東京都" for c in B.load_cities()))


class FrameTest(unittest.TestCase):
    PTS = [(38.1447, 140.4406), (34.8628, 139.0017), (36.2, 136.7717), (35.681, 139.767)]

    def test_all_points_inside_with_margin(self):
        fr = B.Frame(self.PTS, margin=8)
        for lat, lon in self.PTS:
            self.assertTrue(fr.inside(lat, lon, 8), (lat, lon))

    def test_aspect_is_kept_and_land_covers(self):
        fr = B.Frame(self.PTS, margin=8)
        a, b, s, n = fr.bounds()
        self.assertAlmostEqual((b - a) * fr.k, B.FX1 - B.FX0, places=6)
        self.assertAlmostEqual((n - s) * fr.k * B.ASPECT, B.FY1 - B.FY0, places=6)
        self.assertTrue(B.land_covers(B.load_land(), fr))

    def test_few_close_points_do_not_zoom_in_too_far(self):
        self.assertAlmostEqual(B.Frame([(35.7, 139.7), (35.8, 139.8)]).k, B.K_MAX)

    def test_frame_outside_land_data_gives_plain_background(self):
        fr = B.Frame([(41.0, 141.0), (40.0, 140.0)])
        svg, d = B.background(B.load_land(), fr)
        self.assertEqual(d, "")
        self.assertIn('fill="#FFFFFF"', svg)


class CloudCells(unittest.TestCase):
    def setUp(self):
        self.fr = B.Frame([(35.0, 138.0), (36.0, 139.0)], pad_deg=0.0)
        self.index = {"a": {"lat": 35.10, "lon": 138.10}, "b": {"lat": 35.20, "lon": 138.20}, "c": {"lat": 35.60, "lon": 138.60}}

    def level_at(self, cells, lat, lon):
        x, y = self.fr.xy(lat, lon)
        return [lv for cx, cy, w, h, lv in cells if cx <= x < cx + w and cy <= y < cy + h]

    def test_mean_per_cell_and_three_levels(self):
        cells = B.cloud_cells({"a": 20.0, "b": 60.0, "c": 75.0}, self.index, self.fr)
        self.assertEqual(self.level_at(cells, 35.15, 138.15), [1])       # (20 + 60) / 2 = 40 → 半分ほど
        self.assertEqual(self.level_at(cells, 35.60, 138.60), [2])       # 75 → 多い
        self.assertEqual(self.level_at(cells, 35.90, 138.90), [None])    # 値が無い → 斜線

    def test_boundaries(self):
        for value, level in ((29.9, 0), (30.0, 1), (59.9, 1), (60.0, 2)):
            cells = B.cloud_cells({"a": value}, self.index, self.fr)
            self.assertEqual(self.level_at(cells, 35.10, 138.10), [level], value)

    def test_svg_hatch_and_paint(self):
        svg = B.cloud_svg(B.cloud_cells({"a": 20.0, "c": 75.0}, self.index, self.fr))
        self.assertIn('fill="url(#bmhx)"', svg)
        self.assertIn('fill-opacity="0.66"', svg)
        self.assertNotIn('fill-opacity="0.34"', svg)

    def test_frame_cells_ids(self):
        cells = B.frame_cells(self.fr)
        self.assertEqual(len({c["id"] for c in cells}), len(cells))
        self.assertIn(B.cell_id(35.10, 138.10), {c["id"] for c in cells})
        self.assertEqual(B.cell_id(34.625, 136.625), "g138_546")


class Spread(unittest.TestCase):
    BOUNDS = (B.FX0 + 7, B.FX1 - 7, B.FY0 + 7, B.FY1 - 7)

    def test_edge_marks_stay_where_they_are(self):
        """正本の spread は幅 680 の図の枠(x 72〜628・y 52〜634)で直すので、幅 380 の図の西・北の端の点が内側へずれる。写しは枠を受け取る。"""
        pts = [[53.8, 200.0], [300.0, 23.5]]
        B.spread(pts, [[200.0, 300.0]], 20, self.BOUNDS)
        self.assertEqual(pts, [[53.8, 200.0], [300.0, 23.5]])

    def test_close_marks_are_separated_inside_bounds(self):
        pts = [[20.0, 20.0], [21.0, 20.0], [22.0, 21.0]]
        B.spread(pts, [], 6, self.BOUNDS)
        for i in range(3):
            self.assertTrue(self.BOUNDS[0] <= pts[i][0] <= self.BOUNDS[1] and self.BOUNDS[2] <= pts[i][1] <= self.BOUNDS[3])
            for j in range(i + 1, 3):
                self.assertGreaterEqual(math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]), 5.0)

    def test_same_input_same_output(self):
        a = B.spread([[20.0, 20.0], [20.0, 20.0]], [], 6, self.BOUNDS)
        b = B.spread([[20.0, 20.0], [20.0, 20.0]], [], 6, self.BOUNDS)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
