"""展望図の実証 段階3.9 第2部: 雲の直し(指示書 4・5 章)。段階3.8 の render38 と同じ組み立てで、違うのは次の 2 つ(値はどれも仮)。

4 章 山にかかる丸い雲(スタンプに見えないように):
- かたまりの形(下の段・上の段の丸の数、丸の大きさ、左右の広がり、上下の位置)を山ごとに変える。乱数の種は
  (視点・山の ID)だけで、時刻を入れない。大きさと濃さが雲量に比例する決まりは変えない(広がりは幅の 0.85〜1.2 倍)。
- 同じ層(図の距離の区切り)で、方位が MERGE_DEG(4°)以内に並ぶ山のかたまりは、1 つのひと続きの雲にまとめる。
  まとめた雲は、山ごとの丸(それぞれ山の ID が種)と、間をつなぐ丸(となりどうしの 2 つの ID が種)でできていて、
  濃さは方位に沿って、山ごとの雲量の濃さを線形につなぐ(横方向のグラデーションの mask。帯と同じ作り)。
- 縁・線は付けない。下の端・山頂の丸の扱いは段階3.8 のまま(山頂の点は雲の上に描く)。

5 章 雲の帯の重なり:
- 方位 1° ごとに、雲海の帯の上の縁の高さを比べ、BAND_MERGE_PX(6px)以内に近い奥の帯は、その方位では手前の帯に
  まとめる(2 本のうち、うすいほうの濃さを 0 にする。濃いほうはそのまま)。
- 同じ方位で重なる帯の濃さの合計(1 − Π(1 − 不透明度))が BAND_ALPHA_CAP(0.85)を超えないよう、奥の帯から薄める。
- 濃さの係数は方位に沿って cl.FADE_DEG(15°)の幅でなめらかにつなぐ(縦の境目を作らない)。
- 雲の上面より高い山が帯の上に頭を出す決まり(上の縁の形)は変えない。変えるのは濃さだけ。
"""
from __future__ import annotations

import html
import math
import random
import re

import numpy as np

import mountain_weather_core as core
import stage15_draw as d15
import stage2_common as c2
import stage2_draw as dw
import stage25_draw as d25
import stage25_summits as s25
import stage2_view as sv
import stage35_run as r
import stage35_sky as sk
import stage36_clouds as c6
import stage36_run as r6
import stage37_clouds as c7
import stage37_run as r7
import stage38_clouds as cl
import stage3_weather as w

MERGE_DEG = 4.0              # 4 章: この方位の幅以内に並ぶ山のかたまりを 1 つにまとめる(仮)
SPREAD_RANGE = (0.85, 1.2)   # 4 章: 左右の広がり(幅の倍率。仮)
BAND_MERGE_PX = 6.0          # 5 章: 上の縁の高さがこれ以内の帯は 1 本にまとめる(仮)
BAND_ALPHA_CAP = 0.85        # 5 章: 同じ方位で重なる帯の濃さの合計の上限(仮)
SAME_SHAPE_NEIGHBOR_DEG = 8.0    # 確かめ: 「となり」とみなす方位の差(数えるためだけ)
SAME_SHAPE_TOL = 0.1             # 確かめ: 幅・高さがこの割合以内なら同じ大きさ

# 切り替え(前と後を同じコードで描くため。両方 False で段階3.8 と同じ図)
OPTS = {"clumps": True, "bands": False}   # 5 章は既定にしない(前と後のどちらが良いか迷うため。samples/ で利用者が選ぶ)


# ---------------------------------------------------------------------------
# 4 章 かたまりの形
# ---------------------------------------------------------------------------
def clump_shape39(seed: int, width_px: float, height_px: float) -> list:
    """段階3.6 の clump_shape と同じ作り(下の段の丸 + 上の丸)で、丸の数・大きさ・左右の広がり・上下の位置を山ごとに変える。"""
    rnd = random.Random(seed)
    spread = rnd.uniform(*SPREAD_RANGE)
    w = float(width_px) * spread
    h = max(float(height_px), float(width_px) * 0.3)
    dy = rnd.uniform(-0.12, 0.12) * h
    out = []
    nb = rnd.randint(2, 5)
    rb = rnd.uniform(0.2, 0.34)
    for i in range(nb):
        t = (i + 0.5) / nb
        r_ = h * rb * rnd.uniform(0.85, 1.15)
        cx = (t - 0.5) * (w - 2 * r_) + rnd.uniform(-0.08, 0.08) * w
        out.append((cx, h / 2 - r_ + dy, r_))
    nt = rnd.randint(1, 6)
    lean = rnd.uniform(-0.15, 0.15)
    for _ in range(nt):
        r_ = h * rnd.uniform(0.2, 0.47)
        cx = (rnd.uniform(-0.34, 0.34) + lean) * w
        cy = rnd.uniform(-0.2, 0.22) * h + dy
        out.append((cx, cy, r_))
    return [(round(x, 2), round(y, 2), round(r_, 2)) for x, y, r_ in out]


