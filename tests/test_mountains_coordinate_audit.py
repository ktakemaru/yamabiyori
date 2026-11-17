"""76 座の座標の点検の部品のテスト(通信しない。作った名前・作った点だけを使い、実在の山を指さない)。

- 名前の照らし方(括弧の補足・括弧の中・辞書の呼び名・辞書の対応先)
- 「別の山の近く」の判定
- 「1003 山の点は別の峰」の印
- 区分
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments", "panorama"))

import audit_mountain_coordinates as au  # noqa: E402


def pt(name, lat, lon, ele=1000.0):
    return {"name": name, "lat": lat, "lon": lon, "ele_m": ele, "variants": au.name_variants(name)}


class NameKeys(unittest.TestCase):
    def test_strip_and_inner(self):
        k = au.mountain_keys("アイ山(ウエ岳)")
        self.assertEqual(k["アイ山"], "name")
        self.assertEqual(k["ウエ岳"], "括弧の中")

    def test_normalize(self):
        # ケ→ヶ・ノ の正規化は段階1 と同じ
        self.assertIn("オヶ岳", au.mountain_keys("オケ岳"))
        self.assertEqual(au.name_variants("カキ山＜クコ岳＞"), {"カキ山", "クコ岳"})

    def test_dictionary_names(self):
        k = au.mountain_keys("北サシ岳", ["北サシ岳", ("サシ岳", "辞書の対応先")])
        self.assertEqual(k["北サシ岳"], "name")
        self.assertEqual(k["サシ岳"], "辞書の対応先")

    def test_match_by_name_no_distance_limit_and_far(self):
        pts = [pt("スセ岳", 35.0, 139.0 + 0.08), pt("スセ岳", 37.0, 139.0), pt("ソタ山", 35.0, 139.0)]
        res = au.match_by_name(au.mountain_keys("スセ岳"), pts, 35.0, 139.0)
        self.assertIsNotNone(res["best"])
        self.assertGreater(res["best"]["dist_m"], 3000)        # 3km を超えても名前で拾う
        self.assertEqual(res["n_same_name"], 1)
        self.assertEqual(len(res["far"]), 1)                    # 50km を超える同名の点は候補にしない
        self.assertEqual(res["best"]["matched"], ["スセ岳"])

    def test_no_match(self):
        res = au.match_by_name(au.mountain_keys("チツ山"), [pt("テト岳", 35.0, 139.0)], 35.0, 139.0)
        self.assertIsNone(res["best"])


class NearOther(unittest.TestCase):
    def test_flag_when_other_name_is_nearer(self):
        pts = [pt("ナニ岳", 35.06, 139.0), pt("ヌネ岳", 35.001, 139.0)]
        keys = au.mountain_keys("ナニ岳")
        best = au.match_by_name(keys, pts, 35.0, 139.0)["best"]
        near = au.nearest_point(pts, 35.0, 139.0)
        self.assertTrue(au.near_other_mountain(best, near, keys))

    def test_no_flag_when_same_name_is_nearest(self):
        pts = [pt("ナニ岳", 35.001, 139.0), pt("ヌネ岳", 35.06, 139.0)]
        keys = au.mountain_keys("ナニ岳")
        best = au.match_by_name(keys, pts, 35.0, 139.0)["best"]
        near = au.nearest_point(pts, 35.0, 139.0)
        self.assertFalse(au.near_other_mountain(best, near, keys))

    def test_no_flag_without_same_name(self):
        near = au.nearest_point([pt("ヌネ岳", 35.001, 139.0)], 35.0, 139.0)
        self.assertFalse(au.near_other_mountain(None, near, au.mountain_keys("ナニ岳")))


class OtherPeak(unittest.TestCase):
    def test_inner_name_unmatched_and_elevation_differs(self):
        self.assertTrue(au.other_peak("ハヒ山(フヘ山)", ["ハヒ山"], -40.0))

    def test_inner_name_matched(self):
        self.assertFalse(au.other_peak("ハヒ山(フヘ山)", ["ハヒ山", "フヘ山"], 1.0))

    def test_same_elevation(self):
        self.assertFalse(au.other_peak("ホマ岳", ["マ岳"], 0.0))

    def test_dictionary_only_match(self):
        self.assertTrue(au.other_peak("東ミム岳", ["ミム岳"], -6.0))


class Category(unittest.TestCase):
    def test_edges(self):
        self.assertEqual(au.category(99.9), "100m未満")
        self.assertEqual(au.category(100.0), "100〜300m")
        self.assertEqual(au.category(300.0), "300m〜1km")
        self.assertEqual(au.category(1000.0), "1〜3km")
        self.assertEqual(au.category(3000.0), "3km以上")
        self.assertEqual(au.category(None), "照らす相手なし")

    def test_bearing_text(self):
        self.assertEqual(au.bearing_text(0), "北")
        self.assertEqual(au.bearing_text(359), "北")
        self.assertEqual(au.bearing_text(180), "南")
        self.assertEqual(au.bearing_text(292.5), "西北西")


if __name__ == "__main__":
    unittest.main()
