"""展望図の実証 段階3.6 4 章: 縁のない、もこもこの雲(docs/panorama-stage3.6-instructions.md)。純粋な関数だけ。

利用者の決定(2026-11-19): 雲に線を使わない。縁のない形のもこもこの雲。雲海や層の雲は、ひと続きの半透明の帯
(長方形ではなく、もこもこの形)。高さが分からない範囲に「?」を出さない。大きさと濃さは雲量に比例、位置は予報の高さ、
重なった所は白が濃くなる、山頂の印は雲の上。

決まり(係数はどれも「仮」。採用は利用者):
- 層の雲(4.2): 方角の格子(10° ごと・20/50/100km)の予報から、気圧面ごと・方位ごとの雲量(3 つの距離の平均。
  その点の地面より低い面は入れない)と高さ(同じ点の平均)を作る。雲量が描き始め以上の面を「雲」とする。
  方位ごとに、上下に続く雲の面を 1 つの縦の区間にまとめ、隣の方位で面の範囲が重なる区間どうしを 1 対 1 でつなぐ
  (雲なしの面をはさむ区間はまとめない)。つながったもの 1 つ = 帯 1 本(1 つのグループ)。帯の縦の位置は、高さを代表の距離 REP_DIST_KM から見た見上げ角。
- 帯の形: 上の縁は大きめの弧、下の縁は小さく浅い弧を連ねた線。両端は TAPER_DEG でつぼめて丸く終わる。
  厚み = 区間の下の面〜上の面 + 雲量に比例した余白(PAD_MIN_PX + PAD_SPAN_PX × c/100)。
  濃さは方位ごとの雲量(区間のいちばん大きい値)の不透明度 0.15 + 0.80 × c/100 を、横方向のグラデーションの止まりに置く。
- うすい雲(4.3): 区間のすぐ上の面が雲なし(描き始め未満)のとき、その面の高さまで、帯の THIN_RATIO 倍の濃さで続ける。
  上の縁は小さな弧を、ところどころ下げて(まばらに)連ねる。うすい雲の面は帯の下の縁から上まで 1 枚で描き、帯の濃さは
  重ねたときに帯の値になるように (a − a_thin)/(1 − a_thin) にする(境目に線が出ないように)。
- 山ごとのかたまり(4.4): その山の位置の予報で、山頂 − CLUMP_BELOW_SUMMIT_M より上の雲の面だけ。帯・うすい雲が
  その方位でその高さを包んでいれば描かない。上下に続く面は 1 つのかたまりにまとめる。白い丸を重ねた形を 1 つの
  グループにまとめ、グループに不透明度を付ける(丸 1 つずつの輪郭は見えない)。
- どの雲にも線(stroke)・影・ぼかしを使わない。形は位置や山の id から決まる乱数の種で 1 つずつ変える。
"""
from __future__ import annotations

import hashlib
import math
import random

START_PCT = 10.0
START_CHOICES = (5.0, 10.0, 20.0)
OPACITY_MIN = 0.15
OPACITY_SPAN = 0.80
REP_DIST_KM = 50.0            # 帯の代表の距離(指示書 4.2)
THIN_RATIO = 0.35             # うすい雲の濃さ = 帯の × これ(仮)
CLUMP_BELOW_SUMMIT_M = 300.0  # 山ごとのかたまりは、山頂 − これ より上の雲だけ(仮)
PAD_MIN_PX = 2.0              # 帯の上下の余白(雲量 0% のとき。仮)
PAD_SPAN_PX = 8.0             # 雲量 100% で足す余白(仮)
TAPER_DEG = 5.0               # 帯の端をつぼめる幅(格子の半分)
UP_ARC_PX = (14.0, 52.0)      # 上の縁の弧の幅(雲量 100% のとき。雲量が少ないと小さく)
UP_ARC_H = (0.25, 0.50)       # 上の縁の弧の高さ / 幅
LO_ARC_PX = (10.0, 30.0)      # 下の縁の弧の幅
LO_ARC_H = (0.10, 0.22)       # 下の縁の弧の高さ / 幅(浅く)
THIN_ARC_PX = (6.0, 28.0)     # うすい雲の上の縁の弧の幅(小さく)
THIN_DIP = 0.6                # うすい雲の上の縁を、ところどころ厚みの最大この割合まで下げる(まばらに)
ARC_SAMPLES = 6
CLUMP_MAX_ASPECT = 0.7       # かたまりの高さは幅のこの倍まで(仮。高い面まで続く雲でも、山頂のまわりの 1 つにする)
CELL_KM = 5.0                 # かたまりの幅(段階3.5 と同じ式)
MAX_DEG_CAP = 4.0
MAX_DEG_FLOOR = 1.2
MIN_RATIO = 0.35
MIN_DEG_FLOOR = 0.6
CLOUD_FILL = "#ffffff"