def group_neighbors(specs, px, merge_deg=MERGE_DEG):
    """specs: [{"x", ...}](同じ層・同じ種類)。x の順に並べ、となりとの差が merge_deg 以内なら同じまとまり。"""
    s = sorted(specs, key=lambda q: q["x"])
    out = []
    for q in s:
        if out and q["x"] - out[-1][-1]["x"] <= merge_deg * px + 1e-9:
            out[-1].append(q)
        else:
            out.append([q])
    return out


def _shadow_path(xl, xr, ys_fn, ybot, rnd):
    pts, xx = [], xl
    while xx < xr:
        wd = max(3.0, (xr - xl) * rnd.uniform(0.12, 0.3)) if xr - xl > 60 else max(3.0, (xr - xl) * rnd.uniform(0.22, 0.4))
        hk = rnd.uniform(*c7.UP_ARC_H) * c7.SHADOW_ARC_RATIO
        for s in range(c7.ARC_SAMPLES + 1):
            if pts and s == 0:
                continue
            tt = s / c7.ARC_SAMPLES
            x = xx + wd * tt
            pts.append((x, ys_fn(x) - wd * hk * math.sin(math.pi * tt)))
        xx += wd
    return c7.path_d(pts + [(xr + 3, ybot + 1), (xl, ybot + 1)])


def clump_svg39(x, y, c_pct, width_px, height_px, seed, title="", cid="", thin=False) -> str:
    """1 つの山のかたまり(形は clump_shape39)。それ以外は段階3.7 の clump_svg37 と同じ作り。"""
    t = f"<title>{title}</title>" if title else ""
    shape = clump_shape39(seed, width_px, height_px)
    circles = "".join(f'<circle cx="{x + cx:.1f}" cy="{y + cy:.1f}" r="{r_:.1f}"/>' for cx, cy, r_ in shape)
    ybot = max(y + cy + r_ for cx, cy, r_ in shape)
    ytop = min(y + cy - r_ for cx, cy, r_ in shape)
    xl = min(x + cx - r_ for cx, cy, r_ in shape) - 1
    xr = max(x + cx + r_ for cx, cy, r_ in shape) + 1
    ys = ybot - (ybot - ytop) * c7.SHADOW_FRAC
    sh = _shadow_path(xl, xr, lambda _x: ys, ybot, random.Random(seed ^ 0x5A5A))
    op = c6.opacity(c_pct) * (c6.THIN_RATIO if thin else 1.0)
    cls = "cloud-clump cloud-thin-clump" if thin else "cloud-clump"
    return (f'<g class="{cls}" opacity="{op:.3f}" fill="{c6.CLOUD_FILL}">{t}<defs><clipPath id="cc{cid}">{circles}</clipPath></defs>'
            f'{circles}<path class="cloud-shadow" d="{sh}" fill="{c7.SHADOW_FILL}" clip-path="url(#cc{cid})"/></g>'), \
        {"w": xr - xl, "h": ybot - ytop, "n": len(shape)}


