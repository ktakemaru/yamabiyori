"""展望図の実証 段階2.5 第2部: 足もとの描き方(通信しない)。

- 双線形補間: 視点から 3km 以内の地形の高さを、z14 のマスの値そのままではなく、周りの 4 マス(マスの中心どうし)から
  線形に補間して取る(描き方だけ。見える・見えないの区分は段階2 のやり方=マスの値のまま)。
  隣のタイルが手元に無い・値が欠ける所はマスの値に戻す(隣のタイルを取りには行かない)。
- 輪郭を「3km 以内(足もと)」と「3km より先」に分けて取る。足もとの壁の幅 = 足もとの地形の高さが、3km より先の
  地形の高さ以上になる方位の幅(0.1° 刻みの数 × 0.1)。視点から外す距離(30・50・100・200m)ごとに数える。
- 図の縦の範囲: 上端は「3km より先の地形のいちばん高い点」と「名前を出す山の点」の高い方。足もとの地形がそれを超える
  所は上端で切り、「上は省略」と印を付ける。
"""
from __future__ import annotations

import html
import math

import numpy as np

import geometry as g
import stage2_common as c
import stage2_draw as dw
import stage2_view as sv
import stage15_draw as d15

SKIPS_M = (30.0, 50.0, 100.0, 200.0)
CLIP_MARK = "上は省略"


