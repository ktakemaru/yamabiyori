"""診断のレポートを 1 つのコマンドで作る scripts/make_report.py(2026-12-24)のテスト。ネットワークには出ない。

予報・天気図・パノラマのプログラムは差し替え、HTML は本物の render_report.py で作る。"""
import base64
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import mountain_weather_core as core

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_report  # noqa: E402
import render_report  # noqa: E402
from tests import test_report  # noqa: E402  仮の展望図の HTML を借りる

NAME = "立山(雄山)"
DAYS = "2026-10-17,2026-10-18"
NOW = datetime(2026, 10, 12, 8, 0)
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
LIMIT = '取得に失敗しました: HTTP 429(利用上限、種類=daily、reason=Daily API request limit exceeded.)'


class Fake:
    """プログラムの代わり。呼ばれた順を calls に残す。"""

    def __init__(self, work, forecast=True, synoptic="ok", panorama="ok", break_render=None):
        self.work, self.forecast, self.synoptic, self.panorama = Path(work), forecast, synoptic, panorama
        self.break_render, self.calls = break_render, []
        with open(ROOT / "tests" / "fixtures" / "report" / "diagnosis.json", encoding="utf-8-sig") as f:
            self.data = json.load(f)
        self.data["mountain"]["id"] = next(m["id"] for m in core.MOUNTAINS if m["name"] == NAME)

    def __call__(self, script, args, show_progress=False):
        args = [str(a) for a in args]
        after = lambda key: args[args.index(key) + 1]
        if script == make_report.RENDER:
            self.calls.append("render")
            if self.break_render and self.break_render in args:
                return 2, "", "エラー: ValueError: 図が壊れています"
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = render_report.main(args)
            return code, out.getvalue(), err.getvalue()
        if script == make_report.SYNOPTIC:
            self.calls.append("synoptic")
            if self.synoptic == "crash":
                return 1, "", "Traceback\nRuntimeError: ブラウザがありません"
            images = Path(after("--out-dir"))
            images.mkdir(parents=True, exist_ok=True)
            (images / "now.png").write_bytes(PNG)
            failed = [] if self.synoptic == "ok" else [{"what": "ひまわり画像", "reason": "HTTPError: 503"}]
            make_report.write_json(after("--out"), {
                "images": [{"src": "images/now.png", "kind": "jma_now", "cap": "実況天気図の見本", "attribution": "出典:気象庁ホームページ"}],
                "failed": failed, "fetched_at": "2026-10-12 08:00"})
            return 0, "", ""
        if "--panorama-estimate" in args:
            self.calls.append("estimate")
            return 0, "展望図の見積もり: x\n時間の目安: 約 5 分(タイルの取得 約 4 分 + 予報と図づくり 約 50 秒)\n", ""
        kind = "panorama" if "--panorama" in args else "forecast"
        self.calls.append(kind)
        if not self.forecast:
            Path(after("--out")).write_text(LIMIT + "\n", encoding="utf-8-sig")
            return 2, "[NG] 終了コード2", ""
        data = dict(self.data)
        if kind == "panorama":
            if self.panorama == "crash":
                return 1, "", ""
            day = after("--panorama-date")
            page = self.work / "pano.html"
            page.write_text(test_report.TestPanorama.SUMMIT.replace("2026-11-22", day), encoding="utf-8")
            data["panorama"] = ({"error": "標高タイルを取れません"} if self.panorama == "error" else
                                {"date": day, "files": [{"path": str(page), "kind": "summit"}], "viewpoint": None, "notes": []})
        make_report.write_json(after("--json-out"), data)
        return 0, "[OK]", ""


