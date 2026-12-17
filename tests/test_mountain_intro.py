"""山の簡単な説明の材料(mountain_intro。2026-12-17)のテスト。通信しない。"""
import unittest
from pathlib import Path

import mountain_intro as MI
import mountain_terrain as mt
import mountain_weather_core as core

AZ = [i * 22.5 for i in range(16)]


def profile(**kw):
    p = {"azimuths_deg": AZ, "drop_m": [500.0] * 16, "horizon_deg": [-5.0] * 16, "horizon_near_deg": [-9.0] * 16,
         "exposure_deg": 0.0, "ridge_axis_deg": 45.0}
    p.update(kw)
    return p


MTN = {"id": "m001", "name": "見本山", "elevation_m": 1500, "region": "関東甲信", "access": "登山"}


class Facts(unittest.TestCase):
    def test_ridge_and_the_wind_across_it(self):
        r = MI.facts(MTN, profile())["ridge"]
        self.assertEqual((r["along"], r["across"]), (["北東", "南西"], ["南東", "北西"]))
        self.assertIsNone(MI.facts(MTN, profile(ridge_axis_deg=None))["ridge"])

    def test_big_drops_use_the_windward_border(self):
        d = [500.0] * 16
        d[0], d[4] = 900.0, 700.0
        f = MI.facts(MTN, profile(drop_m=d))
        self.assertEqual([(x["az_name"], x["drop_m"]) for x in f["big_drops"]], [("北", 900), ("東", 700)])
        self.assertTrue(all(x["ratio"] >= mt.REL_DROP_WINDWARD for x in f["big_drops"]))
        self.assertEqual(MI.facts(MTN, profile())["big_drops"], [])                 # どの方位も同じなら「大きく落ち込む」は無い

    def test_higher_terrain_is_shelter_and_not_open(self):
        h = [-5.0] * 16
        h[8] = 1.5
        f = MI.facts(MTN, profile(horizon_deg=h))
        self.assertEqual([x["az_name"] for x in f["shelter"]["within_10km"]], ["南"])
        self.assertEqual(f["shelter"]["within_3km"], [])
        self.assertNotIn("南", f["wind_open"])
        self.assertEqual(len(f["wind_open"]), 15)

    def test_missing_values_are_not_filled(self):
        d, h = [500.0] * 16, [-5.0] * 16
        d[3] = h[3] = None
        f = MI.facts(MTN, profile(drop_m=d, horizon_deg=h))
        self.assertNotIn(mt.compass16(AZ[3]), f["wind_open"])
        self.assertEqual(f["mean_drop_m"], 500)

    def test_the_same_mark_for_every_mountain_is_not_material(self):
        """「吹きさらし」は全部の山に付くので、説明の材料に入れない(利用者の決定 2026-12-17 D23)。"""
        self.assertNotIn("exposure", MI.facts(MTN, profile()))
        for m in core.MOUNTAINS:
            self.assertNotIn("吹きさらし", str(MI.facts(m)), m["name"])

    def test_only_in_the_diagnosis_mode(self):
        """探索モードのランキング・おすすめの一覧には付けない。"""
        root = Path(core.__file__).resolve().parent
        self.assertIn('"mountain_intro": mountain_intro.facts(mtn)', (root / "mountain_weather_detail.py").read_text(encoding="utf-8"))
        self.assertNotIn("mountain_intro", (root / "mountain_weather_mvp.py").read_text(encoding="utf-8"))

    def test_unregistered_place_is_none(self):
        self.assertIsNone(MI.facts({"id": None, "name": "登録外の山", "elevation_m": 900, "region": "登録外", "access": "指定"}))

    def test_all_mountains_have_material(self):
        for m in core.MOUNTAINS:
            f = MI.facts(m)
            self.assertIsNotNone(f, m["name"])
            self.assertEqual(f["elevation_m"], m["elevation_m"])
            if m["id"] != "m012":
                self.assertIsNotNone(f["fuji"], m["name"])


if __name__ == "__main__":
    unittest.main()