# ---------------------------------------------------------------------------
# 双線形補間
# ---------------------------------------------------------------------------
def bilinear_from_grid(grid: np.ndarray, gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    """grid[y, x] の値を、マスの中心を格子点として補間する(gx, gy はマスの単位。マス i の中心は i + 0.5)。
    端の外は端のマスの値。テスト用にも使う純粋な関数。"""
    fx = np.asarray(gx, dtype=float) - 0.5
    fy = np.asarray(gy, dtype=float) - 0.5
    h, w = grid.shape
    x0 = np.clip(np.floor(fx).astype(int), 0, w - 1)
    y0 = np.clip(np.floor(fy).astype(int), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    wx = np.clip(fx - np.floor(fx), 0.0, 1.0)
    wy = np.clip(fy - np.floor(fy), 0.0, 1.0)
    wx = np.where(fx < 0, 0.0, np.where(fx > w - 1, 0.0, wx))
    wy = np.where(fy < 0, 0.0, np.where(fy > h - 1, 0.0, wy))
    v00, v10, v01, v11 = grid[y0, x0], grid[y0, x1], grid[y1, x0], grid[y1, x1]
    return (v00 * (1 - wx) * (1 - wy) + v10 * wx * (1 - wy) + v01 * (1 - wx) * wy + v11 * wx * wy)


def bilinear_sample(dem: c.Dem, lats, lons):
    """dem(z14)の双線形補間。4 マスのどれかのタイルが手元に無い・欠ける点は nan(呼ぶ側でマスの値に戻す)。"""
    xf, yf = dem.tile_ids(lats, lons)
    xf, yf = np.ravel(xf), np.ravel(yf)
    gx = xf * 256.0 - 0.5
    gy = yf * 256.0 - 0.5
    ix0 = np.floor(gx).astype(np.int64)
    iy0 = np.floor(gy).astype(np.int64)
    wx = gx - ix0
    wy = gy - iy0
    out = np.zeros(len(gx))
    bad = np.zeros(len(gx), dtype=bool)
    tiles = {}

    def val(ix, iy):
        tx, ty = ix // 256, iy // 256
        px, py = ix % 256, iy % 256
        v = np.full(len(ix), np.nan)
        key = tx * 1_000_000 + ty
        for k in np.unique(key):
            sel = key == k
            x, y = int(k // 1_000_000), int(k % 1_000_000)
            if (x, y) not in tiles:
                tiles[(x, y)] = dem.store.get_tile(x, y) if dem.have(x, y) else None
            t = tiles[(x, y)]
            if t is None:
                continue
            vv = t[py[sel], px[sel]]
            v[sel] = np.where(np.isnan(vv), 0.0, vv)     # 海・無効値は 0m(段階2 と同じ)
        return v
    for dx, dy, w in ((0, 0, (1 - wx) * (1 - wy)), (1, 0, wx * (1 - wy)), (0, 1, (1 - wx) * wy), (1, 1, wx * wy)):
        v = val(ix0 + dx, iy0 + dy)
        bad |= np.isnan(v)
        out += np.nan_to_num(v) * w
    out[bad] = np.nan
    return out.reshape(np.shape(lats))


class DrawElev(sv.Elev):
    """描くための標高: 3km 以内は z14 の双線形補間(欠ける所はマスの値)、その先は段階2 と同じ z11 のマスの値。"""

    def __init__(self, z11, z14, near_max_m=sv.NEAR_MAX_M):
        super().__init__(z11, z14, near_max_m)
        self.fallback = 0

    def at(self, lats, lons, d):
        out = np.full(np.shape(lats), np.nan)
        near = d <= self.near_max_m
        if near.any():
            b = bilinear_sample(self.z14, lats[near], lons[near])
            cell = self.z14.sample(lats[near], lons[near])
            miss = np.isnan(b)
            self.fallback += int(miss.sum())
            out[near] = np.where(miss, cell, b)
        if (~near).any():
            out[~near] = self.z11.sample(lats[~near], lons[~near])
        return out


# ---------------------------------------------------------------------------
# 足もととその先を分けた輪郭
# ---------------------------------------------------------------------------
def split_skyline(viewer, elev, az_list, bands=dw.DEFAULT_BANDS, steps=dw.SKY_STEPS, skips=SKIPS_M):
    """band_skyline と同じ標本で、層ごとの累積の輪郭(ang・dist)に加えて、
    far_top(3km より先だけの最大)と near_top[skip](skip m 〜 3km の最大)を返す。"""
    start = min(skips)
    max_m = bands[-1]
    ds = np.asarray(g.sample_distances(max_m, steps, start))
    az = np.asarray(az_list, dtype=float)
    obs_m = viewer["ele_m"] + sv.EYE_M
    band_of = np.searchsorted(np.asarray(bands), ds, side="left")
    n_b = len(bands)
    ang_out = np.full((len(az), n_b), np.nan)
    dist_out = np.full((len(az), n_b), np.nan)
    far_top = np.full(len(az), np.nan)
    far_dist = np.full(len(az), np.nan)
    near_top = {s: np.full(len(az), np.nan) for s in skips}
    near_dist = {s: np.full(len(az), np.nan) for s in skips}
    missing = 0
    near_mask = ds <= dw.NEAR_BAND_M
    CH = max(1, 400000 // len(ds))
    for s0 in range(0, len(az), CH):
        A = az[s0:s0 + CH]
        AA, DD = np.meshgrid(A, ds, indexing="ij")
        la, lo = c.dest_points(viewer["lat"], viewer["lon"], AA.ravel(), DD.ravel())
        h = elev.at(la, lo, DD.ravel()).reshape(AA.shape)
        missing += int(np.isnan(h).sum())
        ang = c.angle_deg(obs_m, h, DD)
        ang = np.where(np.isnan(ang), -np.inf, ang)
        rows = np.arange(len(A))
        for b in range(n_b):
            sub = np.where(band_of[None, :] <= b, ang, -np.inf)
            j = np.argmax(sub, axis=1)
            v = sub[rows, j]
            ang_out[s0:s0 + len(A), b] = np.where(np.isfinite(v), v, np.nan)
            dist_out[s0:s0 + len(A), b] = np.where(np.isfinite(v), ds[j], np.nan)
        sub = np.where(~near_mask[None, :], ang, -np.inf)
        j = np.argmax(sub, axis=1)
        v = sub[rows, j]
        far_top[s0:s0 + len(A)] = np.where(np.isfinite(v), v, np.nan)
        far_dist[s0:s0 + len(A)] = np.where(np.isfinite(v), ds[j], np.nan)
        for sk in skips:
            m = near_mask & (ds >= sk)
            sub = np.where(m[None, :], ang, -np.inf)
            j = np.argmax(sub, axis=1)
            v = sub[rows, j]
            near_top[sk][s0:s0 + len(A)] = np.where(np.isfinite(v), v, np.nan)
            near_dist[sk][s0:s0 + len(A)] = np.where(np.isfinite(v), ds[j], np.nan)
    return {"az": np.round(az, 4), "ang": ang_out, "dist": dist_out, "missing": missing,
            "far_top": far_top, "far_dist": far_dist, "near_top": near_top, "near_dist": near_dist}


def wall_width(near_top, far_top, step_deg) -> float:
    """足もとの地形が、3km より先の地形以上になる方位の幅(度)。"""
    nt = np.where(np.isfinite(near_top), near_top, -np.inf)
    ft = np.where(np.isfinite(far_top), far_top, -np.inf)
    return float(np.sum((nt >= ft) & np.isfinite(nt)) * step_deg)


def wall_runs(az, near_top, far_top, near_dist, min_width=1.0, step=0.1):
    """足もとの壁の方位のまとまり(0° をまたぐものはつなぐ)。返り値: [{"az_from","az_to","width","dist_m":[min,max]}]。"""
    nt = np.where(np.isfinite(near_top), near_top, -np.inf)
    ft = np.where(np.isfinite(far_top), far_top, -np.inf)
    w = (nt >= ft) & np.isfinite(nt)
    n = len(w)
    full = len(az) and (az[-1] - az[0]) >= 360 - step - 1e-6
    runs, i = [], 0
    while i < n:
        if not w[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and w[j + 1]:
            j += 1
        runs.append([i, j])
        i = j + 1
    if full and len(runs) > 1 and runs[0][0] == 0 and runs[-1][1] == n - 1:
        last = runs.pop()
        runs[0] = [last[0], runs[0][1] + n]
    out = []
    for a, b in runs:
        idx = np.arange(a, b + 1) % n
        width = (b - a + 1) * step
        if width < min_width:
            continue
        dd = near_dist[idx]
        out.append({"az_from": round(float(az[a % n]) % 360.0, 1), "az_to": round(float(az[b % n]) % 360.0, 1),
                    "width": round(width, 1), "dist_m": [round(float(np.nanmin(dd))), round(float(np.nanmax(dd)))]})
    return sorted(out, key=lambda r: -r["width"])


# ---------------------------------------------------------------------------
# 図(段階2 の stage2_draw.render を写し、縦の範囲の決め方と「上は省略」だけを変えたもの)
# ---------------------------------------------------------------------------
def top_angle(far_top, peaks) -> float:
    """図の上端の見上げ角: 3km より先の地形のいちばん高い点と、名前を出す山の点の高い方。"""
    cands = [float(np.nanmax(far_top))] + [p["draw_angle"] for p in peaks]
    return max(cands)


def clip_runs(az, near_ang, amax, min_width=0.5):
    over = np.isfinite(near_ang) & (near_ang > amax + 1e-9)
    runs, cur = [], None
    for a, o in zip(az, over):
        if o and cur is None:
            cur = [a, a]
        elif o:
            cur[1] = a
        elif cur is not None:
            runs.append(cur)
            cur = None
    if cur:
        runs.append(cur)
    return [(float(a), float(b)) for a, b in runs if b - a >= min_width]


def render_v2(sky, peaks, *, az0, az1, px_per_deg, v_exag, title, bands=dw.DEFAULT_BANDS, near_label=None,
              min_rows=3, max_rows=12, note="", credit_extra=""):
    az = np.asarray(sky["az"])
    ang = np.asarray(sky["ang"])
    n_b = ang.shape[1]
    W = (az1 - az0) * px_per_deg + 40

    def X(a):
        return 20 + (a - az0) * px_per_deg
    amax_all = float(np.nanmax(ang[:, -1]))
    amax = top_angle(sky["far_top"], peaks)
    top_far = ang[:, -1]
    far_min = float(np.nanmin(top_far))
    peak_min = min([p["draw_angle"] for p in peaks] or [far_min])
    amin = min(max(far_min - 0.6, amax - 4.0), peak_min - 0.25)
    px_v = px_per_deg * v_exag
    res = None
    for rows_n in range(min_rows, max_rows + 1):
        label_h = 24 * rows_n + 14
        row_ys = [label_h - 6 - i * 24 for i in range(rows_n)]
        ts = label_h + 8
        items = [{"label": p["label"], "x": X(p["az"]), "py": ts + (amax - p["draw_angle"]) * px_v, "tier": p["tier"],
                  "prio": p.get("prio", 0.0), "marginal": p.get("marginal", False), "ref": p} for p in peaks]
        placed, unplaced, dropped = dw.layout(items, W, row_ys)
        loose = sum(1 for p_ in placed if not p_["strict"]) + len(dropped)
        if res is None or (len(unplaced), loose) < (len(res[3]), res[5]):
            res = (rows_n, label_h, placed, unplaced, dropped, loose)
        if not unplaced and loose == 0:
            break
        if not res[3] and rows_n - res[0] >= 3:
            break
    rows_n, label_h, placed, unplaced, dropped, _ = res
    top_sky = label_h + 8
    H = top_sky + (amax - amin) * px_v + 56

    def Y(a):
        return top_sky + (amax - a) * px_v
    bottom = H - 44
    parts = ['<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
             '<rect width="6" height="6" class="nearbg"/><line x1="0" y1="0" x2="0" y2="6" class="nearln"/></pattern></defs>']
    for bi in range(n_b - 1, -1, -1):
        ys = np.where(np.isfinite(ang[:, bi]), np.clip(Y(ang[:, bi]), top_sky, bottom), bottom)
        pts = " ".join(f"{X(a):.1f},{y:.1f}" for a, y in zip(az, ys))
        poly = f"{X(az[0]):.1f},{bottom:.1f} {pts} {X(az[-1]):.1f},{bottom:.1f}"
        cls = "near" if bands[bi] <= dw.NEAR_BAND_M else f"B{bi}"
        parts.append(f'<polygon points="{poly}" class="{cls}"/>')
    for p in peaks:
        if p.get("ridge"):
            pts = " ".join(f"{X(a):.1f},{min(max(Y(v), top_sky), bottom):.1f}" for a, v in p["ridge"])
            parts.append(f'<polyline points="{pts}" class="ridge R{p["band"]}"/>')
    # 上は省略(足もとの地形が上端を超える所)
    cuts = clip_runs(az, ang[:, -1], amax)
    for a_from, a_to in cuts:
        parts.append(f'<line x1="{X(a_from):.1f}" y1="{top_sky:.1f}" x2="{X(a_to):.1f}" y2="{top_sky:.1f}" class="cut"/>')
        if a_to - a_from >= 3.0:
            parts.append(f'<text x="{X((a_from + a_to) / 2):.1f}" y="{top_sky + 13:.1f}" text-anchor="middle" class="nearlab">{CLIP_MARK}</text>')
    for a in range(int(math.ceil(az0)), int(math.floor(az1)) + 1):
        if a % 5:
            continue
        x = X(a)
        lab = dw.DIR8.get(a % 360 if a != 360 else 360)
        parts.append(f'<line x1="{x:.1f}" y1="{bottom:.1f}" x2="{x:.1f}" y2="{bottom + (9 if lab else 4):.1f}" class="tick"/>')
        if a % 10 == 0 or lab:
            text = f'{html.escape(lab) + " " if lab else ""}{a % 360}°'
            anchor = "middle"
            if a == int(math.ceil(az0)):
                anchor, x = "start", x - 2
            elif a == int(math.floor(az1)):
                anchor, x = "end", x + 2
            parts.append(f'<text x="{x:.1f}" y="{bottom + 21:.1f}" class="tickt{" dir" if lab else ""}" text-anchor="{anchor}">{text}</text>')
    geom = []
    for pl in placed:
        p = pl["ref"]
        x, yp = X(p["az"]), Y(p["draw_angle"])
        t = p["tier"]
        mark = (f'<tspan class="mk" style="font-size:{pl["font"] * 0.6:.1f}px">{dw.MARGINAL_MARK}</tspan>'
                if p.get("marginal") else "")
        tip = html.escape(p.get("title", p["label"]))
        parts.append(f'<g><title>{tip}</title><line x1="{pl["text_x"]:.1f}" y1="{pl["box"]["y1"] + 1:.1f}" x2="{x:.1f}" '
                     f'y2="{yp - 3:.1f}" class="lead {t}"/><circle cx="{x:.1f}" cy="{yp:.1f}" r="{dw.DOT_R[t]}" class="dot {t}"/>'
                     f'<text x="{pl["text_x"]:.1f}" y="{pl["text_y"]:.1f}" text-anchor="middle" class="nm {t}" '
                     f'style="font-size:{pl["font"]}px;font-weight:{dw.WEIGHT[t]}">{html.escape(p["label"])}{mark}</text></g>')
        geom.append({"display": p["label"], "tier": t, "box": pl["box"], "lead_from": [pl["text_x"], pl["box"]["y1"] + 1],
                     "peak": [x, yp], "dot_r": dw.DOT_R[t]})
    for a_from, a_to, text in (near_label or []):
        parts.append(f'<text x="{X((a_from + a_to) / 2):.1f}" y="{bottom - 8:.1f}" text-anchor="middle" class="nearlab">{html.escape(text)}</text>')
    cred = f"出典: {dw.CREDIT}{credit_extra}。{dw.DRAFT_NOTE}。縦は横の {v_exag:g} 倍に強調。{note}"
    parts.append(f'<text x="12" y="{H - 8:.1f}" class="credit">{html.escape(cred)}</text>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" '
           f'role="img" aria-label="{html.escape(title)}">' + "".join(parts) + "</svg>")
    import stage15_draw_b as db
    corr = db.correspondence(geom) if geom else {}
    boxes = [pl["box"] for pl in placed]
    check = {"title": title, "width": round(W), "height": round(H), "rows": rows_n, "v_exag": v_exag,
             "px_per_deg": px_per_deg, "angle_range": [round(amin, 3), round(amax, 3)],
             "angle_max_all_terrain": round(amax_all, 3), "clipped_runs": [[round(a, 1), round(b, 1)] for a, b in cuts],
             "n_names": len(placed), "by_tier": {t: sum(1 for pl in placed if pl["tier"] == t) for t in dw.FONT},
             "overlaps": d15.count_overlaps(boxes),
             "unplaced_big_mid": [it["label"] for it in unplaced], "dropped_small": [it["label"] for it in dropped],
             "shrunk": [{"label": pl["label"], "font": pl["font"]} for pl in placed if pl["font"] != dw.FONT[pl["tier"]]],
             "shifted": [{"label": pl["label"], "px": pl["shift"]} for pl in placed if abs(pl["shift"]) > 1],
             "labels_out_of_frame": [pl["label"] for pl in placed if pl["box"]["x0"] < 0 or pl["box"]["x1"] > W],
             "peaks_below_frame": [p["label"] for p in peaks if Y(p["draw_angle"]) > bottom],
             "credit_fits": 12 + d15.text_width(cred, 10) <= W,
             "correspondence": {k: (len(v) if isinstance(v, list) else v) for k, v in corr.items()},
             "correspondence_detail": {k: v for k, v in corr.items() if isinstance(v, list) and v and k != "closest_peak_pairs_px"}}
    return svg, check


EXTRA_CSS = "line.cut{stroke:var(--fg);stroke-width:1.2;stroke-dasharray:4 3}"


def page(title, intro, bodies, n_bands, footer=""):
    s = dw.page(title, intro, bodies, n_bands, footer)
    return s.replace("</style>", EXTRA_CSS + "</style>", 1)


def smoothness(sky_near_ang) -> dict:
    """輪郭のなめらかさの目安: 隣の方位(0.1°)との見上げ角の差の絶対値の、95 パーセンタイルと最大(度)。"""
    a = np.asarray(sky_near_ang, dtype=float)
    d = np.abs(np.diff(a[np.isfinite(a)]))
    if not len(d):
        return {"p95": None, "max": None, "n_flat_steps": None}
    return {"p95": round(float(np.percentile(d, 95)), 4), "max": round(float(d.max()), 4),
            "share_zero_steps": round(float(np.mean(d < 1e-9)), 3)}
