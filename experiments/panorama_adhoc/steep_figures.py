"""実験: 輪郭のいちばん高い所が 8° 以上の山(第 2 部の結果)で、76 座の図(1.5 倍)の縦の範囲がどう決まっているかを調べる。

図は保存しない(svg を作って、縦の範囲・上を省略した方位の幅・高さだけを記録する)。図の地形の保存(cache/panorama/parts)にも書かない。
far_top(3km より先だけの輪郭)のいちばん高い所も記録する(76 座の図の縦の上端は、これと名前の出る山で決まる)。
"""
from __future__ import annotations

import json
import os
import pickle
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
from panorama import config, draw, run, terrain, weather  # noqa: E402

import skyline_76  # noqa: E402  同じフォルダ

OUT = os.path.join(ROOT, "experiments", "panorama_adhoc", "data", "steep_figures.json")


def figure_info(parts, v_exag=1.5):
    states = weather.make_states("2000-01-01", ())
    svg, ch, _st, _b = draw.render_figure(parts, {}, states, weather.TERRAIN, "check", seed_key="check", v_exag=v_exag)
    sky = parts["sky"]
    far = np.asarray(sky["far_top"])[:-1]
    az = np.asarray(sky["az"])[:-1] % 360.0
    j = int(np.nanargmax(far))
    clipped = sum(b - a for a, b in ch["clipped_runs"])
    return {"angle_range": ch["angle_range"], "height_px": ch["height"], "clipped_deg_of_az": round(clipped, 1),
            "clipped_runs": ch["clipped_runs"][:6], "far_top_max": {"deg": round(float(far[j]), 2), "az": round(float(az[j]), 1)}}


def main():
    res = skyline_76.load(skyline_76.OUT)
    ids = [k for k, r in res["mountains"].items() if r["max"]["deg"] >= skyline_76.STEEP_DEG]
    ctx, _ = run.build_context()
    elev = run.LocalElev(ctx["z11"], ctx["z14"])
    out = {}
    for mid in ids:
        mtn = core.mountain_by_id(mid)
        summit = run.summit_viewer(mtn, ctx)
        el, _ = skyline_76.osm_elements_offline(mid)
        vp, summit = run.choose_viewpoint(summit, el, elev)
        v = vp or summit
        pkl = os.path.join(config.parts_dir(), f"{mid}{'v' if v['kind'] == 'viewpoint' else ''}.pkl")
        if os.path.exists(pkl):
            with open(pkl, "rb") as fh:
                parts = pickle.load(fh)["parts"]
        else:
            parts = terrain.figure_parts(v, ctx)
        out[mid] = dict(name=mtn["name"], kind=v["kind"], **figure_info(parts))
        print(mid, mtn["name"], out[mid], flush=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