def opacity(c_pct) -> float:
    c = max(0.0, min(100.0, float(c_pct)))
    return OPACITY_MIN + OPACITY_SPAN * c / 100.0


def is_cloud(c, start_pct=START_PCT) -> bool:
    return c is not None and float(c) >= start_pct


def seed_of(*parts) -> int:
    s = "|".join(str(p) for p in parts)
    return int(hashlib.sha256(s.encode("utf-8")).hexdigest()[:12], 16)


def size_bounds_deg(dist_km: float) -> tuple:
    d = max(0.5, float(dist_km))
    mx = math.degrees(math.atan(CELL_KM / d))
    mx = max(MAX_DEG_FLOOR, min(MAX_DEG_CAP, mx))
    mn = max(MIN_DEG_FLOOR, mx * MIN_RATIO)
    return mn, max(mn, mx)


def width_deg(c_pct: float, dist_km: float) -> float:
    mn, mx = size_bounds_deg(dist_km)
    c = max(0.0, min(100.0, float(c_pct)))
    return mn + (mx - mn) * c / 100.0


# ---------------------------------------------------------------------------
# 層の雲: 方位ごとの雲量 → 縦の区間 → 帯
# ---------------------------------------------------------------------------
def level_profile(points: dict, hpas) -> dict:
    """points: {方位: [(levels, 地面の高さ m or None), ...]}(levels は stage35_sky.levels_at の返り値)。
    返り値: {"azs", "hpas"(低い面から), "c": [[雲量 or None]*方位]*面, "alt": 同じ形の高さ}。
    雲量・高さは、その方位の点(距離ごと)の平均。点の地面より低い面は入れない。"""
    hp = sorted(hpas, reverse=True)
    azs = sorted(points)
    C = [[None] * len(azs) for _ in hp]
    A = [[None] * len(azs) for _ in hp]
    for j, a in enumerate(azs):
        for k, h in enumerate(hp):
            cs, al = [], []
            for levels, ground in points[a]:
                for alt, c, hpa, *_ in levels or []:
                    if hpa != h or c is None:
                        continue
                    if ground is not None and alt < float(ground):
                        continue
                    cs.append(float(c))
                    al.append(float(alt))
            if cs:
                C[k][j] = sum(cs) / len(cs)
                A[k][j] = sum(al) / len(al)
    return {"azs": azs, "hpas": hp, "c": C, "alt": A}


def segments_at(profile: dict, j: int, start_pct=START_PCT) -> list:
    """方位 j の、上下に続く雲の面の区間。返り値: [{"lo","hi"(面の番号), "bottom","top"(m), "c"(区間の最大),
    "thin_top"(すぐ上の面が雲なしならその高さ。無ければ None)}]。"""
    C, A = profile["c"], profile["alt"]
    n = len(C)
    out, k = [], 0
    while k < n:
        if not is_cloud(C[k][j], start_pct) or A[k][j] is None:
            k += 1
            continue
        lo = k
        while k + 1 < n and is_cloud(C[k + 1][j], start_pct) and A[k + 1][j] is not None:
            k += 1
        hi = k
        up = hi + 1
        thin = A[up][j] if up < n and C[up][j] is not None and A[up][j] is not None else None
        out.append({"lo": lo, "hi": hi, "bottom": A[lo][j], "top": A[hi][j],
                    "c": max(C[q][j] for q in range(lo, hi + 1)), "thin_top": thin})
        k += 1
    return out


