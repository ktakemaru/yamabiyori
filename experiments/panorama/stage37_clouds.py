"""展望図の実証 段階3.7 3 章: 雲の直し(docs/panorama-stage3.7-instructions.md)。純粋な関数だけ。

段階3.6 の雲の見た目(縁なし・もこもこ・半透明・重なると濃くなる)は変えない。変えるのは次の 5 点(値はどれも仮):

- 3.1 雲海を山並みの層の間に: 視点より低い雲(上下に続く雲の面の区間で、上の面が視点より低いもの)を、図の層の
  区切り(stage2_draw.DEFAULT_BANDS の 3/10/20/35/60/100/150km)ごとに 1 本ずつ入れる。区切りの距離 D の帯は、
  「D より遠い層」の手前・「D より近い層」の奥に入る。帯の上の縁 = 雲の上面の高さを D で見た見上げ角。
  下の縁は図の下端(平ら。手前の山並みに隠れる)。雲量と高さは、方位ごとに D をはさむ格子の距離(視点 0・20・50・100km)
  の値を距離で線形に補間する(100km より遠い区切りは 100km の値)。区切りで雲の無い方位には描かない。
  上下に続く区間が視点の高さをまたぐもの(視点が雲の中)は、段階3.6 の帯(50km 先に置く記号)のまま。
- 3.2 影: 雲の下のほうに、うすい影の色(SHADOW_FILL)の平らな面。面の上の縁はゆるいもこもこ。線・ぼかしなし。
- 3.3 雲の奥の稜線の線: 手前の帯が不透明度 RIDGE_HIDE_ALPHA 以上で重なる区間は描かない。
- 3.4 名前のうすさ: 不透明度 = 1 − NAME_FADE_SPAN × 隠す雲の量/100。隠す雲の量 = その山より手前の雲海の帯で、
  上の縁が山頂より上にあるものの雲量と、山頂の高さの雲量の大きいほう。
- 3.5 空の「分からない範囲」: 視点のすぐ下の面が雲・すぐ上の面が雲なしのとき、その点の空の値に、下の面の雲量 ×
  SKY_UNKNOWN_RATIO を足す(100 まで)。

形の決め方(4.2): 縁の弧の並びは、図の方位(0〜360°)に固定した列を、視点・帯の種類・区切り(または面)から決まる
乱数の種で 1 回だけ作る(時刻を種に入れない)。時刻で変わるのは、弧の高さ(雲量)・帯の上下の位置・左右の範囲・濃さだけ。
"""
from __future__ import annotations

import bisect
import math
import random

import stage36_clouds as c6

START_PCT = c6.START_PCT
SEA_BOUNDARIES_M = (3000.0, 10000.0, 20000.0, 35000.0, 60000.0, 100000.0, 150000.0)   # 図の層の区切り(DEFAULT_BANDS の最後を除く)
GRID_DISTS_KM = (20.0, 50.0, 100.0)
SHADOW_FILL = "#e2e7ee"          # 白(#fff)の明るさを約 1 割下げた、青みのある明るい灰色(仮)
SHADOW_FRAC = 0.40               # 帯・かたまりの下からこの割合が影(仮)
SEA_SHADOW_PX = 10.0             # 雲海の帯: 上の縁からこの画素より下が影(仮)
SHADOW_ARC_RATIO = 0.35          # 影の上の縁の弧の高さ = 縁の弧の × これ(ゆるいもこもこ)
RIDGE_HIDE_ALPHA = 0.5           # 3.3(仮)
NAME_FADE_SPAN = 0.6             # 3.4(仮)
SKY_UNKNOWN_RATIO = c6.THIN_RATIO   # 3.5(仮。山のうすい雲と同じ 0.35)
SEA_TAPER_DEG = c6.TAPER_DEG
UP_ARC_PX = c6.UP_ARC_PX
UP_ARC_H = c6.UP_ARC_H
LO_ARC_PX = c6.LO_ARC_PX
LO_ARC_H = c6.LO_ARC_H
THIN_ARC_PX = c6.THIN_ARC_PX
ARC_W_SCALE = 0.75               # 弧の幅は、段階3.6 の「雲量で 0.45〜1.0 倍」の真ん中に固定(形が時刻で飛ばないように)
ARC_SAMPLES = c6.ARC_SAMPLES
SEA_ARC_REF_KM = 35.0            # 雲海の帯の弧の大きさ・影の深さ: 区切りの距離がこれより遠いと、距離に反比例して小さく(仮)
SEA_ARC_MIN_SCALE = 0.35         # その下限(仮)


