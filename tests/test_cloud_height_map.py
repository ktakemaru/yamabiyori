"""登山レーダーの高さ別の雲と、山マーク 1〜3 つ(2026-12-11。scripts/report_map.py)のオフラインテスト。通信しない。"""
import os
import re
import sys
import unittest

import cloud_grid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import report_map  # noqa: E402

import tests.test_cloud_grid as cloud_tests  # noqa: E402  (クラスを名前で読み込むと、そのテストもここで走るので、モジュールで読む)
from tests.test_report import load  # noqa: E402
from tests.test_report_map import DATA, map_data, map_part, page_of_data  # noqa: E402

CODES = "0123456"


def data_with_heights(drop=(), empty=False):
    """見本の数値データに、高さ別の雲を足す(マスごと・日ごとに段階を回す)。"""
    data = cloud_tests.TestMapWithCloud("test_cloud_layers_per_day").data_with_grid()
    g = data["cloud_grid"]
    g.update({"levels_hpa": list(cloud_grid.LEVELS_HPA), "heights_m": list(cloud_grid.HEIGHTS_M), "height_rule": cloud_grid.HEIGHT_RULE})
    hd = {}
    for k, d in enumerate(data["days"]):
        hd[d["date"]] = {} if empty else {c["id"]: "".join(CODES[(n + k + h) % 7] for h in range(6))
                                          for n, c in enumerate(g["cells"]) if c["id"] not in drop}
    g["height_days"] = hd
    g["height_fetched"] = 0 if empty else len(g["cells"]) - len(drop)
    return data


class TestHeightLayers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = data_with_heights()
        code, err, cls.page = page_of_data(cls.data, ["--map"])
        assert code == 0, err
        cls.part = map_part(cls.page)

    def test_slider_is_shown_with_six_steps_and_starts_at_2000(self):
        self.assertIn('<input type="range" id="ymap-hv" class="ymap-hv" min="0" max="5" step="1" value="3"', self.part)
        self.assertIn('<span class="ymap-hm">2000m</span>', self.part)
        self.assertLess(self.part.index('class="ymap-hv"'), self.part.index('<svg class="ymap-svg"'))     # 地図の上
        self.assertEqual(map_data(self.page)["hm"], [500, 1000, 1500, 2000, 2500, 3000])

    def test_layers_per_day_and_height(self):
        n_days = len(self.data["days"])
        self.assertEqual(self.part.count('<g data-h="'), n_days * 6)
        self.assertEqual(self.part.count('<g data-h="3">'), n_days)                 # 最初は 2000 m だけ出ている
        self.assertEqual(self.part.count('<g data-h="0" style="display:none">'), n_days)
        self.assertEqual(self.part.count('<g data-d="'), n_days)

    def test_colours(self):
        for color, op in report_map.STAGE_STYLE.values():
            self.assertIn(f'fill="{color}" fill-opacity="{op}"', self.part)
        # 利用者の決定(2026-12-11): 塗るのは、その高さの雲だけ(頭の上・足もとの雲は塗らない)
        self.assertEqual(report_map.STAGE_STYLE, {"1": ("#F1EFE8", 0.55), "2": ("#F1EFE8", 0.9)})
        self.assertNotIn("#888780", self.part)
        self.assertIn('fill="#3B6D11" stroke="#24420A"', self.part)                  # 陸地は緑
        self.assertNotIn('class="bm-hx"', self.part)                                  # 全部のマスに値がある

    def test_texts(self):
        self.assertIn("白い所は、選んだ高さにある雲の予報です。6〜15 時で平均", self.part)
        self.assertIn("高さは目安です", self.part)
        self.assertIn("今の観測ではありません", self.part)
        self.assertIn("山ごとの点数に使う雲量とは別の値です", self.part)
        self.assertIn("0.25 度のマスごと。ECMWF", self.part)
        for word in ("この高さの雲(白いほど多い)", "雲なし", "値が無い"):
            self.assertIn(word, self.part)
        for word in ("頭の上に雲", "足もとに雲"):                                      # 利用者の決定(2026-12-11): 出さない
            self.assertNotIn(word, self.part)
        self.assertIn("気圧面の雲量と高さの予報", self.part)

    def test_missing_cells_are_hatched_and_noted(self):
        first = self.data["cloud_grid"]["cells"][0]["id"]
        _, _, page = page_of_data(data_with_heights(drop={first}), ["--map"])
        self.assertIn('class="bm-hx"', map_part(page))
        self.assertEqual(set(map_data(page)["cnote"]), {report_map.CLOUD_PARTIAL})

    def test_empty_height_days_is_like_old_data(self):
        _, _, page = page_of_data(data_with_heights(empty=True), ["--map"])
        part = map_part(page)
        self.assertNotIn('class="ymap-hv"', part)
        self.assertNotIn('data-h="', part)
        self.assertIn("下層の雲(山を隠す低い雲)の予報を、6〜15 時で平均", part)
        self.assertNotIn("hm", map_data(page))

    def test_old_data_without_grid_does_not_break(self):
        code, err, page = page_of_data(load(DATA), ["--map"])
        self.assertEqual(code, 0, err)
        self.assertNotIn('class="ymap-hv"', map_part(page))


class TestPeakMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(DATA)
        code, err, cls.page = page_of_data(cls.data, ["--map"])
        assert code == 0, err
        cls.part = map_part(cls.page)

    def test_count_rule(self):
        self.assertEqual(report_map.MARK_COUNT, {"g": 3, "c": 2, "s": 1})
        for n in (1, 2, 3):
            svg = report_map.peaks_svg(n)
            self.assertEqual(svg.count(report_map.PEAK), n)
            self.assertIn('fill="#3B6D4A"', svg)   # 山マークは山の色(2026-12-20 本人の決定で #3B6D11 から。陸地の緑は変えない)
            self.assertIn('<circle r="12" fill="#FFFFFF"', svg)

    def test_sizes(self):
        # 利用者の決定(2026-12-11): 名前を出す山 > ほかの行ける山 > 見送る山 の順に大きい(重なりを減らし、行ける山を目立たせる)
        self.assertGreater(report_map.R_TOP, report_map.R_GO)
        self.assertGreater(report_map.R_GO, report_map.R_SKIP)
        d = map_data(self.page)
        self.assertEqual(d["sz"], [round(report_map.R_GO / 12, 3), round(report_map.R_TOP / 12, 3)])
        self.assertEqual(len(d["top"]), len(d["dates"]))
        for k in d["top"][d["start"]]:                                      # 最初の日の、名前を出す山は大きい
            self.assertRegex(self.part, rf'<g class="mk" data-v="g" data-k="{k}" [^>]*>.*?<g class="sz" transform="scale\({d["sz"][1]:.3f}\)"')
        self.assertIn("名前を出す山は、マークを大きくしています。", self.part)

    def test_marks_follow_the_kind_on_the_first_day(self):
        d = map_data(self.page)
        cats = [c[d["start"]] for c in d["c"]]
        for k, c in enumerate(cats):
            m = re.search(rf'<g class="mk" data-v="g" data-k="{k}" [^>]*>(.*?)</g></g>', self.part)
            inner = m.group(1)
            if c == "c":
                self.assertIn('<use class="m2" href="#ymap-m2"/>', inner)
                self.assertIn('<use class="m3" href="#ymap-m3" style="display:none"/>', inner)
            else:
                self.assertIn('<use class="m3" href="#ymap-m3"/>', inner)
                self.assertIn('<use class="m2" href="#ymap-m2" style="display:none"/>', inner)
        self.assertEqual(self.part.count('<use href="#ymap-m1"/>'), len(cats))         # 見送る山の層は山 1 つ

    def test_legend(self):
        for word in ("行ける山(山 3 つ)", "危険信号が注意(山 2 つ)", "見送る山・警戒以上(小さい印)", "基準未満", "出発地"):
            self.assertIn(word, self.part)

    def test_script_switches_two_and_three(self):
        self.assertIn("querySelector('.m3')", report_map.JS)
        self.assertIn("querySelectorAll('[data-h]')", report_map.JS)


if __name__ == "__main__":
    unittest.main()
