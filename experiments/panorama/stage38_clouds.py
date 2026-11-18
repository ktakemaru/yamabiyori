"""展望図の実証 段階3.8 第1部: 雲の境目をなくす(docs/panorama-stage3.8-instructions.md 3 章)。純粋な関数だけ。

段階3.7 の雲の見た目(縁なし・もこもこ・半透明・影・方位に固定した弧の列)は変えない。変えるのは帯の「端」と「近い区切り」:

- 3.1 雲量を方位に沿ってなめらかに: 方位 10° ごとの雲量を、隣の方位の値との間で線形に補間する(帯の濃さ・厚み・
  上の縁は、この補間した値で決まる)。帯の外の隣の方位の値(帯に入らなかった方位の、同じ高さの範囲の雲量)にも
  向かって線形に下げ、補間した雲量が描き始め(START_PCT)を下回る所を帯の「終わり」とする。
  終わりは縦に切らない: 終わりを真ん中にした FADE_DEG(仮 15°)の幅で、濃さを smoothstep で 0 まで下げ、
  同じ幅で厚みも細くする(上の縁のもこもこは小さくなりながら下がる)。ぼかし(blur)は使わない。
  同じ直しを、視点の高さをまたぐ雲・視点より上の雲の帯(段階3.6 の 50km 先の記号)と、うすい雲にも当てる。
- 3.2 近い区切りの雲: 雲海の濃い帯は、区切りの距離が NEAR_THIN_KM(仮 10km)より遠いものだけ。
  NEAR_THIN_KM 以下の区切りは、うすい雲(濃さ = 帯の × c6.THIN_RATIO、影なし)で描く。手前の山並みが透けて読める。

濃さのグラデーションの止まりは、10° の格子の点(帯の中は線形なので、それで足りる)と、端の FADE_DEG の範囲だけ 1° ごと。
"""
from __future__ import annotations

import math

import stage36_clouds as c6
import stage37_clouds as c7

START_PCT = c6.START_PCT
FADE_DEG = 15.0                  # 3.1 帯の端の濃さ・厚みを下げる幅(仮)
NEAR_THIN_KM = 10.0              # 3.2 これ以下の区切りの雲海は、うすい雲で(仮)
NEAR_THIN_RATIO = c6.THIN_RATIO  # その濃さ = 帯の × これ(段階3.6 の倍率 0.35)
STEP = 10.0
SEA_END_DROP_PX = 40.0           # 雲海の帯の端で上の縁が下がる量の上限(画素。仮。指示書に無い値)