def merged_clump_svg(members, cid, thin=False) -> tuple:
    """members: x の順の [{"x","y","c","w","h","seed","key","tt"}](2 つ以上)。1 つのひと続きの雲。"""
    circles = []
    for m in members:
        circles += [(m["x"] + cx, m["y"] + cy, r_) for cx, cy, r_ in clump_shape39(m["seed"], m["w"], m["h"])]
    for a, b in zip(members, members[1:]):
        rnd = random.Random(c6.seed_of("bridge", a["key"], b["key"]))
        hh = (a["h"] + b["h"]) / 2.0
        n = max(1, int(math.ceil((b["x"] - a["x"]) / max(4.0, 0.5 * hh))))
        for i in range(1, n + 1):
            t = i / (n + 1.0)
            x = a["x"] + (b["x"] - a["x"]) * t
            y = a["y"] + (b["y"] - a["y"]) * t
            h = a["h"] + (b["h"] - a["h"]) * t
            circles.append((x + rnd.uniform(-0.1, 0.1) * h, y + rnd.uniform(-0.12, 0.05) * h, h * rnd.uniform(0.26, 0.4)))
            circles.append((x + rnd.uniform(-0.15, 0.15) * h, y + h * rnd.uniform(0.12, 0.24), h * rnd.uniform(0.22, 0.32)))
    xl = min(x - r_ for x, y, r_ in circles) - 1
    xr = max(x + r_ for x, y, r_ in circles) + 1
    ytop = min(y - r_ for x, y, r_ in circles)
    ybot = max(y + r_ for x, y, r_ in circles)
    xs = [m["x"] for m in members]
    ysh = []
    for m in members:
        cs = [(x, y, r_) for x, y, r_ in circles if abs(x - m["x"]) <= m["w"]]
        b_ = max(y + r_ for x, y, r_ in cs)
        t_ = min(y - r_ for x, y, r_ in cs)
        ysh.append(b_ - (b_ - t_) * c7.SHADOW_FRAC)
    sh = _shadow_path(xl, xr, lambda x: float(np.interp(x, xs, ysh)), ybot, random.Random(c6.seed_of("mshadow", members[0]["key"])))
    k = c6.THIN_RATIO if thin else 1.0
    stops = "".join(f'<stop offset="{(m["x"] - xl) / (xr - xl):.4f}" stop-color="#fff" stop-opacity="{c6.opacity(m["c"]) * k:.3f}"/>'
                    for m in members)
    circ = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r_:.1f}"/>' for x, y, r_ in circles)
    t = "<title>" + html.escape(" / ".join(html.unescape(m["tt"]) for m in members)) + "</title>"
    defs = (f'<linearGradient id="mcg{cid}" gradientUnits="userSpaceOnUse" x1="{xl:.1f}" y1="0" x2="{xr:.1f}" y2="0">{stops}'
            f'</linearGradient><mask id="mcm{cid}" maskUnits="userSpaceOnUse" x="{xl - 1:.1f}" y="{ytop - 2:.1f}" '
            f'width="{xr - xl + 2:.1f}" height="{ybot - ytop + 4:.1f}"><rect x="{xl - 1:.1f}" y="{ytop - 2:.1f}" '
            f'width="{xr - xl + 2:.1f}" height="{ybot - ytop + 4:.1f}" fill="url(#mcg{cid})"/></mask>'
            f'<clipPath id="cc{cid}">{circ}</clipPath>')
    cls = "cloud-clump cloud-clump-merged" + (" cloud-thin-clump" if thin else "")
    svg = (f'<g class="{cls}" fill="{c6.CLOUD_FILL}">{t}<defs>{defs}</defs><g mask="url(#mcm{cid})">{circ}'
           f'<path class="cloud-shadow" d="{sh}" fill="{c7.SHADOW_FILL}" clip-path="url(#cc{cid})"/></g></g>')
    return svg, {"w": xr - xl, "h": ybot - ytop, "n": len(circles)}


def same_shape_runs(objs, px, deg=SAME_SHAPE_NEIGHBOR_DEG, tol=SAME_SHAPE_TOL):
    """objs: [{"x","w","h","bi","n"}](1 つの状態)。同じ層で、x の順にとなり(deg 以内)どうしが同じ大きさ(幅・高さが tol 以内)
    で並ぶ所(2 つ以上の続き)の数。"""
    n = 0
    by = {}
    for o in objs:
        by.setdefault(o["bi"], []).append(o)
    for lst in by.values():
        lst.sort(key=lambda o: o["x"])
        run = 1
        for a, b in zip(lst, lst[1:]):
            same = (b["x"] - a["x"] <= deg * px and abs(a["w"] - b["w"]) <= tol * max(a["w"], b["w"])
                    and abs(a["h"] - b["h"]) <= tol * max(a["h"], b["h"]))
            if same:
                run += 1
                if run == 2:
                    n += 1
            else:
                run = 1
    return n


# ---------------------------------------------------------------------------
# 5 章 帯の重なり
# ---------------------------------------------------------------------------
def _interp_upper(geom, x):
    up = sorted(geom["upper"])
    xs = [p[0] for p in up]
    if x < xs[0] or x > xs[-1]:
        return None
    return float(np.interp(x, xs, [p[1] for p in up]))


