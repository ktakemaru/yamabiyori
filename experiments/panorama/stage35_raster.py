"""展望図の実証 段階3.5: 雲を重ねた展望図の SVG を、Pillow で PNG に描き直す(目で確かめるため。ブラウザの描画とは違う)。

使い方: ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_raster.py <図の html> <出力 png> [--x0 px --x1 px]
stage2_raster.py の要素(polygon・polyline・line・circle・text)に、空の背景の rect(fill)と雲のグループ
(<g class="cloud" opacity="…">)を足したもの。要素は SVG の順に描く(重なりの順を確かめるため)。
雲は 1 つずつ別の層に白で描き、グループの不透明度で重ねる(1 つの雲の中は同じ濃さ、別の雲との重なりだけ濃くなる)。
"""
from __future__ import annotations

import argparse
import html
import re
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import stage2_raster as r2  # noqa: E402

TOKEN = re.compile(r'<g class="cloud"[^>]*>.*?</g>|<rect [^>]*/>|<polygon [^>]*/>|<polyline [^>]*/>|<line [^>]*/>'
                   r'|<circle [^>]*/>|<text [^>]*>.*?</text>', re.S)


def attr(s, name):
    m = re.search(r'\b' + name + r'="([^"]*)"', s)
    return m.group(1) if m else None


def to_rgb(v, cv):
    if v is None:
        return (150, 150, 150)
    v = r2.color(v, cv)
    if isinstance(v, tuple):
        return v
    if v.startswith("#") and len(v) == 7:
        return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
    return (150, 150, 150)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--x0", type=float, default=0)
    ap.add_argument("--x1", type=float, default=None)
    ap.add_argument("--scale", type=float, default=1.0)
    args = ap.parse_args()
    doc = open(args.src, encoding="utf-8").read()
    cv = r2.css_vars(doc)
    svg = re.findall(r'<svg xmlns.*?</svg>', doc, re.S)[0]
    W, H = [float(x) for x in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups()]
    x0 = args.x0
    x1 = args.x1 or W
    img = Image.new("RGBA", (int(x1 - x0), int(H)), (255, 255, 255, 255))
    dr = ImageDraw.Draw(img)
    fill_of = {}
    for i in range(12):
        if f"B{i}" in cv:
            fill_of[f"B{i}"] = r2.color(cv[f"B{i}"], cv)
            fill_of[f"R{i}"] = r2.color(cv[f"R{i}"], cv)
    fill_of["near"] = r2.color(cv["nearbg"], cv)
    tier_col = {"大": r2.color(cv["main"], cv), "中": r2.color(cv["sub"], cv), "小": r2.color(cv["side"], cv)}

    def pts(s):
        return [(float(a) - x0, float(b)) for a, b in (p.split(",") for p in s.split())]
    n_cloud = 0
    for m in TOKEN.finditer(svg):
        t = m.group(0)
        if t.startswith('<g class="cloud"'):
            op = float(attr(t, "opacity") or 1.0)
            layer = Image.new("L", img.size, 0)
            ld = ImageDraw.Draw(layer)
            for cm in re.finditer(r'<circle cx="([\d.-]+)" cy="([\d.-]+)" r="([\d.]+)"/>', t):
                x, y, rr = float(cm.group(1)) - x0, float(cm.group(2)), float(cm.group(3))
                ld.ellipse([x - rr, y - rr, x + rr, y + rr], fill=255)
            for rm in re.finditer(r'<rect x="([\d.-]+)" y="([\d.-]+)" width="([\d.]+)" height="([\d.]+)" rx="([\d.]+)"/>', t):
                x, y, ww, hh, rx = (float(rm.group(i)) for i in range(1, 6))
                ld.rounded_rectangle([x - x0, y, x - x0 + ww, y + hh], radius=rx, fill=255)
            # 縁(細い灰色)は省く。白をグループの不透明度で重ねる
            alpha = layer.point(lambda v: int(v * op))
            white = Image.new("RGBA", img.size, (255, 255, 255, 255))
            img.paste(white, (0, 0), alpha)
            n_cloud += 1
            continue
        if t.startswith("<rect"):
            x, y = float(attr(t, "x") or 0) - x0, float(attr(t, "y") or 0)
            ww, hh = float(attr(t, "width") or 0), float(attr(t, "height") or 0)
            fill = attr(t, "fill")
            if fill:
                dr.rectangle([x, y, x + ww, y + hh], fill=to_rgb(fill, cv))
            continue
        if t.startswith("<polygon"):
            dr.polygon(pts(attr(t, "points")), fill=fill_of.get(attr(t, "class"), (150, 150, 150)))
            continue
        if t.startswith("<polyline"):
            cls = (attr(t, "class") or "").split()
            dr.line(pts(attr(t, "points")), fill=fill_of.get(cls[-1] if cls else "", (40, 40, 40)), width=2)
            continue
        if t.startswith("<line"):
            a, b, c_, d_ = (float(attr(t, k)) for k in ("x1", "y1", "x2", "y2"))
            cls = attr(t, "class") or ""
            col = tier_col["大"] if "大" in cls and "lead" in cls else (110, 120, 130)
            dr.line([(a - x0, b), (c_ - x0, d_)], fill=col, width=1)
            continue
        if t.startswith("<circle"):
            cls = attr(t, "class") or ""
            if not cls.startswith("dot"):
                continue
            x, y, rr = float(attr(t, "cx")) - x0, float(attr(t, "cy")), float(attr(t, "r"))
            dr.ellipse([x - rr, y - rr, x + rr, y + rr], fill=tier_col.get(cls.split()[-1], (60, 60, 60)))
            continue
        if t.startswith("<text"):
            tm = re.match(r'<text x="([\d.-]+)" y="([\d.-]+)"([^>]*)>(.*?)</text>', t, re.S)
            if not tm:
                continue
            x, y, attrs, body = float(tm.group(1)) - x0, float(tm.group(2)), tm.group(3), tm.group(4)
            text = html.unescape(re.sub(r"<.*?>", "", body))
            size = 11
            sm = re.search(r"font-size:([\d.]+)px", attrs)
            if sm:
                size = float(sm.group(1))
            elif "credit" in attrs:
                size = 10
            bold = "font-weight:700" in attrs or "font-weight:600" in attrs
            font = ImageFont.truetype(r2.FONT_BOLD if bold else r2.FONT_PATH, int(round(size)))
            col = (90, 100, 110)
            if "fill:#b00" in attrs:
                col = (190, 0, 0)
            for tt, cc in tier_col.items():
                if f"nm {tt}" in attrs:
                    col = cc
            w_ = dr.textlength(text, font=font)
            anchor = re.search(r'text-anchor="(\w+)"', attrs)
            a = anchor.group(1) if anchor else "start"
            xx = x - w_ / 2 if a == "middle" else (x - w_ if a == "end" else x)
            dr.text((xx, y - size), text, fill=col, font=font)
    out = img.convert("RGB")
    if args.scale != 1.0:
        out = out.resize((int(out.width * args.scale), int(out.height * args.scale)))
    out.save(args.dst)
    print(args.dst, out.size, "雲", n_cloud)


if __name__ == "__main__":
    sys.exit(main())