def sea_scale(d_km: float) -> float:
    """遠い区切りの雲海の帯ほど、縁の弧を小さく(遠くの雲は小さく見える。段階3.6 のかたまりの大きさと同じ考え方)。"""
    return max(SEA_ARC_MIN_SCALE, min(1.0, SEA_ARC_REF_KM / max(1e-6, float(d_km))))


# ---------------------------------------------------------------------------
# 3.5 空の「分からない範囲」
# ---------------------------------------------------------------------------
def unknown_add(levels: list, viewer_m: float, start_pct=START_PCT, ratio=SKY_UNKNOWN_RATIO) -> float:
    """levels: [(高さ, 雲量, hPa, ...)]。視点のすぐ下の面が雲・すぐ上の面が雲なしなら 下の面の雲量 × ratio。なければ 0。"""
    lv = sorted((float(a), None if c is None else float(c)) for a, c, *_ in levels or [])
    lower = [x for x in lv if x[0] <= viewer_m]
    upper = [x for x in lv if x[0] > viewer_m]
    if not lower or not upper:
        return 0.0
    lo, up = lower[-1], upper[0]
    if c6.is_cloud(lo[1], start_pct) and up[1] is not None and not c6.is_cloud(up[1], start_pct):
        return lo[1] * ratio
    return 0.0


def sky_with_unknown(base, levels, viewer_m, start_pct=START_PCT):
    """空の値(段階3.6 の sky_value_above)に、分からない範囲の分を足す(100 まで)。base が None なら None のまま。"""
    if base is None:
        return None
    return min(100.0, float(base) + unknown_add(levels, viewer_m, start_pct))


# ---------------------------------------------------------------------------
# 3.1 距離ごとの雲の面と、区切りの距離での値
# ---------------------------------------------------------------------------
def interp_profile(profiles: dict, d_km: float) -> dict:
    """profiles: {距離 km(0 = 視点): level_profile の形}(方位・面の並びは同じ)。d_km をはさむ 2 つの距離の値を線形に補間。
    片方が無ければもう片方。いちばん遠い距離より遠ければその値。"""
    ds = sorted(profiles)
    if d_km >= ds[-1]:
        d0 = d1 = ds[-1]
    elif d_km <= ds[0]:
        d0 = d1 = ds[0]
    else:
        i = bisect.bisect_right(ds, d_km)
        d0, d1 = ds[i - 1], ds[i]
    t = 0.0 if d1 == d0 else (d_km - d0) / (d1 - d0)
    p0, p1 = profiles[d0], profiles[d1]
    C = [[None] * len(p0["azs"]) for _ in p0["hpas"]]
    A = [[None] * len(p0["azs"]) for _ in p0["hpas"]]
    for k in range(len(p0["hpas"])):
        for j in range(len(p0["azs"])):
            c0, c1 = p0["c"][k][j], p1["c"][k][j]
            a0, a1 = p0["alt"][k][j], p1["alt"][k][j]
            if c0 is None or a0 is None:
                c0, a0 = c1, a1
            if c1 is None or a1 is None:
                c1, a1 = c0, a0
            if c0 is None or a0 is None:
                continue
            C[k][j] = c0 * (1 - t) + c1 * t
            A[k][j] = a0 * (1 - t) + a1 * t
    return {"azs": list(p0["azs"]), "hpas": list(p0["hpas"]), "c": C, "alt": A}


def sea_column(profile: dict, j: int, viewer_m: float, start_pct=START_PCT):
    """方位 j の雲海: 上の面が視点より低い区間のうち、いちばん高いもの。無ければ None。"""
    segs = [s for s in c6.segments_at(profile, j, start_pct) if s["top"] < viewer_m]
    if not segs:
        return None
    return max(segs, key=lambda s: s["top"])


def straddles(seg: dict, viewer_m: float) -> bool:
    return seg["top"] >= viewer_m


