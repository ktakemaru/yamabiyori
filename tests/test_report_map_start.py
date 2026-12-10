"""登山レーダーが最初に開く日(2026-12-09。行ける山が 1 座以上ある最初の日。どの日にも無ければ最初の日)のオフラインテスト。

利用者の返事はまだ(要らなければ、この commit ごと外す)。
"""
import copy
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import report_map  # noqa: E402

import tests.test_cloud_grid as cloud_tests  # noqa: E402
from tests.test_report import load  # noqa: E402
from tests.test_report_map import DATA, map_data, map_part, page_of_data  # noqa: E402


def no_go(data, index):
    """日 index の山を全部、危険信号が警戒以上にする(行ける山 0 座)。"""
    for a in data["days"][index]["all"]:
        a["hazard_class"] = "warning"
    for r in data["days"][index]["rows"]:
        r["hazard_class"] = "warning"


class TestStartDay(unittest.TestCase):
    def test_first_day_with_go_mountains(self):
        self.assertEqual(report_map.start_day([{"counts": {"go": 0}}, {"counts": {"go": 0}}, {"counts": {"go": 2}}]), 2)
        self.assertEqual(report_map.start_day([{"counts": {"go": 1}}, {"counts": {"go": 5}}]), 0)
        self.assertEqual(report_map.start_day([{"counts": {"go": 0}}, {"counts": {"go": 0}}]), 0)   # どの日にも無ければ最初の日
        self.assertEqual(report_map.start_day([]), 0)

    def test_page_opens_on_the_first_day_with_go_mountains(self):
        data = load(DATA)                                      # 12/8: 行ける 3 座 → 今までどおり最初の日
        _, _, page = page_of_data(data, ["--map"])
        self.assertEqual(map_data(page)["start"], 0)
        data = copy.deepcopy(data)
        no_go(data, 0)                                         # 12/8 も 12/10 も行ける山 0 座 → 12/12 を開く
        _, _, page = page_of_data(data, ["--map"])
        d = map_data(page)
        self.assertEqual(d["start"], 2)
        part = map_part(page)
        self.assertIn('data-day="2" aria-pressed="true"', part)
        self.assertIn('data-day="0" aria-pressed="false"', part)
        self.assertIn(f'<p class="ymap-cnt">{d["cnt"][2]}</p>', part)
        self.assertIn('<p class="ymap-emp" hidden>', part)
        shown = re.findall(r'<text class="bm-lb" data-d="(\d+)" x="[^"]+" y="[^"]+" text-anchor="\w+">', part)   # style の無いラベル
        self.assertTrue(shown)
        self.assertEqual(set(shown), {"2"})                    # 名前のラベルも、開いた日の分だけが出ている

    def test_cloud_layer_of_the_start_day_is_shown(self):
        data = cloud_tests.TestMapWithCloud("test_cloud_layers_per_day").data_with_grid()
        no_go(data, 0)
        _, _, page = page_of_data(data, ["--map"])
        part = map_part(page)
        self.assertIn('<g data-d="2">', part)
        self.assertIn('<g data-d="0" style="display:none">', part)

    def test_no_go_day_anywhere_opens_the_first_day(self):
        data = load(DATA)
        for i in range(len(data["days"])):
            no_go(data, i)
        _, _, page = page_of_data(data, ["--map"])
        self.assertEqual(map_data(page)["start"], 0)


if __name__ == "__main__":
    unittest.main()
