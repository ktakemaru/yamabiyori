"""展望図の実証 段階2: 1 つの展望地の「見える山の表」と「図に出す山」を作る(雷岩と 76 座の山頂で共通。通信しない)。

流れ:
1. 材料(1003 山 + MOUNTAINS だけの山)から、200km 以内の山を候補にする(展望地そのものの山は外す)。
2. stage2_view.evaluate_place で「場所」として区分(代表点 + 周り 25m の 8 点)。
3. 辞書で格(大=百名山・中=76 座)と呼び名を付ける。小は choose_minor の 2 つの案で選ぶ。
4. 方位ごとの距離の層の輪郭を取り、名前を出す山ごとに、点の高さ(輪郭に合わせる)と埋もれる山の稜線を決める。
"""
from __future__ import annotations

import math

import numpy as np

import geometry as g
import peak_dictionary as pdict
import stage2_common as c
import stage2_draw as dw
import stage2_view as sv

MAX_M = 200000.0
MIN_M = 100.0
SKY_AZ_STEP = 0.1
GAP_DEG = 8.0                 # 案1: 名前の無い区間がこの方位の幅以上あいたら、1 つ足す
NEAR_PROMINENT_KM = 30.0      # 案2: 近い(30km 以内)
PROMINENT_DEG = 0.5           # 案2: 目立つ = 見えている高さ(距離の 5%)が 0.5° 以上
ON_SKYLINE_DEG = 0.03         # 案2: 輪郭を作っている = 山頂の見上げ角が、その方位の輪郭の高さ − 0.03° 以上
MINOR_MIN_SEP_DEG = 1.0       # 案2: 小どうし、名前を出す山から 1° 以内は足さない


def candidates(viewer, materials, exclude_ids=(), max_m=MAX_M, min_m=MIN_M):
    out = []
    for m in materials:
        if m["id"] in exclude_ids:
            continue
        dd, _ = g.vincenty_inverse(viewer["lat"], viewer["lon"], m["lat"], m["lon"])
        if min_m <= dd <= max_m:
            out.append(m)
    return out


def rows_for(place, targets, marks):
    r0 = place["center"]
    rows = []
    for i, m in enumerate(targets):
        mk = marks.get(m["id"], {})
        vh = {k: float(r0["vh"][k][i]) for k in sv.CONFIGS}
        rows.append({
            "id": m["id"], "material": m["name"], "src": m["src"], "ele_m": m["ele_m"], "pref": m.get("pref"),
            "tier": mk.get("tier"), "display": mk.get("display") or pdict.strip_decor(m["name"]),
            "own_name": mk.get("own_name"), "alt_name": mk.get("alt_name"),
            "hyakumeizan": mk.get("hyakumeizan"), "m76_ids": mk.get("m76_ids", []),
            "uncertain": mk.get("uncertain", False),
            "az": float(r0["az"][i]), "dist_km": float(r0["dist"][i]) / 1000.0,
            "summit_angle": float(r0["summit_angle"][i]),
            "vh_deg": vh[sv.PRIMARY], "vh_m": float(r0["dist"][i]) * math.tan(math.radians(vh[sv.PRIMARY])),
            "vh_by_config": vh, "saddle_vh_deg": None if np.isnan(r0["saddle"][i]) else float(r0["saddle"][i]),
            "blocker_km": None if np.isnan(r0["at"][sv.PRIMARY][i]) else float(r0["at"][sv.PRIMARY][i]) / 1000.0,
            "center_class": r0["class"][i], "class": place["class"][i], "how": place["how"][i],
            "missing": {k: int(r0["miss"][k][i]) for k in sv.CONFIGS}})
    return rows


def near_runs(sky, amin, min_width=0.5):
    """視点から 3km 以内の地形が、図でいちばん上の輪郭になっていて、図の下端より上に出る方位のまとまり。"""
    near = sky["ang"][:, 0]
    top = sky["ang"][:, -1]
    vis = (near >= top - 1e-9) & (near > amin)
    runs, cur = [], None
    for a, v, dd in zip(sky["az"], vis, sky["dist"][:, 0]):
        if v and cur is None:
            cur = [a, a, [dd]]
        elif v:
            cur[1] = a
            cur[2].append(dd)
        elif cur is not None:
            runs.append(cur)
            cur = None
    if cur:
        runs.append(cur)
    return [{"az_from": round(float(r[0]), 1), "az_to": round(float(r[1]), 1),
             "dist_m": [round(float(np.nanmin(r[2]))), round(float(np.nanmax(r[2])))]}
            for r in runs if r[1] - r[0] >= min_width]


