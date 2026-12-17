"""試作: 山頂(展望地の保存があれば展望地)から、アルプス・八ヶ岳・百名山がいくつ見えるか(2026-12-17。本体のデータは変えない)。

使い方: ./venv/Scripts/python.exe -X utf8 experiments/view_tags/view_tags.py --out <result.csv> [--tiles | --fetch N] [--only m008,...]
  --tiles : 足りない標高タイルを数えるだけ / --fetch N : 足りないタイルを N 枚まで取ってから計算する(1 秒 1 枚)

- 見通しの計算は展望図の部品そのまま(panorama.terrain.evaluate_point。3 つの刻み方と鞍部までたどる測り方)。「見える」だけを数え、「きわどい」は別に数える。
- 的は 200km 以内(展望図と同じ)の日本百名山の点(panorama/data/summits.json)。八ヶ岳は百名山が 2 座(赤岳・蓼科山)しか無いので、76 座の 8 座で見る。
- 山域は 3 座以上見えたら「見える」(指示書の決まり)。見ているのは地形だけ(樹林・建物・天気は見ていない)。1 座ずつ計算して、すぐ書き出す。
"""
import argparse
import csv
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "experiments", "fuji_visible")]

import fuji_visible as FV  # noqa: E402
import mountain_terrain as mt  # noqa: E402

NEED = 3                                              # 山域ごとに 3 座以上(指示書)
GROUPS = {"北アルプス": list(range(45, 60)), "中央アルプス": [74, 75, 76], "南アルプス": list(range(77, 87))}   # 百名山の番号
YATSU = ["八ヶ岳(赤岳)", "硫黄岳", "横岳", "権現岳", "編笠山", "東天狗岳", "北横岳", "蓼科山"]               # 76 座の名前
MAX_M, SELF_M = 200000.0, 500.0
COLS = ["id", "name", "視点", "北アルプス", "北アルプス_座", "中央アルプス", "中央アルプス_座", "南アルプス", "南アルプス_座", "八ヶ岳", "八ヶ岳_座",
        "百名山_見える", "百名山_きわどい", "百名山_200km以内", "足りないタイル", "見える百名山"]


def judge(n, missing=0, members=NEED):
    """3 座以上なら見える。足りないタイルで計算できない的があって 3 に届かないときは「判定できない」。
    members = その山から見る的の数(自分は入れない)。中央アルプスは百名山が 3 座だけなので、自分がその 1 つの山(木曽駒ヶ岳・空木岳)では残りの 2 座で見る。"""
    need = min(NEED, members)
    if not need:
        return "見えない"
    return "見える" if n >= need else ("判定できない" if n + missing >= need else "見えない")


def targets(core):
    with open(os.path.join(ROOT, "panorama", "data", "summits.json"), encoding="utf-8") as f:
        S = json.load(f)["summits"]
    T = [{"key": f"h{s['hyakumeizan_no']}", "no": s["hyakumeizan_no"], "name": s["display"], "lat": s["lat"], "lon": s["lon"], "ele_m": float(s["ele_m"]),
          "ids": s["mountain_ids"]} for s in S if s["hyakumeizan_no"]]
    pts = FV.summit_points()
    for n in YATSU:
        m = next(x for x in core.MOUNTAINS if x["name"] == n)
        p = pts.get(m["id"])
        T.append({"key": "y" + m["id"], "no": None, "name": n, "lat": p["lat"] if p else m["lat"], "lon": p["lon"] if p else m["lon"],
                  "ele_m": float(p["ele_m"] if p else m["elevation_m"]), "ids": [m["id"]]})
    return T


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tiles", action="store_true")
    ap.add_argument("--fetch", type=int, default=0)
    ap.add_argument("--only")
    a = ap.parse_args(argv)
    import mountain_weather_core as core
    from panorama import terrain
    z11, z14 = terrain.Dem(zoom=11, allow_fetch=False), terrain.Dem(zoom=14, allow_fetch=False)
    elev = terrain.Elev(z11, z14)
    T, pts = targets(core), FV.summit_points()
    jobs, miss = [], {11: set(), 14: set()}
    for m in core.MOUNTAINS:
        v = FV.viewer_for(m, pts, z14)
        vp, _ = FV.osm_viewpoint(m, v, z11, z14)
        see, label = (vp, f"展望地({vp['label']})") if vp else (v, "山頂")
        dist, _ = terrain.target_geometry(see, T)
        near = [t for t, d in zip(T, dist) if SELF_M < d <= MAX_M and m["id"] not in t["ids"]]
        w11, w14 = set(), set()
        for t in near:
            _, _, x, y = FV.tiles_on_line(see, t, z11, z14)
            w11 |= x
            w14 |= y
        miss[11] |= w11
        miss[14] |= w14
        jobs.append((m, see, label, near, len(w11) + len(w14)))
    print("足りないタイル(重なりを除く): z11", len(miss[11]), "/ z14", len(miss[14]))
    if a.tiles:
        return 0
    mt._POLITE_DELAY_SEC, left = 1.0, a.fetch
    for z in (14, 11):
        st = mt.DemTileStore(zoom=z)
        for t in sorted(miss[z])[:max(0, left)]:
            st.get_tile(*t)
            left -= 1
        print(f"取得 z{z}", st.downloaded_count, "失敗", st.failed_count)
    only = set(a.only.split(",")) if a.only else None
    with open(a.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        for m, see, label, near, n_miss in jobs:
            if only and m["id"] not in only:
                continue
            t0 = time.time()
            see = dict(see)
            if see.get("ele_m") is None or np.isnan(see["ele_m"]):
                h = z14.sample(np.array([see["lat"]]), np.array([see["lon"]]))[0]
                see["ele_m"] = None if np.isnan(h) else float(h)
            if see["ele_m"] is None:
                print(m["id"], m["name"], "視点の標高が無い")
                continue
            c = dict(zip([t["key"] for t in near], terrain.evaluate_point(see, near, elev)["class"]))
            row = {"id": m["id"], "name": m["name"], "視点": label, "足りないタイル": n_miss}
            keys = {g: [f"h{n}" for n in ns] for g, ns in GROUPS.items()}
            keys["八ヶ岳"] = [t["key"] for t in T if t["no"] is None]
            own = {t["key"] for t in T if m["id"] in t["ids"]}
            members = {g: sum(k not in own for k in ks) for g, ks in keys.items()}      # 200km より遠い的も数に入れる(見えない側)
            for g, ks in keys.items():
                n = sum(c.get(k) == "見える" for k in ks)
                row[g], row[g + "_座"] = judge(n, sum(c.get(k) == "判定できない" for k in ks), members[g]), n
            hy = [t for t in near if t["no"]]
            vis = [t["name"] for t in hy if c[t["key"]] == "見える"]
            row.update({"百名山_見える": len(vis), "百名山_きわどい": sum(c[t["key"]] == "きわどい" for t in hy), "百名山_200km以内": len(hy), "見える百名山": "・".join(vis)})
            w.writerow(row)
            f.flush()
            print(m["id"], m["name"], label, {g: row[g + "_座"] for g in keys}, "百名山", len(vis), f"{time.time() - t0:.1f}秒", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
