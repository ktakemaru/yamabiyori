"""scripts/candidate_check.py(おすすめの候補を診断の --json-out から読む道具)のテスト。通信しない。"""
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import candidate_check as cc  # noqa: E402


def _no_socket(*a, **k):
    raise AssertionError("テストで通信しようとした")


def _hourly(date, probs):
    return [{"date": date, "label": date, "time": f"{6 + i:02d}:00", "precip": p} for i, p in enumerate(probs)]


def sample():
    """診断モードの --json-out と同じ形(必要な項目だけ)。"""
    day = {"model": "MSM", "score": 95.0, "precip_wet_hours": 0.0, "precip_total_hours": 11,
           "precip_total_mm": 0.2, "cells": {"hazard": "⚠低体温症注意(体感1.7℃)"}}
    return {
        "schema": "yamabiyori-report-data/1", "mode": "diagnosis",
        "mountain": {"name": "大山(伊勢原)", "elevation_m": 1252},
        "days": [dict(day, date="2026-11-30", label="2026-11-30(月)"),
                 dict(day, date="2026-12-01", label="2026-12-01(火)", model="ECMWF", score=60.0,
                      precip_wet_hours=3.5, precip_total_mm=4.0, cells={"hazard": "-"})],
        "confidence": [{"date": "2026-12-01", "label": "2026-12-01(火)", "forecast": "雨", "confidence": 41.2,
                        "cloud": 50.0, "precip": 30.0, "temp": 44.0}],
        "confidence_error": None,
        "hourly": {"rows": _hourly("2026-11-30", ["0", "2", "-", "10", "35", "55", "40", "12", "0", "31", "0"])
                   + _hourly("2026-12-01", ["20"] * 11)},
    }


class TestCandidateCheck(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(socket, "socket", _no_socket)
        p.start()
        self.addCleanup(p.stop)

    def test_tomorrow_has_no_confidence_and_prob_only_rain(self):
        text = "\n".join(cc.summarize(sample(), "2026-11-30"))
        self.assertIn("■ 大山(伊勢原)(1252m)", text)
        self.assertIn("2026-11-30(月) スコア 95.0 / 危険信号 ⚠低体温症注意(体感1.7℃) / 予報 MSM", text)
        self.assertIn("雨と判定された時間 0.0/11h / 降水量(活動時間) 0.2mm", text)
        # "-" は読み飛ばし、30% 以上の時間はとびとびをまとめる
        self.assertIn("降水確率(06〜16時) 最大 55% / 30%以上の時間: 10〜12時、15時", text)
        self.assertIn("確信度: この日の分はありません(確信度は 2 日先から。最初の日は 2026-12-01)", text)
        self.assertIn("降水確率だけが高い日", text)

    def test_day_with_confidence(self):
        text = "\n".join(cc.summarize(sample(), "2026-12-01"))
        self.assertIn("確信度 41.2(雲量 50.0 / 降水 30.0 / 気温 44.0、予報 雨)", text)
        self.assertIn("雨の見込み(降水確率の期待値) 3.5/11h", text)
        self.assertIn("30%以上の時間: なし", text)
        self.assertNotIn("降水確率だけが高い日", text)

    def test_missing_date_and_confidence_error(self):
        data = sample()
        self.assertIn("2026-12-09 の予報がありません", "\n".join(cc.summarize(data, "2026-12-09")))
        data["confidence"], data["confidence_error"] = [], "取得失敗"
        self.assertIn("確信度: 取れませんでした(取得失敗)", "\n".join(cc.summarize(data, "2026-12-01")))

    def test_main_files_glob_and_errors(self):
        tmp = tempfile.mkdtemp()
        good = os.path.join(tmp, "detail_大山(伊勢原).json")
        with open(good, "w", encoding="utf-8-sig") as f:   # --json-out と同じく BOM があっても読める
            json.dump(sample(), f, ensure_ascii=False)
        explore = os.path.join(tmp, "explore.json")
        with open(explore, "w", encoding="utf-8") as f:
            json.dump({"mode": "explore"}, f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cc.main(["--date", "2026-11-30", good, os.path.join(tmp, "detail_*.json")])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().count("■ 大山(伊勢原)"), 1)   # 同じファイルは1回だけ
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cc.main(["--date", "2026-11-30", os.path.join(tmp, "nothing.json"), explore])
        self.assertEqual(code, 2)
        self.assertIn("[NG] ファイルがありません", out.getvalue())
        self.assertIn("[NG] 診断モードの --json-out ではありません", out.getvalue())

class TestThresholdsSingleSource(unittest.TestCase):
    """「降水確率だけが高い日」の境の値は candidate_check.py の 1 か所だけ(本人の決定 2026-11-29)。手順書は値を書かずに名前で指す。"""

    def test_guides_point_to_the_constants_without_values(self):
        ref = os.path.join(ROOT, "skills", "yamabiyori", "references")
        for name in ("recommend_guide.md", "report_style.md"):
            with open(os.path.join(ref, name), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("PROB_HIGH", text, name)
            self.assertNotIn(f"{cc.PROB_HIGH}% 以上", text, name)
            self.assertNotIn(f"{cc.WET_MM_LIMIT}mm 未満", text, name)


if __name__ == "__main__":
    unittest.main()
