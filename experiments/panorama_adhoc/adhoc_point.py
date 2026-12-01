"""実験: 76 座でない地点(一時的な地点。保存しない・id は null)から、地形だけの展望図を 1 枚作る(2026-12-01)。

使い方:
  ./venv/Scripts/python.exe -X utf8 experiments/panorama_adhoc/adhoc_point.py --name 武甲キャンプ場
      --lat 35.99091289293749 --lon 139.10337369578113 --elevation 217 --out out/panorama/adhoc_bukou_terrain.html

- 76 座の展望図の流れ(panorama.run.make_panorama)は呼ばない。展望地(OpenStreetMap)は探さない。富士山の方角で開く決まりも使わない。
- 標高タイルは足りない分だけ取る(terrain_cache/。76 座と同じ置き場)。図の地形の計算は保存しない(cache/panorama/parts/ に書かない)。
- 名前: 76 座と同じ辞書(大 = 百名山・中 = 76 座・小 = 輪郭の山)に加え、panorama/data/local/temporary_point_names.json の山は、
  見える(または、きわどい)ときに必ず名前を出す(格は「小」。色は 76 座の青にしない)。
- 視点の高さ: 図は標高タイルの値(+ 目の高さ)を使う。渡した標高は報告に並べて出すだけ。
- 開いたときの方角: open_candidates の候補から --open で選ぶ(既定は仮の決まり)。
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
WINDOW_DEG = 45.0     # 「標準」の幅(draw.open_dirs の "45" と同じ)


def load_local_names(path=LOCAL_NAMES):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["mountains"]


def forced_ids(materials, local):
    """辞書の山に当たる材料の id → 呼び名。"""
    out = {}
    for e in local:
        k = e["material"]
        for m in materials:
            if (m.get("src") == "gsi1003" and m["name"] == k["name"] and int(round(m["ele_m"])) == int(k["ele_m"])
                    and m.get("pref") == k["pref"]):
                out[m["id"]] = e["display"]
    return out


def figure_parts_adhoc(v, ctx, forced):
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
    return {"v": v, "viewer": viewer, "rows": rows, "sky": sky, "peaks": peaks}, forced_rows


def _window_mean(az, val, center, width):
    d = np.abs(((az - center) + 180.0) % 360.0 - 180.0)
    return float(np.mean(val[d <= width / 2.0]))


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


def main(argv=None):
    ap = argparse.ArgumentParser(description="一時的な地点から地形だけの展望図を作る(実験)")
    ap.add_argument("--name", required=True)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--elevation", type=float, required=True, help="渡された標高(m)。報告に並べるだけ")
    ap.add_argument("--open", default="named_local",
                    help="開く方角の決まり: named_local / skyline_peak / skyline_window_high / skyline_window_low")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", help="数値の報告(JSON)の保存先")
    a = ap.parse_args(argv)
    t0 = time.time()
    v = {"kind": "summit", "id": None, "name": a.name, "lat": a.lat, "lon": a.lon, "osm_used": False,
         "temporary": True}
    ctx, gsi_file = run.build_context()
    stats = {"tiles_fetched": 0, "tiles_needed": 0, "tiles_sec": 0.0, "tiles_failed": 0}
    run.ensure_tiles([v], stats)
    forced = forced_ids(ctx["materials"], load_local_names())
    t1 = time.time()
    parts, forced_rows = figure_parts_adhoc(v, ctx, forced)
    parts_sec = time.time() - t1
    cands = open_candidates(parts, forced_rows)
    used = a.open if a.open in cands else "skyline_peak"
    rule = cands[used]
    states = weather.make_states("2000-01-01", ())        # 「地形だけ」だけ(時刻なし)
    title = f"{a.name}からの展望(地形だけ)"
    svg, ch, _st, banners = draw.render_figure(parts, {}, states, weather.TERRAIN, title,
                                               seed_key=f"adhoc-{a.lat:.5f}-{a.lon:.5f}")
    tile_ele = float(parts["viewer"]["ele_m"])
    intro = (f"<p>一時的な地点(登録の山ではない。保存しない): 北緯 {a.lat:.5f}・東経 {a.lon:.5f}。"
             f"標高は、渡された値 {a.elevation:.0f}m と標高タイルの値 {tile_ele:.1f}m のうち、図には標高タイルの値(+ 目の高さ "
             f"{terrain.EYE_M}m)を使っています。{TERRAIN_ONLY_TEXT}。</p>")
    t2 = time.time()
    info = draw.write_page(a.out, svg=svg, ch=ch, peaks=parts["peaks"], states=states, default=weather.TERRAIN,
                           notes={}, banners=banners, title_base=title, title_suffix={weather.TERRAIN: ""}, intro=intro,
                           legend_html="", osm_used=False, gsi_partial=gsi_file is None,
                           open_override=rule, weather=False, credit_extra=(TERRAIN_ONLY_TEXT,))
    rep = {"point": {"name": a.name, "lat": a.lat, "lon": a.lon, "id": None},
           "elevation": {"given_m": a.elevation, "tile_m": round(tile_ele, 1), "used": "tile", "eye_m": terrain.EYE_M},
           "tiles": stats, "parts_sec": round(parts_sec, 1), "page_sec": round(time.time() - t2, 1),
           "sec": round(time.time() - t0, 1),
           "open_candidates": {k: {"az": round(x["az"], 1), "rule": x["rule"]} for k, x in cands.items()},
           "open_used": used,
           "local_names": [{"display": r["display"], "class": r["class"], "az": round(r["az"], 1),
                            "dist_km": round(r["dist_km"], 2), "summit_angle": round(r["summit_angle"], 2),
                            "vh_deg": round(r["vh_deg"], 2)} for r in forced_rows],
           "labels": [{"label": p["label"], "tier": p["tier"], "az": round(p["az"], 1), "dist_km": round(p["dist_km"], 1)}
                      for p in parts["peaks"]],
           "file": a.out, "size": info["size"]}
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
