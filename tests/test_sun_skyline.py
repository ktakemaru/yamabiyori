"""実験 experiments/panorama_adhoc/sun_skyline.py(太陽が空の輪郭を越える時刻)のテスト。通信しない。"""
import os
import sys
import unittest
from datetime import date

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "panorama_adhoc"))
import sun_skyline as s  # noqa: E402

import sun_times  # noqa: E402

FUMOTO = (35.3996763373004, 138.56153148322406)
BUKOU = (35.99091289293749, 139.10337369578113)


def _flat_sky(deg):
    az = np.round(np.arange(0.0, 360.0 + 1e-9, 0.1), 4)
    return az, np.full(az.shape, float(deg))


def _min(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


class SunSkylineTest(unittest.TestCase):
    def test_flat_times_match_sun_times_within_2_min(self):
        for lat, lon in (FUMOTO, BUKOU, (43.06, 141.35), (26.2, 127.7)):
            for day in ("2026-03-20", "2026-06-21", "2026-12-06"):
                f = s.flat_times(lat, lon, day)
                r, st = sun_times.sun_times(lat, lon, day)
                self.assertLessEqual(abs(_min(f["rise"]) - _min(r)), 2, (lat, day))
                self.assertLessEqual(abs(_min(f["set"]) - _min(st)), 2, (lat, day))

    def test_sun_azimuth_is_south_at_noon_and_southeast_in_winter_morning(self):
        alt, az = s.sun_altaz(FUMOTO[0], FUMOTO[1], date(2026, 12, 6), 11 * 60 + 35)
        self.assertAlmostEqual(az, 180.0, delta=3.0)
        self.assertAlmostEqual(alt, 90.0 - FUMOTO[0] - 22.5, delta=1.0)
        _, az = s.sun_altaz(FUMOTO[0], FUMOTO[1], date(2026, 12, 6), 6 * 60 + 41)
        self.assertTrue(114.0 < az < 122.0, az)

    def test_zero_skyline_is_close_to_flat_times(self):
        az, top = _flat_sky(0.0)
        ev = s.skyline_events(FUMOTO[0], FUMOTO[1], "2026-12-06", az, top)
        self.assertLessEqual(abs(ev["rise_delay_min"]), 2)
        self.assertLessEqual(abs(ev["set_early_min"]), 2)
        self.assertEqual(len(ev["crossings"]), 2)

    def test_high_wall_delays_sunrise_and_reports_its_height(self):
        az, top = _flat_sky(10.0)
        ev = s.skyline_events(FUMOTO[0], FUMOTO[1], "2026-12-06", az, top)
        self.assertGreater(ev["rise_delay_min"], 40)
        self.assertGreater(ev["set_early_min"], 40)
        self.assertAlmostEqual(ev["rise"]["skyline_deg"], 10.0, places=6)
        self.assertGreaterEqual(ev["rise"]["upper_limb_apparent_deg"], 10.0)

    def test_skyline_height_is_interpolated_from_the_figure_values(self):
        az, top = _flat_sky(0.0)
        top = np.where((az >= 100) & (az <= 130), 4.0 + (az - 100) * 0.1, 0.0)
        ev = s.skyline_events(FUMOTO[0], FUMOTO[1], "2026-12-06", az, top)
        c = ev["rise"]
        self.assertAlmostEqual(c["skyline_deg"], round(s.skyline_at(az, top, c["az"]), 2), places=6)
        i = int(round(c["az"] * 10))
        self.assertAlmostEqual(c["skyline_deg"], top[i], delta=0.02)

    def test_notch_gives_extra_crossings_and_first_last_are_answers(self):
        az, top = _flat_sky(8.0)
        _, a_flat = s.sun_altaz(FUMOTO[0], FUMOTO[1], date(2026, 12, 6), 6 * 60 + 50)
        top = np.where(np.abs(az - a_flat) <= 1.0, 0.0, top)      # 日の出の方角だけ切れ目
        ev = s.skyline_events(FUMOTO[0], FUMOTO[1], "2026-12-06", az, top)
        self.assertGreaterEqual(len(ev["crossings"]), 4)
        self.assertEqual(ev["rise"], ev["crossings"][0])
        self.assertEqual(ev["set"], ev["crossings"][-1])

    def test_offset_from_reference_is_signed_clockwise(self):
        az, top = _flat_sky(0.0)
        ev = s.skyline_events(FUMOTO[0], FUMOTO[1], "2026-12-06", az, top, ref_az=105.9)
        self.assertGreater(ev["rise_offset_from_ref_deg"], 0)          # 富士山より右(南より)

    def test_svg_marks_adds_one_group(self):
        az, top = _flat_sky(2.0)
        ev = s.skyline_events(FUMOTO[0], FUMOTO[1], "2026-12-06", az, top)
        svg = '<svg viewBox="0 0 100 100"></svg>'
        out = s.svg_marks(svg, {"rows": 3, "angle_range": [0.0, 10.0], "height": 300}, [ev], 24.0, 1.0)
        self.assertEqual(out.count('class="sunmk"'), 1)
        self.assertEqual(out.count("<circle"), 2)
        self.assertTrue(out.endswith("</svg>"))


if __name__ == "__main__":
    unittest.main()
