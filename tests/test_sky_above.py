"""頭の上の雲(sky_above.py・探索の --json-out の sky_above・レポートの 1 行・地図の文)のオフラインテスト。通信しない。

点数・危険信号・順位・画面の表は変えない(見せるためだけの値。利用者の決定 2026-12-09)。
"""
import copy
import os
import re
import sys
import unittest
from datetime import date

import mountain_weather_core as core
import sky_above as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import report_map  # noqa: E402

import tests.test_cloud_grid as cloud_tests  # noqa: E402  (クラスを名前で読み込むと、そのテストもここで走るので、モジュールで読む)
from tests.test_report import load  # noqa: E402
from tests.test_report_map import DATA, map_data, map_part, page_of_data  # noqa: E402

SUMMIT = 1000.0


def hour(summit=10.0, levels=None, mid=0.0, high=0.0):
    """1 時刻の値。levels: {hPa: (雲 %, 高さ m)}。"""
    v = {S.SUMMIT_RAW_VAR: summit, "cloudcover_mid": mid, "cloudcover_high": high}
    for p in core.LEVEL_STACK_HPA:
        c, z = (levels or {}).get(p, (0.0, 0.0))
        v[f"cloudcover_{p}hPa"] = c
        v[f"geopotential_height_{p}hPa"] = z
    return v


def hourly_of(day, per_hour, other_day=None):
    """日の 0〜23 時の hourly。per_hour: 時 → 1 時刻の値(無い時は晴れ)。"""
    out = {"time": []}
    keys = list(hour().keys())
    for k in keys:
        out[k] = []
    for d in [day] + ([other_day] if other_day else []):
        for h in range(24):
            out["time"].append(f"{d}T{h:02d}:00")
            v = per_hour.get(h, hour()) if d == day else hour()
            for k in keys:
                out[k].append(v.get(k))
    return out


ABOVE = hour(levels={700: (80.0, 3000.0)})          # 山頂(1000 m)より上の気圧面に雲
BELOW = hour(levels={925: (90.0, 700.0)})           # 山頂より下に雲(雲海)
BOTH = hour(levels={925: (90.0, 700.0), 700: (80.0, 3000.0)})
HIGH = hour(high=90.0)                              # 上層の雲だけ
IN = hour(summit=70.0)