def build_bands(profile: dict, start_pct=START_PCT, max_bottom_m=None, az_step=10.0) -> list:
    """帯の一覧。隣の方位で面の範囲が重なる区間を 1 対 1 でつなぐ(重なりの大きい組から。全周の格子なら 350° と 0° も)。
    1 本の帯は、1 つの方位に区間を 1 つしか持たない(雲なしの面をはさむ 2 つの区間を 1 つにまとめない)。
    max_bottom_m: 区間の下の面がこれより高いもの(図の枠の上にはみ出す雲)は入れない。
    返り値: [{"full": 全周か, "cols": [{"az"(つながる向きにほどいた方位), "j", "lo","hi","bottom","top","c","thin_top"}],
    "hpas": [その帯に入る面]}](方位の順)。"""
    azs = profile["azs"]
    n = len(azs)
    circular = n > 1 and abs(n * az_step - 360.0) < 1e-6
    segs = {j: [s for s in segments_at(profile, j, start_pct) if max_bottom_m is None or s["bottom"] <= max_bottom_m]
            for j in range(n)}
    nxt, prv = {}, {}
    for j in range(n):
        if not circular and j + 1 >= n:
            continue
        j2 = (j + 1) % n
        if j2 == j:
            continue
        pairs = []
        for i, s in enumerate(segs[j]):
            for i2, t in enumerate(segs[j2]):
                ov = min(s["hi"], t["hi"]) - max(s["lo"], t["lo"])
                if ov >= 0:
                    pairs.append((-ov, abs(s["lo"] - t["lo"]), i, i2))
        for _, _, i, i2 in sorted(pairs):
            if (j, i) not in nxt and (j2, i2) not in prv:
                nxt[(j, i)] = (j2, i2)
                prv[(j2, i2)] = (j, i)
    used, bands = set(), []

    def chain(start):
        keys, k = [], start
        cols_seen = set()
        while k is not None and k not in used and k[0] not in cols_seen:
            keys.append(k)
            used.add(k)
            cols_seen.add(k[0])
            k = nxt.get(k)
        return keys, k == start
    starts = [(j, i) for j in range(n) for i in range(len(segs[j])) if (j, i) not in prv]
    rest = [(j, i) for j in range(n) for i in range(len(segs[j]))]
    for st in starts + rest:
        if st in used:
            continue
        keys, closed = chain(st)
        full = circular and closed and len(keys) == n
        a0 = azs[keys[0][0]]
        out_cols = [dict(segs[j][i], j=j, az=a0 + az_step * k) for k, (j, i) in enumerate(keys)]
        hp = sorted({profile["hpas"][q] for c in out_cols for q in range(c["lo"], c["hi"] + 1)}, reverse=True)
        bands.append({"full": full, "cols": out_cols, "hpas": hp})
    bands.sort(key=lambda b: (b["cols"][0]["az"], b["cols"][0]["bottom"]))
    return bands


def cover_by_az(bands: list, n_az: int, az_step=10.0) -> dict:
    """方位の番号 → [(下の面の高さ, 上の面の高さ, うすい雲を含めた上の高さ)](帯がその方位で包む高さの範囲)。"""
    out = {j: [] for j in range(n_az)}
    for b in bands:
        for c in b["cols"]:
            out[c["j"]].append((c["bottom"], c["top"], c["thin_top"] if c["thin_top"] is not None else c["top"]))
    return out


def covered(cover: list, alt_m: float) -> bool:
    """帯かうすい雲が、その高さを包んでいるか。"""
    return any(b <= alt_m <= t for b, _, t in cover)


def hidden_by_band(cover: list, summit_m: float, viewer_m: float) -> bool:
    """山頂が帯に隠れるか: 山頂が帯の中(下の面〜上の面)にある、または視点が帯の上面より上で山頂が上面より低い。
    うすい雲(高さが分からない範囲)は数えない。"""
    for b, t, _ in cover:
        if summit_m < t and (summit_m >= b or viewer_m > t):
            return True
    return False


# ---------------------------------------------------------------------------
# 帯の形
# ---------------------------------------------------------------------------
def _interp_cols(cols, full, a, key, step=10.0):
    m = len(cols)
    p = (a - cols[0]["az"]) / step
    if full:
        i0 = int(math.floor(p))
        t = p - i0
        v0, v1 = cols[i0 % m][key], cols[(i0 + 1) % m][key]
    else:
        p = max(0.0, min(m - 1.0, p))
        i0 = int(math.floor(p))
        i1 = min(m - 1, i0 + 1)
        t = p - i0
        v0, v1 = cols[i0][key], cols[i1][key]
    return v0 * (1 - t) + v1 * t