def _alpha_at(geom, x, idx=3):
    """止まりの idx 番目(1: 帯の白い面の mask・2: うすい雲・3: 帯の不透明度)を x で。"""
    x0, x1 = geom["x0"], geom["x1"]
    if not (x0 <= x <= x1) or x1 <= x0:
        return 0.0
    o = (x - x0) / (x1 - x0)
    offs = [s[0] for s in geom["stops"]]
    return float(np.interp(o, offs, [s[idx] for s in geom["stops"]]))


def band_factors(bands, X, px, period, merge_px=BAND_MERGE_PX, cap=BAND_ALPHA_CAP, fade_deg=None):
    """bands: [{"bi", "geom", "wrap"}](1 つの状態の雲海の帯)。返り値: (帯ごとの係数の配列(方位 1° ごと、0〜360)・
    まとめた方位の数・上限で薄めた方位の数)。係数は 0〜1(まとめた 2 本のうすいほうは 0)。"""
    fade_deg = cl.FADE_DEG if fade_deg is None else fade_deg
    n = len(bands)
    fac = np.ones((n, 360))
    n_merge = n_cap = 0
    for a in range(360):
        x = X(a + 0.5)
        cov = []
        for k, b in enumerate(bands):
            for dx in [0.0] + list(b["wrap"] or []):
                xx = x - dx
                y = _interp_upper(b["geom"], xx)
                al = _alpha_at(b["geom"], xx, 3)
                if y is not None and al > 0:
                    cov.append([k, b["bi"], y, al])
                    break
        if len(cov) < 2:
            continue
        cov.sort(key=lambda q: q[1])            # 手前(区切りの近い)から
        merged = False
        for i in range(len(cov)):
            for j in range(i + 1, len(cov)):
                if cov[j][3] > 0 and cov[i][3] > 0 and abs(cov[i][2] - cov[j][2]) <= merge_px:
                    # 濃いほうを残し、うすいほうを 0 に(近い区切りのうすい雲に、奥の濃い帯をまとめて消さないように)
                    lo_ = j if cov[j][3] <= cov[i][3] else i
                    fac[cov[lo_][0], a] = 0.0
                    cov[lo_][3] = 0.0
                    merged = True
        n_merge += merged
        # 上限: 雲海の帯は下の端が図の下の端まで続くので、同じ方位の帯はすべて縦に重なる
        tot = 1.0 - np.prod([1.0 - q[3] for q in cov])
        if tot > cap + 1e-9:
            n_cap += 1
            for q in sorted(cov, key=lambda q: -q[1]):          # 奥から
                if q[3] <= 0:
                    continue
                rest = 1.0 - np.prod([1.0 - p[3] for p in cov if p is not q])
                # 1 − (1 − rest)(1 − a') = cap → a' = 1 − (1 − cap)/(1 − rest)
                need = 1.0 - (1.0 - cap) / max(1e-9, 1.0 - rest) if rest < cap else 0.0
                new = max(0.0, min(q[3], need))
                fac[q[0], a] *= (new / q[3]) if q[3] > 0 else 0.0
                q[3] = new
                tot = 1.0 - np.prod([1.0 - p[3] for p in cov])
                if tot <= cap + 1e-9:
                    break
    # 方位に沿ってなめらかに: まず幅 fade_deg の中の最小をとり(薄めた所のまわりを先に薄める)、次に同じ幅の三角形の重みで
    # ならす(全周でつなぐ)。こうすると、薄めた方位の値は元の係数を超えない(上限を守る)。
    half = max(1, int(round(fade_deg / 2.0)))
    ker = np.array([half + 1 - abs(i) for i in range(-half, half + 1)], dtype=float)
    ker /= ker.sum()
    out = np.empty_like(fac)
    for k in range(n):
        ext = np.concatenate([fac[k, -2 * half:], fac[k], fac[k, :2 * half]])
        er = np.array([ext[i - half:i + half + 1].min() for i in range(half, len(ext) - half)])
        out[k] = np.convolve(er, ker, mode="valid")
    return out, n_merge, n_cap