def near_labels(runs, rows, min_width=3.0):
    """足もとの地形のまとまりに付ける説明。そのまとまりの方位と距離の中に材料の山頂があれば、その山の名前を出す
    (確かめられないときは距離だけ)。返り値: [(方位から, 方位まで, 文)]。"""
    out = []
    for r in runs:
        if r["az_to"] - r["az_from"] < min_width:
            continue
        lo, hi = r["dist_m"]
        inside = [x for x in rows if r["az_from"] <= x["az"] <= r["az_to"] and lo * 0.5 <= x["dist_km"] * 1000 <= hi * 1.5]
        txt = f"斜線: 足もとの地形({lo}〜{hi}m 先)"
        if inside:
            m = min(inside, key=lambda x: x["dist_km"])
            txt = f"斜線: 足もとの地形({lo}〜{hi}m 先。{m['display']}の山頂 {m['dist_km'] * 1000:.0f}m の方向)"
        out.append((r["az_from"], r["az_to"], txt))
    return out


def skyline(viewer, elev, az0=0.0, az1=360.0, step=SKY_AZ_STEP):
    azs = np.round(np.arange(az0, az1 + 1e-9, step), 4)
    ang, dist, missing = dw.band_skyline(viewer, elev, azs % 360.0)
    return {"az": azs, "ang": ang, "dist": dist, "missing": missing}


def in_range(az, a0, a1):
    if a1 - a0 >= 360:
        return True
    return a0 <= az <= a1


def az_in_fig(az, a0, a1):
    """図の横の位置に使う方位(0〜360 の図で、方位をそのまま)。"""
    if a1 - a0 >= 360:
        return az % 360.0
    return az


def draw_info(viewer, elev, sky, row, bands=dw.DEFAULT_BANDS):
    """名前を出す山の、点を置く高さ・埋もれるか・稜線。比べる相手は、図に描く輪郭(sky の刻み)の、その方位の高さ。"""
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
        rl = dw.ridge_line(viewer, elev, row["az"], row["dist_km"] * 1000.0)
        info["ridge"] = rl
        if rl:
            near = min(rl, key=lambda p: abs(p[0] - row["az"]))
            # 点は稜線の高さに合わせる。ただし稜線が山頂より高い(奥の地形が窓に入った)ときは上げない
            if near[1] <= sa + dw.BURIED_DEG:
                info["snap_deg"] = near[1] - sa
                info["draw_angle"] = near[1]
            else:
                info["ridge_above_summit_deg"] = near[1] - sa
    return info


def choose_minor(rows, named, a0, a1, sky, scheme):
    """小の山を選ぶ。named: 名前を出す大・中の行。返り値: 選んだ小の行のリスト(順に)。"""
    full = a1 - a0 >= 360
    pool = [r for r in rows if r["tier"] is None and r["class"] == "見える" and in_range(r["az"], a0, a1)]
    chosen = []
    if scheme == 1:
        closed = set()
        while True:
            azs = sorted(az_in_fig(r["az"], a0, a1) for r in named + chosen)
            if full:
                bounds = azs + [azs[0] + 360.0] if azs else [0.0, 360.0]
            else:
                bounds = [a0] + azs + [a1]
            gaps = []
            for lo, hi in zip(bounds, bounds[1:]):
                if hi - lo >= GAP_DEG and (round(lo, 3), round(hi, 3)) not in closed:
                    gaps.append((hi - lo, lo, hi))
            if not gaps:
                break
            gaps.sort(reverse=True)
            _, lo, hi = gaps[0]
            inside = [r for r in pool if r not in chosen and lo < (az_in_fig(r["az"], a0, a1) + (360.0 if full and az_in_fig(r["az"], a0, a1) < lo else 0.0)) < hi]
            if not inside:
                closed.add((round(lo, 3), round(hi, 3)))
                continue
            best = max(inside, key=lambda r: r["vh_deg"])
            chosen.append(best)
        return chosen
    # 案2: 輪郭を作っている、近くの目立つ山
    az = sky["az"] % 360.0
    top = sky["ang"][:, -1]
    cand = []
    for r in pool:
        if r["dist_km"] > NEAR_PROMINENT_KM or r["vh_deg"] < PROMINENT_DEG:
            continue
        j = int(np.argmin(np.abs(((az - r["az"]) + 180.0) % 360.0 - 180.0)))
        if r["summit_angle"] >= top[j] - ON_SKYLINE_DEG:
            cand.append(r)
    cand.sort(key=lambda r: -r["vh_deg"])
    for r in cand:
        near = [x for x in named + chosen if abs(((x["az"] - r["az"]) + 180.0) % 360.0 - 180.0) < MINOR_MIN_SEP_DEG]
        if not near:
            chosen.append(r)
    return chosen