def band_extent(band, step=10.0):
    cols = band["cols"]
    if band["full"]:
        return cols[0]["az"] - step / 2.0, cols[0]["az"] - step / 2.0 + 360.0 + 1e-9
    return cols[0]["az"] - step / 2.0, cols[-1]["az"] + step / 2.0


def taper(a, a0, a1, full, width=TAPER_DEG) -> float:
    if full:
        return 1.0
    u = max(0.0, min(1.0, min(a - a0, a1 - a) / width))
    return math.sqrt(max(0.0, 1.0 - (1.0 - u) ** 2))


def band_geometry(band, y_of_alt, x_of_az, px_per_deg, seed, step=10.0) -> dict:
    """帯 1 本の形。返り値: {"body": [(x,y)...](閉じた輪郭), "thin": [(x,y)...] or None, "x0","x1",
    "stops": [(offset, 帯の不透明度, うすい雲の不透明度)]}。y_of_alt(高さ) → 画素の y(代表の距離での見上げ角)。"""
    rnd = random.Random(seed)
    cols = band["cols"]
    full = band["full"]
    a0, a1 = band_extent(band, step)
    for c in cols:
        c["_thin_add"] = (c["thin_top"] - c["top"]) if c["thin_top"] is not None else 0.0
        c["_has_thin"] = 1.0 if c["thin_top"] is not None else 0.0

    def g(a, key):
        return _interp_cols(cols, full, a, key, step)

    def edges(a):
        cc = g(a, "c")
        pad = PAD_MIN_PX + PAD_SPAN_PX * cc / 100.0
        yt = y_of_alt(g(a, "top")) - pad
        yb = y_of_alt(g(a, "bottom")) + pad * 0.6
        ythin = y_of_alt(g(a, "top") + g(a, "_thin_add")) if g(a, "_has_thin") > 0 else yt
        tf = taper(a, a0, a1, full)
        mid = (yt + yb) / 2.0
        return (mid - (mid - yt) * tf, mid + (yb - mid) * tf, min(mid - (mid - ythin) * tf, mid - (mid - yt) * tf),
                tf, cc)

    def a_of_x(x):
        return a0 + (x - x_of_az(a0)) / px_per_deg
    x_start, x_end = x_of_az(a0), x_of_az(a1)

    def arc_line(lo_w, hi_w, h_rng, sign, which, reverse=False, dip=False):
        pts = []
        x = x_start
        while x < x_end - 1e-6:
            a = a_of_x(x)
            up, lo, th, tf, cc = edges(a)
            scale = (0.45 + 0.55 * cc / 100.0) * (0.5 + 0.5 * tf)
            wa = min(max(rnd.uniform(lo_w, hi_w) * scale, 3.0), x_end - x)
            if x_end - (x + wa) < lo_w * 0.4:
                wa = x_end - x
            hk = rnd.uniform(*h_rng) * (rnd.uniform(0.5, 1.0) if which == "th" else 1.0)
            drop = rnd.random() * THIN_DIP if (dip and rnd.random() < 0.45) else 0.0
            for s in range(ARC_SAMPLES + 1):
                if pts and s == 0:
                    continue
                t = s / ARC_SAMPLES
                xx = x + wa * t
                up_, lo_, th_, tf_, _ = edges(a_of_x(xx))
                base = {"up": up_, "lo": lo_, "th": th_}[which]
                h = wa * hk * tf_
                if which == "up":
                    h = min(h, (lo_ - up_) * 1.2 + 6.0)
                if which == "th":
                    base = base + (up_ - base) * drop
                    h = min(h, max(0.0, up_ - base) * 0.8 + 1.5)
                y = base + sign * h * math.sin(math.pi * t)
                if which == "th":
                    y = min(y, up_)
                pts.append((round(xx, 1), round(y, 1)))
            x += wa
        return pts[::-1] if reverse else pts
    upper = arc_line(*UP_ARC_PX, UP_ARC_H, -1.0, "up")
    lower = arc_line(*LO_ARC_PX, LO_ARC_H, +1.0, "lo", reverse=True)
    has_thin = any(c["thin_top"] is not None for c in cols)
    thin = (arc_line(*THIN_ARC_PX, UP_ARC_H, -1.0, "th", dip=True) + lower) if has_thin else None
    stops = []
    span = (a1 - a0) or 1.0
    seq = list(cols) + ([cols[0]] if full else [])
    for k, c in enumerate(seq):
        az = cols[0]["az"] + step * k if full else c["az"]
        ab = opacity(c["c"])
        at = THIN_RATIO * ab if c["thin_top"] is not None else 0.0
        stops.append((round((az - a0) / span, 4), round((ab - at) / (1.0 - at), 3), round(at, 3)))
    return {"body": upper + lower, "thin": thin, "x0": x_start, "x1": x_end, "stops": stops, "a0": a0, "a1": a1}


