"""登山レーダーの「先の予報」の 1 行(2026-12-12。利用者の決定 2026-12-11 夜: 星空レーダーと合わせられる所は合わせる)のオフラインテスト。

数値データの作成日(generated)から FAR_FROM_DAYS 日より先の日(今日を 1 日目として 4 日目から)を選んだときだけ、
「先の予報なので、雲の出方は変わりやすいです。」を出す。足すのはこの 1 行だけ(マーク・雲・つまみ・説明の文は変えない)。
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import report_map  # noqa: E402

from tests.test_report import load  # noqa: E402
from tests.test_report_map import DATA, map_data, map_part, page_of, page_of_data  # noqa: E402


class TestFarNote(unittest.TestCase):
    def test_far_days(self):
        days = [{"date": "2026-12-08"}, {"date": "2026-12-10"}, {"date": "2026-12-11"}, {"date": "2026-12-12"}]
        self.assertEqual(report_map.far_days("2026-12-08", days), [False, False, True, True])
        self.assertEqual(report_map.far_days(None, days), [False] * 4)

    def test_line_follows_the_selected_day(self):
        _, _, page = page_of_data(load(DATA), ["--map"])      # 作成日 12/8: 12/8・12/10 は近い日、12/12・12/13 は先の日
        d = map_data(page)
        self.assertEqual(d["far"], [False, False, True, True])
        part = map_part(page)
        self.assertIn(f'<p class="ymap-sub ymap-fn" hidden>{report_map.FAR_NOTE}</p>', part)   # 最初に開く 12/8 は出さない
        self.assertIn("fn.hidden=!D.far[day]", part)

    def test_no_far_day_keeps_the_map_as_before(self):
        data = copy.deepcopy(load(DATA))
        data["generated"] = "2026-12-12"                       # 全部の日が作成日から 3 日より前
        _, _, page = page_of_data(data, ["--map"])
        part = map_part(page)
        self.assertNotIn("ymap-fn", part)
        self.assertNotIn("far", map_data(page))
        self.assertIn(f"<script>{report_map.JS}</script>", page)

    def test_report_without_map_is_unchanged(self):
        _, _, page = page_of(DATA)
        self.assertNotIn(report_map.FAR_NOTE, page)


if __name__ == "__main__":
    unittest.main()