def global_labels(rows):
    """大・中の呼び名を、展望地の候補の全部でそろえて重なりを直す(図に出ない山とも同じ名前にしない)。
    返り値: 行の id → 呼び名(大・中だけ)。"""
    named = [r for r in rows if r["tier"] in ("大", "中")]
    labs = pdict.dedupe_labels([{"display": r["display"], "tier": r["tier"], "own_name": r["own_name"],
                                 "alt_name": r.get("alt_name"), "ele_m": r["ele_m"]} for r in named])
    return {r["id"]: lab["display"] for r, lab in zip(named, labs)}


def figure_peaks(viewer, elev, sky, rows, a0, a1, minor_rows, labels=None):
    """名前を出す山(大・中の見える/きわどい + 選んだ小)の図の情報。呼び名の重なりは dedupe_labels で直す。"""
    labels = labels if labels is not None else global_labels(rows)
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい") and in_range(r["az"], a0, a1)]
    allp = named + [r for r in minor_rows if r not in named]
    labs = pdict.dedupe_labels([{"display": labels.get(r["id"], r["display"]), "tier": r["tier"] or "小",
                                 "own_name": r["own_name"], "alt_name": None, "ele_m": r["ele_m"]} for r in allp])
    out = []
    for r, lab in zip(allp, labs):
        info = draw_info(viewer, elev, sky, r)
        title = f"{lab['display']}(材料: {r['material']} {r['ele_m']:.0f}m)方位 {r['az']:.1f}° 距離 {r['dist_km']:.1f}km"
        if r["class"] == "きわどい":
            title += " 見えるかどうかが境目"
        out.append({"label": lab["display"], "tier": r["tier"] or "小", "marginal": r["class"] == "きわどい",
                    "az": az_in_fig(r["az"], a0, a1), "angle": r["summit_angle"], "dist_km": r["dist_km"],
                    "prio": r["vh_deg"], "title": title, "row_id": r["id"], **info})
    return out


def slice_sky(sky, a0, a1):
    if a1 - a0 >= 360:
        return {"az": sky["az"], "ang": sky["ang"], "dist": sky["dist"]}
    m = (sky["az"] >= a0 - 1e-9) & (sky["az"] <= a1 + 1e-9)
    return {"az": sky["az"][m], "ang": sky["ang"][m], "dist": sky["dist"][m]}


def band_order_check(sky, bands=dw.DEFAULT_BANDS):
    """近い層ほど濃く・遠い層ほど薄い、の順が崩れないか: 図の上で、ある方位に見えている層(面が出ている層)は、
    下から上へ、層の番号(=距離)が増える順にしか並ばない(輪郭は手前からの累積なので)。あわせて、各層の輪郭を作る
    地形の距離が、その層の距離の範囲に入っているか(入っていなければ、その層は手前の層と同じ線)。"""
    ang, dist = sky["ang"], sky["dist"]
    bad_order = 0
    for row in ang:
        r = np.where(np.isfinite(row), row, -np.inf)
        if np.any(np.diff(r) < -1e-9):
            bad_order += 1
    lo = np.concatenate([[0.0], np.asarray(bands[:-1])])
    hi = np.asarray(bands)
    own = (dist >= lo[None, :] - 1e-6) & (dist <= hi[None, :] + 1e-6)
    return {"n_az": int(ang.shape[0]), "az_with_nonmonotonic_bands": bad_order,
            "share_band_outline_formed_in_band": [round(float(own[:, b].mean()), 3) for b in range(len(bands))]}
