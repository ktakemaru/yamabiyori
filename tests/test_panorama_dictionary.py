"""展望図の実証 段階2 第1部: 山名辞書(experiments/panorama/dictionary/)のテスト。

通信しない。国土地理院「日本の主な山岳標高」の GeoJSON(cache/panorama/gsi_1003/。リポジトリに入れない)が
手元に無い環境では、材料との照合のテストだけ skip する。
"""
import glob
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAN = os.path.join(ROOT, "experiments", "panorama")
sys.path.insert(0, ROOT)
sys.path.insert(0, PAN)

import peak_dictionary as pd  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

DICT_DIR = os.path.join(PAN, "dictionary")
GSI_DIR = os.path.join(ROOT, "cache", "panorama", "gsi_1003")
HAVE_GSI = bool(glob.glob(os.path.join(GSI_DIR, "*.geojson")))


class DictionaryContents(unittest.TestCase):
    def setUp(self):
        self.d = pd.load(DICT_DIR)

    def test_hyakumeizan_is_exactly_100_without_duplicates(self):
        hy = self.d["hyakumeizan"]
        self.assertEqual(len(hy), 100)
        self.assertEqual(sorted(h["no"] for h in hy), list(range(1, 101)))
        self.assertEqual(len({h["name"] for h in hy}), 100)
        keys = {(h["material"]["name"], h["material"]["ele_m"], h["material"]["pref"]) for h in hy}
        self.assertEqual(len(keys), 100)

    def test_all_76_ids_present(self):
        ids = [e["id"] for e in self.d["m76"]]
        self.assertEqual(len(ids), len(MOUNTAINS))
        self.assertEqual(sorted(ids), sorted(m["id"] for m in MOUNTAINS))

    def test_every_hyakumeizan_and_m76_has_display_name(self):
        for h in self.d["hyakumeizan"]:
            self.assertTrue(h["name"].strip())
        for e in self.d["m76"]:
            self.assertTrue(e["display"].strip(), e["id"])

    def test_tier_rule(self):
        self.assertEqual(pd.tier_of(True, False), pd.TIER_BIG)
        self.assertEqual(pd.tier_of(False, True), pd.TIER_MID)
        self.assertEqual(pd.tier_of(True, True), pd.TIER_BIG)
        self.assertIsNone(pd.tier_of(False, False))

    def test_no_lat_lon_like_numbers_in_dictionary_files(self):
        # 緯度(20〜46)・経度(122〜154)らしい小数が入っていないこと(標高は整数で持つ)
        pat = re.compile(r"(?<![\d.])(\d{2,3})\.(\d{2,})")
        for path in glob.glob(os.path.join(DICT_DIR, "*.json")):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for m in pat.finditer(text):
                v = float(m.group(0))
                self.assertFalse(20 <= v <= 46 or 122 <= v <= 154, f"{os.path.basename(path)}: {m.group(0)}")
            data = json.loads(text)
            self.assertFalse(_has_key(data, {"lat", "lon", "latitude", "longitude", "coordinates"}), path)

    def test_similar_groups_contain_marked_mountain(self):
        for gr in self.d["similar"]:
            self.assertGreaterEqual(len(gr["members"]), 2)
            self.assertTrue(any(m.get("hyakumeizan") or m.get("m76") for m in gr["members"]), gr["names"])


def _has_key(o, keys):
    if isinstance(o, dict):
        return any(k in keys for k in o) or any(_has_key(v, keys) for v in o.values())
    if isinstance(o, list):
        return any(_has_key(v, keys) for v in o)
    return False


class DisplayAndTiers(unittest.TestCase):
    """作った材料で、格・呼び名・重複の付け方を確かめる(実在の座標は使わない)。"""

    def setUp(self):
        self.pdict = pd.PeakDictionary(DICT_DIR)

    def test_attach_marks_with_fake_materials(self):
        h = self.pdict.hy[0]
        fake = [
            {"src": "gsi1003", "id": "g1", "name": h["material"]["name"], "ele_m": float(h["material"]["ele_m"]),
             "pref": h["material"]["pref"]},
            {"src": "gsi1003", "id": "g2", "name": "テスト山＜北峰＞", "ele_m": 1000.0, "pref": "どこか県"},
            {"src": "gsi1003", "id": "g3", "name": "テスト山＜南峰＞", "ele_m": 1200.0, "pref": "どこか県"},
        ]
        marks = self.pdict.attach(fake)
        self.assertEqual(marks["g1"]["tier"], pd.TIER_BIG)
        self.assertEqual(marks["g1"]["display"], h["name"])
        self.assertIsNone(marks["g2"]["tier"])
        self.assertEqual(marks["g2"]["display"], "北峰")      # いちばん高い峰でない → 山頂名
        self.assertEqual(marks["g3"]["display"], "テスト山")  # いちばん高い峰 → 飾りを外す

    def test_m76_only_mountain_is_mid(self):
        e = next(e for e in self.pdict.m76 if e["match"] == "mountains_only" and not e["hyakumeizan_no"])
        marks = self.pdict.attach([{"src": "MOUNTAINS", "id": e["id"], "name": e["name"], "ele_m": 1000.0}])
        self.assertEqual(marks[e["id"]]["tier"], pd.TIER_MID)
        self.assertEqual(marks[e["id"]]["display"], e["display"])

    def test_dedupe_labels(self):
        labs = [{"display": "A山", "tier": "大", "own_name": "B峰", "ele_m": 1673},
                {"display": "A山", "tier": "中", "own_name": "A山", "ele_m": 1567},
                {"display": "C山", "tier": "小", "own_name": "C山", "ele_m": 900}]
        out = pd.dedupe_labels(labs)
        self.assertEqual([x["display"] for x in out], ["A山(B峰)", "A山(1567m)", "C山"])

    def test_strip_decor(self):
        self.assertEqual(pd.strip_decor("富士山＜剣ヶ峯＞"), "富士山")
        self.assertEqual(pd.strip_decor("東岳（悪沢岳）"), "東岳")
        self.assertEqual(pd.summit_name("大雪山（ヌタプカウシペ）＜旭岳＞"), "旭岳")


@unittest.skipUnless(HAVE_GSI, "国土地理院の 1003 山の GeoJSON が手元に無い(cache/panorama/gsi_1003/)")
class DictionaryAgainstMaterials(unittest.TestCase):
    def test_all_100_hyakumeizan_resolve_to_one_material(self):
        import stage1_daibosatsu as s1
        mats, _, _, _ = s1.load_materials()
        pdict = pd.PeakDictionary(DICT_DIR)
        marks = pdict.attach(mats)
        self.assertEqual(pdict.missing["hyakumeizan"], [])
        nos = [v["hyakumeizan_no"] for v in marks.values() if v["hyakumeizan_no"]]
        self.assertEqual(sorted(nos), list(range(1, 101)))
        self.assertEqual(pdict.missing["m76"], [])


if __name__ == "__main__":
    unittest.main()
