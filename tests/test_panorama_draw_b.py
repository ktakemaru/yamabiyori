"""展望図の実証 案B の倍率違いの版の部品のテスト(通信しない)。

stage15_draw_b.py の、名前と頂の対応の数え方(線の交差・線が名前を通る・線がほかの頂に触れる・点の重なり・寝た線)。
名前・座標は作った値。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "panorama"))

import stage15_draw_b as db  # noqa: E402


def lab(name, tx, peak, r=1.8, w=30.0, y=40.0):
    """名前の枠(下端 y)と、その真下に向かう線の始まり。"""
    return {"display": name, "tier": "脇役", "box": {"x0": tx - w / 2, "x1": tx + w / 2, "y0": y - 11, "y1": y + 3},
            "lead_from": [tx, y + 4], "peak": list(peak), "dot_r": r}


class TestGeometry(unittest.TestCase):
    def test_segments_cross(self):
        self.assertTrue(db.segments_cross((0, 0), (10, 10), (0, 10), (10, 0)))
        self.assertFalse(db.segments_cross((0, 0), (10, 0), (0, 5), (10, 5)))
        self.assertFalse(db.segments_cross((0, 0), (5, 5), (5, 5), (10, 0)))   # 端が触れるだけ

    def test_point_segment_dist(self):
        self.assertAlmostEqual(db.point_segment_dist((5, 3), (0, 0), (10, 0)), 3.0)
        self.assertAlmostEqual(db.point_segment_dist((13, 4), (0, 0), (10, 0)), 5.0)

    def test_segment_hits_box(self):
        box = {"x0": 10, "x1": 20, "y0": 10, "y1": 20}
        self.assertTrue(db.segment_hits_box((0, 15), (30, 15), box))
        self.assertFalse(db.segment_hits_box((0, 0), (30, 5), box))


class TestCorrespondence(unittest.TestCase):
    def test_clean(self):
        c = db.correspondence([lab("A", 50, (50, 200)), lab("B", 120, (120, 210))])
        self.assertEqual((c["lead_crossings"], c["lead_touches_other_peak"], c["dot_overlaps"], c["flat_leads"]),
                         ([], [], [], []))
        self.assertEqual(c["closest_peak_pairs_px"][0][0], 70.7)   # hypot(70, 10)

    def test_crossing_and_touch(self):
        # A の名前は左、頂は右。B はその逆。線が交わる
        c = db.correspondence([lab("A", 50, (150, 200)), lab("B", 150, (50, 200))])
        self.assertEqual(c["lead_crossings"], [["A", "B"]])
        # A の線が B の頂の点を通る
        c = db.correspondence([lab("A", 50, (50, 300)), lab("B", 200, (50, 150))])
        self.assertIn(["A", "B"], c["lead_touches_other_peak"])

    def test_dot_overlap_and_flat(self):
        c = db.correspondence([lab("A", 50, (100, 200)), lab("B", 150, (102, 201))])
        self.assertEqual(c["dot_overlaps"], [["A", "B"]])
        c = db.correspondence([lab("A", 50, (300, 60))])      # 横 250px・縦 13px の線
        self.assertEqual(c["flat_leads"], ["A"])


if __name__ == "__main__":
    unittest.main()
