"""展望図の実証 段階3 第2部-B: 描き方の手直し(通信しない)。見える・見えないの区分は段階2 のやり方のまま変えない。

1. 3km より先の段の形: 段階2.5 は 3km より先を z11 のマスの値そのままで描いたため、3〜10km の山並みが四角い段になった。
   3km より先も、z11 の周りの 4 マス(マスの中心どうし)から線形に補間して描く(`DrawElev3`)。隣のタイルが手元に無い・
   値が欠ける所はマスの値に戻す(タイルは取りに行かない)。3km 以内は段階2.5 と同じ(z14 の補間)。
2. 輪郭の上にはみ出す細い線: 埋もれた山の稜線(`ridge_line`)を 20m 刻みの距離で取り、図の輪郭は 50m 刻み
   (`stage2_draw.SKY_STEPS`)で取っていたため、稜線のほうが細かく高い所を拾って輪郭より上に出ていた(棒ノ折山の図の
   川乗山で最大 0.356°)。稜線を、輪郭と同じ距離の標本(その山までの距離の前後の分だけ)で取る(`ridge_line_v3`)。
   同じ標本・同じ標高の出どころなので、稜線は輪郭を超えない。
"""
from __future__ import annotations

import math

import numpy as np

import geometry as g
import stage2_common as c
import stage2_draw as dw
import stage2_place as pl
import stage2_view as sv
import stage25_draw as d25


class DrawElev3(sv.Elev):
    """描くための標高: 3km 以内は z14 の双線形補間、3km より先は z11 の双線形補間(どちらも欠ける所はマスの値)。"""

    def __init__(self, z11, z14, near_max_m=sv.NEAR_MAX_M, far_bilinear=True):
        super().__init__(z11, z14, near_max_m)
        self.far_bilinear = far_bilinear
        self.fallback_near = 0
        self.fallback_far = 0

    @property
    def fallback(self):
        return self.fallback_near + self.fallback_far

    def at(self, lats, lons, d):
        out = np.full(np.shape(lats), np.nan)
        near = d <= self.near_max_m
        if near.any():
            b = d25.bilinear_sample(self.z14, lats[near], lons[near])
            cell = self.z14.sample(lats[near], lons[near])
            miss = np.isnan(b)
            self.fallback_near += int(miss.sum())
            out[near] = np.where(miss, cell, b)
        far = ~near
        if far.any():
            cell = self.z11.sample(lats[far], lons[far])
            if self.far_bilinear:
                b = d25.bilinear_sample(self.z11, lats[far], lons[far])
                miss = np.isnan(b)
                self.fallback_far += int(miss.sum())
                out[far] = np.where(miss, cell, b)
            else:
                out[far] = cell
        return out


def sky_distances(bands=dw.DEFAULT_BANDS, steps=dw.SKY_STEPS, start=min(d25.SKIPS_M)):
    """図の輪郭(stage25_draw.split_skyline)と同じ距離の標本。"""
    return np.asarray(g.sample_distances(bands[-1], steps, start))


def ridge_line_v3(viewer, elev, az0, dist_m, half_deg=dw.RIDGE_HALF_DEG, frac=dw.RIDGE_DIST_FRAC,
                  step=pl.SKY_AZ_STEP, ds_all=None):
    """stage2_draw.ridge_line と同じ窓(方位 ±half_deg、距離の手前 frac[0]〜奥 frac[1])で、標本を図の輪郭と同じもの
    (距離は輪郭と同じ刻み、方位は輪郭と同じ 0.1° の格子の上)にした稜線。返り値: [(方位, 見上げ角)]。
    窓に標本が無ければ空。段階2 の稜線は方位 0.05° 刻みで、輪郭の標本の間の方位で輪郭を少し超えることがあった。"""
    ds_all = sky_distances() if ds_all is None else np.asarray(ds_all)
    lo_d, hi_d = dist_m * (1 - frac[0]), dist_m * (1 + frac[1])
    ds = ds_all[(ds_all >= lo_d) & (ds_all <= hi_d)]
    if not len(ds):
        return []
    k0 = int(np.ceil((az0 - half_deg) / step - 1e-9))
    k1 = int(np.floor((az0 + half_deg) / step + 1e-9))
    azs = np.round(np.arange(k0, k1 + 1) * step, 4)
    AA, DD = np.meshgrid(azs, ds, indexing="ij")
    la, lo = c.dest_points(viewer["lat"], viewer["lon"], AA.ravel(), DD.ravel())
    h = elev.at(la, lo, DD.ravel()).reshape(AA.shape)
    ang = c.angle_deg(viewer["ele_m"] + sv.EYE_M, h, DD)
    ang = np.where(np.isnan(ang), -np.inf, ang)
    top = ang.max(axis=1)
    return [(float(a), float(t)) for a, t in zip(azs, top) if np.isfinite(t)]