def sea_runs(profile: dict, viewer_m: float, start_pct=START_PCT, az_step=10.0) -> list:
    """雲海の列を、方位で続く範囲ごとにまとめる(全周の格子なら 350° と 0° もつなぐ)。
    返り値: [{"full", "cols": [{"az"(ほどいた方位), "j", "top","bottom","c","thin_top"}]}]。"""
    azs = profile["azs"]
    n = len(azs)
    col = [sea_column(profile, j, viewer_m, start_pct) for j in range(n)]
    have = [c is not None for c in col]
    circular = n > 1 and abs(n * az_step - 360.0) < 1e-6
    if not any(have):
        return []
    if all(have) and circular:
        return [{"full": True, "cols": [dict(col[j], j=j, az=azs[j]) for j in range(n)]}]
    start = 0
    if circular:
        start = next(j for j in range(n) if not have[j])     # 雲の無い方位から回り始める
    runs, cur = [], None
    for k in range(n):
        j = (start + k) % n
        if have[j]:
            if cur is None:
                cur = []
                runs.append(cur)
            cur.append(j)
        else:
            cur = None
    out = []
    for r in runs:
        a0 = azs[r[0]]
        out.append({"full": False, "cols": [dict(col[j], j=j, az=a0 + az_step * k) for k, j in enumerate(r)]})
    return out


def upper_segments_filter(viewer_m):
    """段階3.6 の帯(50km 先の記号)に残す区間: 視点の高さをまたぐか、視点より上の区間。"""
    return lambda s: s["top"] >= viewer_m


def build_bands_filtered(profile: dict, start_pct, max_bottom_m, keep) -> list:
    """stage36_clouds.build_bands と同じ(1 対 1 でつなぐ)。区間を keep(seg) で選んでから。"""
    orig = c6.segments_at

    def seg_f(p, j, sp=START_PCT):
        return [s for s in orig(p, j, sp) if keep(s)]
    c6.segments_at = seg_f
    try:
        return c6.build_bands(profile, start_pct, max_bottom_m)
    finally:
        c6.segments_at = orig


# ---------------------------------------------------------------------------
# 縁の弧の列(方位に固定。時刻で変わらない)
# ---------------------------------------------------------------------------
class ArcPattern:
    """図の 0〜360°(画素で 0〜period)を、幅 w_rng の弧で埋めた列。種だけで決まる。value(x) は 0〜1 の山形 × 高さ比。"""

    def __init__(self, seed, w_rng, h_rng, period_px, scale=ARC_W_SCALE, dip_ratio=0.0):
        rnd = random.Random(seed)
        self.period = float(period_px)
        self.x0s, self.ws, self.hk, self.dip = [], [], [], []
        x = 0.0
        while x < self.period - 1e-6:
            w = max(3.0, rnd.uniform(*w_rng) * scale)
            if self.period - (x + w) < w_rng[0] * scale * 0.4:
                w = self.period - x
            self.x0s.append(x)
            self.ws.append(w)
            self.hk.append(rnd.uniform(*h_rng))
            self.dip.append(rnd.random() * c6.THIN_DIP if (dip_ratio and rnd.random() < dip_ratio) else 0.0)
            x += w

    def _find(self, x):
        u = x % self.period
        i = max(0, bisect.bisect_right(self.x0s, u) - 1)
        return i, u

    def bump(self, x):
        """弧の高さ(画素)= 弧の幅 × 高さ比 × sin(π t)。"""
        i, u = self._find(x)
        t = (u - self.x0s[i]) / self.ws[i]
        return self.ws[i] * self.hk[i] * math.sin(math.pi * max(0.0, min(1.0, t)))

    def bump_max(self, x):
        i, _ = self._find(x)
        return self.ws[i] * self.hk[i]

    def dip_at(self, x):
        i, _ = self._find(x)
        return self.dip[i]

    def samples(self, xa, xb):
        """xa〜xb の間で、弧ごとに ARC_SAMPLES 等分した x(両端を含む)。"""
        out = [xa]
        k = math.floor(xa / self.period)
        while k * self.period < xb:
            off = k * self.period
            for x0, w in zip(self.x0s, self.ws):
                for s in range(1, ARC_SAMPLES + 1):
                    x = off + x0 + w * s / ARC_SAMPLES
                    if xa + 1e-6 < x < xb - 1e-6:
                        out.append(x)
            k += 1
        out.append(xb)
        return out


def _interp(cols, full, a, key, step=10.0):
    return c6._interp_cols(cols, full, a, key, step)


