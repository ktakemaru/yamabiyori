"""展望図の実証 段階2.5 第1部 視点の選び方のテスト(通信しない。作った値だけを使い、実在の地点を指さない)。

300m・−50m の境目、名前の優先、近さ、山頂と同じ場所(30m)、図に書く視点の出どころ。
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import viewpoints as vps  # noqa: E402


def vp(name, dist, diff):
    return {"name": name or "名前なし", "has_name": bool(name), "dist_m": dist, "dem_diff_m": diff}


class ChooseViewpoint(unittest.TestCase):
    def test_radius_boundary(self):
        self.assertEqual(vps.choose([vp("A", 300.0, 0.0)])[0]["name"], "A")
        self.assertIsNone(vps.choose([vp("A", 300.1, 0.0)])[0])

    def test_elevation_boundary(self):
        self.assertEqual(vps.choose([vp("A", 100.0, -50.0)])[0]["name"], "A")      # ちょうど −50m は使う
        self.assertIsNone(vps.choose([vp("A", 100.0, -50.1)])[0])
        self.assertIsNone(vps.choose([vp("A", 100.0, None)])[0])                   # 標高差が分からないものは使わない
        self.assertEqual(vps.choose([vp("A", 100.0, 80.0)])[0]["name"], "A")       # 高いのはよい

    def test_named_first_then_nearest(self):
        best, ok = vps.choose([vp(None, 50.0, 0.0), vp("遠い名前", 250.0, -10.0), vp("近い名前", 200.0, -10.0)])
        self.assertEqual(best["name"], "近い名前")
        self.assertEqual(len(ok), 3)
        best, _ = vps.choose([vp(None, 150.0, 0.0), vp(None, 120.0, 0.0), vp("低すぎる", 10.0, -60.0)])
        self.assertEqual(best["dist_m"], 120.0)

    def test_same_place(self):
        self.assertTrue(vps.is_same_place(vp("A", 30.0, 0.0)))
        self.assertFalse(vps.is_same_place(vp("A", 30.5, 0.0)))
        self.assertFalse(vps.is_same_place(None))

    def test_source_text(self):
        t = vps.source_text({"source": vps.SRC_OSM, "label": "岩", "az_name": "南", "dist_m": 276.4, "center_is_summit": True})
        self.assertEqual(t, "視点: 岩(OpenStreetMap の展望地。山頂の南 276m)")
        t = vps.source_text({"source": vps.SRC_OSM, "label": "台", "az_name": "西", "dist_m": 200, "center_is_summit": False})
        self.assertIn("山頂の点から測った距離ではない", t)
        self.assertEqual(vps.source_text({"source": vps.SRC_SUMMIT}), "視点: 山頂(国土地理院の山頂の点)")
        t = vps.source_text({"source": vps.SRC_MOUNTAINS, "borrowed_name": {"name": "X", "dist_m": 20}, "name_unverified": True})
        self.assertIn("ヤマビヨリの座標(山頂の点ではない)", t)
        self.assertIn("名前の意味は未確認", t)


if __name__ == "__main__":
    unittest.main()