def path_d(pts) -> str:
    if not pts:
        return ""
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z"


def band_svg(geom, bid, wrap_px=None, title="", clip_id=None) -> str:
    """帯 1 本 = 1 つのグループ。中に、うすい雲の面(あれば)と帯の面。どちらも白、線なし、横方向のグラデーション。
    wrap_px: 図の端(0°/360°)をまたぐとき、その幅だけずらした写しを <use> で足す。"""
    def grad(gid, idx):
        st = "".join(f'<stop offset="{o:.4f}" stop-color="{CLOUD_FILL}" stop-opacity="{v[idx]:.3f}"/>'
                     for o, *v in [(s[0], s[1], s[2]) for s in geom["stops"]])
        return (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{geom["x0"]:.1f}" y1="0" '
                f'x2="{geom["x1"]:.1f}" y2="0">{st}</linearGradient>')
    t = f"<title>{title}</title>" if title else ""
    defs = grad(f"bg{bid}", 0) + (grad(f"tg{bid}", 1) if geom["thin"] else "")
    body = ""
    if geom["thin"]:
        body += f'<path id="bt{bid}" class="cloud-thin" d="{path_d(geom["thin"])}" fill="url(#tg{bid})"/>'
    body += f'<path id="bb{bid}" class="cloud-band-body" d="{path_d(geom["body"])}" fill="url(#bg{bid})"/>'
    uses = ""
    for dx in wrap_px or []:
        if geom["thin"]:
            uses += f'<use href="#bt{bid}" transform="translate({dx:.1f},0)"/>'
        uses += f'<use href="#bb{bid}" transform="translate({dx:.1f},0)"/>'
    cp = f' clip-path="url(#{clip_id})"' if clip_id else ""
    return f'<g class="cloud-band"{cp}>{t}<defs>{defs}</defs>{body}{uses}</g>'


# ---------------------------------------------------------------------------
# 山ごとのかたまり
# ---------------------------------------------------------------------------
def clump_levels(levels: list, summit_m: float, start_pct=START_PCT, cover=None, all_hpas=None) -> list:
    """levels: [(高さ m, 雲量 %, hPa)]。山頂 − CLUMP_BELOW_SUMMIT_M より上の雲の面で、帯に包まれていないもの。
    上下に続く面(all_hpas の並びで隣どうし)は 1 つにまとめる。返り値: [{"bottom","top","c","hpas"}]。"""
    order = sorted(all_hpas or [h for _, _, h in levels], reverse=True)
    pos = {h: i for i, h in enumerate(order)}
    ok = []
    for alt, c, hpa in sorted(levels, key=lambda x: x[0]):
        if not is_cloud(c, start_pct) or alt < summit_m - CLUMP_BELOW_SUMMIT_M:
            continue
        if cover and covered(cover, alt):
            continue
        ok.append((alt, float(c), hpa))
    groups = []
    for alt, c, hpa in ok:
        if groups and pos.get(hpa, -9) - pos.get(groups[-1]["hpas"][-1], -99) == 1:
            gp = groups[-1]
            gp["top"], gp["c"] = alt, max(gp["c"], c)
            gp["hpas"].append(hpa)
        else:
            groups.append({"bottom": alt, "top": alt, "c": c, "hpas": [hpa]})
    return groups