def draw_info_v3(viewer, elev, sky, row, bands=dw.DEFAULT_BANDS):
    """stage2_place.draw_info と同じ決まりで、稜線だけ ridge_line_v3 にしたもの。"""
    band = int(np.searchsorted(np.asarray(bands), row["dist_km"] * 1000.0, side="left"))
    band = min(band, len(bands) - 1)
    azs = np.asarray(sky["az"], dtype=float)
    a = row["az"] % 360.0
    col = sky["ang"][:, band]
    ok = np.isfinite(col)
    own = float(np.interp(a, azs[ok], col[ok]))
    top = float(np.interp(a, azs[ok], np.nan_to_num(sky["ang"][:, -1][ok], nan=-90.0)))
    sa = row["summit_angle"]
    info = {"band": band, "own_outline": own, "top_outline": top, "buried": False, "ridge": None,
            "snap_deg": 0.0, "draw_angle": sa}
    if sa > own:
        diff = sa - own
        diff_m = row["dist_km"] * 1000.0 * math.tan(math.radians(diff))
        info["float_m"] = diff_m
        if diff <= dw.SNAP_MAX_DEG or diff_m <= dw.SNAP_MAX_M:
            info["snap_deg"] = -diff
            info["draw_angle"] = own
        else:
            info["float_unsnapped_deg"] = diff
    elif own - sa > dw.BURIED_DEG:
        info["buried"] = True
        rl = ridge_line_v3(viewer, elev, row["az"], row["dist_km"] * 1000.0)
        info["ridge"] = rl
        if rl:
            near = min(rl, key=lambda p: abs(p[0] - row["az"]))
            if near[1] <= sa + dw.BURIED_DEG:
                info["snap_deg"] = near[1] - sa
                info["draw_angle"] = near[1]
            else:
                info["ridge_above_summit_deg"] = near[1] - sa
    return info


def figure_peaks_v3(viewer, elev, sky, rows, a0, a1, minor_rows, label_fn):
    """stage2_place.figure_peaks と同じ選び方で、呼び名は label_fn(図に出す行のリスト → 呼び名のリスト)で決め、
    稜線は draw_info_v3 で描く。label_fn は図ごとに呼ぶ(括弧は同じ図に同じ名前が 2 つ以上のときだけ。stage3_names)。"""
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい") and pl.in_range(r["az"], a0, a1)]
    allp = named + [r for r in minor_rows if r not in named]
    labs = label_fn(allp)
    out = []
    for r, lab in zip(allp, labs):
        info = draw_info_v3(viewer, elev, sky, r)
        title = f"{lab}(材料: {r['material']} {r['ele_m']:.0f}m)方位 {r['az']:.1f}° 距離 {r['dist_km']:.1f}km"
        if r["class"] == "きわどい":
            title += " 見えるかどうかが境目"
        out.append({"label": lab, "tier": r["tier"] or "小", "marginal": r["class"] == "きわどい",
                    "az": pl.az_in_fig(r["az"], a0, a1), "angle": r["summit_angle"], "dist_km": r["dist_km"],
                    "prio": r["vh_deg"], "title": title, "row_id": r["id"], **info})
    return out


def ridge_excess(peaks, sky) -> dict:
    """稜線が図の輪郭(いちばん上の層)を超える量(度)。同じ方位(0.1° の標本のいちばん近いもの)で比べる。"""
    azs = np.asarray(sky["az"], dtype=float) % 360.0
    top = np.asarray(sky["ang"])[:, -1]
    worst, n_over, n_all, who = 0.0, 0, 0, []
    for p in peaks:
        if not p.get("ridge"):
            continue
        m = 0.0
        for a, t in p["ridge"]:
            j = int(np.argmin(np.abs(((azs - a % 360.0) + 180.0) % 360.0 - 180.0)))
            e = t - top[j]
            n_all += 1
            if e > 0.01:
                n_over += 1
            m = max(m, e)
        worst = max(worst, m)
        if m > 0.01:
            who.append({"label": p["label"], "max_deg": round(m, 3)})
    return {"max_deg": round(worst, 4), "n_points_over_0.01deg": n_over, "n_points": n_all, "peaks": who}


# ---------------------------------------------------------------------------
# 3〜10km の輪郭の跳び(段階2.5 の 4.1 と同じ測り方: 0.1° 刻みの隣どうしの見上げ角の差)
# ---------------------------------------------------------------------------
def outline_between(viewer, elev, az_list, lo_m, hi_m, ds_all=None):
    """距離 lo_m より先・hi_m まで(図の輪郭と同じ距離の標本)の地形だけで取った輪郭。手前の地形は混ぜない。"""
    ds_all = sky_distances() if ds_all is None else np.asarray(ds_all)
    ds = ds_all[(ds_all > lo_m) & (ds_all <= hi_m)]
    az = np.asarray(az_list, dtype=float)
    out = np.full(len(az), np.nan)
    CH = max(1, 400000 // len(ds))
    obs = viewer["ele_m"] + sv.EYE_M
    for s0 in range(0, len(az), CH):
        A = az[s0:s0 + CH]
        AA, DD = np.meshgrid(A, ds, indexing="ij")
        la, lo = c.dest_points(viewer["lat"], viewer["lon"], AA.ravel(), DD.ravel())
        h = elev.at(la, lo, DD.ravel()).reshape(AA.shape)
        ang = c.angle_deg(obs, h, DD)
        ang = np.where(np.isnan(ang), -np.inf, ang)
        v = ang.max(axis=1)
        out[s0:s0 + len(A)] = np.where(np.isfinite(v), v, np.nan)
    return out


def step_stats(outline) -> dict:
    """隣の方位との差: 差が 0 の割合と最大の差・95 パーセンタイル(度)。"""
    a = np.asarray(outline, dtype=float)
    a = a[np.isfinite(a)]
    d = np.abs(np.diff(a))
    if not len(d):
        return {"share_zero": None, "max": None, "p95": None}
    return {"share_zero": round(float(np.mean(d < 1e-9)), 3), "max": round(float(d.max()), 3),
            "p95": round(float(np.percentile(d, 95)), 4)}