class TestMakeReport(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.work = Path(d.name)

    def go(self, fake, *args, dates=DAYS):
        out, err = io.StringIO(), io.StringIO()
        argv = ["--mountain", NAME, "--work-dir", str(self.work), *args] + (["--dates", dates] if dates else [])
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = make_report.main(argv, run=fake, now=NOW)
        return code, out.getvalue(), err.getvalue()

    def html(self):
        return (self.work / "report.html").read_text(encoding="utf-8")

    def assert_page(self, *texts, without=()):
        """ページに文があるか(ページは大きいので、無いときに全部は出さない)。"""
        page = self.html()
        self.assertEqual([t for t in texts if t not in page], [], "ページに無い")
        self.assertEqual([t for t in without if t in page], [], "ページにあってはいけない")

    def write_commentary(self, **value):
        path = self.work / "mine.json"
        make_report.write_json(path, value)
        return str(path)

    def test_all_ok(self):
        fake = Fake(self.work)
        code, out, _ = self.go(fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.calls, ["estimate", "forecast", "synoptic", "panorama", "render"])
        lines = out.splitlines()
        self.assertIn("パノラマに約 5 分", lines[0])
        self.assertEqual(lines[-1], f"HTML: {(self.work / 'report.html').resolve()}")
        self.assertNotIn("入らなかったもの", out)
        self.assert_page("実況天気図の見本", "山頂からの展望", "10/17", "代表写真です")
        self.assertEqual(make_report.read_json(self.work / "commentary.json")["dates"], DAYS.split(","))

    def test_synoptic_failure_does_not_stop(self):
        for kind, why in (("crash", "RuntimeError: ブラウザがありません"), ("part", "HTTPError: 503")):
            with self.subTest(kind):
                (self.work / "synoptic.json").unlink(missing_ok=True)
                code, out, _ = self.go(Fake(self.work, synoptic=kind))
                self.assertEqual(code, 0)
                self.assertRegex(out, f"入らなかったもの: .*ひまわり画像: {why}")
                self.assert_page("山頂からの展望", "代表写真です")

    def test_panorama_failure_does_not_stop(self):
        for kind, why in (("crash", "終了コード 1"), ("error", "標高タイルを取れません")):
            with self.subTest(kind):
                code, out, _ = self.go(Fake(self.work, panorama=kind))
                self.assertEqual(code, 0)
                self.assertIn(f"入らなかったもの: 天気入り360°パノラマ: {why}", out)
                self.assert_page("実況天気図の見本", without=["山頂からの展望"])

    def test_broken_panorama_is_dropped_at_render(self):
        code, out, _ = self.go(Fake(self.work, break_render="--panorama-html"))
        self.assertEqual(code, 0)
        self.assertRegex(out, "入らなかったもの: 天気入り360°パノラマ: .*図が壊れています")
        self.assert_page("代表写真です", "実況天気図の見本", without=["山頂からの展望"])

    def test_images_dropped_by_page_weight_are_listed(self):
        with mock.patch.object(render_report, "MAX_BYTES", 1000):
            code, out, _ = self.go(Fake(self.work))
        self.assertEqual(code, 0)
        self.assertIn("入らなかったもの: 写真: ページの重さの上限", out)
        with mock.patch.object(render_report, "MAX_BYTES", 1000), mock.patch.object(render_report, "DROP_ORDER", ("実況天気図",)):
            code, out, _ = self.go(Fake(self.work), "--reuse")
        self.assertIn("入らなかったもの: 実況天気図の見本: ページの重さの上限", out)

    def test_forecast_failure_is_an_error_with_the_reason(self):
        fake = Fake(self.work, forecast=False)
        code, _, err = self.go(fake)
        self.assertEqual(code, 2)
        self.assertIn(LIMIT, err)                       # 429 の理由をそのまま出す
        self.assertEqual(fake.calls, ["estimate", "forecast"])
        self.assertFalse((self.work / "report.html").exists())

    def test_body_first_then_panorama(self):
        first = Fake(self.work)
        code, out, _ = self.go(first, "--no-panorama")
        self.assertEqual((code, first.calls), (0, ["forecast", "synoptic", "render"]))
        self.assert_page("実況天気図の見本", without=["山頂からの展望"])
        second = Fake(self.work)
        code, out, _ = self.go(second)
        self.assertEqual(second.calls, ["estimate", "forecast", "panorama", "render"])   # 気象庁へは 1 診断 1 回
        self.assert_page("山頂からの展望", "実況天気図の見本")

    def test_reuse_does_not_fetch(self):
        self.go(Fake(self.work))
        fake = Fake(self.work)
        code, out, _ = self.go(fake, "--reuse", "--commentary", self.write_commentary(overview="解説の見本"), dates=None)
        self.assertEqual((code, fake.calls), (0, ["render"]))
        self.assert_page("解説の見本", "実況天気図の見本", "山頂からの展望")
        self.assertEqual(make_report.read_json(self.work / "commentary.json")["dates"], DAYS.split(","))   # 日付は前のまま

    def test_reuse_without_data_is_an_error(self):
        fake = Fake(self.work)
        code, _, err = self.go(fake, "--reuse")
        self.assertEqual((code, fake.calls), (2, []))
        self.assertIn("取得済みのデータがありません", err)

    def test_dates_conflict_stops_before_fetching(self):
        fake = Fake(self.work)
        code, _, err = self.go(fake, "--commentary", self.write_commentary(dates=["2026-10-20"]))
        self.assertEqual((code, fake.calls), (2, []))
        self.assertIn("食い違っています", err)

    def test_dates_out_of_forecast(self):
        code, out, _ = self.go(Fake(self.work), dates="2026-10-25,2026-10-26")
        self.assertEqual(code, 0)
        self.assertIn("入らなかったもの: 2026-10-26: 予報の範囲の外です", out)
        fake = Fake(self.work)
        code, _, err = self.go(fake, dates="2026-12-01")
        self.assertEqual(code, 2)
        self.assertIn("予報がありません", err)
        self.assertEqual(self.go(Fake(self.work), dates="10/17")[0], 2)


if __name__ == "__main__":
    unittest.main()