# ---------------------------------------------------------------------------
# 雲海の帯の形(上の縁はもこもこ、下の縁は図の下端)
# ---------------------------------------------------------------------------
def sea_band_geometry(run, y_of_alt, x_of_az, px_per_deg, y_bottom, pats, step=10.0, scale=1.0) -> dict:
    """run: sea_runs の 1 つ。y_of_alt(高さ) → 画素の y(その区切りの距離での見上げ角)。pats: {"up","thin","shadow"} の ArcPattern。
    上の縁の弧の頂は、雲の上面の見上げ角にちょうど届く(弧は上面から下へ垂れる形。上面より高い山頂は帯より上)。
    両端(全周でないとき)は形でつぼめず、端から格子の半分(5°)で濃さを 0 まで下げる。
    返り値: {"upper","thin_upper","shadow_upper": [(x,y)], "x0","x1","stops","a0","a1"}。"""
    cols = run["cols"]
    full = run["full"]
    a0, a1 = c6.band_extent({"cols": cols, "full": full}, step)
    for c in cols:
        c["_thin_add"] = (c["thin_top"] - c["top"]) if c["thin_top"] is not None else 0.0
        c["_has_thin"] = 1.0 if c["thin_top"] is not None else 0.0
    x0, x1 = x_of_az(a0), x_of_az(a1)

    def a_of_x(x):
        return a0 + (x - x0) / px_per_deg

    def at(x):
        a = a_of_x(x)
        cc = _interp(cols, full, a, "c", step)
        tf = 1.0      # 端は形でつぼめず、濃さを 0 まで下げる(下の _stops。形でつぼめると図の下端まで縦の壁になるため)
        y_top = y_of_alt(_interp(cols, full, a, "top", step))
        has_thin = _interp(cols, full, a, "_has_thin", step) > 0
        y_thin = y_of_alt(_interp(cols, full, a, "top", step) + _interp(cols, full, a, "_thin_add", step)) if has_thin else None
        amp = 0.45 + 0.55 * cc / 100.0
        return a, cc, tf, y_top, y_thin, amp
    xs = pats["up"].samples(x0, x1)
    upper, thin_up, shadow_up = [], [], []
    any_thin = any(c["thin_top"] is not None for c in cols)
    for x in xs:
        a, cc, tf, y_top, y_thin, amp = at(x)
        hmax = pats["up"].bump_max(x) * amp
        y = y_top + hmax - pats["up"].bump(x) * amp                 # 弧の頂 = y_top
        y = y_bottom - (y_bottom - y) * tf                          # 端は下へ丸くつぼめる
        upper.append((round(x, 1), round(min(y, y_bottom), 1)))
        ys = y_top + SEA_SHADOW_PX * scale + pats["shadow"].bump_max(x) * amp * SHADOW_ARC_RATIO \
            - pats["shadow"].bump(x) * amp * SHADOW_ARC_RATIO
        ys = max(ys, y + 2.0)
        ys = y_bottom - (y_bottom - ys) * tf
        shadow_up.append((round(x, 1), round(min(ys, y_bottom), 1)))
    if any_thin:
        for x in pats["thin"].samples(x0, x1):
            a, cc, tf, y_top, y_thin, amp = at(x)
            yb_ = y_top + pats["up"].bump_max(x) * amp - pats["up"].bump(x) * amp
            if y_thin is None:
                yt = yb_
            else:
                dip = pats["thin"].dip_at(x)
                base = y_thin + (yb_ - y_thin) * dip
                h = min(pats["thin"].bump(x) * amp, max(0.0, yb_ - base) * 0.8 + 1.5)
                yt = min(base - h, yb_)
            yt = y_bottom - (y_bottom - yt) * tf
            thin_up.append((round(x, 1), round(min(yt, y_bottom), 1)))
    stops = _stops(cols, full, a0, a1, step)
    if not full:
        stops = [(0.0, 0.0, 0.0, 0.0)] + stops + [(1.0, 0.0, 0.0, 0.0)]
    return {"upper": upper, "thin_upper": thin_up or None, "shadow_upper": shadow_up, "x0": x0, "x1": x1,
            "y_bottom": y_bottom, "stops": stops, "a0": a0, "a1": a1, "kind": "sea"}


def _stops(cols, full, a0, a1, step):
    stops = []
    span = (a1 - a0) or 1.0
    seq = list(cols) + ([cols[0]] if full else [])
    for k, c in enumerate(seq):
        az = cols[0]["az"] + step * k if full else c["az"]
        ab = c6.opacity(c["c"])
        at_ = c6.THIN_RATIO * ab if c["thin_top"] is not None else 0.0
        stops.append((round((az - a0) / span, 4), round((ab - at_) / (1.0 - at_), 3), round(at_, 3), round(ab, 3)))
    return stops