class TestClassifyHour(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(S.classify_hour(IN, SUMMIT), (S.IN_CLOUD, set()))
        self.assertEqual(S.classify_hour(ABOVE, SUMMIT), (S.ABOVE_ONLY, {"level"}))
        self.assertEqual(S.classify_hour(BELOW, SUMMIT), (S.BELOW_ONLY, set()))
        self.assertEqual(S.classify_hour(BOTH, SUMMIT), (S.BOTH, {"level"}))
        self.assertEqual(S.classify_hour(hour(), SUMMIT), (S.CLEAR, set()))

    def test_mid_and_high_count_as_above(self):
        self.assertEqual(S.classify_hour(HIGH, SUMMIT), (S.ABOVE_ONLY, {"high"}))
        self.assertEqual(S.classify_hour(hour(mid=55.0), SUMMIT), (S.ABOVE_ONLY, {"mid"}))
        self.assertEqual(S.classify_hour(hour(mid=49.9, high=49.9), SUMMIT), (S.CLEAR, set()))

    def test_border_values(self):
        self.assertEqual(S.classify_hour(hour(summit=50.0), SUMMIT)[0], S.IN_CLOUD)              # 50 % 以上は雲の中
        self.assertEqual(S.classify_hour(hour(levels={850: (80.0, SUMMIT)}), SUMMIT)[0], S.BELOW_ONLY)   # 同じ高さは下
        self.assertEqual(S.classify_hour(hour(levels={850: (49.0, 3000.0)}), SUMMIT)[0], S.CLEAR)

    def test_missing_summit_value_is_no_class(self):
        self.assertEqual(S.classify_hour(hour(summit=None), SUMMIT), (None, set()))

    def test_missing_level_values_are_skipped(self):
        v = hour(levels={700: (80.0, 3000.0)})
        v["geopotential_height_700hPa"] = None
        self.assertEqual(S.classify_hour(v, SUMMIT)[0], S.CLEAR)


class TestDayValues(unittest.TestCase):
    DAY = "2026-12-10"

    def values(self, per_hour, other_day=None):
        return S.day_values(hourly_of(self.DAY, per_hour, other_day), SUMMIT, {self.DAY})[self.DAY]

    def test_counts_only_six_to_fifteen(self):
        v = self.values({5: ABOVE, 6: ABOVE, 15: BELOW, 16: ABOVE})
        self.assertEqual(v["hours"], {"above_only": 1, "in_cloud": 0, "below_only": 1, "both": 0, "clear": 8})
        self.assertEqual(v["valid_hours"], 10)

    def test_stages(self):
        def st(n):
            return self.values({h: ABOVE for h in range(6, 6 + n)})["stage"]
        self.assertEqual([st(n) for n in (0, 2, 3, 5, 6, 10)], ["none", "none", "some", "some", "overcast", "overcast"])

    def test_both_counts_as_above(self):
        v = self.values({h: (BOTH if h < 9 else ABOVE) for h in range(6, 12)})
        self.assertEqual((v["above_hours"], v["stage"], v["sea_hours"], v["sea"]), (6, "overcast", 3, True))

    def test_short_day_has_no_stage(self):
        per = {h: ABOVE for h in range(6, 16)}
        per[9] = hour(summit=None)
        v = self.values(per)
        self.assertEqual((v["valid_hours"], v["above_hours"], v["stage"], v["sea"]), (9, 9, None, False))

    def test_high_cloud_wording(self):
        v = self.values({h: (HIGH if h < 10 else ABOVE) for h in range(6, 13)})     # 上 7 時間のうち上層だけ 4 時間
        self.assertEqual((v["above_hours"], v["above_by"]["high"], v["high_cloud"]), (7, 4, True))
        v = self.values({h: (HIGH if h < 9 else ABOVE) for h in range(6, 12)})      # 6 時間のうち 3 時間(半分ちょうど)
        self.assertFalse(v["high_cloud"])
        self.assertTrue(S.report_line(self.values({h: HIGH for h in range(6, 16)})).startswith("頭の上: 高い雲がかかりがち"))

    def test_sea_line(self):
        v = self.values({h: BELOW for h in range(6, 10)})
        self.assertEqual((v["stage"], v["sea"]), ("none", True))
        self.assertEqual(S.report_line(v), "雲海の見込み(山頂より下に雲 4 時間)")
        self.assertEqual(S.popup_sentence(v), "")

    def test_other_dates_and_errors(self):
        self.assertEqual(S.day_values(hourly_of(self.DAY, {}), SUMMIT, {"2026-12-11"}), {})
        block = S.empty_block()
        S.add_mountain(block, "m001", "壊れた予報", SUMMIT, [self.DAY])                       # 例外を外に出さない
        S.add_mountain(block, None, {"hourly": hourly_of(self.DAY, {})}, SUMMIT, [self.DAY])
        self.assertEqual(block["days"], {})
        S.add_mountain(block, "m001", {"hourly": hourly_of(self.DAY, {6: ABOVE})}, SUMMIT, [self.DAY])
        self.assertEqual(block["days"][self.DAY]["m001"]["hours"]["above_only"], 1)


class TestTexts(unittest.TestCase):
    def v(self, stage, above, high=False, sea=False, sea_hours=0):
        return {"stage": stage, "above_hours": above, "high_cloud": high, "sea": sea, "sea_hours": sea_hours}

    def test_report_line(self):
        self.assertEqual(S.report_line(self.v("overcast", 8)), "頭の上: 曇りがち(6〜15 時のうち 8 時間。雲は山頂より上)")
        self.assertEqual(S.report_line(self.v("some", 4)), "")      # 2026-12-09 昼: 「雲が出る時間あり」はランキングの行に出さない(地図の吹き出しだけ)
        self.assertEqual(S.report_line(self.v("some", 4, sea=True, sea_hours=3)), "雲海の見込み(山頂より下に雲 3 時間)")
        self.assertEqual(S.popup_sentence(self.v("some", 4)), "山頂は雲の外の見込みですが、頭の上に雲が出る時間があります(6〜15 時のうち 4 時間)。")
        self.assertEqual(S.report_line(self.v("overcast", 7, sea=True, sea_hours=3)),
                         "頭の上: 曇りがち(6〜15 時のうち 7 時間。雲は山頂より上) / 雲海の見込み(山頂より下に雲 3 時間)")
        self.assertEqual(S.report_line(self.v("none", 2)), "")
        self.assertEqual(S.report_line(self.v(None, 9)), "")
        self.assertEqual(S.report_line(None), "")

    def test_popup_sentence(self):
        self.assertEqual(S.popup_sentence(self.v("overcast", 8)), "山頂は雲の外の見込みですが、頭の上は曇りがちです(6〜15 時のうち 8 時間)。")
        self.assertEqual(S.popup_sentence(self.v("overcast", 8, high=True)), "山頂は雲の外の見込みですが、頭の上は高い雲がかかりがちです(6〜15 時のうち 8 時間)。")
        self.assertEqual(S.popup_sentence(self.v("some", 3)), "山頂は雲の外の見込みですが、頭の上に雲が出る時間があります(6〜15 時のうち 3 時間)。")
        self.assertEqual(S.popup_sentence(self.v("none", 1)), "")

    def test_no_internal_words(self):
        for text in (S.report_line(self.v("overcast", 8, sea=True, sea_hours=4)), S.popup_sentence(self.v("some", 3)), S.MAP_DAY_NOTE):
            for word in ("sky_above", "overcast", "above_only", "stage", "both"):
                self.assertNotIn(word, text)


class TestJsonOut(unittest.TestCase):
    """本物の run_ranking を通す(TestExploreOption.run_explore)。引数なしで sky_above が入り、ほかは変わらない。"""

    def test_sky_above_is_in_the_json_without_options(self):
        helper = cloud_tests.TestExploreOption("test_default_does_not_fetch_the_grid")
        code, out, data, calls, _ = helper.run_explore([], helper.good)
        self.assertEqual((code, calls), (0, 0))                       # 通信は増えない
        block = data["sky_above"]
        self.assertEqual(block["schema"], S.SCHEMA)
        self.assertEqual((block["hours"], block["cloud_on_pct"], block["overcast_hours"], block["some_hours"]), ([6, 15], 50.0, 6, 3))
        self.assertIsInstance(block["days"], dict)
        self.assertNotIn("頭の上", out)                               # 画面の表には出さない
        for key in ("days", "mountains", "pool_size", "min_score"):
            self.assertIn(key, data)

    def test_real_forecast_shape(self):
        """fetch_forecast の形の予報(MSM 優先でつないだ hourly)から、全部の山の日の値が入る。"""
        from unittest import mock
        import mountain_weather_mvp as mvp
        helper = cloud_tests.TestExploreOption("test_default_does_not_fetch_the_grid")
        today = str(date.today())
        fc = {"hourly": hourly_of(today, {h: ABOVE for h in range(6, 16)})}
        real_add = S.add_mountain
        # run_explore は予報を山の名前に差し替えるので、sky_above に渡る予報だけを、本物の形の予報に替える
        with mock.patch.object(mvp.sky_above, "add_mountain",
                               side_effect=lambda block, mid, forecast, summit_m, dates: real_add(block, mid, fc, SUMMIT, dates)):
            code, _, data, _, pool = helper.run_explore([], helper.good)
        self.assertEqual(code, 0)
        self.assertEqual(set(data["sky_above"]["days"][today]), {m["id"] for m in pool})
        v = data["sky_above"]["days"][today][pool[0]["id"]]
        self.assertEqual((v["above_hours"], v["stage"]), (10, "overcast"))


def data_with_sky(base, day_index=0, stage="overcast", which=None):
    """見本の数値データに、日 day_index の行ける山(which が無ければ全部)の頭の上の雲を足す。"""
    data = copy.deepcopy(base)
    block = S.empty_block()
    d = data["days"][day_index]
    for r in d["rows"]:
        if which and r["id"] not in which:
            continue
        above = 8 if stage == "overcast" else 4 if stage == "some" else 1
        block["days"].setdefault(d["date"], {})[r["id"]] = {
            "hours": {"above_only": above, "in_cloud": 0, "below_only": 0, "both": 0, "clear": 10 - above},
            "valid_hours": 10, "above_hours": above, "sea_hours": 0, "above_by": {"level": above, "mid": 0, "high": 0},
            "high_cloud": False, "stage": stage, "sea": False}
    data["sky_above"] = block
    return data


class TestReport(unittest.TestCase):
    def test_ranking_rows_get_one_line(self):
        data = data_with_sky(load(DATA), 0, which={"m029"})            # 12/8 高尾山
        code, err, page = page_of_data(data)
        self.assertEqual(code, 0, err)
        notes = re.findall(r'<tr class="rownote"><td colspan="\d+"[^>]*>(.*?)</td></tr>', page)
        self.assertEqual(notes, ["頭の上: 曇りがち(6〜15 時のうち 8 時間。雲は山頂より上)"])
        i = page.index(notes[0])
        self.assertIn("高尾山", page[page.rindex("<tr>", 0, i):i])     # 高尾山の行のすぐ下

    def test_none_stage_and_old_data_add_nothing(self):
        _, _, page = page_of_data(data_with_sky(load(DATA), 0, stage="none"))
        self.assertNotIn("rownote", page)
        _, _, page = page_of_data(load(DATA))
        self.assertNotIn("rownote", page)

    def test_note_looks_like_the_same_mountain(self):
        """2026-12-09 昼: 山の行との間の線を消し(border-top:hidden)、山の名前の列まで字下げする。"""
        _, _, page = page_of_data(data_with_sky(load(DATA), 0, which={"m029"}))
        td = re.search(r'<tr class="rownote">(<td [^>]*>)', page).group(1)
        self.assertIn("border-top:hidden", td)
        self.assertIn("padding-left:72px", td)                       # 順位の列(36 + 余白 24)+ 余白 12

    def test_some_stage_is_not_in_the_ranking(self):
        """2026-12-09 昼: 「雲が出る時間あり」は、ランキングの行には出さない(地図の吹き出しだけ)。"""
        _, _, page = page_of_data(data_with_sky(load(DATA), 0, stage="some"))
        self.assertNotIn("rownote", page)

    def test_scores_and_order_are_the_same(self):
        _, _, with_sky = page_of_data(data_with_sky(load(DATA), 0))
        _, _, without = page_of_data(load(DATA))
        strip = re.sub(r'<tr class="rownote">.*?</tr>', "", with_sky)
        self.assertEqual(strip, without)


class TestMap(unittest.TestCase):
    def test_popup_sentence_for_go_and_skip(self):
        data = data_with_sky(load(DATA), 2)                            # 12/12: 槍ヶ岳は見送る山
        _, _, page = page_of_data(data, ["--map"])
        d = map_data(page)
        k = next(i for i, m in enumerate(data["mountains"]) if m["name"] == "槍ヶ岳")
        self.assertEqual(d["i"][k][2], "槍ヶ岳(3180m) — 見送る山。96.7点。⚠強風危険(09時17.4m/s)・低体温症危険(体感-16.8℃)。稜線の風 16.8 m/s。"
                                       "山頂は雲の外の見込みですが、頭の上は曇りがちです(6〜15 時のうち 8 時間)。")
        k = next(i for i, m in enumerate(data["mountains"]) if m["name"] == "谷川岳")
        self.assertEqual(d["i"][k][2], "谷川岳(1977m) — 64.1点(基準の 70 点未満)。")         # 基準未満には足さない

    def test_day_note_only_with_cloud_and_overcast_go_mountain(self):
        grid = cloud_tests.TestMapWithCloud("test_cloud_layers_per_day").data_with_grid()
        _, _, page = page_of_data(data_with_sky(grid, 0), ["--map"])
        cn = map_data(page)["cnote"]
        self.assertEqual(cn[0], S.MAP_DAY_NOTE)
        self.assertEqual(cn[1:], [""] * (len(cn) - 1))
        self.assertIn(S.MAP_DAY_NOTE, map_part(page))                  # 最初の日は、スクリプト無しでも出ている
        _, _, page = page_of_data(data_with_sky(grid, 0, stage="some"), ["--map"])
        self.assertEqual(set(map_data(page)["cnote"]), {""})
        _, _, page = page_of_data(data_with_sky(grid, 2, which={"m037"}), ["--map"])     # 見送る山だけ曇りがち → 注なし
        self.assertEqual(set(map_data(page)["cnote"]), {""})
        _, _, page = page_of_data(data_with_sky(load(DATA), 0), ["--map"])       # 雲を塗っていない → 注なし
        self.assertNotIn(S.MAP_DAY_NOTE, page)
        self.assertNotIn("cnote", map_data(page))


if __name__ == "__main__":
    unittest.main()
