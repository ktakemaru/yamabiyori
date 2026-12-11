"""探索モードのレポートの地図(scripts/render_report.py --map。scripts/report_map.py)のオフラインテスト。

見本 tests/fixtures/report/explore_map.json は、2026-12-08 の探索の数値データから 12 座・4 日を抜き出したもの(数字はそのまま)。
"""
import copy
import json
import os
import re
import sys
import tempfile
import unittest

import mountain_weather_core as core

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import render_report  # noqa: E402
import report_baseline  # noqa: E402
import report_map  # noqa: E402

import tests.test_ranking_order as ranking_tests  # noqa: E402  本物の run_ranking を通す入口(TestExploreOutput.run_explore)を借りる
from tests.test_report import load, render  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "report")
DATA = os.path.join(FIX, "explore_map.json")


def page_of(data_path, extra=()):
    with tempfile.TemporaryDirectory() as d:
        o = os.path.join(d, "o.html")
        code, _, err = render(["--data", data_path, "--out", o, *extra])
        page = ""
        if code == 0:
            with open(o, encoding="utf-8") as f:
                page = f.read()
    return code, err, page


def page_of_data(data, extra=()):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "e.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return page_of(p, extra)


def map_part(page):
    """ページのうち、地図の部品(<div class="ymap" …> から、その後ろのスクリプトまで)。"""
    a = page.index('<div class="ymap" id="ymap">')
    b = page.index("</script>", page.index('id="ymap-data"'))
    return page[a:page.index("</script>", b + 1)]