# ---------------------------------------------------------------------------
# 段階3.6 の帯(視点の高さをまたぐか上の雲。50km 先の記号)の形: 弧の列を方位に固定したもの
# ---------------------------------------------------------------------------
def upper_band_geometry(band, y_of_alt, x_of_az, px_per_deg, pats, step=10.0) -> dict:
    """段階3.6 の band_geometry と同じ決まり(厚み = 面の範囲 + 雲量に比例した余白、両端はつぼめる、うすい雲)。
    違うのは、弧の幅を方位に固定した列(pats)から取ることだけ(時刻で形が飛ばないように)。"""
    cols = band["cols"]
    full = band["full"]
    a0, a1 = c6.band_extent(band, step)
    for c in cols:
        c["_thin_add"] = (c["thin_top"] - c["top"]) if c["thin_top"] is not None else 0.0
        c["_has_thin"] = 1.0 if c["thin_top"] is not None else 0.0
    x0, x1 = x_of_az(a0), x_of_az(a1)

    def a_of_x(x):
        return a0 + (x - x0) / px_per_deg

    def edges(x):
        a = a_of_x(x)
        cc = _interp(cols, full, a, "c", step)
        pad = c6.PAD_MIN_PX + c6.PAD_SPAN_PX * cc / 100.0
        yt = y_of_alt(_interp(cols, full, a, "top", step)) - pad
        yb = y_of_alt(_interp(cols, full, a, "bottom", step)) + pad * 0.6
        has_thin = _interp(cols, full, a, "_has_thin", step) > 0
        ythin = y_of_alt(_interp(cols, full, a, "top", step) + _interp(cols, full, a, "_thin_add", step)) if has_thin else yt
        tf = c6.taper(a, a0, a1, full)
        mid = (yt + yb) / 2.0
        up = mid - (mid - yt) * tf
        lo = mid + (yb - mid) * tf
        th = min(mid - (mid - ythin) * tf, up)
        amp = (0.45 + 0.55 * cc / 100.0) * (0.5 + 0.5 * tf)
        return up, lo, th, tf, amp
    upper, lower, thin, shadow = [], [], [], []
    for x in pats["up"].samples(x0, x1):
        up, lo, th, tf, amp = edges(x)
        h = min(pats["up"].bump(x) * amp * tf, (lo - up) * 1.2 + 6.0)
        upper.append((round(x, 1), round(up - h, 1)))
        ys = lo - (lo - up) * SHADOW_FRAC
        hs = pats["shadow"].bump(x) * amp * tf * SHADOW_ARC_RATIO
        shadow.append((round(x, 1), round(min(ys - hs, lo), 1)))
    for x in pats["lo"].samples(x0, x1):
        up, lo, th, tf, amp = edges(x)
        h = pats["lo"].bump(x) * amp * tf
        lower.append((round(x, 1), round(lo + h, 1)))
    has_thin = any(c["thin_top"] is not None for c in cols)
    if has_thin:
        for x in pats["thin"].samples(x0, x1):
            up, lo, th, tf, amp = edges(x)
            dip = pats["thin"].dip_at(x)
            base = th + (up - th) * dip
            h = min(pats["thin"].bump(x) * amp * tf, max(0.0, up - base) * 0.8 + 1.5)
            thin.append((round(x, 1), round(min(base - h, up), 1)))
    return {"upper": upper, "lower": lower, "thin_upper": thin or None, "shadow_upper": shadow, "x0": x0, "x1": x1,
            "stops": _stops(cols, full, a0, a1, step), "a0": a0, "a1": a1, "kind": "upper"}


# ---------------------------------------------------------------------------
# SVG(線なし。帯は 1 つのグループ: うすい雲の面 + 不透明度の面(mask)の中に白い面と影の面)
# ---------------------------------------------------------------------------
def path_d(pts) -> str:
    """閉じた輪郭(段階3.6 の path_d と同じ形)を、相対座標(l)で短く書く。点は 0.1 画素に丸めてから差を取る(ずれがたまらない)。"""
    if not pts:
        return ""
    q = [(round(x * 10), round(y * 10)) for x, y in pts]
    out = [f"M{q[0][0] / 10:.1f},{q[0][1] / 10:.1f}l"]
    prev = q[0]
    segs = []
    for x, y in q[1:]:
        dx, dy = x - prev[0], y - prev[1]
        prev = (x, y)
        if dx == 0 and dy == 0:
            continue
        segs.append(f"{_n(dx)},{_n(dy)}")
    return out[0] + " ".join(segs) + "Z"