def smoothstep(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


# ---------------------------------------------------------------------------
# 帯の終わり(補間した雲量が描き始めを下回る方位)と、端の係数
# ---------------------------------------------------------------------------
def crossing_offset(c_end: float, c_nb, start_pct=START_PCT, step=STEP) -> float:
    """端の列の雲量 c_end(描き始め以上)から、隣の方位の雲量 c_nb(帯の外。None は 0)へ線形に下げたとき、
    描き始めを下回る所までの方位の差(0〜step)。"""
    nb = 0.0 if c_nb is None else max(0.0, float(c_nb))
    c_end = float(c_end)
    if nb >= start_pct:          # 隣も描き始め以上(別の帯につながる)なら、隣の列のちょうど手前まで
        return step
    if c_end <= start_pct:
        return 0.0
    return step * (c_end - start_pct) / (c_end - nb)


def run_ends(cols, full, nb_left, nb_right, start_pct=START_PCT, step=STEP):
    """帯の「終わり」の方位(ほどいた方位)。全周なら None, None。"""
    if full:
        return None, None
    a_l = cols[0]["az"] - crossing_offset(cols[0]["c"], nb_left, start_pct, step)
    a_r = cols[-1]["az"] + crossing_offset(cols[-1]["c"], nb_right, start_pct, step)
    return a_l, a_r


def edge_factor(a: float, a_l, a_r, width=FADE_DEG) -> float:
    """端の係数(0〜1)。終わり a_l・a_r を真ん中にした width の幅で、smoothstep で 0 まで。全周(None)なら 1。"""
    if a_l is None:
        return 1.0
    h = width / 2.0
    return min(smoothstep((a - (a_l - h)) / width), smoothstep(((a_r + h) - a) / width))


def extent(a_l, a_r, width=FADE_DEG):
    h = width / 2.0
    return a_l - h, a_r + h


def c_along(cols, full, a, nb_left, nb_right, step=STEP) -> float:
    """方位 a の雲量: 帯の列の間は線形、端の列の外は隣の方位の値(None は 0)へ step の間で線形、その先は隣の値。"""
    if full:
        return c6._interp_cols(cols, True, a, "c", step)
    a0, a1 = cols[0]["az"], cols[-1]["az"]
    # 隣の値が端の列より大きい(隣は別の種類の雲: 視点の高さをまたぐ帯など)ときは、上げずに端の値のまま(端の係数で下げる)
    nb_left = None if nb_left is None else min(float(nb_left), cols[0]["c"])
    nb_right = None if nb_right is None else min(float(nb_right), cols[-1]["c"])
    if a < a0:
        nb = 0.0 if nb_left is None else float(nb_left)
        t = min(1.0, (a0 - a) / step)
        return cols[0]["c"] * (1 - t) + nb * t
    if a > a1:
        nb = 0.0 if nb_right is None else float(nb_right)
        t = min(1.0, (a - a1) / step)
        return cols[-1]["c"] * (1 - t) + nb * t
    return c6._interp_cols(cols, False, a, "c", step)


def alpha_along(cols, full, a, nb_left, nb_right, a_l, a_r, width=FADE_DEG, step=STEP) -> float:
    """方位 a の帯の不透明度 = 雲量の不透明度 × 端の係数。"""
    return c6.opacity(max(0.0, c_along(cols, full, a, nb_left, nb_right, step))) * edge_factor(a, a_l, a_r, width)


def stop_azimuths(cols, full, a_l, a_r, width=FADE_DEG, step=STEP) -> list:
    """グラデーションの止まりの方位: 格子の点と、端の width の範囲の 1° ごと(と範囲の両端)。昇順・重複なし。"""
    if full:
        a0 = cols[0]["az"]
        return [a0 - step / 2.0] + [c["az"] for c in cols] + [a0 + 360.0 - step / 2.0]
    x0, x1 = extent(a_l, a_r, width)
    s = {round(x0, 3), round(x1, 3)}
    s |= {round(c["az"], 3) for c in cols if x0 <= c["az"] <= x1}
    for lo, hi in ((x0, x0 + width), (x1 - width, x1)):
        k = math.ceil(lo)
        while k <= hi:
            if x0 <= k <= x1:
                s.add(float(k))
            k += 1
    # 帯の列から端の外の隣の方位(±step)までの、雲量の折れ目
    for a in (cols[0]["az"] - step, cols[-1]["az"] + step):
        if x0 < a < x1:
            s.add(round(a, 3))
    return sorted(s)


def stops38(cols, full, nb_left, nb_right, a_l, a_r, alpha_scale=1.0, width=FADE_DEG, step=STEP) -> list:
    """段階3.7 の _stops と同じ形 [(offset, 帯の(うすい雲と重ねる前の)不透明度, うすい雲の不透明度, 帯の不透明度)]。
    alpha_scale: 3.2 の近い区切り(うすい雲で描く)のときの倍率。"""
    azs = stop_azimuths(cols, full, a_l, a_r, width, step)
    x0, x1 = azs[0], azs[-1]
    span = (x1 - x0) or 1.0
    out = []
    for a in azs:
        ab = alpha_along(cols, full, a, nb_left, nb_right, a_l, a_r, width, step) * alpha_scale
        has_thin = _nearest(cols, full, a, step).get("thin_top") is not None
        at_ = c6.THIN_RATIO * ab if has_thin else 0.0
        body = (ab - at_) / (1.0 - at_) if at_ < 1.0 else 0.0
        out.append((round((a - x0) / span, 4), round(body, 3), round(at_, 3), round(ab, 3)))
    return out


def _nearest(cols, full, a, step=STEP):
    m = len(cols)
    p = (a - cols[0]["az"]) / step
    i = int(round(p))
    return cols[i % m] if full else cols[max(0, min(m - 1, i))]


# ---------------------------------------------------------------------------
# 帯の外の隣の方位の雲量
# ---------------------------------------------------------------------------
def neighbor_sea_c(profile: dict, j: int, viewer_m: float):
    """雲海の帯の外の方位 j の「同じ高さの範囲」の雲量: 視点より低い面の雲量の最大(無ければ None)。"""
    vals = [profile["c"][k][j] for k in range(len(profile["hpas"]))
            if profile["c"][k][j] is not None and profile["alt"][k][j] is not None and profile["alt"][k][j] < viewer_m]
    return max(vals) if vals else None


def neighbor_band_c(profile: dict, j: int, lo: int, hi: int):
    """視点の高さをまたぐ・上の帯の外の方位 j の、端の列と同じ面(lo〜hi)の雲量の最大(無ければ None)。"""
    vals = [profile["c"][k][j] for k in range(lo, hi + 1) if profile["c"][k][j] is not None]
    return max(vals) if vals else None


def attach_neighbors_sea(runs: list, profile: dict, viewer_m: float, step=STEP):
    """sea_runs の各帯に nb_left・nb_right(隣の方位の雲量)を付ける。"""
    n = len(profile["azs"])
    for run in runs:
        if run["full"]:
            run["nb"] = (None, None)
            continue
        jl = (run["cols"][0]["j"] - 1) % n
        jr = (run["cols"][-1]["j"] + 1) % n
        run["nb"] = (neighbor_sea_c(profile, jl, viewer_m), neighbor_sea_c(profile, jr, viewer_m))
    return runs


def attach_neighbors_band(bands: list, profile: dict):
    n = len(profile["azs"])
    for b in bands:
        if b["full"]:
            b["nb"] = (None, None)
            continue
        c0, c1 = b["cols"][0], b["cols"][-1]
        b["nb"] = (neighbor_band_c(profile, (c0["j"] - 1) % n, c0["lo"], c0["hi"]),
                   neighbor_band_c(profile, (c1["j"] + 1) % n, c1["lo"], c1["hi"]))
    return bands


# ---------------------------------------------------------------------------
# 雲海の帯の形(段階3.7 の sea_band_geometry に、端の係数と 3.2 を足したもの)
# ---------------------------------------------------------------------------
def sea_band_geometry38(run, y_of_alt, x_of_az, px_per_deg, y_bottom, pats, scale=1.0, near_thin=False,
                        start_pct=START_PCT, width=FADE_DEG, step=STEP) -> dict:
    """run: sea_runs の 1 つに nb を付けたもの。上の縁の弧の頂は雲の上面の見上げ角(段階3.7 と同じ)。
    端: 終わりを真ん中にした width の幅で、濃さを 0 まで下げ、上の縁を雲の下の面の高さまで下げる(厚みが細くなる)。
    near_thin: 3.2 の近い区切り。うすい雲(濃さ × NEAR_THIN_RATIO、影なし)で描く。"""
    cols = run["cols"]
    full = run["full"]
    nb_l, nb_r = run.get("nb", (None, None))
    a_l, a_r = run_ends(cols, full, nb_l, nb_r, start_pct, step)
    if full:
        a0, a1 = c6.band_extent({"cols": cols, "full": True}, step)
    else:
        a0, a1 = extent(a_l, a_r, width)
    for c in cols:
        c["_thin_add"] = (c["thin_top"] - c["top"]) if c["thin_top"] is not None else 0.0
        c["_has_thin"] = 1.0 if c["thin_top"] is not None else 0.0
    x0, x1 = x_of_az(a0), x_of_az(a1)

    def a_of_x(x):
        return a0 + (x - x0) / px_per_deg

    def at(x):
        a = a_of_x(x)
        cc = max(0.0, c_along(cols, full, a, nb_l, nb_r, step))
        f = edge_factor(a, a_l, a_r, width)
        top = c7._interp(cols, full, a, "top", step)
        bot = c7._interp(cols, full, a, "bottom", step)
        # 厚みが細くなる: 上の縁が下の面(図の下の端より下なら下の端)へ向かって下がる。下がる量は SEA_END_DROP_PX まで
        # (下の面が図のずっと下にあると、上の縁が図の下の端まで斜めの線になって見えたため。仮)
        y_full = y_of_alt(top)
        y_floor = min(y_of_alt(bot), y_bottom)
        drop = min(max(0.0, y_floor - y_full), SEA_END_DROP_PX) * (1.0 - f)
        y_top = y_full + drop
        has_thin = c7._interp(cols, full, a, "_has_thin", step) > 0
        y_thin = (y_of_alt(top + c7._interp(cols, full, a, "_thin_add", step)) + drop) if has_thin else None
        amp = (0.45 + 0.55 * cc / 100.0) * (0.5 + 0.5 * f)
        return cc, f, y_top, y_thin, amp
    upper, thin_up, shadow_up = [], [], []
    for x in pats["up"].samples(x0, x1):
        cc, f, y_top, y_thin, amp = at(x)
        hmax = pats["up"].bump_max(x) * amp
        y = y_top + hmax - pats["up"].bump(x) * amp
        upper.append((round(x, 1), round(min(y, y_bottom), 1)))
        ys = y_top + c7.SEA_SHADOW_PX * scale + pats["shadow"].bump_max(x) * amp * c7.SHADOW_ARC_RATIO \
            - pats["shadow"].bump(x) * amp * c7.SHADOW_ARC_RATIO
        ys = max(ys, y + 2.0)
        shadow_up.append((round(x, 1), round(min(ys, y_bottom) if not near_thin else y_bottom, 1)))
    if any(c["thin_top"] is not None for c in cols):
        for x in pats["thin"].samples(x0, x1):
            cc, f, y_top, y_thin, amp = at(x)
            yb_ = y_top + pats["up"].bump_max(x) * amp - pats["up"].bump(x) * amp
            if y_thin is None:
                yt = yb_
            else:
                h = min(pats["thin"].bump(x) * amp, max(0.0, yb_ - y_thin) * 0.8 + 1.5)
                yt = min(y_thin - h, yb_)
            thin_up.append((round(x, 1), round(min(yt, y_bottom), 1)))
    k = NEAR_THIN_RATIO if near_thin else 1.0
    stops = (stops38(cols, full, nb_l, nb_r, a_l, a_r, k, width, step) if not full
             else _scale_stops(c7._stops(cols, True, a0, a1, step), k))
    return {"upper": upper, "thin_upper": thin_up or None, "shadow_upper": shadow_up, "x0": x0, "x1": x1,
            "y_bottom": y_bottom, "stops": stops, "a0": a0, "a1": a1, "a_l": a_l, "a_r": a_r, "kind": "sea",
            "near_thin": near_thin}


def _scale_stops(stops, k):
    """全周の帯の止まりに倍率 k(3.2 の近い区切り)。帯とうすい雲を重ねた値が k 倍になるように付け直す。"""
    if k == 1.0:
        return stops
    out = []
    for o, _, at_, ab in stops:
        ab2, at2 = ab * k, at_ * k
        body = (ab2 - at2) / (1.0 - at2) if at2 < 1.0 else 0.0
        out.append((o, round(body, 3), round(at2, 3), round(ab2, 3)))
    return out


# ---------------------------------------------------------------------------
# 視点の高さをまたぐ・上の雲の帯(50km 先の記号)の形
# ---------------------------------------------------------------------------
def upper_band_geometry38(band, y_of_alt, x_of_az, px_per_deg, pats, start_pct=START_PCT, width=FADE_DEG,
                          step=STEP) -> dict:
    """段階3.7 の upper_band_geometry と同じ決まり。端のつぼめ(段階3.6 の 5°)を、端の係数(width の幅)に替えた。"""
    cols = band["cols"]
    full = band["full"]
    nb_l, nb_r = band.get("nb", (None, None))
    a_l, a_r = run_ends(cols, full, nb_l, nb_r, start_pct, step)
    if full:
        a0, a1 = c6.band_extent(band, step)
    else:
        a0, a1 = extent(a_l, a_r, width)
    for c in cols:
        c["_thin_add"] = (c["thin_top"] - c["top"]) if c["thin_top"] is not None else 0.0
        c["_has_thin"] = 1.0 if c["thin_top"] is not None else 0.0
    x0, x1 = x_of_az(a0), x_of_az(a1)

    def a_of_x(x):
        return a0 + (x - x0) / px_per_deg

    def edges(x):
        a = a_of_x(x)
        cc = max(0.0, c_along(cols, full, a, nb_l, nb_r, step))
        pad = c6.PAD_MIN_PX + c6.PAD_SPAN_PX * cc / 100.0
        yt = y_of_alt(c7._interp(cols, full, a, "top", step)) - pad
        yb = y_of_alt(c7._interp(cols, full, a, "bottom", step)) + pad * 0.6
        has_thin = c7._interp(cols, full, a, "_has_thin", step) > 0
        ythin = y_of_alt(c7._interp(cols, full, a, "top", step) + c7._interp(cols, full, a, "_thin_add", step)) \
            if has_thin else yt
        tf = edge_factor(a, a_l, a_r, width)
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
        ys = lo - (lo - up) * c7.SHADOW_FRAC
        hs = pats["shadow"].bump(x) * amp * tf * c7.SHADOW_ARC_RATIO
        shadow.append((round(x, 1), round(min(ys - hs, lo), 1)))
    for x in pats["lo"].samples(x0, x1):
        up, lo, th, tf, amp = edges(x)
        h = pats["lo"].bump(x) * amp * tf
        lower.append((round(x, 1), round(lo + h, 1)))
    if any(c["thin_top"] is not None for c in cols):
        for x in pats["thin"].samples(x0, x1):
            up, lo, th, tf, amp = edges(x)
            dip = pats["thin"].dip_at(x)
            base = th + (up - th) * dip
            h = min(pats["thin"].bump(x) * amp * tf, max(0.0, up - base) * 0.8 + 1.5)
            thin.append((round(x, 1), round(min(base - h, up), 1)))
    stops = stops38(cols, full, nb_l, nb_r, a_l, a_r, 1.0, width, step) if not full else c7._stops(cols, True, a0, a1, step)
    return {"upper": upper, "lower": lower, "thin_upper": thin or None, "shadow_upper": shadow, "x0": x0, "x1": x1,
            "stops": stops, "a0": a0, "a1": a1, "a_l": a_l, "a_r": a_r, "kind": "upper"}


# ---------------------------------------------------------------------------
# 縦の範囲(4 章)
# ---------------------------------------------------------------------------
NEAR_TOP_KM = 3.0                 # 足もとの地形(段階2.5 の決まり)
NEAR_CLIP_TEXT = "足もとの地形(上は省略)"


def clamp_near_peaks(peaks: list, far_top_max: float, near_km=NEAR_TOP_KM):
    """図の上端 = 3km より遠い地形のいちばん高い点と、3km より遠い山の点の高い方。3km 以内の山の点は、上端より上なら
    上端に置く(図の外に出さない)。返り値: (新しい peaks, 上端の角度, 上端に置いた山の名前)。"""
    far = [p["draw_angle"] for p in peaks if p["dist_km"] > near_km]
    top = max([float(far_top_max)] + far)
    out, clamped = [], []
    for p in peaks:
        if p["dist_km"] <= near_km and p["draw_angle"] > top:
            out.append(dict(p, draw_angle=top))
            clamped.append(p["label"])
        else:
            out.append(p)
    return out, top, clamped