def map_data(page):
    m = re.search(r'<script type="application/json" id="ymap-data">(.*?)</script>', page, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class TestDefaultUnchanged(unittest.TestCase):
    def test_without_map_there_is_no_map(self):
        for name in ("explore", "explore_map"):
            code, err, page = page_of(os.path.join(FIX, f"{name}.json"))
            self.assertEqual(code, 0, err)
            self.assertNotIn("ymap", page)
            self.assertNotIn("data-day", page)
            self.assertNotIn("登山レーダー", page)

    def test_spec_without_map_is_the_same_with_or_without_coordinates(self):
        data = load(DATA)
        bare = copy.deepcopy(data)
        del bare["mountains"]
        self.assertEqual(report_baseline.build_spec(data), report_baseline.build_spec(bare))

    def test_old_data_without_coordinates_gets_a_note(self):
        code, err, page = page_of(os.path.join(FIX, "explore.json"), ["--map"])
        self.assertEqual(code, 0, err)
        self.assertIn("登山レーダー", page)
        self.assertIn(report_map.NO_COORD_NOTE, page)
        self.assertNotIn('<div class="ymap"', page)


class TestMapSection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        code, err, cls.page = page_of(DATA, ["--map"])
        assert code == 0, err
        cls.data = load(DATA)
        cls.d = map_data(cls.page)

    def test_section_is_right_after_region_summary(self):
        spec = report_baseline.build_spec(self.data, map_on=True)
        ids = [b.get("id") for b in spec["blocks"]]
        self.assertEqual(ids[ids.index("regions") + 1], "map")
        self.assertLess(self.page.index("山域サマリー"), self.page.index("登山レーダー"))
        self.assertLess(self.page.index("登山レーダー"), self.page.index("日ごとのランキング"))

    def test_counts_match_the_numbers(self):
        self.assertEqual(self.d["dates"], ["2026-12-08", "2026-12-10", "2026-12-12", "2026-12-13"])
        self.assertEqual(self.d["cnt"][0], "12/8(火): 行ける山 3 座・見送る山 0 座・基準未満 9 座")
        self.assertEqual(self.d["cnt"][2], "12/12(土): 行ける山 6 座・見送る山 2 座・基準未満 4 座")
        self.assertEqual(self.d["shown"][2], [6, 8, 12])
        for di, day in enumerate(self.data["days"]):
            cats = [c[di] for c in self.d["c"]]
            want_go = sum(1 for a in day["all"] if a["score"] >= 70 and a["hazard_class"] != "warning")
            want_skip = sum(1 for a in day["all"] if a["score"] >= 70 and a["hazard_class"] == "warning")
            self.assertEqual(sum(c in ("g", "c") for c in cats), want_go)
            self.assertEqual(cats.count("s"), want_skip)
            self.assertEqual(cats.count("l"), len(day["all"]) - want_go - want_skip)

    def test_marks_three_layers_for_every_mountain(self):
        part = map_part(self.page)
        n = len(self.data["mountains"])
        for v in ("l", "s", "g"):
            self.assertEqual(part.count(f'class="mk" data-v="{v}"'), n)

    def test_first_day_is_drawn_without_script(self):
        part = map_part(self.page)
        visible_go = len(re.findall(r'<g class="mk" data-v="g" data-k="\d+" transform="[^"]+">', part))
        self.assertEqual(visible_go, 3)                       # 12/8 の行ける山
        self.assertIn("12/8(火): 行ける山 3 座", part)

    def test_info_text_uses_the_numbers_as_they_are(self):
        k = next(i for i, m in enumerate(self.data["mountains"]) if m["name"] == "槍ヶ岳")
        self.assertEqual(self.d["i"][k][2], "槍ヶ岳(3180m) — 見送る山。96.7点。⚠強風危険(09時17.4m/s)・低体温症危険(体感-16.8℃)。稜線の風 16.8 m/s。")
        k = next(i for i, m in enumerate(self.data["mountains"]) if m["name"] == "高尾山")
        self.assertTrue(self.d["i"][k][0].startswith("高尾山(599m) — 行ける山。88.5点。危険信号なし。"))
        k = next(i for i, m in enumerate(self.data["mountains"]) if m["name"] == "谷川岳")
        self.assertEqual(self.d["i"][k][2], "谷川岳(1977m) — 64.1点(基準の 70 点未満)。")

    def test_day_without_go_mountains(self):
        self.assertEqual(self.d["emp"][1], "この日は、行ける山がありません(70 点以上の山がありません)。")
        self.assertEqual(self.d["emp"][0], "")
        data = copy.deepcopy(self.data)
        for a in data["days"][2]["all"]:
            a["hazard_class"] = "warning"
        for r in data["days"][2]["rows"]:
            r["hazard_class"] = "warning"
        _, _, page = page_of_data(data, ["--map"])
        self.assertEqual(map_data(page)["emp"][2], "この日は、行ける山がありません(70 点以上の 8 座は、どれも危険信号が警戒以上です)。")

    def test_labels_default_top_five_and_picks(self):
        part = map_part(self.page)
        day2 = re.findall(r'<text class="bm-lb" data-d="2"[^>]*>([^<]+)</text>', part)
        go_order = [r["mountain"].split("(")[0] for r in report_baseline.ranked_day(self.data["days"][2])["rows"] if r["hazard_class"] != "warning"]
        self.assertTrue(day2)
        self.assertTrue(set(day2) <= set(go_order[:5]), (day2, go_order))
        with tempfile.TemporaryDirectory() as d:
            cm = os.path.join(d, "c.json")
            with open(cm, "w", encoding="utf-8") as f:
                json.dump({"picks": ["高尾山"]}, f, ensure_ascii=False)
            _, _, page = page_of(DATA, ["--map", "--commentary", cm])
        names = set(re.findall(r'<text class="bm-lb" data-d="\d"[^>]*>([^<]+)</text>', map_part(page)))
        self.assertEqual(names, {"高尾山"})
        self.assertIn("名前を出しているのは、おすすめの山です。", page)

    def test_table_headers_carry_the_day(self):
        for date in self.d["dates"]:
            self.assertIn(f'data-day="{date}"', self.page)

    def test_name_and_tagline(self):
        """呼び名は「登山レーダー」(利用者の決定 2026-12-08)。予報であることを、名前のすぐ下に書く。"""
        self.assertEqual(report_map.NAME, "登山レーダー")
        self.assertIn("<h2>登山レーダー</h2>", self.page)
        self.assertIn("予報から、行ける山を探す地図です。", self.page)
        self.assertIn("<title>登山レーダー</title>", map_part(self.page))

    def test_origin_is_tokyo_station(self):
        self.assertEqual(report_map.ORIGIN, {"name": "東京駅", "lat": 35.681, "lon": 139.767})
        self.assertIn(">東京駅</text>", map_part(self.page))

    def test_all_marks_are_inside_the_frame(self):
        from biyori_map import base as B
        for x, y in re.findall(r'data-k="\d+" transform="translate\(([-\d.]+),([-\d.]+)\)"', map_part(self.page)):
            self.assertTrue(B.FX0 <= float(x) <= B.FX1 and B.FY0 <= float(y) <= B.FY1, (x, y))

    def test_same_input_same_output(self):
        _, _, again = page_of(DATA, ["--map"])
        self.assertEqual(self.page, again)

    def test_map_reads_nothing_from_outside(self):
        part = map_part(self.page)
        self.assertNotRegex(part, r'(src|href)="(https?:)?//')
        self.assertNotIn("<img", part)
        self.assertNotIn("<iframe", part)

    def test_dates_in_commentary_limit_the_days(self):
        with tempfile.TemporaryDirectory() as d:
            cm = os.path.join(d, "c.json")
            with open(cm, "w", encoding="utf-8") as f:
                json.dump({"dates": ["2026-12-12", "2026-12-13"]}, f)
            _, _, page = page_of(DATA, ["--map", "--commentary", cm])
        self.assertEqual(map_data(page)["dates"], ["2026-12-12", "2026-12-13"])
        self.assertIn("12/12(土): 行ける山 6 座", map_part(page))

    def test_one_day_has_no_day_buttons(self):
        with tempfile.TemporaryDirectory() as d:
            cm = os.path.join(d, "c.json")
            with open(cm, "w", encoding="utf-8") as f:
                json.dump({"dates": ["2026-12-12"]}, f)
            _, _, page = page_of(DATA, ["--map", "--commentary", cm])
        self.assertNotIn('class="ymap-chip"', page)


class TestCategory(unittest.TestCase):
    def test_category(self):
        self.assertEqual(report_map.category(70.0, "none", 70.0), "g")
        self.assertEqual(report_map.category(88.0, "caution", 70.0), "c")
        self.assertEqual(report_map.category(96.7, "warning", 70.0), "s")
        self.assertEqual(report_map.category(69.9, "none", 70.0), "l")
        self.assertEqual(report_map.category(None, "none", 70.0), "l")


class TestJsonOutHasCoordinates(unittest.TestCase):
    def test_mountains_are_written_as_they_are(self):
        pool = [m for m in core.MOUNTAINS if m["name"] in ("谷川岳", "高尾山", "大菩薩嶺")]
        _, data = ranking_tests.TestExploreOutput("test_screen_and_json_order").run_explore(pool)
        # 2026-12-11 わざと変えた: 山の項目に富士山の事実(fuji_view)がいつも足される。それを除けば前と同じ
        self.assertEqual([{k: v for k, v in m.items() if k != "fuji_view"} for m in data["mountains"]],
                         [{k: m.get(k) for k in ("id", "name", "lat", "lon", "elevation_m", "region", "access")} for m in pool])
        self.assertTrue(all("fuji_view" in m for m in data["mountains"]))
        self.assertEqual(data["schema"], "yamabiyori-report-data/1")


if __name__ == "__main__":
    unittest.main()