def apply_factor(geom, fac_k, X, px, period):
    """帯の濃さの止まり(stops)を、方位 1° ごとの係数 fac_k で掛け直す(止まりは元の止まりと、1° ごとの点)。"""
    if np.allclose(fac_k, 1.0):
        return geom
    x0, x1 = geom["x0"], geom["x1"]
    offs = sorted(set([s[0] for s in geom["stops"]] +
                      [((X(a + 0.5) + dk * period) - x0) / (x1 - x0) for a in range(360) for dk in (-1, 0, 1)
                       if x0 <= X(a + 0.5) + dk * period <= x1]))
    st = []
    for o in offs:
        x = x0 + o * (x1 - x0)
        a = int(math.floor(((x - X(0)) / px) % 360.0))
        f = float(fac_k[a])
        st.append((o,) + tuple(min(1.0, _alpha_at(geom, x, i) * f) for i in (1, 2, 3)))
    g = dict(geom)
    g["stops"] = st
    return g


# ---------------------------------------------------------------------------
# 図(render38 と同じ組み立て。雲海の帯・山ごとのかたまりの所だけ違う)
# ---------------------------------------------------------------------------
def render39(parts, scenes, states, default, title, start_pct=cl.START_PCT, note_extra="", seed_key="", opts=None):
    opts = dict(OPTS, **(opts or {}))
    sky = parts["sky"]
    rows_by = {st: {x["key"]: x for x in sc["rows"]} for st, sc in scenes.items()}
    variants = {}
    peaks = []
    for p in parts["peaks"]:
        h = w.short_hash(p["row_id"])
        var = {r7.TERRAIN: p["label"]}
        for st in scenes:
            x = rows_by[st].get(p["row_id"])
            var[st] = r6.label36(x, start_pct) if x is not None else p["label"]
        font = dw.FONT[p["tier"]]
        longest = max(var.values(), key=lambda s: d15.text_width(s, font))
        variants[h] = {"var": var, "longest": longest, "name": p["label"], "row_id": p["row_id"],
                       "marginal": p.get("marginal", False)}
        peaks.append(dict(p, label=longest, title=p["title"] + f" #{h}"))
    peaks, top_deg, clamped = cl.clamp_near_peaks(peaks, float(np.nanmax(sky["far_top"])))
    note = (f"雲は描き始め {start_pct:g}%(仮)。雲の高さは気圧面(1000〜600hPa の 7 面)のジオポテンシャル高度。"
            f"雲海の帯は図の層の区切りごと({cl.NEAR_THIN_KM:g}km 以下の区切りはうすい雲)、視点の高さをまたぐ雲の帯は 50km 先に置いた記号。"
            f"かすみ(視程)・木・格子より細かい雲・面の間の雲の高さは入っていません。{note_extra}")
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra="、" + r.CREDIT35 + (s25.OSM_CREDIT if parts["v"].get("osm_used") else ""),
                            note=note)
    svg = svg.replace(f">{d25.CLIP_MARK}</text>", f">{cl.NEAR_CLIP_TEXT}</text>")
    ch["near_peaks_clamped"] = clamped
    px, v_ex = s25.PX360, 1.5
    top_sky = 24 * ch["rows"] + 14 + 8
    amin, amax = ch["angle_range"]
    H, W = ch["height"], ch["width"]
    bottom = H - 44
    obs = parts["viewer"]["ele_m"] + sv.EYE_M

    def X(a):
        return 20 + a * px

    def Y(a):
        return top_sky + (amax - a) * px * v_ex

    def angle_fn(alt, d_m):
        return float(c2.angle_deg(obs, alt, d_m))
    ridges = [(m.group(1), int(m.group(2))) for m in r7.POLYLINE_RE.finditer(svg)]
    RIDGE_TOKEN = "<!--RIDGES-->"
    first = [True]

    def rid(mo):
        if first[0]:
            first[0] = False
            return RIDGE_TOKEN
        return ""
    svg = r7.POLYLINE_RE.sub(rid, svg)
    names = []

    def peak_rep(mo):
        title_, x1, line_rest, circ, text = mo.groups()
        hm = r7.HASH_RE.search(title_)
        tm = r7.TEXT_RE.match(text)
        if not hm or not tm or hm.group(1) not in variants:
            return mo.group(0)
        v = variants[hm.group(1)]
        tx, ty, cls, fs, fw, content = tm.groups()
        fs_f = float(fs)
        wbox = d15.text_width(v["longest"], fs_f) + (fs_f * 0.6 if v["marginal"] else 0)
        x0 = float(tx) - wbox / 2.0
        name_w = d15.text_width(v["name"], fs_f)
        mark = ""
        mk = re.search(r'(<tspan class="mk".*?</tspan>)', content)
        if mk:
            mark = mk.group(1)
        names.append({"h": hm.group(1), "x0": x0, "y": ty, "cls": cls, "fs": fs, "fw": fw, "mark": mark, **v})
        lead_x = x0 + name_w / 2.0
        return f'<g><title>{title_}</title><line x1="{lead_x:.1f}"{line_rest}/><circle{circ}/></g>'
    svg = r7.PEAK_G_RE.sub(peak_rep, svg)
    sky_parts, ridge_parts, name_parts = [], [], []
    banners = {}
    depth_items = {}
    stats = {}
    clip = (f'<clipPath id="cloudclip"><rect x="0" y="{top_sky:.1f}" width="{W:.1f}" height="{bottom - top_sky:.1f}"/>'
            f'</clipPath>')
    rep_m = c6.REP_DIST_KM * 1000.0
    rep_bi = r6.depth_index(rep_m)
    max_bottom = float(r6.alt_at_angle(obs, amax, rep_m))
    period = 360.0 * px
    all_states = [st for st, _, _ in states]
    for st in all_states:
        sc = scenes.get(st)
        if st == r7.TERRAIN:
            sky_parts.append(r7.wx_group(st, default, f'<rect x="20" y="{top_sky:.1f}" width="{period:.1f}" '
                                                      f'height="{bottom - top_sky:.1f}" fill="{sk.sky_color(r7.TERRAIN_SKY)}"/>'))
            ridge_parts.append(r7.wx_group(st, default, "".join(f'<polyline points="{pts}" class="ridge R{L}"/>'
                                                                for pts, L in ridges)))
            name_parts.append(r7.wx_group(st, default, "".join(r7._name_text(n, n["name"], 1.0) for n in names), " wxn"))
            stats[st] = {"names_faded": 0}
            continue
        if sc is None:
            continue
        st_stats = {"sea_bands": 0, "sea_bands_thin": 0, "sea_cols": 0, "upper_bands": 0, "clumps": 0, "thin_clumps": 0,
                    "ridge_hidden_pts": 0, "ridge_pts": 0, "clumps_merged_groups": 0, "clumps_in_merged": 0,
                    "band_merge_cols": 0, "band_cap_cols": 0}
        runs, n_none = r7._sky_runs(sc, sky, X, Y, top_sky, bottom, px)
        body = r7.sky_paths(runs, X, px)
        st_stats["sky_cells_no_forecast"] = n_none
        azs = np.asarray(sky["az"], dtype=float)
        top = np.asarray(sky["ang"])[:, -1]
        j0 = int(np.argmin(np.abs(azs - 0.5)))
        ys0 = min(max(Y(top[j0]) if np.isfinite(top[j0]) else bottom, top_sky + 8), bottom)
        rh0 = (ys0 - top_sky) / 4.0
        if rh0 >= 9:
            for k, nm in enumerate(r6.TIER_NAMES):
                body += (f'<text x="23" y="{top_sky + rh0 * (k + 0.5) + 3.5:.1f}" class="tier" '
                         f'style="font-size:9.5px;fill:#3d5266">{nm}</text>')
        sky_parts.append(r7.wx_group(st, default, body))
        alpha_by_layer = []
        # 雲海の帯: 先に形を全部作り、5 章の係数を掛けてから描く
        sea_list = []
        for sb in sc["sea_bands"]:
            D = sb["D_m"]
            near_thin = D / 1000.0 <= cl.NEAR_THIN_KM
            for k, run in enumerate(sb["runs"]):
                sc_ = c7.sea_scale(D / 1000.0)
                pats = r7._sea_pats(seed_key, sb["bi"], period, sc_)
                geom = cl.sea_band_geometry38(run, lambda alt, D=D: Y(angle_fn(alt, D)), X, px, bottom, pats, scale=sc_,
                                              near_thin=near_thin)
                sea_list.append({"bi": sb["bi"], "D": D, "k": k, "run": run, "geom": geom, "near_thin": near_thin,
                                 "wrap": r7._wrap(geom, period)})
        if opts["bands"] and len(sea_list) > 1:
            fac, n_m, n_c = band_factors(sea_list, X, px, period)
            st_stats["band_merge_cols"], st_stats["band_cap_cols"] = n_m, n_c
            for i, b in enumerate(sea_list):
                b["geom"] = apply_factor(b["geom"], fac[i], X, px, period)
        for b in sea_list:
            geom, D, run, near_thin, wrap = b["geom"], b["D"], b["run"], b["near_thin"], b["wrap"]
            if max((s[1] for s in geom["stops"]), default=0.0) <= 1e-4 and not geom["thin_upper"]:
                continue
            tt = html.escape(f"雲海 {D / 1000:g}km の区切り{'(うすい雲で表示)' if near_thin else ''} "
                             f"方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                             f"上面 約{min(c['top'] for c in run['cols']):.0f}〜{max(c['top'] for c in run['cols']):.0f}m "
                             f"雲量 最大 {w.r0(max(c['c'] for c in run['cols']))}%")
            svg_b = c7.band_svg37(geom, f"{st}s{b['bi']}_{b['k']}", wrap, tt, "cloudclip")
            if near_thin:
                svg_b = svg_b.replace('class="cloud-band cloud-sea"', 'class="cloud-band cloud-sea cloud-sea-thin"', 1)
                st_stats["sea_bands_thin"] += 1
            depth_items.setdefault((b["bi"], st), []).append(svg_b)
            alpha_by_layer.append((b["bi"], c7.band_alpha_fn(geom, wrap)))
            st_stats["sea_bands"] += 1
            st_stats["sea_cols"] += len(run["cols"])
        ubands = c7.build_bands_filtered(sc["profile"], start_pct, max_bottom, c7.upper_segments_filter(obs))
        cl.attach_neighbors_band(ubands, sc["profile"])
        for k, b in enumerate(ubands):
            pats = r7._upper_pats(seed_key, b["hpas"][0], period)
            geom = cl.upper_band_geometry38(b, lambda alt: Y(angle_fn(alt, rep_m)), X, px, pats)
            wrap = r7._wrap(geom, period)
            tt = html.escape(f"雲の帯 {'・'.join(str(h) for h in b['hpas'])}hPa 方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                             f"雲量 最大 {w.r0(max(c['c'] for c in b['cols']))}%")
            depth_items.setdefault((rep_bi, st), []).append(c7.band_svg37(geom, f"{st}u{k}", wrap, tt, "cloudclip"))
            alpha_by_layer.append((rep_bi, c7.band_alpha_fn(geom, wrap)))
            st_stats["upper_bands"] += 1
        fig_mts = {mm["key"]: mm for mm in r.figure_mountains(parts)}
        specs = []
        for x in sc["rows"]:
            if not x.get("levels") or x.get("elev_m") is None:
                continue
            lv = [(alt, c, hpa) for alt, c, hpa, _ in x["levels"]]
            fm = fig_mts.get(x["key"])
            d_m = x["dist_km"] * 1000.0
            behind_band = rep_bi >= 0 and d_m > dw.DEFAULT_BANDS[rep_bi]
            cover = (list(x["upper_cover"]) if behind_band else []) + list(x["sea_cover"])
            groups = c6.clump_levels(lv, x["elev_m"], start_pct, cover or None, core.LEVEL_STACK_HPA)
            xx = X(fm["fig_az"] if fm else x["az"])
            if not groups:
                th = c6.thin_at_summit(lv, x["elev_m"], start_pct, core.LEVEL_STACK_HPA)
                if th is not None and not behind_band and not c6.covered(cover, x["elev_m"]):
                    wpx = c6.width_deg(th["c"], x["dist_km"]) * px
                    yc = Y(angle_fn(x["elev_m"], d_m))
                    tt = html.escape(f"{x['label']} の山頂: うすい雲(雲があるか、予報の高さの刻みでは分からない範囲)")
                    specs.append({"thin": True, "bi": r6.depth_index(d_m), "x": xx, "y": yc, "c": th["c"], "w": wpx,
                                  "h": wpx * c6.CLUMP_MAX_ASPECT, "seed": c6.seed_of("thin", seed_key, x["key"]),
                                  "key": x["key"], "tt": tt})
                continue
            wpx = c6.width_deg(groups[0]["c"], x["dist_km"]) * px
            ab, hpx, gp = c6.clump_box(groups, angle_fn, d_m, wpx, px * v_ex)
            if ab > amax or Y(ab) - hpx > bottom:
                continue
            a_sum = angle_fn(x["elev_m"], d_m)
            yc = Y(a_sum) if gp["bottom"] < x["elev_m"] else Y(ab) - hpx / 2.0
            tt = html.escape(f"{x['label']} にかかる雲 {'・'.join(str(h) for h in gp['hpas'])}hPa "
                             f"約{gp['bottom']:.0f}〜{gp['top']:.0f}m 雲量 {w.r0(gp['c'])}%")
            specs.append({"thin": False, "bi": r6.depth_index(d_m), "x": xx, "y": yc, "c": gp["c"], "w": wpx, "h": hpx,
                          "seed": c6.seed_of("clump", seed_key, x["key"]), "key": x["key"], "tt": tt})
        shape_objs = []
        n_c = 0
        if opts["clumps"]:
            for thin in (False, True):
                by_bi = {}
                for q in specs:
                    if q["thin"] == thin:
                        by_bi.setdefault(q["bi"], []).append(q)
                for bi, lst in by_bi.items():
                    for grp in group_neighbors(lst, px):
                        if len(grp) == 1:
                            q = grp[0]
                            s_, info = clump_svg39(q["x"], q["y"], q["c"], q["w"], q["h"], q["seed"], q["tt"], f"{st}c{n_c}",
                                                   thin=thin)
                        else:
                            s_, info = merged_clump_svg(grp, f"{st}c{n_c}", thin=thin)
                            st_stats["clumps_merged_groups"] += 1
                            st_stats["clumps_in_merged"] += len(grp)
                        depth_items.setdefault((bi, st), []).append(s_)
                        shape_objs.append(dict(info, x=sum(q["x"] for q in grp) / len(grp), bi=(bi, thin)))
                        n_c += 1
        else:
            for q in specs:
                s_ = c7.clump_svg37(q["x"], q["y"], q["c"], q["w"], q["h"], q["seed"], q["tt"], f"{st}{'t' if q['thin'] else 'c'}{n_c}",
                                    thin=q["thin"])
                depth_items.setdefault((q["bi"], st), []).append(s_)
                shape = c6.clump_shape(q["seed"], q["w"], q["h"])
                shape_objs.append({"x": q["x"], "w": max(cx + r_ for cx, cy, r_ in shape) - min(cx - r_ for cx, cy, r_ in shape),
                                   "h": max(cy + r_ for cx, cy, r_ in shape) - min(cy - r_ for cx, cy, r_ in shape),
                                   "n": len(shape), "bi": (q["bi"], q["thin"])})
                n_c += 1
        st_stats["clumps"] = sum(1 for q in specs if not q["thin"])
        st_stats["thin_clumps"] = sum(1 for q in specs if q["thin"])
        st_stats["clump_objects"] = len(shape_objs)
        st_stats["same_shape_runs"] = same_shape_runs(shape_objs, px)
        rl = []
        for pts, L in ridges:
            P = [tuple(map(float, q.split(","))) for q in pts.split()]
            fns = [fn for bi, fn in alpha_by_layer if bi < L]
            vis = c7.visible_ridge_runs(P, fns)
            st_stats["ridge_pts"] += len(P)
            st_stats["ridge_hidden_pts"] += len(P) - sum(len(v) for v in vis)
            rl += [f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in v)}" class="ridge R{L}"/>' for v in vis]
        ridge_parts.append(r7.wx_group(st, default, "".join(rl)))
        rb = rows_by[st]
        txt, n_f = [], 0
        for n in names:
            row = rb.get(n["row_id"])
            op = 1.0 if row is None else row["name_opacity"]
            n_f += op < 1.0
            txt.append(r7._name_text(n, n["var"][st], op))
        name_parts.append(r7.wx_group(st, default, "".join(txt), " wxn"))
        st_stats["names_faded"] = n_f
        banners[st] = (sc.get("viewer_state") or {}).get("text") or ""
        stats[st] = st_stats
    svg = svg.replace("</defs>", clip + "</defs>" + "".join(sky_parts), 1)
    items = []
    for (bi, st), lst in depth_items.items():
        items.append((bi, all_states.index(st), r7.wx_group(st, default, "".join(lst))))
    items.sort(key=lambda t: t[1])
    svg = r6.insert_by_depth(svg, [(bi, s) for bi, _, s in items])
    svg = svg.replace(RIDGE_TOKEN, "".join(ridge_parts), 1) if RIDGE_TOKEN in svg else svg
    ci = svg.rfind('<text x="12" y="')
    svg = svg[:ci] + "".join(name_parts) + svg[ci:]
    stats["_question_marks"] = len(re.findall(r"<text[^>]*>[^<]*[?？]", svg))
    stats["_names"] = len(names)
    return svg, ch, stats, banners
