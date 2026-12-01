"""実験: 76 座でない地点(一時的な地点。保存しない・id は null)から、地形だけの展望図を 1 枚作る(2026-12-01)。

使い方:
  ./venv/Scripts/python.exe -X utf8 experiments/panorama_adhoc/adhoc_point.py --name 武甲キャンプ場
      --lat 35.99091289293749 --lon 139.10337369578113 --elevation 217 --out out/panorama/adhoc_bukou_terrain.html

- 76 座の展望図の流れ(panorama.run.make_panorama)は呼ばない。展望地(OpenStreetMap)は探さない。富士山の方角で開く決まりも使わない。
- 標高タイルは足りない分だけ取る(terrain_cache/。76 座と同じ置き場)。図の地形の計算は保存しない(cache/panorama/parts/ に書かない)。
- 名前: 76 座と同じ辞書(大 = 百名山・中 = 76 座・小 = 輪郭の山)に加え、panorama/data/local/temporary_point_names.json の山は、
  見える(または、きわどい)ときに必ず名前を出す(格は「小」。色は 76 座の青にしない)。
- 視点の高さ: 図は標高タイルの値(+ 目の高さ)を使う。渡した標高は報告に並べて出すだけ。
- 開いたときの方角(2026-12-01 利用者の決定): 辞書の山が見えればその方角、無ければ 45° の幅で輪郭の平均がいちばん高い方角。
  45° の幅で輪郭の平均がいちばん低い方角は、開く向きには使わず「いちばん開けている方角」として図の枠の中に 1 行出す。
- 縦の強調(案 A、--v-exag auto): 開く方角 ±45° の輪郭のいちばん高い所が 8° 以上なら 1.0 倍・「広く」で開く、未満なら 1.5 倍
  (2026-12-02 利用者の決定で、全方位から開く方角 ±45° に変えた。一時的な地点の図だけ。76 座は変えない)。
- --date を付けると、その日の 6・8・10・12 時の天気を重ねる(76 座と同じ予報の取り方)。視点が谷底なので雲海の帯は出さない。
  辞書の山(武甲山)は予報の地点に入れ、山頂の高さの雲量を図(名前の横の「雲 NN%」と、山にかかる雲)と枠の中の 1 行に出す。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from panorama import draw, names, run, terrain, weather  # noqa: E402

LOCAL_NAMES = os.path.join(ROOT, "panorama", "data", "local", "temporary_point_names.json")
TERRAIN_ONLY_TEXT = "地形だけの計算。木や建物は入っていない"
NO_SEA_TEXT = "雲海の帯は出していない"
HOURS = (6, 8, 10, 12)
DEFAULT_HOUR = 8
OPEN_ORDER = ("named_local", "skyline_window_high")
STEEP_DEG = 8.0      # 案 A(2026-12-01 利用者の決定): 輪郭のいちばん高い所がこれ以上なら 1.0 倍・「広く」で開く(保存済みの 76 座 9 座は最大 5.5°)
STEEP_HALF_DEG = 45.0  # 案 A の「いちばん高い所」を測る範囲: 開く方角 ±45°(2026-12-02 利用者の決定。それまでは全方位)
WINDOW_DEG = 45.0     # 「標準」の幅(draw.open_dirs の "45" と同じ)


def load_local_names(path=LOCAL_NAMES):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["mountains"]


def local_materials(local, materials):
    """辞書の山のうち「日本の主な山岳標高」に無い山(point を持つ)を、材料の形にして返す(一時的な地点の図だけで使う)。"""
    have = {m["id"] for m in materials}
    out = []
    for e in local:
        pt = e.get("point")
        if not pt:
            continue
        mid = f"local:{e['display']}"
        if mid in have:
            continue
        out.append({"src": "local", "id": mid, "name": e["display"], "ele_m": float(pt["ele_m"]), "lat": float(pt["lat"]),
                    "lon": float(pt["lon"]), "variants": {e["display"]}})
    return out


def forced_ids(materials, local):
    """辞書の山に当たる材料の id → 呼び名。"""
    out = {}
    ids = {m["id"] for m in materials}
    for e in local:
        if e.get("point"):
            if f"local:{e['display']}" in ids:          # local_materials で材料に足したときだけ
                out[f"local:{e['display']}"] = e["display"]
            continue
        k = e["material"]
        for m in materials:
            if (m.get("src") == "gsi1003" and m["name"] == k["name"] and int(round(m["ele_m"])) == int(k["ele_m"])
                    and m.get("pref") == k["pref"]):
                out[m["id"]] = e["display"]
    return out


def figure_parts_adhoc(v, ctx, forced, must_names=()):
    """terrain.figure_parts と同じ。違いは、forced の山を(見える・きわどいとき)小の名前に足すことだけ。"""
    materials, marks, elev, z11, z14 = ctx["materials"], ctx["marks"], ctx["elev"], ctx["z11"], ctx["z14"]
    place = {"lat": v["lat"], "lon": v["lon"]}
    targets = terrain.candidates(place, materials, exclude_ids=set(), max_m=terrain.FAR_M)
    res = terrain.evaluate_place(place, targets, elev, z14)
    rows = terrain.rows_for(res, targets, marks)
    for r in rows:
        if r["id"] in forced:
            r["display"] = forced[r["id"]]
    viewer = dict(place, ele_m=res["viewer_ele_m"])
    delev = terrain.DrawElev3(z11, z14)
    azs = np.round(np.arange(0.0, 360.0 + 1e-9, terrain.SKY_AZ_STEP), 4)
    sky = terrain.split_skyline(viewer, delev, azs % 360.0)
    sky["az"] = azs
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    minor = terrain.choose_minor(rows, named, 0.0, 360.0, sky, 1)
    forced_rows = [r for r in rows if r["id"] in forced]
    for r in forced_rows:
        if r["class"] in ("見える", "きわどい") and r not in minor and r not in named:
            minor.append(r)
    peaks = terrain.figure_peaks_v3(viewer, delev, sky, rows, 0.0, 360.0, minor, names.figure_labels)
    must_rows = {r["id"] for r in rows if r["display"] in must_names}
    for p in peaks:
        if p["row_id"] in forced or p["row_id"] in must_rows:
            p["must_name"] = True      # 「広く」でも名前を出す(draw.layout_names)
    return {"v": v, "viewer": viewer, "rows": rows, "sky": sky, "peaks": peaks}, forced_rows


def _window_mean(az, val, center, width):
    d = np.abs(((az - center) + 180.0) % 360.0 - 180.0)
    return float(np.mean(val[d <= width / 2.0]))


def steep_max(sky_az, sky_top, center_az, half=STEEP_HALF_DEG):
    """案 A の判定に使う輪郭のいちばん高い所(開く方角 center_az の ±half の範囲)。(角度, 方位) を返す。"""
    az = np.asarray(sky_az, dtype=float) % 360.0
    top = np.asarray(sky_top, dtype=float)
    d = np.abs(((az - center_az) + 180.0) % 360.0 - 180.0)
    idx = np.flatnonzero(d <= half)
    j = int(idx[np.argmax(top[idx])])
    return float(top[j]), float(az[j])


def open_candidates(parts, forced_rows):
    """開いたときの方角の候補(提案用。どれも図の地形の値から計算)。"""
    sky = parts["sky"]
    az = np.asarray(sky["az"])[:-1] % 360.0
    top = np.asarray(sky["ang"])[:-1, -1]
    centers = np.arange(0.0, 360.0, 1.0)
    means = np.array([_window_mean(az, top, c, WINDOW_DEG) for c in centers])
    out = {}
    j = int(np.argmax(top))
    out["skyline_peak"] = {"az": float(az[j]), "rule": f"輪郭がいちばん高い方角(見上げ角 {top[j]:.1f}°)"}
    k = int(np.argmax(means))
    out["skyline_window_high"] = {"az": float(centers[k]),
                                  "rule": f"45° の幅で輪郭の平均がいちばん高い方角(平均 {means[k]:.1f}°)"}
    k = int(np.argmin(means))
    out["skyline_window_low"] = {"az": float(centers[k]),
                                 "rule": f"45° の幅で輪郭の平均がいちばん低い方角(開けた方角。平均 {means[k]:.1f}°)"}
    vis = [r for r in forced_rows if r["class"] in ("見える", "きわどい")]
    if vis:
        r = max(vis, key=lambda r: r["vh_deg"])
        out["named_local"] = {"az": float(r["az"]), "rule": f"辞書の山({r['display']})の方角"}
    return out


def weather_scenes(parts, forced_rows, ctx, day, summit_names=None):
    """76 座と同じ予報の取り方で、その日の 6・8・10・12 時の場面を作る。雲海の帯は外す。
    名前の出る山(大・中)に加え、見える辞書の山を予報の地点に入れる(山頂の雲量を図に出すため)。"""
    import mountain_weather_core as core
    pts = {}
    for p in parts["peaks"]:
        if p["tier"] in ("大", "中"):
            row = next(r for r in parts["rows"] if r["id"] == p["row_id"])
            pts[p["row_id"]] = terrain.peak_point(row, ctx["materials_by_id"])
    parts["points"] = pts
    mountains = weather.figure_mountains(parts)
    vis_ids = {r["id"] for r in forced_rows if r["class"] in ("見える", "きわどい")}
    for p in parts["peaks"]:
        if p["row_id"] in vis_ids:
            m = ctx["materials_by_id"][p["row_id"]]
            mountains.append({"key": p["row_id"], "label": p["label"], "lat": m["lat"], "lon": m["lon"],
                              "elev_m": float(m["ele_m"]), "az": p["az"] % 360.0, "dist_km": p["dist_km"],
                              "fig_az": p["az"], "draw_angle": p["draw_angle"]})
    states = weather.make_states(day, HOURS)
    default = weather.state_of(f"{day}T{DEFAULT_HOUR:02d}:00")
    core.configure_open_meteo_pacing(True)
    v = parts["v"]
    weather.CTX = weather.FetchContext(allow_fetch=True, main_point=(v["lat"], v["lon"]))
    obs = parts["viewer"]["ele_m"] + terrain.EYE_M
    scenes = weather.scene_set(v["lat"], v["lon"], day, states, obs, (v["lat"], v["lon"]), mountains)
    removed = 0
    for sc in scenes.values():
        if sc is not None:
            removed += len(sc.get("sea_bands") or [])
            sc["sea_bands"] = []
    ok = {st: sc for st, sc in scenes.items() if sc is not None and sc["viewer"]["summary"] is not None}
    summit, lines = {}, []
    shown = {p["row_id"] for p in parts["peaks"]}
    if summit_names:
        targets = [r for r in parts["rows"] if r["display"] in summit_names and r["id"] in shown]
        targets.sort(key=lambda r: list(summit_names).index(r["display"]))
    else:
        targets = [r for r in forced_rows if r["id"] in vis_ids]
    for r in targets:
        vals = []
        for st, _, h in states:
            if h is None:
                continue
            sc = ok.get(st)
            row = None if sc is None else next((x for x in sc["rows"] if x["key"] == r["id"]), None)
            c = None if row is None else row.get("summit_cloud")
            summit.setdefault(r["display"], {})[h[-5:]] = None if c is None else round(float(c), 1)
            vals.append(f"{int(h[-5:-3])}時 " + ("予報なし" if c is None else f"{float(c):.0f}%"))
        lines.append(f"{r['display']}の山頂({r['ele_m']:.0f}m)の高さの雲量: " + "・".join(vals)
                     + f"(雲量 {run.clouds_start_pct():g}% 以上で山頂に雲を描く)")
    return {"states": states, "scenes": ok, "default": default if default in ok else weather.TERRAIN,
            "summit": summit, "summit_lines": lines, "calls": weather.CTX.calls, "sea_removed": removed}


LOS_FRACS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)   # 視線に沿って取る点(視点から的までの距離の割合。仮)
LOS_HAZY_PCT = 30.0      # 判定の値がこれ以上なら「かすむ」(仮の値)
LOS_HIDDEN_PCT = 70.0    # これ以上なら「隠れる」(仮の値)
LEVEL_GAP_M = 1000.0     # 雲量の段のあいだがこれより広い所は「段のあいだ(分からない)」の印(仮)
OVERCAST_NEAR_M = 3000.0 # 空一面の低い雲を重ねる手前の端(図の最初の層の区切り 3km。雲の底の高さは分からないので目安)
LOW_CLOUD_TOP_M = 3000.0 # 低層雲の上端の目安(診断モードの説明「低層雲は高度約3kmまで(目安)」と同じ)
MODEL_GROUND_FILE = os.path.join(ROOT, "cache", "panorama", "model_ground.json")


def los_class(v):
    if v is None:
        return "分からない"
    return "隠れる" if v >= LOS_HIDDEN_PCT else "かすむ" if v >= LOS_HAZY_PCT else "見える"


def model_ground(lat, lon, model="ecmwf_ifs025"):
    """予報のモデルの地面の高さ(格子の平均。Open-Meteo に elevation=nan で問い合わせる)と、その格子の点。保存して使い回す。"""
    key = f"{model}_{lat:.4f}_{lon:.4f}"
    saved = {}
    try:
        with open(MODEL_GROUND_FILE, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        pass
    if key in saved:
        return saved[key]
    import requests
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=30,
                     params={"latitude": lat, "longitude": lon, "models": model, "elevation": "nan",
                             "hourly": "surface_pressure", "forecast_days": 1})
    r.raise_for_status()
    d = r.json()
    saved[key] = {"ground_m": float(d["elevation"]), "grid": [d["latitude"], d["longitude"]], "model": model}
    os.makedirs(os.path.dirname(MODEL_GROUND_FILE), exist_ok=True)
    with open(MODEL_GROUND_FILE, "w", encoding="utf-8") as fh:
        json.dump(saved, fh, ensure_ascii=False, indent=1)
    return saved[key]


def valid_levels(hourly, idx, ground_m):
    """気圧面の (高さ, 雲量)(低い順)。モデルの地面より下の面は使わない。"""
    import mountain_weather_core as core
    pts = core.level_profile(hourly, "cloudcover", idx) or []
    return [(float(z), float(c)) for z, c in pts if ground_m is None or z >= ground_m]


def interp(levels, alt):
    """線形補間(端より外は端の値。本体の interp_at_altitude と同じ考え方)。面が無ければ None。"""
    if not levels:
        return None
    if alt <= levels[0][0]:
        return levels[0][1]
    if alt >= levels[-1][0]:
        return levels[-1][1]
    for (z0, c0), (z1, c1) in zip(levels, levels[1:]):
        if z0 <= alt <= z1:
            return c0 + (c1 - c0) * (alt - z0) / (z1 - z0)
    return None


def interval_of(levels, alt):
    """alt が入る段のあいだ(下の面, 上の面)。端より外は (None, 端) / (端, None)。"""
    zs = [z for z, _ in levels]
    if not zs or alt < zs[0]:
        return (None, zs[0] if zs else None)
    for z0, z1 in zip(zs, zs[1:]):
        if z0 <= alt <= z1:
            return (z0, z1)
    return (zs[-1], None)


def los_clouds(lv_viewer, lv_target, viewer_m, target_m, fracs=LOS_FRACS):
    """視点から的(高さ target_m)への視線の途中の雲(2026-12-02 利用者の決まり)。
    - 視線の点の高さは距離で按分(地球の丸みは入れない)。その高さの雲量を、視点の地点と的の地点の値(モデルの地面より下の面は
      除いた気圧面の線形補間)から、距離の割合で按分する。
    - 高さの段のあいだごとに 1 つの値(その段の中の最大)にまとめ、段どうしを重ね合わせる: 100 ×(1 − Π(1 − 値/100))。
    返り値: {"points", "groups", "combined"}。"""
    pts = []
    for f in fracs:
        alt = viewer_m + (target_m - viewer_m) * f
        cv, ct = interp(lv_viewer, alt), interp(lv_target, alt)
        c = None if cv is None or ct is None else (1.0 - f) * cv + f * ct
        iv = interval_of(lv_viewer, alt)
        gap = iv[0] is not None and iv[1] is not None and iv[1] - iv[0] > LEVEL_GAP_M
        pts.append({"f": f, "alt": round(alt), "viewer": None if cv is None else round(cv, 1),
                    "target": None if ct is None else round(ct, 1), "value": None if c is None else round(c, 1),
                    "interval": [None if x is None else round(x) for x in iv], "gap": gap})
    groups = {}
    for p in pts:
        k = tuple(p["interval"])
        if p["value"] is not None:
            groups[k] = max(groups.get(k, 0.0), p["value"])
    t = 1.0
    for v in groups.values():
        t *= 1.0 - v / 100.0
    comb = None if not groups else round(100.0 * (1.0 - t), 1)
    return {"points": pts, "groups": [{"interval": list(k), "max": v} for k, v in groups.items()], "combined": comb}


def judge(los, low_pct, viewer_m, target_m, low_top_m=LOW_CLOUD_TOP_M):
    """判定(2026-12-02 利用者の決まり): 視点が低い雲の層より下にあり、的がその上にあるときは、視点の低層雲%と視線の値の大きいほう。
    層の上端は LOW_CLOUD_TOP_M の目安。層の下端は分からないので、視点が層の中にいるときも「下にある」として扱う。"""
    use_low = low_pct is not None and viewer_m < low_top_m < target_m
    vals = [v for v in (los["combined"], low_pct if use_low else None) if v is not None]
    v = max(vals) if vals else None
    return {"value": v, "class": los_class(v), "used_low": use_low,
            "by": ("低層雲%" if use_low and low_pct is not None and (los["combined"] is None or low_pct > los["combined"])
                   else "視線")}


def facing_mid(parts, ctx, az, dist_m, summit_angle, step_m=25.0):
    """こちら向きの斜面の、見上げる角度が山頂の半分あたりに見える地表の点(山の内部の点ではない)。
    視点から山の方角に地形をたどり、見えている地表の点(手前のどの点より角度が高い点)のうち、角度が山頂の半分にいちばん近い点。
    返り値: {"lat","lon","ele_m","dist_m","angle"} or None。"""
    v = parts["viewer"]
    obs = v["ele_m"] + terrain.EYE_M
    el = terrain.DrawElev3(ctx["z11"], ctx["z14"])
    ds = np.arange(step_m * 4, dist_m, step_m)
    if len(ds) == 0:
        return None
    la, lo = terrain.dest_points(v["lat"], v["lon"], np.full(ds.shape, az), ds)
    h = np.asarray(el.at(la, lo, ds), dtype=float)
    ang = np.array([terrain.angle_deg(obs, float(hh), float(d)) for hh, d in zip(h, ds)])
    run_max = np.maximum.accumulate(np.where(np.isfinite(ang), ang, -90.0))
    vis = np.where(np.isfinite(ang) & (ang >= run_max - 1e-9))[0]
    if len(vis) == 0:
        return None
    k = vis[int(np.argmin(np.abs(ang[vis] - summit_angle / 2.0)))]
    return {"lat": float(la[k]), "lon": float(lo[k]), "ele_m": float(h[k]), "dist_m": float(ds[k]), "angle": float(ang[k])}


def los_apply(parts, ctx, wx, day, names_):
    """名前の出る山(予報の地点のある山)のうち names_ の山について、時刻ごとに山頂と中腹への視線の雲を判定し、
    場面の行に名前のうすさ(かすむ・隠れる)を書き、視点の低層雲%が高い時刻は場面に空一面の低い雲(overcast)を書く。返り値: {山: {時刻: {...}}}。"""
    from panorama import clouds
    v = parts["viewer"]
    obs = v["ele_m"] + terrain.EYE_M
    camp_g = model_ground(v["lat"], v["lon"])["ground_m"]
    out = {}
    for p in parts["peaks"]:
        if p["label"] not in names_:
            continue
        row = next(r for r in parts["rows"] if r["id"] == p["row_id"])
        pt = (parts.get("points") or {}).get(p["row_id"])
        if pt is None:
            m = ctx["materials_by_id"][p["row_id"]]
            pt = {"lat": m["lat"], "lon": m["lon"], "elev_m": float(m["ele_m"])}
        dist_m = row["dist_km"] * 1000.0
        mid = facing_mid(parts, ctx, row["az"], dist_m, row["summit_angle"])
        top_g = model_ground(pt["lat"], pt["lon"])["ground_m"]
        mid_g = model_ground(mid["lat"], mid["lon"])["ground_m"] if mid else None
        res = {"summit_m": pt["elev_m"], "mid": mid, "model_ground": {"viewer": camp_g, "summit": top_g, "mid": mid_g}, "hours": {}}
        for st, sc in wx["scenes"].items():
            hour = next(h for s2, _, h in wx["states"] if s2 == st)
            vf = weather.get_fc(v["lat"], v["lon"], day, [hour])
            tf = weather.get_fc(pt["lat"], pt["lon"], day, [hour])
            iv, it = weather.idx_of(vf, hour), weather.idx_of(tf, hour)
            low = weather.point_summary(vf, iv)["low"]
            lv_v = valid_levels(vf, iv, camp_g)
            s_ = los_clouds(lv_v, valid_levels(tf, it, top_g), obs, pt["elev_m"])
            js = judge(s_, low, obs, pt["elev_m"])
            jm, m_ = None, None
            if mid:
                mf = weather.get_fc(mid["lat"], mid["lon"], day, [hour])
                im = weather.idx_of(mf, hour)
                m_ = los_clouds(lv_v, valid_levels(mf, im, mid_g), obs, mid["ele_m"])
                jm = judge(m_, low, obs, mid["ele_m"])
            worst = max([j for j in (js, jm) if j], key=lambda j: j["value"] if j["value"] is not None else -1)
            res["hours"][hour[-5:]] = {"low": low, "summit": {"combined": s_["combined"], **js},
                                       "mid": None if jm is None else {"combined": m_["combined"], **jm}}
            srow = next((x for x in sc["rows"] if x["key"] == p["row_id"]), None)
            if srow is None or worst["value"] is None:
                continue
            if worst["class"] in ("かすむ", "隠れる"):
                srow["name_opacity"] = min(srow.get("name_opacity", 1.0), clouds.name_opacity(worst["value"]))
        out[p["label"]] = res
    # 空一面の低い雲: 視点の低層雲%が「かすむ」のしきい値以上の時刻は、OVERCAST_NEAR_M より先の景色と空に一様に重ねる
    # (山だけを包む雲の形は予報に根拠がないので使わない。2026-12-02 利用者の決定)
    for st, sc in wx["scenes"].items():
        hour = next(h for s2, _, h in wx["states"] if s2 == st)
        vf = weather.get_fc(v["lat"], v["lon"], day, [hour])
        low = weather.point_summary(vf, weather.idx_of(vf, hour))["low"]
        if low is not None and low >= LOS_HAZY_PCT and v["ele_m"] < LOW_CLOUD_TOP_M:
            sc["overcast"] = {"c": float(low), "near_m": OVERCAST_NEAR_M,
                              "tt": f"空一面の低い雲(キャンプ場の低層雲 {low:.0f}%)。{OVERCAST_NEAR_M / 1000:g}km より先と空に重ねた目安"}
    return out


def los_lines(los, name_, states):
    """図の枠の中の 3 行(山の見え方・キャンプ場の低層雲・注意)。"""
    r = los.get(name_)
    if not r:
        return []
    hs = [h[-5:] for _, _, h in states if h]
    def cls(j):
        return "—" if j is None else j["class"]
    a = "・".join(f"{int(h[:2])}時 山頂 {cls(r['hours'][h]['summit'])}/中腹 {cls(r['hours'][h]['mid'])}"
                 for h in hs if h in r["hours"])
    b = "・".join(f"{int(h[:2])}時 {r['hours'][h]['low']:.0f}%" for h in hs if h in r["hours"])
    return [f"{name_}の見え方(視線の途中の雲から): {a}",
            f"キャンプ場の低層雲(空全体の見た目): {b}",
            f"低層雲が {LOS_HAZY_PCT:g}% 以上の時刻は、空一面の低い雲として、{OVERCAST_NEAR_M / 1000:g}km より先の景色と空に"
            f"灰色を一様に重ねた(濃さは低層雲%。雲の底の高さは予報では分からない)",
            f"高さの段のあいだの雲量は推定。しきい値({LOS_HAZY_PCT:g}%・{LOS_HIDDEN_PCT:g}%)は仮の値"]


def skyline_max_info(parts):
    """輪郭のいちばん高い所の方位と見上げる角度、その方位(±2°)で輪郭を作っている山(見える山のうち、見上げる角度が輪郭に近い順)。"""
    sky = parts["sky"]
    az = np.asarray(sky["az"])[:-1] % 360.0
    top = np.asarray(sky["ang"])[:-1, -1]
    j = int(np.argmax(top))
    a0, t0 = float(az[j]), float(top[j])
    near = []
    for r in parts["rows"]:
        d = abs(((r["az"] - a0) + 180.0) % 360.0 - 180.0)
        if d <= 2.0 and r["class"] in ("見える", "きわどい"):
            near.append({"name": r["display"], "az": round(r["az"], 1), "dist_km": round(r["dist_km"], 2),
                         "summit_angle": round(r["summit_angle"], 2), "gap_deg": round(t0 - r["summit_angle"], 2)})
    near.sort(key=lambda x: abs(x["gap_deg"]))
    return {"az": round(a0, 1), "dir": draw.dir_name(a0), "angle": round(t0, 2), "peaks_near": near[:3]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="一時的な地点から地形だけの展望図を作る(実験)")
    ap.add_argument("--name", required=True)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--elevation", type=float, required=True, help="渡された標高(m)。報告に並べるだけ")
    ap.add_argument("--v-exag", default="auto",
                    help="縦の強調(縦は横の何倍か)。auto(既定): 案 A(開く方角 ±45° の輪郭のいちばん高い所が 8° 以上なら 1.0 倍で「広く」で開く、"
                         "それ未満は 1.5 倍で従来の開き方)。数を渡すとその倍率(開き方は従来)")
    ap.add_argument("--open-deg", type=int, choices=(90, 45, 20), help="せまい画面で開く縮尺を決める(既定は上の auto に従う)")
    ap.add_argument("--date", help="天気を重ねる日(YYYY-MM-DD)。省くと地形だけ")
    ap.add_argument("--open-toward", help="開く方角をこの山(図に名前の出る山の呼び名)の方角にする。例: 富士山")
    ap.add_argument("--must", nargs="*", help="必ず名前を出す山の呼び名(76 座・百名山・一時的な辞書の山)。省くと一時的な辞書の山すべて")
    ap.add_argument("--los", nargs="*", help="視線の途中の雲で見え方を判定する山(名前の出る山の呼び名)。例: 富士山 毛無山")
    ap.add_argument("--los-line", help="見え方を図の枠の中に 1 行で書く山。例: 富士山")
    ap.add_argument("--summit-cloud", nargs="*", help="山頂の高さの雲量を 1 行で出す山の呼び名。省くと一時的な辞書の山")
    ap.add_argument("--no-sea-reason", default="視点が谷底のため", help="雲海の帯を出さない理由(図の枠の中の行に括弧で付ける)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", help="数値の報告(JSON)の保存先")
    ap.add_argument("--sun-days", nargs="*", help="(実験)太陽が稜線を越える時刻と場所を計算して、図に印と枠の中の 1 行を足す日"
                                                  "(YYYY-MM-DD)。省くと何もしない")
    ap.add_argument("--sun-ref", help="(実験)太陽の出る方位を、この山(図に名前の出る山の呼び名)の方角と比べる。例: 富士山")
    ap.add_argument("--sky-out", help="(実験)空の輪郭(方位・見上げる角度・距離)を JSON に保存する先")
    a = ap.parse_args(argv)
    t0 = time.time()
    v = {"kind": "summit", "id": None, "name": a.name, "lat": a.lat, "lon": a.lon, "osm_used": False,
         "temporary": True}
    ctx, gsi_file = run.build_context()
    stats = {"tiles_fetched": 0, "tiles_needed": 0, "tiles_sec": 0.0, "tiles_failed": 0}
    run.ensure_tiles([v], stats)
    local = load_local_names()
    if a.must is not None:
        local = [e for e in local if e["display"] in a.must]
    extra_mats = local_materials(local, ctx["materials"])
    ctx["materials"] = ctx["materials"] + extra_mats
    ctx["materials_by_id"] = {m["id"]: m for m in ctx["materials"]}
    forced = forced_ids(ctx["materials"], local)
    t1 = time.time()
    parts, forced_rows = figure_parts_adhoc(v, ctx, forced, must_names=tuple(a.must or ()))
    parts_sec = time.time() - t1
    sky_max = float(np.max(np.asarray(parts["sky"]["ang"])[:, -1]))
    cands = open_candidates(parts, forced_rows)
    if a.open_toward:
        hit = [p for p in parts["peaks"] if p["label"] == a.open_toward]
        if hit:
            cands["toward"] = {"az": float(hit[0]["az"]) % 360.0, "rule": f"{a.open_toward}の方角(利用者の指定)"}
    used = "toward" if "toward" in cands else next(k for k in OPEN_ORDER if k in cands)
    rule = cands[used]
    steep_deg, steep_az = steep_max(parts["sky"]["az"], np.asarray(parts["sky"]["ang"])[:, -1], rule["az"])
    if a.v_exag == "auto":
        steep = steep_deg >= STEEP_DEG
        v_exag, open_deg = (1.0, 90) if steep else (1.5, None)
        where = f"開く方角 ±{STEEP_HALF_DEG:g}° の輪郭のいちばん高い所 {steep_deg:.1f}°"
        exag_rule = (f"{where} が {STEEP_DEG:g}° 以上なので、強調なし(1.0 倍)・「広く」で開く" if steep
                     else f"{where} が {STEEP_DEG:g}° 未満なので、76 座と同じ 1.5 倍")
    else:
        v_exag, open_deg, exag_rule = float(a.v_exag), None, f"縦の強調を {float(a.v_exag):g} 倍に指定"
    if a.open_deg:
        open_deg = a.open_deg
    low = cands["skyline_window_low"]
    open_line = f"いちばん開けている方角: {draw.dir_name(low['az'])}(方位 {low['az']:.0f}°。{low['rule']})"
    tile_ele = float(parts["viewer"]["ele_m"])
    extra = [TERRAIN_ONLY_TEXT, open_line, f"縦の強調: {exag_rule}"]
    sun = None
    if a.sun_days:
        import sun_skyline  # 同じフォルダ(experiments/panorama_adhoc)
        sky_az, sky_top = np.asarray(parts["sky"]["az"]), np.asarray(parts["sky"]["ang"])[:, -1]
        ref = next((float(p["az"]) % 360.0 for p in parts["peaks"] if a.sun_ref and p["label"] == a.sun_ref), None)
        sun = [sun_skyline.skyline_events(a.lat, a.lon, d, sky_az, sky_top, ref_az=ref) for d in a.sun_days]
        extra += [sun_skyline.event_line(a.name, ev) for ev in sun]
    if a.sky_out:
        sk = parts["sky"]
        with open(a.sky_out, "w", encoding="utf-8") as fh:
            json.dump({"point": {"name": a.name, "lat": a.lat, "lon": a.lon}, "viewer_ele_m": float(parts["viewer"]["ele_m"]),
                       "az": [round(float(x), 2) for x in sk["az"]],
                       "top_deg": [round(float(x), 3) for x in np.asarray(sk["ang"])[:, -1]],
                       "top_dist_m": [None if not np.isfinite(x) else round(float(x)) for x in np.asarray(sk["dist"])[:, -1]],
                       "far_top_deg": [None if not np.isfinite(x) else round(float(x), 3) for x in np.asarray(sk["far_top"])],
                       "peaks": [{"label": p["label"], "tier": p["tier"], "az": round(float(p["az"]) % 360.0, 2)}
                                 for p in parts["peaks"]]}, fh, ensure_ascii=False)
    wx = None
    if a.date:
        wx = weather_scenes(parts, forced_rows, ctx, a.date, summit_names=a.summit_cloud)
        states, ok, default = wx["states"], wx["scenes"], wx["default"]
        extra += [NO_SEA_TEXT + (f"({a.no_sea_reason})" if a.no_sea_reason else "")] + wx["summit_lines"]
        if a.los:
            los = los_apply(parts, ctx, wx, a.date, a.los)
            wx["los"] = los
            if a.los_line:
                extra += los_lines(los, a.los_line, states)
        title = f"{a.name}からの展望と雲({a.date})"
        suffix = {st: (f"・{int(h[-5:-3])} 時" if h else "・地形だけ") for st, _, h in states}
        notes = draw.state_notes(states, ok, weather.sunrise_from_main_cache(a.lat, a.lon, a.date))
        legend = run.clouds_start_pct()
        legend_html = draw.legend(legend)
        fc_text = f"{a.date} の予報(Open-Meteo。気象庁 MSM、無い時間は ECMWF)。予報にもとづく目安です。"
    else:
        states, ok, default = weather.make_states("2000-01-01", ()), {}, weather.TERRAIN   # 「地形だけ」だけ
        title = f"{a.name}からの展望(地形だけ)"
        suffix, notes, legend_html, fc_text = {weather.TERRAIN: ""}, {}, "", ""
    svg, ch, _st, banners = draw.render_figure(parts, ok, states, default, title,
                                               seed_key=f"adhoc-{a.lat:.5f}-{a.lon:.5f}", v_exag=v_exag)
    if sun:
        import sun_skyline  # 同じフォルダ(experiments/panorama_adhoc)
        svg = sun_skyline.svg_marks(svg, ch, sun, terrain.PX360, v_exag)
    intro = (f"<p>一時的な地点(登録の山ではない。保存しない): 北緯 {a.lat:.5f}・東経 {a.lon:.5f}。"
             f"標高は、渡された値 {a.elevation:.0f}m と標高タイルの値 {tile_ele:.1f}m のうち、図には標高タイルの値(+ 目の高さ "
             f"{terrain.EYE_M}m)を使っています。{TERRAIN_ONLY_TEXT}。{fc_text}</p>")
    t2 = time.time()
    info = draw.write_page(a.out, svg=svg, ch=ch, peaks=parts["peaks"], states=states, default=default,
                           notes=notes, banners=banners, title_base=title, title_suffix=suffix, intro=intro,
                           legend_html=legend_html, osm_used=False, gsi_partial=gsi_file is None,
                           open_override=rule, weather=bool(a.date), credit_extra=tuple(extra), v_exag=v_exag,
                           open_deg=open_deg)
    rep = {"point": {"name": a.name, "lat": a.lat, "lon": a.lon, "id": None},
           "elevation": {"given_m": a.elevation, "tile_m": round(tile_ele, 1), "used": "tile", "eye_m": terrain.EYE_M},
           "tiles": stats, "parts_sec": round(parts_sec, 1), "page_sec": round(time.time() - t2, 1),
           "sec": round(time.time() - t0, 1),
           "open_candidates": {k: {"az": round(x["az"], 1), "rule": x["rule"]} for k, x in cands.items()},
           "open_used": used, "open_line": open_line, "v_exag": v_exag, "open_deg": open_deg,
           "exag_rule": exag_rule, "skyline_max_deg": round(sky_max, 2),
           "steep_rule": {"half_deg": STEEP_HALF_DEG, "center_az": round(float(rule["az"]), 1), "max_deg": round(steep_deg, 2), "max_az": round(steep_az, 1)}, "skyline_max": skyline_max_info(parts),
           "must": {n: next(({"shown": True, "tier": p["tier"], "az": round(p["az"], 1)} for p in parts["peaks"]
                             if p["label"] == n), {"shown": False}) for n in (a.must or [])},
           "weather": None if wx is None else {"date": a.date, "summit": wx["summit"], "calls": wx["calls"],
                                               "sea_bands_removed": wx["sea_removed"], "los": wx.get("los")},
           "local_names": [{"display": r["display"], "class": r["class"], "az": round(r["az"], 1),
                            "dist_km": round(r["dist_km"], 2), "summit_angle": round(r["summit_angle"], 2),
                            "vh_deg": round(r["vh_deg"], 2)} for r in forced_rows],
           "labels": [{"label": p["label"], "tier": p["tier"], "az": round(p["az"], 1), "dist_km": round(p["dist_km"], 1)}
                      for p in parts["peaks"]],
           "file": a.out, "size": info["size"]}
    if sun is not None:
        rep["sun"] = sun
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