def thin_at_summit(levels: list, summit_m: float, start_pct=START_PCT, all_hpas=None):
    """山頂が「高さが分からない範囲」(すぐ下の面が雲・すぐ上の面が雲なし。面は all_hpas の並びで隣どうし)にあるか。
    levels: [(高さ, 雲量, hPa)]。返り値: {"bottom","top","c"(下の面の雲量)} or None。"""
    order = sorted(all_hpas or [h for _, _, h in levels], reverse=True)
    pos = {h: i for i, h in enumerate(order)}
    lv = sorted((float(a), c, h) for a, c, h in levels if c is not None)
    for (a0, c0, h0), (a1, c1, h1) in zip(lv, lv[1:]):
        if pos.get(h1, -9) - pos.get(h0, -99) != 1:
            continue
        if is_cloud(c0, start_pct) and not is_cloud(c1, start_pct) and a0 < summit_m <= a1:
            return {"bottom": a0, "top": a1, "c": float(c0)}
    return None


def clump_box(groups: list, angle_fn, dist_m: float, width_px: float, px_v: float):
    """山 1 つにかたまりは 1 つ: いちばん低いまとまり(山頂に近い雲)だけを使う。下の端はその雲の下の面の見上げ角、
    高さは面の範囲の画素(+ 幅 × 0.42)を、幅 × CLUMP_MAX_ASPECT までに抑える。返り値: (下の端の見上げ角, 高さ px, まとまり) or None。"""
    if not groups:
        return None
    gp = groups[0]
    ab, at = angle_fn(gp["bottom"], dist_m), angle_fn(gp["top"], dist_m)
    h = min((at - ab) * px_v + width_px * 0.42, width_px * CLUMP_MAX_ASPECT)
    return ab, h, gp


def clump_shape(seed: int, width_px: float, height_px: float) -> list:
    """かたまり 1 つの形: 白い丸の並び(中心 0,0 の相対座標)。下の段に 2〜4 個、上に 2〜5 個を、乱数でずらして置く。"""
    rnd = random.Random(seed)
    w, h = float(width_px), max(float(height_px), float(width_px) * 0.3)
    out = []
    nb = rnd.randint(2, 4)
    for i in range(nb):
        t = (i + 0.5) / nb
        r = h * rnd.uniform(0.22, 0.34)
        cx = (t - 0.5) * (w - 2 * r) + rnd.uniform(-0.06, 0.06) * w
        out.append((cx, h / 2 - r, r))
    nt = rnd.randint(2, 5)
    for _ in range(nt):
        r = h * rnd.uniform(0.25, 0.45)
        cx = rnd.uniform(-0.32, 0.32) * w
        cy = rnd.uniform(-0.15, 0.2) * h
        out.append((cx, cy, r))
    return [(round(x, 2), round(y, 2), round(r, 2)) for x, y, r in out]


def clump_svg(x, y, c_pct, width_px, height_px, seed, title="") -> str:
    """かたまり 1 つ = 1 つのグループ(不透明度はグループにだけ。線なし)。(x, y) は中心。"""
    t = f"<title>{title}</title>" if title else ""
    body = "".join(f'<circle cx="{x + cx:.1f}" cy="{y + cy:.1f}" r="{r:.1f}"/>'
                   for cx, cy, r in clump_shape(seed, width_px, height_px))
    return f'<g class="cloud-clump" opacity="{opacity(c_pct):.3f}" fill="{CLOUD_FILL}">{t}{body}</g>'


def thin_clump_svg(x, y, c_pct, width_px, height_px, seed, title="") -> str:
    """帯より手前の山の山頂が、高さの分からない範囲にあるとき: 山頂を包むうすいかたまり(帯のうすい雲と同じ THIN_RATIO)。"""
    t = f"<title>{title}</title>" if title else ""
    body = "".join(f'<circle cx="{x + cx:.1f}" cy="{y + cy:.1f}" r="{r:.1f}"/>'
                   for cx, cy, r in clump_shape(seed, width_px, height_px))
    return (f'<g class="cloud-clump cloud-thin-clump" opacity="{THIN_RATIO * opacity(c_pct):.3f}" fill="{CLOUD_FILL}">'
            f"{t}{body}</g>")
