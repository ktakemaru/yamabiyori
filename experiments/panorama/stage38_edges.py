"""展望図の実証 段階3.8 3.3 の機械の確かめ(縦の境目を数える)と、5 章 スマートフォンの幅の画像。

縦の境目の数え方(値はどれも仮):
- 図の SVG から、雲の層(class が cloud- で始まるグループ)だけを残し、空・山並み・稜線・文字・山の点を隠して、黒の背景で
  1 つの状態(時刻)を headless のブラウザで画像にする。雲は白の半透明なので、画素の明るさ = 雲の濃さ。
- 雲の範囲(空の上の端〜図の下の端)を、方位 1°(PX360 画素)ごとの列に分け、列ごとに行ごとの明るさの平均を取る。
- 隣の列どうしで、明るさの差が EDGE_DIFF(12%)を超える行が、縦に EDGE_RUN_PX 以上続く所を「縦の境目」として数える。
  もこもこの上の縁(弧の高さは 20px 前後まで)は数えず、帯を縦に切った所(厚みのぶん続く)を数えるため。
- 0° と 360° の間(図の両端)は比べない。
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import stage25_summits as s25  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage37_run as r7  # noqa: E402

EDGE_DIFF = 0.12          # 仮
EDGE_RUN_PX = 24          # 仮(1° の列の幅と同じ)
HIDE_CSS = ("svg{background:#000}svg polygon,svg polyline,svg text,svg .skyc,svg line,svg circle.dot{display:none!important}"
            "svg>rect{display:none!important}")
CLIP_RE = re.compile(r'<clipPath id="cloudclip"><rect x="0" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/>')
BTN_RE = re.compile(r'<button type="button" data-st="([a-z0-9]+)" aria-pressed="(?:true|false)"( disabled)?>')


def isolated_page(page_path, out_path, state, bands_only=False):
    with open(page_path, encoding="utf-8") as fh:
        s = fh.read()
    sv_ = re.search(r"<svg .*?</svg>", s, re.S).group(0)
    st_css = (f'.wx{{display:none!important}}.wx[data-st="{state}"]{{display:inline!important}}')
    if bands_only:
        st_css += ".cloud-clump{display:none!important}"
    W = float(re.search(r'width="([\d.]+)"', sv_).group(1))
    H = float(re.search(r'height="([\d.]+)"', sv_).group(1))
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html><head><meta charset="utf-8"><style>body{{margin:0;background:#000}}{HIDE_CSS}{st_css}'
                 f'</style></head><body>{sv_}</body></html>')
    m = CLIP_RE.search(sv_)
    return int(W), int(H), float(m.group(1)), float(m.group(1)) + float(m.group(3))


def count_edges(gray, y0, y1, x0=20, px=s25.PX360, n_deg=360, diff=EDGE_DIFF, run_px=EDGE_RUN_PX):
    """gray: 0〜1 の 2 次元配列。返り値: [{"az"(境目の方位), "run_px", "max_diff"}]。"""
    g = np.asarray(gray, dtype=float)[int(y0):int(y1), :]
    cols = []
    for k in range(n_deg):
        a, b = int(round(x0 + k * px)), int(round(x0 + (k + 1) * px))
        cols.append(g[:, a:b].mean(axis=1) if b > a and b <= g.shape[1] else np.zeros(g.shape[0]))
    out = []
    for k in range(n_deg - 1):
        d = np.abs(cols[k + 1] - cols[k])
        over = d > diff
        best, cur = 0, 0
        for o in over:
            cur = cur + 1 if o else 0
            best = max(best, cur)
        if best >= run_px:
            out.append({"az": k + 1, "run_px": int(best), "max_diff": round(float(d.max()), 3)})
    return out


def png_gray(path):
    from PIL import Image
    im = np.asarray(Image.open(path).convert("RGB"), dtype=float) / 255.0
    return im.max(axis=2)


def edges_page(page_path, shots_dir, states=None, bands_only=False):
    os.makedirs(shots_dir, exist_ok=True)
    with open(page_path, encoding="utf-8") as fh:
        s = fh.read()
    avail = [m.group(1) for m in BTN_RE.finditer(s) if not m.group(2) and m.group(1) != r7.TERRAIN]
    base = os.path.splitext(os.path.basename(page_path))[0]
    res = {}
    for st in states or avail:
        if st not in avail:
            continue
        tag = "bands" if bands_only else "clouds"
        pv = os.path.join(shots_dir, f"{base}_{st}_{tag}.html")
        W, H, y0, y1 = isolated_page(page_path, pv, st, bands_only)
        png = os.path.join(shots_dir, f"{base}_{st}_{tag}.png")
        if os.path.exists(png):
            os.remove(png)
        ok = r7._shoot_url(pv, "", png, W, H)
        if ok != "ok":
            res[st] = {"error": ok}
            continue
        e = count_edges(png_gray(png), y0, y1)
        res[st] = {"n": len(e), "edges": e}
    return res


def edges_folder(folder, names=None, states=None, bands_only=False):
    """bands_only: 山ごとのかたまり(丸の形。段階3.6 で利用者が良いと言った形)を隠し、帯とうすい雲だけで数える。"""
    sd = os.path.join(folder, "_edges")
    res = {}
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".html") or fn in ("index.html", "tables.html"):
            continue
        if names and os.path.splitext(fn)[0] not in names:
            continue
        res[fn] = edges_page(os.path.join(folder, fn), sd, states, bands_only)
        print(fn, {k: v.get("n", v.get("error")) for k, v in res[fn].items()}, flush=True)
    c2.dump(res, os.path.join(sd, "edges_bands.json" if bands_only else "edges.json"))
    return res


# ---------------------------------------------------------------------------
# 5 章 幅 390 の画像(本物のページ。#st=…&az=… で状態と方角を選ぶ)
# ---------------------------------------------------------------------------
PHONE_STATES = (("open", ""), ("h10", "#st=h10"), ("west", "#az=270"), ("terrain_south", "#st=terrain&az=180"))


def phone_page(page_path, shots_dir, w=390, h=844):
    """headless のブラウザは窓の幅を 504px より狭くできない(試して分かった)ので、幅 w の iframe の中でページを開き、
    画像の左上 w × h を切り出す(iframe の中の幅は w になる)。"""
    from PIL import Image
    os.makedirs(shots_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(page_path))[0]
    src = "file:///" + os.path.abspath(page_path).replace("\\", "/")
    res = {}
    for nm, frag in PHONE_STATES:
        host = os.path.join(shots_dir, f"{base}_phone_{nm}_host.html")
        with open(host, "w", encoding="utf-8") as fh:
            fh.write(f'<!doctype html><html><body style="margin:0;background:#888"><iframe src="{src}{frag}" width="{w}" '
                     f'height="{h}" style="border:0;display:block"></iframe></body></html>')
        png = os.path.join(shots_dir, f"{base}_phone_{nm}.png")
        if os.path.exists(png):
            os.remove(png)
        res[nm] = r7._shoot_url(host, "", png, 600, h)
        if res[nm] == "ok":
            Image.open(png).crop((0, 0, w, h)).save(png)
    return res


def phone_folder(folder, names=("koma", "rai")):
    sd = os.path.join(folder, "_phone")
    res = {}
    for nm in names:
        p = os.path.join(folder, nm + ".html")
        if os.path.exists(p):
            res[nm] = phone_page(p, sd)
            print(nm, res[nm], flush=True)
    return res


# ---------------------------------------------------------------------------
# 目で見る用: 本物の図の一部(方位 az0〜az1)を、1 つの状態で画像に
# ---------------------------------------------------------------------------
def view_crop(page_path, state, az0, az1, png_path, px=s25.PX360):
    with open(page_path, encoding="utf-8") as fh:
        s = fh.read()
    st = re.search(r"<style>(.*?)</style>", s, re.S).group(1)
    sv_ = re.search(r"<svg .*?</svg>", s, re.S).group(0)
    H = float(re.search(r'height="([\d.]+)"', sv_).group(1))
    w = int((az1 - az0) * px) + 40
    st_css = (f'.wx{{display:none!important}}.wx[data-st="{state}"]{{display:inline!important}}')
    pv = png_path.replace(".png", ".html")
    with open(pv, "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html><head><meta charset="utf-8"><style>{st}body{{margin:0;background:#fff}}{st_css}'
                 f'</style></head><body><div style="width:{w}px;height:{H:.0f}px;overflow:hidden;position:relative">'
                 f'<div style="position:absolute;left:{-az0 * px:.0f}px;top:0">{sv_}</div></div></body></html>')
    if os.path.exists(png_path):
        os.remove(png_path)
    return r7._shoot_url(pv, "", png_path, w, int(H))
