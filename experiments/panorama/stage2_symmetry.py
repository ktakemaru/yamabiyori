"""展望図の実証 段階2 第3部: 計算どうしのつじつま(答え合わせの代わり)。通信しない。

使い方(リポジトリのルートで。stage2_summits.py と stage2_raiiwa.py の後に):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_symmetry.py [--data-dir C:/temp/daibosatsu]

1. 見える・見えないの対称性: A の山頂から B が見えるなら、B から A も見えるはず(同じ視線)。
   - 本番の結果(out/panorama/summits/<id>/visible.json)どうしで、76 座の全部の組を比べる。
   - 原因を分けるため、両端をそろえた「対照」から、本番との違いを 1 つずつ足した計算でも数える(STEPS)。
2. 雷岩と大菩薩嶺(m058)の結果の一致。
3. 富士山(m012)から、見上げ角が正になる山があるか。
4. 百名山・76 座の名前が収まらなかった山の数(山ごと)。
出力: out/panorama/summits/consistency.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import stage2_common as c  # noqa: E402
import stage15_common as c15  # noqa: E402
import stage2_view as sv  # noqa: E402
import peak_dictionary as pdict  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

OUT = os.path.join(c.OUT_ROOT, "summits")
MAX_M = 200000.0
# 対照 → 本番 へ、違いを 1 つずつ足す(名前, 説明, 設定)
STEPS = [
    ("S0_対照", "両端とも材料の点・材料の標高、目の高さ 0、両端とも距離の 5% を外す、z11 だけ、一律 100m",
     dict(viewer_pt="material", viewer_ele="material", eye=0.0, viewer_skip="frac", near_z14=False, steps="u100")),
    ("S1_視点側の外し方", "視点の近くは 30m だけ外す(本番と同じ)", dict(viewer_skip="m30")),
    ("S2_目の高さ", "目の高さ 1.6m を足す", dict(eye=1.6)),
    ("S3_視点の標高", "視点の標高を z14 のマスの値にする(山は材料の標高のまま)", dict(viewer_ele="z14")),
    ("S4_近くは z14", "視点から 3km 以内の地形を z14 にする", dict(near_z14=True)),
    ("S5_視点の位置", "視点を MOUNTAINS の座標にする(山は材料の点のまま)", dict(viewer_pt="mountains")),
    ("S6_本番の刻み", "刻みを本番(3km まで 10m・20km まで 200m・その先 500m)にする。1 つの条件・1 点・見えている高さ > 0",
     dict(steps="fine")),
]


def summit_points(materials, marks):
    """76 座それぞれの「材料の点」(辞書で対応する材料。無ければ MOUNTAINS)。"""
    out = {}
    for m in MOUNTAINS:
        q = [x for x in materials if m["id"] in marks.get(x["id"], {}).get("m76_ids", [])]
        if not q:
            q = [x for x in materials if x["id"] == m["id"]]
        mat = q[0]
        out[m["id"]] = {"id": m["id"], "name": m["name"], "mat_id": mat["id"], "mat": mat, "mts": m}
    return out


def vh_one_direction(z11, z14, z14_ele, P, Qs, cfg):
    """P から Qs への見えている高さ(度)。cfg は STEPS を累積したもの。"""
    if cfg["viewer_pt"] == "material":
        vlat, vlon = P["mat"]["lat"], P["mat"]["lon"]
    else:
        vlat, vlon = P["mts"]["lat"], P["mts"]["lon"]
    vele = P["mat"]["ele_m"] if cfg["viewer_ele"] == "material" else z14_ele(vlat, vlon)
    viewer = {"lat": vlat, "lon": vlon, "ele_m": vele}
    targets = [q["mat"] for q in Qs]
    dist, _ = sv.target_geometry(viewer, targets)
    obs = vele + cfg["eye"]
    ds, idx = [], []
    for i, D in enumerate(dist):
        start = 0.05 * D if cfg["viewer_skip"] == "frac" else 30.0
        if cfg["steps"] == "u100":
            arr = np.arange(start, D * 0.95, 100.0)
        else:
            import geometry as g
            arr = np.asarray(g.sample_distances(D - 1e-6, sv.CONFIGS[sv.PRIMARY]["steps"], start))
            arr = arr[arr < D * 0.95]
        ds.append(arr)
        idx.append(np.full(len(arr), i, dtype=np.int64))
    d = np.concatenate(ds)
    ix = np.concatenate(idx)
    tl = np.array([t["lat"] for t in targets])[ix]
    to = np.array([t["lon"] for t in targets])[ix]
    la, lo = sv._positions(viewer, tl, to, d / dist[ix])
    elev = sv.Elev(z11, z14, near_max_m=3000.0 if cfg["near_z14"] else -1.0)
    h = elev.at(la, lo, d)
    ang = np.where(np.isnan(h), -np.inf, c.angle_deg(obs, h, d))
    best = np.full(len(targets), -np.inf)
    np.maximum.at(best, ix, ang)
    miss = np.zeros(len(targets), dtype=np.int64)
    np.add.at(miss, ix, np.isnan(h).astype(np.int64))
    summit = c.angle_deg(obs, np.array([t["ele_m"] for t in targets], dtype=float), dist)
    return summit - best, dist, miss


def ladder(pts, z11, z14):
    ids = list(pts)
    cache = {}

    def z14_ele(lat, lon):
        k = (round(lat, 7), round(lon, 7))
        if k not in cache:
            cache[k] = z14.point(lat, lon)
        return cache[k]
    cfg = {}
    out = []
    for name, desc, change in STEPS:
        cfg.update(change)
        vis = {}
        for a in ids:
            others = [b for b in ids if b != a]
            vh, dist, miss = vh_one_direction(z11, z14, z14_ele, pts[a], [pts[b] for b in others], cfg)
            for b, v, D, ms in zip(others, vh, dist, miss):
                if 100.0 <= D <= MAX_M and pts[a]["mat_id"] != pts[b]["mat_id"]:
                    vis[(a, b)] = (float(v), int(ms))
        pairs = [(a, b) for (a, b) in vis if a < b and (b, a) in vis]
        mism = [(a, b) for a, b in pairs if (vis[(a, b)][0] > 0) != (vis[(b, a)][0] > 0)]
        out.append({"step": name, "desc": desc, "pairs": len(pairs), "mismatch": len(mism),
                    "missing_samples": sum(v[1] for v in vis.values()),
                    "examples": [{"a": pts[a]["name"], "b": pts[b]["name"], "a_to_b_deg": round(vis[(a, b)][0], 3),
                                  "b_to_a_deg": round(vis[(b, a)][0], 3)} for a, b in mism[:8]],
                    "mismatch_pairs": [[a, b] for a, b in mism]})
        print(name, len(pairs), "組・食い違い", len(mism), flush=True)
    return out


def production(pts):
    """本番の結果(場所として扱った区分)どうしの対称性。"""
    rows = {}
    for mid in pts:
        p = os.path.join(OUT, mid, "visible.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                rows[mid] = {r["id"]: r for r in json.load(fh)["rows"]}
    done = list(rows)
    pairs, hard, soft, missing = [], [], [], []
    for i, a in enumerate(done):
        for b in done[i + 1:]:
            ra = rows[a].get(pts[b]["mat_id"])
            rb = rows[b].get(pts[a]["mat_id"])
            if ra is None or rb is None:
                if (ra is None) != (rb is None):
                    missing.append([a, b])
                continue
            pairs.append((a, b))
            ka, kb = ra["class"], rb["class"]
            if ka == kb:
                continue
            item = {"a": pts[a]["name"], "b": pts[b]["name"], "a_sees_b": ka, "b_sees_a": kb,
                    "a_how": ra["how"], "b_how": rb["how"], "dist_km": round(ra["dist_km"], 1),
                    "a_center_vh": round(ra["vh_deg"], 3), "b_center_vh": round(rb["vh_deg"], 3)}
            if {ka, kb} == {"見える", "隠れる"}:
                hard.append(item)
            else:
                soft.append(item)
    return {"summits_done": len(done), "pairs": len(pairs), "mismatch_hard": len(hard), "mismatch_soft": len(soft),
            "hard": hard, "soft_by_kind": dict(Counter(f"{x['a_sees_b']}/{x['b_sees_a']}" for x in soft)),
            "one_side_missing": missing}


def raiiwa_vs_summit():
    p1 = os.path.join(c.OUT_ROOT, "daibosatsu", "stage2", "visible.json")
    p2 = os.path.join(OUT, "m058", "visible.json")
    if not (os.path.exists(p1) and os.path.exists(p2)):
        return None
    with open(p1, encoding="utf-8") as fh:
        r1 = {r["id"]: r for r in json.load(fh)["rows"]}
    with open(p2, encoding="utf-8") as fh:
        j2 = json.load(fh)
    r2 = {r["id"]: r for r in j2["rows"]}
    common = sorted(set(r1) & set(r2))
    same = sum(1 for i in common if r1[i]["class"] == r2[i]["class"])
    kinds = Counter(f"雷岩 {r1[i]['class']} / 山頂 {r2[i]['class']}" for i in common if r1[i]["class"] != r2[i]["class"])
    named_diff = [{"display": r1[i]["display"], "tier": r1[i]["tier"], "raiiwa": r1[i]["class"], "summit": r2[i]["class"],
                   "az": round(r1[i]["az"], 1), "dist_km": round(r1[i]["dist_km"], 1)}
                  for i in common if r1[i]["class"] != r2[i]["class"] and r1[i]["tier"]]
    by_dir = Counter()
    for i in common:
        if r1[i]["class"] != r2[i]["class"]:
            by_dir[int(((r1[i]["az"] + 22.5) % 360) // 45)] += 1
    names8 = ["北", "北東", "東", "南東", "南", "南西", "西", "北西"]
    return {"common": len(common), "same_class": same,
            "raiiwa": dict(Counter(r1[i]["class"] for i in common)), "summit": dict(Counter(r2[i]["class"] for i in common)),
            "diff_kinds": dict(kinds), "diff_by_direction": {names8[k]: v for k, v in sorted(by_dir.items())},
            "named_diff": named_diff, "summit_viewer_ele_z14_m": j2["viewpoint"]["ele_z14_m"]}


def fuji_check():
    p = os.path.join(OUT, "m012", "visible.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        rows = json.load(fh)["rows"]
    pos = [r for r in rows if r["summit_angle"] > 0]
    vis = [r for r in rows if r["class"] in ("見える", "きわどい")]
    top = max(rows, key=lambda r: r["summit_angle"])
    return {"n": len(rows), "positive_summit_angle": [{"display": r["display"], "deg": round(r["summit_angle"], 3),
                                                        "dist_km": round(r["dist_km"], 2)} for r in pos],
            "max_summit_angle": {"display": top["display"], "deg": round(top["summit_angle"], 3),
                                 "dist_km": round(top["dist_km"], 1)},
            "max_summit_angle_visible": round(max(r["summit_angle"] for r in vis), 3) if vis else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c15.DEFAULT_DATA_DIR)
    ap.add_argument("--skip-ladder", action="store_true")
    args = ap.parse_args()
    materials, _ = c15.load_materials()
    marks = pdict.PeakDictionary().attach(materials)
    pts = summit_points(materials, marks)
    led = c.TileLedger()
    z11, z14 = c.Dem(led, 11, allow_fetch=False), c.Dem(led, 14, allow_fetch=False)
    out = {"production": production(pts), "raiiwa_vs_m058": raiiwa_vs_summit(), "fuji": fuji_check()}
    # 名前が収まらなかった山
    sp = os.path.join(OUT, "summary.json")
    if os.path.exists(sp):
        with open(sp, encoding="utf-8") as fh:
            summ = json.load(fh)["summits"]
        done = [s for s in summ if s.get("status") == "done"]
        out["names"] = {"done": len(done), "with_unplaced": [{"id": s["id"], "name": s["name"], "unplaced": s["unplaced"]}
                                                              for s in done if s["unplaced"]],
                        "most_dense": sorted([{"id": s["id"], "name": s["name"], **s["densest_10deg"]} for s in done],
                                             key=lambda x: -x["n"])[:5],
                        "most_names": sorted([{"id": s["id"], "name": s["name"], "n": s["n_names"]} for s in done],
                                             key=lambda x: -x["n"])[:5],
                        "lead_crossings_total": sum(s["lead_crossings"] or 0 for s in done)}
    # 視点の標高と山頂の標高の差(MOUNTAINS の座標が山頂からずれている山)
    if os.path.exists(sp):
        out["viewer_below_summit"] = sorted([{"id": s["id"], "name": s["name"], "ele_m": s["ele_m"],
                                              "viewer_z14": round(s["viewer_ele_z14_m"], 1),
                                              "below_m": round(s["ele_m"] - s["viewer_ele_z14_m"], 1)}
                                             for s in done], key=lambda x: -x["below_m"])
    if not args.skip_ladder:
        out["ladder"] = ladder(pts, z11, z14)
    elif os.path.exists(os.path.join(OUT, "consistency.json")):
        with open(os.path.join(OUT, "consistency.json"), encoding="utf-8") as fh:
            out["ladder"] = json.load(fh).get("ladder")
    c.dump(out, os.path.join(OUT, "consistency.json"))
    p = out["production"]
    print("本番:", {k: p[k] for k in ("summits_done", "pairs", "mismatch_hard", "mismatch_soft", "soft_by_kind")})
    print("雷岩と山頂:", {k: v for k, v in (out["raiiwa_vs_m058"] or {}).items() if k != "named_diff"})
    print("富士山:", out["fuji"])


if __name__ == "__main__":
    main()
