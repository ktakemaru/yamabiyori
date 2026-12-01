"""実験 experiments/panorama_adhoc/weekend_check.py(答え合わせの表)のテスト。通信しない。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments", "panorama_adhoc"))
import weekend_check as w  # noqa: E402


class WeekendCheckTest(unittest.TestCase):
    def test_refresh_keeps_user_fields_and_replaces_forecast(self):
        old = {"rows": [{"key": "fumoto", "date": "2026-12-06", "time": "08:00", "forecast": {"x": 1},
                         "actual": {"sky": "晴れ"}, "memo": "ライブカメラで確認"}],
               "bukou_site_checks": [{"item": "a", "actual": "見えた"}], "fumoto_sun_check": {"actual": "07:05"}}
        new = {"rows": [{"key": "fumoto", "date": "2026-12-06", "time": "08:00", "forecast": {"x": 2},
                         "actual": {"sky": None}, "memo": None},
                        {"key": "bukou", "date": "2026-12-06", "time": "08:00", "forecast": {"x": 3},
                         "actual": {"sky": None}, "memo": None}],
               "bukou_site_checks": [{"item": "a", "actual": None}], "fumoto_sun_check": {"actual": None}}
        out = w.merge_forecast(old, new)
        self.assertEqual(out["rows"][0]["forecast"], {"x": 2})
        self.assertEqual(out["rows"][0]["actual"], {"sky": "晴れ"})
        self.assertEqual(out["rows"][0]["memo"], "ライブカメラで確認")
        self.assertEqual(out["rows"][1]["actual"], {"sky": None})
        self.assertEqual(out["bukou_site_checks"][0]["actual"], "見えた")
        self.assertEqual(out["fumoto_sun_check"]["actual"], "07:05")

    def test_refresh_one_point_keeps_the_other_forecast(self):
        """片方の地点(武甲)だけ取り直しても、もう片方(ふもとっぱら)の予報の欄は残る(2026-12-02 の直し)。"""
        old = {"rows": [{"key": "fumoto", "date": "2026-12-06", "time": "08:00", "forecast": {"source": "f.json", "x": 1},
                         "actual": {"sky": "晴れ"}, "memo": None},
                        {"key": "bukou", "date": "2026-12-06", "time": "08:00", "forecast": {"source": "b.json", "x": 2},
                         "actual": {"sky": None}, "memo": None}]}
        new = {"rows": [{"key": "fumoto", "date": "2026-12-06", "time": "08:00", "forecast": {"source": None},
                         "actual": {"sky": None}, "memo": None},
                        {"key": "bukou", "date": "2026-12-06", "time": "08:00", "forecast": {"source": "b_r.json", "x": 3},
                         "actual": {"sky": None}, "memo": None}]}
        out = w.merge_forecast(old, new, points={"bukou"})
        self.assertEqual(out["rows"][0]["forecast"], {"source": "f.json", "x": 1})
        self.assertEqual(out["rows"][0]["actual"], {"sky": "晴れ"})
        self.assertEqual(out["rows"][1]["forecast"], {"source": "b_r.json", "x": 3})

    def test_states_match_the_earlier_label_words(self):
        for s in ("見える", "雲がかかる", "雲で見えない", "雲の下", "かすみで見えない", "手前に隠れる", "判別できない"):
            self.assertIn(s, w.STATE_CHOICES)


if __name__ == "__main__":
    unittest.main()