def _n(v10):
    """0.1 単位の整数を短い文字に(-0.5 → -.5、1.0 → 1)。"""
    s = f"{v10 / 10:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return s


def _y_on(pts, x):
    """折れ線 pts(x の昇順)の x での y。"""
    xs = [p[0] for p in pts]
    i = bisect.bisect_left(xs, x)
    if i <= 0:
        return pts[0][1]
    if i >= len(xs):
        return pts[-1][1]
    (xa, ya), (xb, yb) = pts[i - 1], pts[i]
    t = 0.0 if xb == xa else (x - xa) / (xb - xa)
    return ya + (yb - ya) * t


def lower_edge(geom):
    if geom["kind"] == "sea":
        return [(geom["x1"], geom["y_bottom"]), (geom["x0"], geom["y_bottom"])]
    return geom["lower"][::-1]


def band_svg37(geom, bid, wrap_px=None, title="", clip_id=None) -> str:
    """bid は図の中で一意(時刻を入れる)。不透明度は mask(横方向のグラデーション)。中の白い面と影の面は不透明で、
    重ねても 1 つの雲の中では濃くならない。"""
    lo = lower_edge(geom)
    x0, x1 = geom["x0"], geom["x1"]
    ys = [y for _, y in geom["upper"] + lo] + [y for _, y in (geom["thin_upper"] or [])]
    y0, y1 = min(ys) - 2, max(ys) + 2

    def grad(gid, idx):
        st = "".join(f'<stop offset="{s[0]:.4f}" stop-color="#fff" stop-opacity="{s[idx]:.3f}"/>' for s in geom["stops"])
        return (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{x0:.1f}" y1="0" x2="{x1:.1f}" y2="0">'
                f'{st}</linearGradient>')
    has_thin = bool(geom["thin_upper"])
    defs = grad(f"mg{bid}", 1)
    defs += (f'<mask id="mk{bid}" maskUnits="userSpaceOnUse" x="{x0 - 1:.1f}" y="{y0:.1f}" width="{x1 - x0 + 2:.1f}" '
             f'height="{y1 - y0:.1f}"><rect x="{x0 - 1:.1f}" y="{y0:.1f}" width="{x1 - x0 + 2:.1f}" height="{y1 - y0:.1f}" '
             f'fill="url(#mg{bid})"/></mask>')
    if has_thin:
        defs += grad(f"tg{bid}", 2)
    t = f"<title>{title}</title>" if title else ""
    body = ""
    if has_thin:
        body += f'<path class="cloud-thin" d="{path_d(geom["thin_upper"] + lo)}" fill="url(#tg{bid})"/>'
    body += (f'<g mask="url(#mk{bid})"><path class="cloud-band-body" d="{path_d(geom["upper"] + lo)}" fill="{c6.CLOUD_FILL}"/>'
             f'<path class="cloud-shadow" d="{path_d(geom["shadow_upper"] + lo)}" fill="{SHADOW_FILL}"/></g>')
    inner = f'<g id="bw{bid}">{body}</g>'
    uses = "".join(f'<use href="#bw{bid}" transform="translate({dx:.1f},0)"/>' for dx in wrap_px or [])
    cp = f' clip-path="url(#{clip_id})"' if clip_id else ""
    cls = "cloud-band cloud-sea" if geom["kind"] == "sea" else "cloud-band"
    return f'<g class="{cls}"{cp}>{t}<defs>{defs}</defs>{inner}{uses}</g>'


