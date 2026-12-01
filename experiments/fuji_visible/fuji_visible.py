"""実験: 76 座から富士山(剣ヶ峰)が地形の上で見えるかを、通信なしで調べる(2026-12-01。本体の動きは変えない)。

使い方: ./venv/Scripts/python.exe -X utf8 experiments/fuji_visible/fuji_visible.py [--out experiments/fuji_visible/results.json]

- 手元の標高タイル(terrain_cache/ の z11・z14。展望図と同じ置き場)だけを読む。足りないタイルは取りに行かない(Dem(allow_fetch=False))。
- 見通しの計算は展望図の部品そのまま(panorama.terrain.evaluate_point: 地球の丸み + 大気の屈折 k=0.13・視点の高さは地面 + 1.6m・
  3km までは z14、その先は z11・3 つの刻み方と鞍部までたどる測り方で「見える / きわどい / 隠れる / 判定できない」)。
  富士山は 1 つの的(MOUNTAINS の m012 の座標と標高 3776m)。
- タイルが足りずに最後まで計算できない山は、terrain_profiles.json の地平線の仰角(山頂から 10km 以内・16 方位・z11)と、
  富士山の見かけの仰角を比べた粗い見込み(10km より先の地形は見ていない)。
- 展望地(山頂から 300m 以内の OpenStreetMap の展望地。展望図が選ぶのと同じ決まり。手元に保存のある山だけ)からも出す。
- 樹林・建物・その日の天気は見ていない。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_terrain as mt  # noqa: E402

FUJI_ID = "m012"
LINE_STEP_M = 50.0          # 要るタイルを数えるときの、見通しの線の上の点の間隔(展望図の鞍部のたどり方と同じ 50m)
NEAR_M = 3000.0             # これより近い所は z14(展望図の NEAR_MAX_M と同じ)
ROUGH_MARGIN_DEG = 0.05     # 粗い見込みで「見える見込み」とする余裕(展望図の MARGINAL_DEG と同じ値)


# ---------------------------------------------------------------- 計算の部分(テストあり)
def apparent_angle_deg(observer_m: float, target_m: float, distance_m: float, k: float = mt.REFRACTION_K) -> float:
    """見かけの仰角(度)。地球の丸みで下がる高さ d²/2R を、大気の屈折で (1-k) 倍にしたものを引く。
    mountain_terrain.apparent_elevation_angle_deg と同じ式(展望図の terrain.angle_deg も同じ)。"""
    drop = (1.0 - k) * distance_m * distance_m / (2.0 * mt.EARTH_RADIUS_M)
    return math.degrees(math.atan2(target_m - observer_m - drop, distance_m))


def clearance_deg(observer_m: float, target_m: float, target_dist_m: float, dists, heights, frac: float = 0.05,
                  k: float = mt.REFRACTION_K) -> float:
    """見通しの判定: 的の見かけの仰角 −(視点と的のあいだの地形の見かけの仰角の最大)。正なら的の頂が地形の上に出る。
    的の手前 frac(5%)より奥の地形は数えない(的そのものの斜面を障害にしないため。展望図の visible_frac と同じ考え方)。
    途中に標高の無い点(nan)があれば nan(判定できない)。"""
    t = apparent_angle_deg(observer_m, target_m, target_dist_m, k)
    best = -math.inf
    for d, h in zip(dists, heights):
        if d >= target_dist_m * (1.0 - frac):
            continue
        if h is None or (isinstance(h, float) and math.isnan(h)):
            return float("nan")
        best = max(best, apparent_angle_deg(observer_m, h, d, k))
    return t - best if best > -math.inf else t


def horizon_at(azimuths, horizon_deg, az: float):
    """terrain_profiles.json の 16 方位の地平線の仰角を、方位 az で線形に補う(どちらかが None なら None)。"""
    n = len(azimuths)
    step = 360.0 / n
    a = (az % 360.0) / step
    i0 = int(math.floor(a)) % n
    i1 = (i0 + 1) % n
    w = a - math.floor(a)
    h0, h1 = horizon_deg[i0], horizon_deg[i1]
    if h0 is None or h1 is None:
        return None
    return h0 * (1 - w) + h1 * w


def rough(fuji_angle: float, horizon: float | None, margin: float = ROUGH_MARGIN_DEG) -> str:
    """粗い見込み: 富士山の見かけの仰角が、その方位の 10km 以内の地平線より margin 以上高ければ「見える見込み」。"""
    if horizon is None:
        return "未確認"
    return "見える見込み" if fuji_angle - horizon >= margin else "隠れる見込み"


# ---------------------------------------------------------------- タイル・視点
def line_points(viewer, target, step_m=LINE_STEP_M):
    from panorama import terrain
    from panorama import geometry
    D, az = geometry.vincenty_inverse(viewer["lat"], viewer["lon"], target["lat"], target["lon"])
    d = np.arange(step_m, D, step_m)
    la, lo = terrain.dest_points(viewer["lat"], viewer["lon"], np.full(len(d), az), d)
    return d, la, lo, D, az


def tiles_on_line(viewer, target, z11, z14):
    """見通しの線(視点 → 富士山)の上の z14(3km まで)・z11(その先)のタイル。→ (要る z11, 要る z14, 足りない z11, 足りない z14)"""
    d, la, lo, _D, _az = line_points(viewer, target)
    near = d <= NEAR_M
    t14 = z14.tiles_for(la[near], lo[near]) | z14.tiles_for(np.array([viewer["lat"]]), np.array([viewer["lon"]]))
    t11 = z11.tiles_for(la[~near], lo[~near]) | z11.tiles_for(np.array([target["lat"]]), np.array([target["lon"]]))
    return t11, t14, {t for t in t11 if not z11.have(*t)}, {t for t in t14 if not z14.have(*t)}


def summit_points():
    p = os.path.join(ROOT, "panorama", "data", "summits.json")
    with open(p, encoding="utf-8") as fh:
        doc = json.load(fh)
    out = {}
    for s in doc.get("summits") or doc.get("points") or []:
        for mid in s.get("mountain_ids") or []:
            out.setdefault(mid, s)
    return out


def viewer_for(m, summits, z14):
    """山頂の視点(展望図の summit_viewer と同じ: 山頂の点の表にあればその点、無ければ MOUNTAINS の座標)。標高は z14 のマスの値。"""
    s = summits.get(m["id"])
    lat, lon, src = (s["lat"], s["lon"], "山頂の点(国土地理院の表)") if s else (m["lat"], m["lon"], "MOUNTAINS の座標")
    ele = z14.sample(np.array([lat]), np.array([lon]))[0]
    return {"lat": lat, "lon": lon, "ele_m": None if np.isnan(ele) else float(ele), "source": src}


HIGH_RADIUS_M = 60.0        # 視点の位置の確かめ: 山頂の点から この半径の中で z14 のいちばん高いマス(山頂の点と標高タイルの頂のずれを見る)
HIGH_STEP_M = 10.0


def highest_near(viewer, z14, radius_m=HIGH_RADIUS_M, step_m=HIGH_STEP_M):
    """山頂の点の近く(半径 radius_m)で z14 のいちばん高い点。→ 視点の dict(無ければ None)"""
    from panorama import terrain
    rs = np.arange(step_m, radius_m + 1e-9, step_m)
    azs = np.arange(0.0, 360.0, 15.0)
    R, A = np.meshgrid(rs, azs)
    la, lo = terrain.dest_points(viewer["lat"], viewer["lon"], A.ravel(), R.ravel())
    la = np.concatenate([[viewer["lat"]], la])
    lo = np.concatenate([[viewer["lon"]], lo])
    h = z14.sample(la, lo)
    if np.all(np.isnan(h)):
        return None
    i = int(np.nanargmax(h))
    from panorama import geometry
    d, _ = geometry.vincenty_inverse(viewer["lat"], viewer["lon"], float(la[i]), float(lo[i]))
    return {"lat": float(la[i]), "lon": float(lo[i]), "ele_m": float(h[i]), "moved_m": round(float(d), 1)}


def osm_viewpoint(m, viewer, z11, z14):
    """手元に保存のある展望地(OpenStreetMap)から、展望図と同じ決まりで 1 つ選ぶ(通信しない)。無ければ None。"""
    from panorama import config, run
    path = os.path.join(config.osm_dir(), f"viewpoints_{m['id']}.json")
    if not os.path.exists(path):
        return None, "保存なし"
    with open(path, encoding="utf-8") as fh:
        elements = json.load(fh)["elements"]
    summit = {"kind": "summit", "id": m["id"], "name": m["name"], "lat": viewer["lat"], "lon": viewer["lon"],
              "summit_point": True, "nominal_ele_m": float(m["elevation_m"]), "osm_used": False}
    vp, _s = run.choose_viewpoint(summit, elements, run.LocalElev(z11, z14))
    if vp is None:
        code, why = run.viewpoint_skip_reason(summit, elements, run.LocalElev(z11, z14))
        return None, why
    ele = z14.sample(np.array([vp["lat"]]), np.array([vp["lon"]]))[0]
    return {"lat": vp["lat"], "lon": vp["lon"], "ele_m": None if np.isnan(ele) else float(ele), "label": vp["label"],
            "dist_m": vp["dist_m"], "az_name": vp["az_name"]}, None


def evaluate(viewer, fuji, elev):
    from panorama import terrain
    r = terrain.evaluate_point(viewer, [fuji], elev)
    vals = {k: float(r["vh"][k][0]) for k in r["vh"]}
    at = float(r["at"][terrain.PRIMARY][0])                 # 見えている高さを決めた地形(いちばん高く見える地形)の距離
    blk = None
    if not math.isnan(at):
        la, lo = terrain.dest_points(viewer["lat"], viewer["lon"], np.array([float(r["az"][0])]), np.array([at]))
        h = elev.at(la, lo, np.array([at]))[0]
        blk = {"dist_km": round(at / 1000.0, 2), "lat": round(float(la[0]), 5), "lon": round(float(lo[0]), 5),
               "ele_m": None if np.isnan(h) else round(float(h), 1)}
    return {"class": r["class"][0], "visible_deg": vals, "saddle_deg": float(r["saddle"][0]) if "saddle" in r else None,
            "missing": {k: int(r["miss"][k][0]) for k in r["miss"]}, "highest_terrain": blk}


# ---------------------------------------------------------------- 本体
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "experiments", "fuji_visible", "results.json"))
    a = ap.parse_args(argv)
    import mountain_weather_core as core
    from panorama import geometry, terrain
    z11 = terrain.Dem(zoom=11, allow_fetch=False)
    z14 = terrain.Dem(zoom=14, allow_fetch=False)
    elev = terrain.Elev(z11, z14)
    M = core.MOUNTAINS
    fm = next(m for m in M if m["id"] == FUJI_ID)
    fuji = {"lat": fm["lat"], "lon": fm["lon"], "ele_m": float(fm["elevation_m"]), "id": FUJI_ID, "name": fm["name"]}
    with open(os.path.join(ROOT, "terrain_profiles.json"), encoding="utf-8") as fh:
        prof = json.load(fh)
    summits = summit_points()
    rows = []
    for m in M:
        if m["id"] == FUJI_ID:
            continue
        v = viewer_for(m, summits, z14)
        D, az = geometry.vincenty_inverse(v["lat"], v["lon"], fuji["lat"], fuji["lon"])
        t11, t14, miss11, miss14 = tiles_on_line(v, fuji, z11, z14)
        p = prof["profiles"].get(m["name"])
        fa = apparent_angle_deg(float(m["elevation_m"]), fuji["ele_m"], D)
        hz = horizon_at(p["azimuths_deg"], p["horizon_deg"], az) if p else None
        row = {"id": m["id"], "name": m["name"], "region": m.get("region"), "elevation_m": m["elevation_m"],
               "dist_km": round(D / 1000.0, 1), "az_deg": round(az, 1), "az_name": _az_name(az),
               "viewer_source": v["source"], "viewer_ele_m": v["ele_m"],
               "tiles": {"z11_needed": len(t11), "z14_needed": len(t14), "z11_missing": len(miss11), "z14_missing": len(miss14)},
               "fuji_angle_deg": round(fa, 3), "horizon10km_deg": None if hz is None else round(hz, 3), "rough": rough(fa, hz)}
        if v["ele_m"] is not None and not miss11 and not miss14:
            e = evaluate(v, fuji, elev)
            row.update(tile_class=e["class"], tile_detail=e, result=_result(e["class"]), certainty="タイルで計算")
            hi = highest_near(v, z14)
            if hi and hi["moved_m"] > 0:
                eh = evaluate(hi, fuji, elev)
                row["highest_near"] = {**hi, "class": eh["class"], "result": _result(eh["class"])}
        else:
            row.update(tile_class=None, result=row["rough"] if row["rough"] != "未確認" else "未確認",
                       certainty="粗い" if row["rough"] != "未確認" else "未確認")
        vp, why = osm_viewpoint(m, v, z11, z14)
        if vp:
            vt11, vt14, vm11, vm14 = tiles_on_line(vp, fuji, z11, z14)
            vrow = {"label": vp["label"], "dist_from_summit_m": vp["dist_m"], "dir_from_summit": vp["az_name"],
                    "lat": vp["lat"], "lon": vp["lon"], "ele_m": vp["ele_m"],
                    "tiles_missing": len(vm11) + len(vm14)}
            if vp["ele_m"] is not None and not vm11 and not vm14:
                e = evaluate(vp, fuji, elev)
                vrow.update(tile_class=e["class"], tile_detail=e, result=_result(e["class"]), certainty="タイルで計算")
            else:
                vrow.update(result="未確認", certainty="未確認")
            row["viewpoint"] = vrow
        else:
            row["viewpoint"] = None
            row["viewpoint_note"] = why
        rows.append(row)
        print(f"{m['id']} {m['name']}: {row['result']}({row['certainty']})・{row['dist_km']}km・足りないタイル z11 {len(miss11)} / z14 {len(miss14)}"
              + (f"・展望地 {row['viewpoint']['label']}: {row['viewpoint']['result']}" if row.get("viewpoint") else ""))
    all11, all14 = set(), set()
    for m in M:
        if m["id"] == FUJI_ID:
            continue
        v = viewer_for(m, summits, z14)
        t11, t14, miss11, miss14 = tiles_on_line(v, fuji, z11, z14)
        all11 |= miss11
        all14 |= miss14
    out = {"experiment": "fuji_visible", "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "fuji": fuji, "params": {"refraction_k": mt.REFRACTION_K, "earth_radius_m": mt.EARTH_RADIUS_M, "eye_m": terrain.EYE_M,
                                    "near_m": NEAR_M, "line_step_m": LINE_STEP_M, "rough_margin_deg": ROUGH_MARGIN_DEG,
                                    "terrain_profiles": prof["params"]},
           "missing_tiles_total": {"z11": len(all11), "z14": len(all14)},
           "attribution": "地形: 国土地理院 地理院タイル(標高タイル)を加工して作成。山頂の点: 「日本の主な山岳標高」(国土地理院)をもとに作成。展望地: © OpenStreetMap contributors(ODbL)",
           "rows": rows}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("書いた:", a.out, "・全部の山で足りないタイル(重なりを除く) z11", len(all11), "/ z14", len(all14))
    return 0


def _result(cls):
    return {"見える": "見える", "隠れる": "見えない", "きわどい": "きわどい", "判定できない": "未確認"}.get(cls, cls)


def _az_name(az):
    names = ["北", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東", "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西"]
    return names[int((az % 360) / 22.5 + 0.5) % 16]


if __name__ == "__main__":
    sys.exit(main())
