"""実験: 76 座の展望図の視点から見た「空の輪郭のいちばん高い所」を調べる(2026-12-02、夜間の作業 第 2 部)。

案 A の境目 8°(輪郭のいちばん高い所)が、76 座の図にとって妥当かを確かめる材料。図は作らない。

- 視点: 76 座の図と同じ決まり(run.summit_viewer → run.choose_viewpoint)。展望地(OpenStreetMap)は通信せず、
  その山の保存(cache/panorama/osm/viewpoints_<id>.json)があればそれ、無ければ 76 座を覆う範囲の保存
  (viewpoints_f70a8681d9db9c2c.json、2026-11-17 取得)から選ぶ。展望地があれば展望地、無ければ山頂。
- 図の地形: 保存済み(cache/panorama/parts/<id>[v].pkl、9 枚)があれば読むだけ(書き込まない)。
  無ければ terrain.figure_parts をその場で計算する(保存しない。run.load_or_compute_parts は呼ばない)。
- 開く方角: draw.open_dirs(76 座の図と同じ。富士山が見える山は富士山を入れる方角)の「45」(標準)と「90」(広く)。
- 1 座ごとに JSON に書き足す。--max-sec を超えたら区切って終わる(もう一度動かすと続きから)。

使い方:
  ./venv/Scripts/python.exe -X utf8 experiments/panorama_adhoc/skyline_76.py --max-sec 480
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
from panorama import config, draw, run, terrain  # noqa: E402

OUT = os.path.join(ROOT, "experiments", "panorama_adhoc", "data", "skyline_76.json")
BULK_OSM = "viewpoints_f70a8681d9db9c2c.json"
STEEP_DEG = 8.0
WINDOW_DEG = 45.0


def osm_elements_offline(mtn_id):
    """通信しない。返り値: (要素, どの保存か)。"""
    p = os.path.join(config.osm_dir(), f"viewpoints_{mtn_id}.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)["elements"], os.path.basename(p)
    with open(os.path.join(config.osm_dir(), BULK_OSM), encoding="utf-8") as fh:
        return json.load(fh)["elements"], BULK_OSM


def _d(a, b):
    return np.abs(((a - b) + 180.0) % 360.0 - 180.0)


def window_max(az, top, dist, center, width):
    m = _d(az, center) <= width / 2.0
    j = np.where(m)[0][int(np.argmax(top[m]))]
    return {"deg": round(float(top[j]), 2), "az": round(float(az[j]), 1),
            "dist_km": None if not np.isfinite(dist[j]) else round(float(dist[j]) / 1000.0, 2)}


def summarize(parts, viewer_is_fuji):
    sky = parts["sky"]
    az = np.asarray(sky["az"])[:-1] % 360.0
    top = np.asarray(sky["ang"])[:-1, -1]
    dist = np.asarray(sky["dist"])[:-1, -1]
    j = int(np.argmax(top))
    centers = np.arange(0.0, 360.0, 1.0)
    means = np.array([float(np.mean(top[_d(az, c) <= WINDOW_DEG / 2.0])) for c in centers])
    k = int(np.argmax(means))
    opens = draw.open_dirs(parts["peaks"], viewer_is_fuji)
    out = {"max": {"deg": round(float(top[j]), 2), "az": round(float(az[j]), 1),
                   "dist_km": None if not np.isfinite(dist[j]) else round(float(dist[j]) / 1000.0, 2)},
           "window45_high": {"az": float(centers[k]), "mean_deg": round(float(means[k]), 2)},
           "open": {}}
    for key, width in (("45", 45.0), ("90", 90.0)):
        o = opens[key]
        out["open"][key] = {"az": o["az"], "fuji": o["fuji"], "rule": o["rule"],
                            "max_in_45": window_max(az, top, dist, o["az"], 45.0),
                            "max_in_90": window_max(az, top, dist, o["az"], 90.0),
                            "max_in_own": window_max(az, top, dist, o["az"], width)}
    out["fuji_visible"] = draw.fuji_visible(parts["peaks"])
    return out


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"meta": {}, "mountains": {}, "failed": {}}


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--max-sec", type=float, default=480.0)
    ap.add_argument("--only", nargs="*", help="この id だけ(確かめ用)")
    ap.add_argument("--recompute", action="store_true", help="保存済みの pkl を読まずに計算する(確かめ用。結果は --out へ)")
    a = ap.parse_args(argv)
    t_start = time.time()
    data = load(a.out)
    data["meta"] = {"what": "76 座の図の視点から見た空の輪郭(いちばん外の層)のまとめ。図は作っていない",
                    "steep_deg": STEEP_DEG, "osm": "通信なし。山ごとの保存か、範囲の保存(" + BULK_OSM + ")",
                    "parts": "保存済み pkl は読むだけ。無い山は terrain.figure_parts をその場で計算(保存しない)"}
    ctx, gsi_file = run.build_context()
    z11, z14 = ctx["z11"], ctx["z14"]
    elev = run.LocalElev(z11, z14)
    todo = [m for m in core.MOUNTAINS if m["id"] not in data["mountains"] and (not a.only or m["id"] in a.only)]
    for mtn in todo:
        if time.time() - t_start > a.max_sec:
            print(f"時間で区切る: 残り {len(todo) - todo.index(mtn)} 座", flush=True)
            break
        t0 = time.time()
        try:
            summit = run.summit_viewer(mtn, ctx)
            elements, osm_src = osm_elements_offline(mtn["id"])
            vp, summit = run.choose_viewpoint(summit, elements, elev)
            v = vp or summit
            kind = v["kind"]
            pkl = os.path.join(config.parts_dir(), f"{mtn['id']}{'v' if kind == 'viewpoint' else ''}.pkl")
            parts, src = None, "computed"
            if os.path.exists(pkl) and not a.recompute:
                with open(pkl, "rb") as fh:
                    saved = pickle.load(fh)
                sv = saved["parts"]["v"]
                if abs(sv["lat"] - v["lat"]) < 1e-6 and abs(sv["lon"] - v["lon"]) < 1e-6:
                    parts, src = saved["parts"], "saved_pkl"
            if parts is None:
                parts = terrain.figure_parts(v, ctx)
            rec = {"name": mtn["name"], "kind": kind, "viewer_label": v.get("label"), "lat": v["lat"], "lon": v["lon"],
                   "viewer_ele_m": round(float(parts["viewer"]["ele_m"]), 1), "osm_source": osm_src, "parts_source": src}
            rec.update(summarize(parts, viewer_is_fuji=(mtn["id"] == run.FUJI_ID and kind == "summit")))
            rec["sec"] = round(time.time() - t0, 1)
            data["mountains"][mtn["id"]] = rec
            data["failed"].pop(mtn["id"], None)
            print(f"{mtn['id']} {mtn['name']} {kind} max {rec['max']['deg']}° @ {rec['max']['az']}° "
                  f"{rec['max']['dist_km']}km ({src}, {rec['sec']}s)", flush=True)
        except Exception as e:  # noqa: BLE001  1 座の失敗で止めない
            data["failed"][mtn["id"]] = {"name": mtn["name"], "error": f"{type(e).__name__}: {e}"}
            print(f"{mtn['id']} {mtn['name']} 失敗: {e}", flush=True)
        save(a.out, data)
    print(f"済み {len(data['mountains'])} 座・失敗 {len(data['failed'])} 座・{time.time() - t_start:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
