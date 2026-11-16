"""展望図の実証 段階2: 自分で書き出した展望図の SVG を、Pillow で PNG に描き直す(目で確かめるため。ブラウザの描画とは違う)。

使い方: ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_raster.py <図の html> <出力 png> [--x0 px --x1 px] [--scale 1]
対応するのは stage2_draw.render が書く要素だけ(polygon・polyline・line・circle・text・tspan)。色は明るい画面のもの。
斜線の模様(足もとの層)は、茶色の塗りで代える。
"""
from __future__ import annotations

import argparse
import html
import re
import sys

from PIL import Image, ImageDraw, ImageFont

FONT_PATH = "C:/Windows/Fonts/YuGothM.ttc"
FONT_BOLD = "C:/Windows/Fonts/YuGothB.ttc"


def css_vars(doc):
    m = re.search(r":root\{(.*?)\}", doc, re.S)
    out = {}
    for k, v in re.findall(r"--([\w]+):([^;]+);", m.group(1)):
        out[k] = v.strip()
    return out


def hsl(s):
    m = re.match(r"hsl\((\d+(?:\.\d+)?) (\d+(?:\.\d+)?)% (\d+(?:\.\d+)?)%\)", s)
    if not m:
        return s
    import colorsys
    h, sat, lum = float(m.group(1)) / 360, float(m.group(2)) / 100, float(m.group(3)) / 100
    r, g, b = colorsys.hls_to_rgb(h, lum, sat)
    return (int(r * 255), int(g * 255), int(b * 255))


def color(v, cv):
    if v.startswith("var("):
        v = cv.get(v[6:-1], "#888")
    return hsl(v) if v.startswith("hsl") else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--x0", type=float, default=0)
    ap.add_argument("--x1", type=float, default=None)
    ap.add_argument("--svg-index", type=int, default=0)
    args = ap.parse_args()
    doc = open(args.src, encoding="utf-8").read()
    cv = css_vars(doc)
    svgs = re.findall(r"<svg .*?</svg>", doc, re.S)
    svg = svgs[args.svg_index]
    W, H = [float(x) for x in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups()]
    x0 = args.x0
    x1 = args.x1 or W
    img = Image.new("RGB", (int(x1 - x0), int(H)), "white")
    dr = ImageDraw.Draw(img)
    fill_of = {}
    for i in range(12):
        if f"B{i}" in cv:
            fill_of[f"B{i}"] = color(cv[f"B{i}"], cv)
            fill_of[f"R{i}"] = color(cv[f"R{i}"], cv)
    fill_of["near"] = color(cv["nearbg"], cv)
    tier_col = {"大": color(cv["main"], cv), "中": color(cv["sub"], cv), "小": color(cv["side"], cv)}

    def pts(s):
        return [(float(a) - x0, float(b)) for a, b in (p.split(",") for p in s.split())]
    for m in re.finditer(r'<polygon points="([^"]+)" class="([^"]+)"/>', svg):
        dr.polygon(pts(m.group(1)), fill=fill_of.get(m.group(2), (150, 150, 150)))
    for m in re.finditer(r'<polyline points="([^"]+)" class="ridge (R\d+)"/>', svg):
        dr.line(pts(m.group(1)), fill=fill_of.get(m.group(2), (40, 40, 40)), width=2)
    for m in re.finditer(r'<line x1="([\d.-]+)" y1="([\d.-]+)" x2="([\d.-]+)" y2="([\d.-]+)" class="([^"]+)"/>', svg):
        a, b, c_, d_ = (float(m.group(i)) for i in range(1, 5))
        cls = m.group(5)
        col = tier_col["大"] if "大" in cls and "lead" in cls else (110, 120, 130)
        dr.line([(a - x0, b), (c_ - x0, d_)], fill=col, width=1)
    for m in re.finditer(r'<circle cx="([\d.-]+)" cy="([\d.-]+)" r="([\d.]+)" class="dot (\S+)"/>', svg):
        x, y, r = float(m.group(1)) - x0, float(m.group(2)), float(m.group(3))
        dr.ellipse([x - r, y - r, x + r, y + r], fill=tier_col.get(m.group(4), (60, 60, 60)))
    for m in re.finditer(r'<text x="([\d.-]+)" y="([\d.-]+)"([^>]*)>(.*?)</text>', svg):
        x, y, attrs, body = float(m.group(1)) - x0, float(m.group(2)), m.group(3), m.group(4)
        text = html.unescape(re.sub(r"<.*?>", "", body))
        size = 11
        sm = re.search(r"font-size:([\d.]+)px", attrs)
        if sm:
            size = float(sm.group(1))
        elif "credit" in attrs:
            size = 10
        bold = "font-weight:700" in attrs or "font-weight:600" in attrs
        font = ImageFont.truetype(FONT_BOLD if bold else FONT_PATH, int(round(size)))
        col = (90, 100, 110)
        for t, cc in tier_col.items():
            if f"nm {t}" in attrs:
                col = cc
        w = dr.textlength(text, font=font)
        anchor = re.search(r'text-anchor="(\w+)"', attrs)
        a = anchor.group(1) if anchor else "start"
        xx = x - w / 2 if a == "middle" else (x - w if a == "end" else x)
        dr.text((xx, y - size), text, fill=col, font=font)
    img.save(args.dst)
    print(args.dst, img.size)


if __name__ == "__main__":
    sys.exit(main())
