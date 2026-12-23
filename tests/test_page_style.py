"""ページの共通の決まり(biyori-concierge docs/page-style.md)に合わせた所のテスト(2026-12-20)。

色(山 #3B6D4A)・バッジの色分け(注意は赤系・予報の確かさは黄色系)・カードの下の「時点 ・ 発信元」・並び(おすすめの表 → 注意)・
出典の折りたたみ・1 ファイル(画像は既定で data: URI)・重さの上限(2,500,000 バイト・data: URI 150 個)・エスケープ。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import render_report  # noqa: E402
import report_baseline  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "report")
CSS = os.path.join(ROOT, "assets", "report", "report.css")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def kinds(blocks):
    return [b.get("id") or b.get("type") for b in blocks]


class TestColors(unittest.TestCase):
    def setUp(self):
        with open(CSS, encoding="utf-8") as f:
            self.css = f.read()

    def test_mountain_color_in_both_modes(self):
        light = [line for line in self.css.splitlines() if "--accent:" in line and "--accent-ink" in line]
        self.assertGreaterEqual(len(light), 2)
        self.assertEqual(light[0].strip().split(";")[0], "--accent:#3B6D4A")    # 診断モード(明るい色)
        self.assertEqual(light[1].strip().split(";")[0], "--accent:#3B6D4A")    # 探索モード(明るい色)
        self.assertNotIn("--accent:#3c5566", self.css)

    def test_caution_badge_is_red_family_and_certainty_yellow(self):
        caution = next(line for line in self.css.splitlines() if line.startswith(".badge.caution"))
        self.assertIn("#B5452F", caution)
        self.assertNotIn("var(--warn)", caution)
        fc = next(line for line in self.css.splitlines() if line.startswith(".conf-pill.mid"))
        self.assertIn("#FFF4D6", fc)
        self.assertIn("#FFF4D6", next(line for line in self.css.splitlines() if line.startswith("td .tag2.fc")))

    def test_ecmwf_only_day_tag_is_yellow(self):
        r = render_report.Renderer({"mode": "diagnosis", "title": "t", "blocks": [], "footer": "f"}, FIX, False)
        cols = [{"key": "date", "label": "日付"}]
        self.assertIn('<span class="tag2 fc">ECMWF</span>', r.cell(cols[0], {"text": "12/26", "tag": "ECMWF"}))
        self.assertIn('<span class="tag2">MSM</span>', r.cell(cols[0], {"text": "12/26", "tag": "MSM"}))


class TestOrderAndSource(unittest.TestCase):
    def test_explore_cards_before_alert(self):
        data = load(os.path.join(FIX, "explore.json"))
        cm = {"overview": "総評", "alert": {"heading": "注意", "body": "注意の文"},
              "picks": ["八ヶ岳(赤岳)(2899m)"], "avoid": ["横岳(2830m)"]}
        spec = report_baseline.build_spec(data, cm)
        k = kinds(spec["blocks"])
        self.assertLess(k.index("analysis"), k.index("picks"))
        self.assertLess(k.index("picks"), k.index("avoid"))
        self.assertLess(k.index("avoid"), k.index("alert"))
        picks = next(b for b in spec["blocks"] if b.get("id") == "picks")
        self.assertEqual(picks["content"][-1], {"type": "srcline", "text": "10月12日時点 ・ ヤマビヨリ(予報: Open-Meteo)"})

    def test_explore_order_overview_regions_alert_then_synoptic(self):
        data = load(os.path.join(FIX, "explore.json"))
        spec = report_baseline.build_spec(data, {"overview": "総評", "alert": {"heading": "注意", "body": "注意の文"}})
        ids = [b.get("id") or b["type"] for b in spec["blocks"]]
        self.assertEqual(ids[:3], ["analysis", "regions", "alert"])    # 結論 → 山域サマリー(地図) → 注意。概況はそのあと

    def test_diagnosis_source_line_under_hero(self):
        data = load(os.path.join(FIX, "diagnosis.json"))
        spec = report_baseline.build_spec(data, {})
        self.assertEqual(spec["blocks"][1]["type"], "srcline")
        self.assertRegex(spec["blocks"][1]["text"], r"^\d+月\d+日時点 ・ ヤマビヨリ")

    def test_no_generated_no_line(self):
        self.assertIsNone(report_baseline.src_line({}))

    def test_source_line_escaped(self):
        r = render_report.Renderer({"mode": "diagnosis", "title": "t", "blocks": [], "footer": "f"}, FIX, False)
        self.assertEqual(r.block_srcline({"text": "<b>x</b>"}), '<p class="srcline">&lt;b&gt;x&lt;/b&gt;</p>')

    def test_footer_folded(self):
        spec = TestOneFileAndWeight._spec(None, ["実況天気図"])
        spec["footer"] = ["出典の文"]
        page = render_report.Renderer(spec, FIX, False).render()
        self.assertIn("<details><summary>出典・データについて</summary><p>出典の文</p></details>", page)


class TestOneFileAndWeight(unittest.TestCase):
    def _spec(self, caps):
        return {"mode": "diagnosis", "title": "t", "footer": ["f"], "blocks": [
            {"type": "hero", "id": "hero", "omitted": "テスト"},
            {"type": "section", "id": "synoptic", "title": "s", "content": [
                {"type": "images", "items": [{"src": f"{i}.png", "cap": c} for i, c in enumerate(caps)]},
                {"type": "analysis", "items": [{"tag": "気圧配置", "text": "t"}]}]},
            {"type": "section", "id": "scores", "title": "t", "omitted": "テスト"}]}

    def _files(self, d, n, size):
        for i in range(n):
            with open(os.path.join(d, f"{i}.png"), "wb") as f:
                f.write(bytes(size))

    def _main(self, d, extra):
        spec = os.path.join(d, "s.json")
        with open(spec, "w", encoding="utf-8") as f:
            json.dump(self._spec(["実況天気図", "+24h予想天気図", "+48h予想天気図"]), f, ensure_ascii=False)
        out = os.path.join(d, "o.html")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(render_report.main([spec, "--out", out] + extra), 0)
        with open(out, encoding="utf-8") as f:
            return f.read()

    def test_images_embedded_by_default(self):
        with tempfile.TemporaryDirectory() as d:
            self._files(d, 3, 100)
            page = self._main(d, [])
            self.assertEqual(page.count('src="data:image/png;base64,'), 3)
            self.assertNotIn('src="0.png"', page)

    def test_link_images_option(self):
        with tempfile.TemporaryDirectory() as d:
            self._files(d, 3, 100)
            page = self._main(d, ["--link-images"])
            self.assertIn('src="0.png"', page)
            self.assertNotIn("data:image/png", page)

    def test_heavy_page_drops_forecast_images_first(self):
        with tempfile.TemporaryDirectory() as d:
            self._files(d, 3, 750_000)       # 3 枚で約 3.0MB(base64 で 4/3 倍)→ 上限を超える。1 枚外せば入る
            page = self._main(d, [])
            size, uris = render_report.weight(page)
            self.assertLessEqual(size, render_report.MAX_BYTES)
            self.assertLessEqual(uris, render_report.MAX_DATA_URIS)
            self.assertIn("実況天気図", page)
            self.assertNotIn("<figcaption>+48h予想天気図</figcaption>", page)
            self.assertIn("次の画像を省きました: +48h予想天気図", page)
            self.assertIn("ページの重さの上限(2.5MB)のため", page)          # 文の数は MAX_BYTES から作る
            self.assertIn("この画像を省きました: +48h予想天気図", page.split("<details>")[0])   # 省いた所にも見える注記

    def test_light_page_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            self._files(d, 3, 1000)
            page = self._main(d, [])
            self.assertNotIn("省きました", page)


if __name__ == "__main__":
    unittest.main()
