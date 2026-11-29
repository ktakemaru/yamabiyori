"""アクセスの表示(2026-11-29): "ロープウェイ/ゴンドラ" を画面・HTML では「ケーブルカー・ロープウェイ等あり」と出す。
MOUNTAINS の値と --json-out の access は変えない(ビヨリコンシェルが読むため)。通信しない。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import mountain_weather_core as core  # noqa: E402
import mountain_weather_detail as detail  # noqa: E402
import report_data  # noqa: E402
import render_report  # noqa: E402
from tests import test_ranking_order  # noqa: E402

LABEL = "ケーブルカー・ロープウェイ等あり"
RAW = "ロープウェイ/ゴンドラ"


class TestAccessLabel(unittest.TestCase):
    def test_label(self):
        self.assertEqual(report_data.access_label(RAW), LABEL)
        for v in ("登山", "バス/車", "-"):
            self.assertEqual(report_data.access_label(v), v)

    def test_data_is_unchanged(self):
        self.assertEqual({m["access"] for m in core.MOUNTAINS}, {RAW, "登山", "バス/車"})

    def test_explore_screen_and_json(self):
        runner = test_ranking_order.TestExploreOutput()
        runner.setUp()
        out, data = runner.run_explore(runner.pool)
        self.assertIn(LABEL, out)
        self.assertNotIn(RAW, out)
        rows = {r["mountain"].split("(")[0]: r["access"] for r in data["days"][0]["rows"]}
        self.assertEqual(rows["高尾山"], RAW)          # --json-out は元の値のまま
        self.assertEqual(rows["大菩薩嶺"], "バス/車")

    def test_detail_list(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            detail.print_mountain_list()
        self.assertIn(LABEL, out.getvalue())
        self.assertNotIn(RAW, out.getvalue())

    def test_html_ranking(self):
        src = os.path.join(ROOT, "tests", "fixtures", "report", "explore.json")
        with open(src, encoding="utf-8") as f:
            self.assertIn(RAW, f.read())
        with tempfile.TemporaryDirectory() as d:
            o = os.path.join(d, "o.html")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(render_report.main(["--data", src, "--out", o]), 0)
            with open(o, encoding="utf-8") as f:
                page = f.read()
        self.assertIn(LABEL, page)
        self.assertNotIn(RAW, page)


if __name__ == "__main__":
    unittest.main()
