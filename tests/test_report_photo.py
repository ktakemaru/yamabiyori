"""レポートの山の代表写真(render_report.py --photo。2026-12-23)のテスト。ネットワークには出ない。"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

import mountain_weather_core as core

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "report")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import render_report  # noqa: E402
import report_photo  # noqa: E402
from report_baseline import build_spec  # noqa: E402


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8-sig") as f:
        return json.load(f)


def render(data, *args):
    """数値データ → HTML(本物のコマンドの入り口を通す)。"""
    with tempfile.TemporaryDirectory() as d:
        src, out = os.path.join(d, "d.json"), os.path.join(d, "o.html")
        with open(src, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = render_report.main(["--data", src, "--out", out, *args])
        assert code == 0, code
        with open(out, encoding="utf-8") as f:
            return f.read()


class TestPhotoFiles(unittest.TestCase):
    def setUp(self):
        self.photos = report_photo.load()

    def test_names_and_ids_match_mountains(self):
        ids = {m["name"]: m["id"] for m in core.MOUNTAINS}
        for name, p in self.photos.items():
            self.assertEqual(ids.get(name), p["id"], name)
            self.assertEqual(p["file"], f"mountains/{p['id']}.jpg")

    def test_only_free_licenses_with_credit(self):
        for name, p in self.photos.items():
            with self.subTest(name):
                self.assertRegex(p["license"], r"^(CC0|Public domain|CC BY(-SA)? \d\.\d)$")
                self.assertTrue(p["author"] and p["title"] and p["checked"])
                self.assertTrue(p["source"].startswith("https://commons.wikimedia.org/wiki/File:"))
                if p["license"].startswith("CC"):
                    self.assertTrue(p["license_url"].startswith("https://creativecommons.org/"))
                if p["license"].startswith("CC BY"):
                    kind, ver = re.match(r"CC (BY(?:-SA)?) (\d\.\d)", p["license"]).groups()
                    self.assertIn(f"/licenses/{kind.lower()}/{ver}", p["license_url"])

    def test_files_exist_and_no_extra(self):
        folder = report_photo.PHOTO_DIR / "mountains"
        want = {p["file"].split("/")[1] for p in self.photos.values()}
        self.assertEqual(want, {f.name for f in folder.iterdir()})
        for f in folder.iterdir():
            self.assertEqual(f.read_bytes()[:3], b"\xff\xd8\xff", f.name)
            self.assertLess(f.stat().st_size, 200_000, f.name)

    def test_credits_file_is_up_to_date(self):
        self.assertEqual(report_photo.CREDITS.read_text(encoding="utf-8"), report_photo.credits_text())


class TestPhotoPage(unittest.TestCase):
    def setUp(self):
        self.diag = fixture("diagnosis.json")
        self.expl = fixture("explore.json")
        self.diag["mountain"]["name"] = "高尾山"

    def test_default_has_no_photo(self):
        for data in (self.diag, self.expl):
            self.assertNotIn("mtphoto", render(data))

    def test_diagnosis_one_photo_with_credit_and_note(self):
        page = render(self.diag, "--photo")
        p = report_photo.load()["高尾山"]
        self.assertEqual(page.count('<figure class="mtphoto">'), 1)
        self.assertIn(report_photo.NOTE, page)
        for text in (p["author"], p["license"], p["source"], p["license_url"], report_photo.CHANGED):
            self.assertIn(render_report.esc(text), page)
        self.assertLess(page.index("mtphoto"), page.index("総合スコア"))     # 題名のすぐ下

    def test_unregistered_place_has_no_photo(self):
        self.diag["mountain"]["name"] = "登録外の地点"
        self.assertEqual(render(self.diag, "--photo"), render(self.diag))

    def test_explore_uses_go_mountains_in_order(self):
        rows = [{"id": m["id"], "name": m["name"]} for m in core.MOUNTAINS[:5]]
        base = {"score": 90.0, "hazards": {}, "ridge_wind_ms": 1.0}
        day = {"date": "2026-12-26", "label": "2026-12-26(土)", "all": [1],
               "rows": [{**base, "id": r["id"], "mountain": f"{r['name']}(1000m)",
                         "hazard_class": "warning" if i == 0 else "none"} for i, r in enumerate(rows)]}
        spec = {"blocks": [{"id": "regions"}, {"id": "map"}, {"id": "synoptic"}], "footer": ["出典"]}
        with mock.patch("report_baseline.ranked_day", side_effect=lambda d: d):
            got = report_photo.add_photos(spec, {"mode": "explore", "days": [{**day, "rows": []}, day]})
        self.assertEqual([p["name"] for p in got], [r["name"] for r in rows[1:4]])     # 見送る山(警戒以上)は出さない
        self.assertEqual([b["id"] for b in spec["blocks"]], ["regions", "map", "photo", "synoptic"])
        self.assertIn("12/26", spec["blocks"][2]["title"])
        self.assertEqual(len(spec["footer"]), 4)

    def fit(self, limit):
        """重さの上限を limit にして、大きい +48h の画像と写真のあるページを作る。"""
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "big.png"), "wb") as f:
                f.write(b"0" * 300_000)
            spec = build_spec(self.diag)
            spec["blocks"].append({"type": "images", "items": [{"src": "big.png", "cap": "+48h予想天気図"}]})
            report_photo.add_photos(spec, self.diag)
            with mock.patch.object(render_report, "MAX_BYTES", limit):
                r = render_report.Renderer(spec, d, True)
                return render_report.fit_weight(r, r.render(), spec, d, True, None)

    def test_photo_never_costs_another_image(self):
        full = render_report.weight(self.fit(9_000_000)[1])[0]
        r, page = self.fit(full - 1)                    # 写真を外せば入る → 天気図は残し、写真を省く
        self.assertEqual((r.drop, r.drop_photo), ((), True))
        self.assertIn(render_report.DROP_PHOTO_NOTE, page)
        self.assertNotIn('<figure class="mtphoto">', page)
        r, page = self.fit(full - 300_000)              # 天気図をどのみち外すとき → 空いた所に写真が入る
        self.assertEqual((r.drop, r.drop_photo), (("+48h予想天気図",), False))
        self.assertIn('<figure class="mtphoto">', page)


if __name__ == "__main__":
    unittest.main()
