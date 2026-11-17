"""展望図の実証 段階2.1(OSM の展望地の調査)の部品のテスト。通信しない。作った値だけを使い、実在の地点を指さない。

- direction の読み取り(16 方位・範囲・0 をまたぐ範囲・複数・全周・数値 1 つ・読めない値)
- 距離での絞り込み(半径ごとの数・近い順・way の center)
- 山頂と同じ場所(30m 以内)の判定
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import stage2_common as c  # noqa: E402
import stage21_osm_viewpoints as ov  # noqa: E402


def rng(r):
    return [(x["from"], x["to"], x["width"]) for x in r]


class ParseDirection(unittest.TestCase):
    def test_cardinal_single(self):
        self.assertEqual(rng(ov.parse_direction("W")), [(270.0, 270.0, 0.0)])
        self.assertEqual(rng(ov.parse_direction("nne")), [(22.5, 22.5, 0.0)])

    def test_cardinal_range(self):
        self.assertEqual(rng(ov.parse_direction("S-W")), [(180.0, 270.0, 90.0)])

    def test_wraparound(self):
        self.assertEqual(rng(ov.parse_direction("330-30")), [(330.0, 30.0, 60.0)])

    def test_multiple(self):
        self.assertEqual(rng(ov.parse_direction("70-110;250-290")), [(70.0, 110.0, 40.0), (250.0, 290.0, 40.0)])

    def test_full_circle(self):
        self.assertEqual(rng(ov.parse_direction("0-360")), [(0.0, 360.0, 360.0)])

    def test_single_number(self):
        self.assertEqual(rng(ov.parse_direction("135")), [(135.0, 135.0, 0.0)])
        self.assertEqual(rng(ov.parse_direction("360")), [(0.0, 0.0, 0.0)])
        self.assertEqual(rng(ov.parse_direction(" 45.5 ")), [(45.5, 45.5, 0.0)])

    def test_unreadable(self):
        for raw in (None, "", "forward", "north-ish", "N-"):
            self.assertIsNone(ov.parse_direction(raw), raw)

    def test_text(self):
        self.assertEqual(ov.direction_text(ov.parse_direction("0-360")), "全周")
        self.assertIn("幅60", ov.direction_text(ov.parse_direction("330-30")))

    def test_az_name(self):
        self.assertEqual(ov.az_name(0), "北")
        self.assertEqual(ov.az_name(359), "北")
        self.assertEqual(ov.az_name(170), "南")
        self.assertEqual(ov.az_name(275), "西")


class Within(unittest.TestCase):
    CENTER = {"lat": 35.0, "lon": 138.0}

    def _el(self, i, az, d, way=False):
        la, lo = c.dest_points(self.CENTER["lat"], self.CENTER["lon"], [az], [d])
        if way:
            return {"type": "way", "id": i, "center": {"lat": float(la[0]), "lon": float(lo[0])}, "tags": {}}
        return {"type": "node", "id": i, "lat": float(la[0]), "lon": float(lo[0]), "tags": {}}

    def test_radius_and_order(self):
        els = [self._el(1, 90, 800), self._el(2, 180, 20), self._el(3, 0, 290), self._el(4, 270, 400, way=True),
               self._el(5, 45, 1500), {"type": "way", "id": 6, "tags": {}}]
        hits = ov.within(self.CENTER, els, 1000)
        self.assertEqual([h["id"] for h in hits], [2, 3, 4, 1])
        self.assertEqual(ov.count_by_radius(hits), {150: 1, 300: 2, 500: 3, 1000: 4})
        self.assertAlmostEqual(hits[1]["dist_m"], 290, delta=2)
        self.assertAlmostEqual(hits[2]["az_deg"], 270, delta=0.5)

    def test_boundary_300(self):
        hits = ov.within(self.CENTER, [self._el(1, 10, 299), self._el(2, 10, 302)], 300)
        self.assertEqual([h["id"] for h in hits], [1])

    def test_same_place(self):
        self.assertTrue(ov.is_same_place(0.0))
        self.assertTrue(ov.is_same_place(30.0))
        self.assertFalse(ov.is_same_place(30.5))

    def test_bbox_and_query(self):
        bb = ov.bbox([{"lat": 35.0, "lon": 138.0}, {"lat": 36.0, "lon": 139.5}])
        self.assertEqual(bb, (34.98, 137.98, 36.02, 139.52))
        q = ov.overpass_query(bb)
        self.assertIn("node[tourism=viewpoint](34.98,137.98,36.02,139.52)", q)
        self.assertIn("out center tags", q)


if __name__ == "__main__":
    unittest.main()