def band_alpha_fn(geom, wrap_px=None):
    """図の点 (x, y) での、その帯の不透明度(帯の中なら帯の値、うすい雲だけの所はうすい雲の値、外は 0)。3.3 用。"""
    lo = lower_edge(geom)
    up = geom["upper"]
    th = geom["thin_upper"]
    x0, x1 = geom["x0"], geom["x1"]
    stops = geom["stops"]
    offs = [s[0] for s in stops]

    def alpha_at_off(o, idx):
        i = bisect.bisect_left(offs, o)
        if i <= 0:
            return stops[0][idx]
        if i >= len(offs):
            return stops[-1][idx]
        oa, ob = offs[i - 1], offs[i]
        t = 0.0 if ob == oa else (o - oa) / (ob - oa)
        return stops[i - 1][idx] + (stops[i][idx] - stops[i - 1][idx]) * t
    lo_sorted = sorted(lo)

    def f(x, y):
        best = 0.0
        for dx in [0.0] + list(wrap_px or []):
            xx = x - dx
            if not (x0 <= xx <= x1):
                continue
            ylo = _y_on(lo_sorted, xx)
            if y > ylo:
                continue
            o = (xx - x0) / ((x1 - x0) or 1.0)
            if y >= _y_on(up, xx):
                best = max(best, alpha_at_off(o, 3))
            elif th and y >= _y_on(th, xx):
                best = max(best, alpha_at_off(o, 2))
        return best
    return f


def visible_ridge_runs(pts, alpha_fns, limit=RIDGE_HIDE_ALPHA) -> list:
    """稜線の折れ線 pts を、手前の帯(alpha_fns)の重なった不透明度が limit 以上の点で切る。返り値: 見える区間の点の列の一覧。"""
    runs, cur = [], []
    for x, y in pts:
        keep = 1.0
        for fn in alpha_fns:
            keep *= (1.0 - fn(x, y))
        hidden = (1.0 - keep) >= limit
        if hidden:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
        else:
            cur.append((x, y))
    if len(cur) >= 2:
        runs.append(cur)
    return runs


# ---------------------------------------------------------------------------
# かたまり(段階3.6 の形に、下のほうの影)
# ---------------------------------------------------------------------------
def clump_svg37(x, y, c_pct, width_px, height_px, seed, title="", cid="", thin=False) -> str:
    """段階3.6 の clump_svg / thin_clump_svg と同じ形・不透明度。中の下のほう(SHADOW_FRAC)に影の面を、丸の形で切り抜いて重ねる
    (グループの不透明度の中なので濃くならない)。cid は図の中で一意。"""
    t = f"<title>{title}</title>" if title else ""
    shape = c6.clump_shape(seed, width_px, height_px)
    circles = "".join(f'<circle cx="{x + cx:.1f}" cy="{y + cy:.1f}" r="{r:.1f}"/>' for cx, cy, r in shape)
    ybot = max(y + cy + r for cx, cy, r in shape)
    ytop = min(y + cy - r for cx, cy, r in shape)
    xl = min(x + cx - r for cx, cy, r in shape) - 1
    xr = max(x + cx + r for cx, cy, r in shape) + 1
    ys = ybot - (ybot - ytop) * SHADOW_FRAC
    rnd = random.Random(seed ^ 0x5A5A)
    pts, xx = [], xl
    while xx < xr:
        w = max(3.0, (xr - xl) * rnd.uniform(0.22, 0.4))
        hk = rnd.uniform(*UP_ARC_H) * SHADOW_ARC_RATIO
        for s in range(ARC_SAMPLES + 1):
            if pts and s == 0:
                continue
            tt = s / ARC_SAMPLES
            pts.append((xx + w * tt, ys - w * hk * math.sin(math.pi * tt)))
        xx += w
    sh = path_d(pts + [(xr + 3, ybot + 1), (xl, ybot + 1)])
    op = c6.opacity(c_pct) * (c6.THIN_RATIO if thin else 1.0)
    cls = "cloud-clump cloud-thin-clump" if thin else "cloud-clump"
    return (f'<g class="{cls}" opacity="{op:.3f}" fill="{c6.CLOUD_FILL}">{t}<defs><clipPath id="cc{cid}">{circles}</clipPath></defs>'
            f'{circles}<path class="cloud-shadow" d="{sh}" fill="{SHADOW_FILL}" clip-path="url(#cc{cid})"/></g>')


# ---------------------------------------------------------------------------
# 3.4 名前の不透明度
# ---------------------------------------------------------------------------
def hide_amount(summit_cloud, sea_hits) -> float:
    """sea_hits: その山より手前の雲海の帯で、上の縁が山頂より上にあるものの雲量の一覧。"""
    vals = [float(v) for v in sea_hits]
    if summit_cloud is not None:
        vals.append(float(summit_cloud))
    return max(vals) if vals else 0.0


def name_opacity(amount_pct, span=NAME_FADE_SPAN) -> float:
    a = max(0.0, min(100.0, float(amount_pct)))
    return round(1.0 - span * a / 100.0, 3)
