"""展望図の実証 段階1.5 第1部: 「見えるか」「どれだけ見えるか」の測り方を比べ、足もとの地形を調べる。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_part1.py [--data-dir C:/temp/daibosatsu] [--no-fetch]

入力: --data-dir の labels JSON と GPX(読むだけ)、cache/panorama/gsi_1003/、段階1の out/panorama/daibosatsu/targets.json
通信: 地理院の標高タイルだけ(段階1と同じ DemTileStore。z14 は視点から 3km 以内用。段階1.5 の合計 200 枚まで)。
出力: out/panorama/daibosatsu/stage15/visibility.json・part1_summary.md
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage15_common as c  # noqa: E402
import visibility as vis  # noqa: E402
import geometry as g  # noqa: E402
import mountain_terrain as mt  # noqa: E402

CHECK = [  # (呼び名, 材料の名前, 標高)。指示書 6 の 2 の確かめに使う山
    ("富士山", "富士山＜剣ヶ峯＞", 3776), ("甲斐駒ヶ岳", "駒ヶ岳", 2967), ("北岳", "北岳", 3193),
    ("間ノ岳", "間ノ岳", 3190), ("鎌ヶ峰", "鎌ヶ峰", 2121), ("木曽駒ヶ岳", "駒ヶ岳", 2956),
    ("御嶽山", "御嶽山＜剣ヶ峰＞", 3067), ("乗鞍岳", "乗鞍岳＜剣ヶ峰＞", 3026),
]
MAIN_METHODS = ["stage1_300m", "fixed_1km", "fixed_3km", "fixed_5km", "frac_5pct", "frac_10pct",
                "saddle_20m", "saddle_50m", "saddle_d200", "saddle_d500"]
TIER_CANDIDATES = {   # 「きわどい」の上限(度)。境目は決めない(候補として比べるだけ)
    "T1_0.05deg": 0.05,
    "T2_0.10deg": 0.10,
}


def compact(res):
    return {"visible_deg": c.rnd(res["visible_deg"], 4), "visible_m": c.rnd(res["visible_m"], 1),
            "visible": res["visible"], "excluded_km": c.rnd(res["excluded_m"] / 1000.0, 2),
            "stop": res["stop"], "other_at_km": c.rnd(res["other_at_km"], 2),
            "other_ele_m": c.rnd(res["other_ele_m"], 0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c.DEFAULT_DATA_DIR)
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    log = []

    def say(m):
        print(m, flush=True)
        log.append(m)

    vps = c.load_viewpoints(args.data_dir)
    materials, mat_info = c.load_materials()
    budget = c.TileBudget()
    z11 = c.CappedDem(budget, 11, allow_fetch=not args.no_fetch)
    z14 = c.CappedDem(budget, 14, allow_fetch=not args.no_fetch)
    say(f"段階1.5 のタイル: 使用 {budget.used()} / {budget.limit} 枚(開始時)")

    # ---- z14: 視点から 3km 以内のタイルを先に取る ----
    need = set()
    for k, v in vps.items():
        need |= c.tiles_in_disc(v["lat"], v["lon"], c.NEAR_MAX_M + 100.0, 14)
    for t in sorted(need):
        z14.tile_ready(*t)
    have = sum(1 for t in need if z14.store._disk_path(*t).exists())
    say(f"z14 タイル: 視点 {len(vps)} か所の 3km 以内に {len(need)} 枚、手元にある {have} 枚。"
        f"段階1.5 の使用 {budget.used()} 枚。止まった理由: {budget.stopped_reason or z14.stopped_reason}")

    # ---- 視点の標高(写真・GPS・z11・z14) ----
    for k, v in vps.items():
        v["ele_z11"] = z11(v["lat"], v["lon"])
        v["ele_z14"] = z14(v["lat"], v["lon"])
        v["z14_cells"] = z14.cell_stats(v["lat"], v["lon"], 2)
        v["z11_cells"] = z11.cell_stats(v["lat"], v["lon"], 1)
    base = vps["raiiwa"]
    for k, v in vps.items():
        v["where"] = c.describe_offset(v, base)

    CONFIGS = c.make_configs(z11, z14)   # (遠くの標高, 近くの標高, 刻み, 視点の近くを取らない m)

    def evaluate(v, which, target, cfg):
        prof = vis.ray_profile(c.vp(v, which), target, **CONFIGS[cfg])
        return prof, vis.all_methods(prof)

    # ---- 雷岩から 200km 以内の全候補 ----
    cands = c.candidates_within(materials, base)
    cands.sort(key=lambda m: g.vincenty_inverse(base["lat"], base["lon"], m["lat"], m["lon"])[0])
    say(f"雷岩から 200km 以内の候補: {len(cands)} 座")
    rows = []
    t1 = time.time()
    HEIGHTS = ["photo", "gps", "z11", "z14"]
    for i, m in enumerate(cands):
        row = {"id": m["id"], "name": m["name"], "src": m["src"], "ele_m": m["ele_m"], "results": {}}
        for cfg in CONFIGS:
            for which in HEIGHTS:
                if cfg.startswith("z11_uniform") and which != "photo":
                    continue
                if cfg == "z14near_u100_skip30" and which != "z14":
                    continue
                prof, res = evaluate(base, which, m, cfg)
                if "azimuth_deg" not in row:
                    row.update({"azimuth_deg": c.rnd(prof["azimuth_deg"], 3), "distance_km": c.rnd(prof["dist_m"] / 1000, 2),
                                "summit_angle_deg": c.rnd(prof["summit_angle_deg"], 4)})
                row["results"][f"{cfg}|{which}"] = {k2: compact(r2) for k2, r2 in res.items()}
                row["results"][f"{cfg}|{which}"]["_missing"] = prof["missing_samples"]
        rows.append(row)
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(cands)} 座({time.time() - t1:.0f} 秒)", flush=True)
    say(f"雷岩の全候補の計算: {time.time() - t1:.0f} 秒")

    BASE = "z11_stage1steps_skip100|photo"

    def vh(row, key, method):
        return row["results"][key][method]["visible_deg"]

    def vis_of(row, key, method):
        return row["results"][key][method]["visible"]

    # 段階1の再現: stage1_300m の結論が段階1の targets.json と同じか
    s1_targets = json.load(open(os.path.join(c.STAGE1_OUT, "targets.json"), encoding="utf-8"))
    s1_rai = {t["id"]: t for t in s1_targets["targets"]["raiiwa"]}
    repro = {"n": 0, "same_visible": 0, "max_abs_margin_diff": 0.0}
    for row in rows:
        t = s1_rai.get(row["id"])
        if not t or t["margin_deg"] is None:
            continue
        repro["n"] += 1
        repro["same_visible"] += int(t["visible"] == vis_of(row, BASE, "stage1_300m"))
        repro["max_abs_margin_diff"] = max(repro["max_abs_margin_diff"],
                                           abs(t["margin_deg"] - vh(row, BASE, "stage1_300m")))
    say(f"段階1の再現(外し方 300m): {repro['same_visible']}/{repro['n']} が同じ結論、余裕の差の最大 {repro['max_abs_margin_diff']:.4f}°")

    # ---- 確かめに使う山 ----
    check_rows = []
    for label, nm, ele in CHECK:
        m, hits = c.find_material(materials, nm, ele, base)
        if m is None:
            check_rows.append({"label": label, "found": False})
            continue
        row = next(r for r in rows if r["id"] == m["id"])
        check_rows.append({"label": label, "found": True, "material": f"{m['name']} {m['ele_m']:.0f}m",
                           "azimuth_deg": row["azimuth_deg"], "distance_km": row["distance_km"],
                           "summit_angle_deg": row["summit_angle_deg"],
                           "by_method": {mm: row["results"][BASE][mm] for mm in MAIN_METHODS},
                           "z14_z14height": {mm: row["results"]["z14near_fine_skip30|z14"][mm] for mm in
                                             ("stage1_300m", "fixed_3km", "frac_5pct", "saddle_20m", "saddle_d200")}})

    # ---- 刻みへの強さ(段階1の刻み vs 一律 100m) ----
    step_changes = {}
    for mm in MAIN_METHODS:
        ch = []
        diffs = []
        for row in rows:
            a = row["results"][BASE][mm]
            b = row["results"]["z11_uniform100_skip100|photo"][mm]
            if a["visible_deg"] is not None and b["visible_deg"] is not None:
                diffs.append(abs(a["visible_deg"] - b["visible_deg"]))
            if a["visible"] != b["visible"]:
                ch.append({"name": row["name"], "ele_m": row["ele_m"], "distance_km": row["distance_km"],
                           "stage1steps": a["visible_deg"], "uniform100": b["visible_deg"]})
        diffs.sort()
        step_changes[mm] = {"n_changed": len(ch), "changed": ch,
                            "n_visible_stage1steps": sum(1 for r in rows if r["results"][BASE][mm]["visible"]),
                            "n_visible_uniform100": sum(1 for r in rows if r["results"]["z11_uniform100_skip100|photo"][mm]["visible"]),
                            "abs_diff_median": c.rnd(diffs[len(diffs) // 2], 4) if diffs else None,
                            "abs_diff_max": c.rnd(diffs[-1], 4) if diffs else None}
    say("刻みで結論が変わる山の数: " + "、".join(f"{k} {v['n_changed']}" for k, v in step_changes.items()))

    # ---- 足もと: 段階1で視点の標高で変わった山(雷岩 20 座・写真D 4 座)が、細かいデータでどうなるか ----
    changed_s1 = s1_targets["viewpoint_elevation_changes"]
    key_to_letter = {v["stage1_key"]: k for k, v in vps.items()}
    footing = []
    photo_rows = {}
    for ch in changed_s1:
        letter = key_to_letter.get(ch["viewpoint"])
        v = vps[letter]
        m = next((x for x in cands if x["name"] == ch["name"]), None)   # 同じ名前なら雷岩に近い方(cands は距離順)
        if m is None:
            continue
        rec = {"viewpoint": v["name"], "name": m["name"], "ele_m": m["ele_m"], "stage1": {
            k2: ch[k2] for k2 in ("photo", "gps", "dem") if k2 in ch}, "matrix": {}}
        for cfg in ("z11_stage1steps_skip100", "z14near_fine_skip100", "z14near_fine_skip30"):
            for which in HEIGHTS:
                prof, res = evaluate(v, which, m, cfg)
                rec["matrix"][f"{cfg}|{which}"] = {mm: {"visible_deg": c.rnd(res[mm]["visible_deg"], 4),
                                                        "visible": res[mm]["visible"],
                                                        "other_at_km": c.rnd(res[mm]["other_at_km"], 3)}
                                                   for mm in ("stage1_300m", "saddle_20m", "saddle_d200")}
                rec.setdefault("distance_km", c.rnd(prof["dist_m"] / 1000, 1))
        footing.append(rec)

    # 写真 A〜E の視点: ラベルが対応した山で、z11 と z14 の結論の違いを数える
    for letter, v in vps.items():
        if letter == "raiiwa":
            continue
        chk_path = os.path.join(c.STAGE1_OUT, f"check_{v['stage1_key']}.json")
        chk = json.load(open(chk_path, encoding="utf-8"))
        res_rows = []
        for x in chk["rows"]:
            if not x.get("match"):
                continue
            m = next((q for q in materials if q["id"] == x["match"]["id"]), None)
            rr = {"name": m["name"]}
            for cfg in ("z11_stage1steps_skip100", "z14near_fine_skip100", "z14near_fine_skip30"):
                for which in HEIGHTS:
                    prof, res = evaluate(v, which, m, cfg)
                    rr[f"{cfg}|{which}"] = {mm: c.rnd(res[mm]["visible_deg"], 4) for mm in ("stage1_300m", "saddle_20m", "saddle_d200")}
            res_rows.append(rr)
        photo_rows[v["name"]] = res_rows

    # ---- 雷岩の足もと(300m 以内)が方位ごとに作る見上げ角(z14) ----
    zf = c.CappedDem(budget, 11, allow_fetch=False)   # 遠くの稜線は手元のタイルだけ
    zf.store._mem = z11.store._mem

    def ranges(flags):
        out_, start_ = [], None
        for i, f in enumerate(flags + [False]):
            if f and start_ is None:
                start_ = i
            if not f and start_ is not None:
                out_.append([start_, i - 1])
                start_ = None
        if len(out_) >= 2 and out_[0][0] == 0 and out_[-1][1] == 359:
            out_[0] = [out_[-1][0], out_[0][1] + 360]
            out_.pop()
        return out_

    def far_skyline(obs):
        sky = []
        for az in range(360):
            best, missing = None, 0
            for d in g.sample_distances(150000.0, vis.FINE_NEAR_STEPS, 300.0):
                la, lo = mt.vincenty_direct(obs["lat"], obs["lon"], float(az), d)
                h = z14(la, lo) if d <= c.NEAR_MAX_M else zf(la, lo)
                if h is None:
                    missing += 1
                    continue
                ang = mt.apparent_elevation_angle_deg(obs["ele_m"] + g.EYE_HEIGHT_M, h, d, mt.REFRACTION_K)
                if best is None or ang > best[2]:
                    best = (d, h, ang)
            sky.append({"azimuth_deg": az, "angle_deg": c.rnd(best[2], 3) if best else None,
                        "at_km": c.rnd(best[0] / 1000, 2) if best else None, "missing": missing})
        return sky

    def blocked_flags(nb, sky):
        return [fs["angle_deg"] is not None and x["angle_deg"] >= fs["angle_deg"] for x, fs in zip(nb, sky)]

    def blocked(nb, sky):
        return ranges(blocked_flags(nb, sky))

    near_block = {}
    for which in ("z14", "gps", "photo"):
        near_block[which] = vis.near_block_by_azimuth(c.vp(base, which), z14, az_step=1.0, max_m=300.0,
                                                      step_m=5.0, start_m=10.0)
    far_sky = far_skyline(c.vp(base, "z14"))
    blocked_ranges = blocked(near_block["z14"], far_sky)
    open_ranges = ranges([not f for f in blocked_flags(near_block["z14"], far_sky)])
    say(f"雷岩の足もとがさえぎる方位(足もと 300m の見上げ角 ≥ 300m より先の稜線、z14 の視点標高): {blocked_ranges}")
    # 雷岩の周り 15m の 4 点(北・東・南・西)。それぞれ自分のマスの z14 の標高に立つ
    near_points = {}
    for nm, az_off in (("北", 0.0), ("東", 90.0), ("南", 180.0), ("西", 270.0)):
        la, lo = mt.vincenty_direct(base["lat"], base["lon"], az_off, 15.0)
        pt = {"lat": la, "lon": lo, "ele_m": z14(la, lo)}
        nb = vis.near_block_by_azimuth(pt, z14, az_step=1.0, max_m=300.0, step_m=5.0, start_m=10.0)
        sky = far_skyline(pt)
        near_points[f"雷岩の{nm} 15m"] = {"ele_z14": pt["ele_m"], "blocked_ranges": blocked(nb, sky),
                                       "near_angle_east_30_150": [c.rnd(min(x["angle_deg"] for x in nb[30:151]), 2),
                                                                  c.rnd(max(x["angle_deg"] for x in nb[30:151]), 2)],
                                       "near_angle_west_180_300": [c.rnd(min(x["angle_deg"] for x in nb[180:301]), 2),
                                                                   c.rnd(max(x["angle_deg"] for x in nb[180:301]), 2)]}
        say(f"  雷岩の{nm} 15m(z14 {pt['ele_m']:.1f}m): さえぎる方位 {near_points[f'雷岩の{nm} 15m']['blocked_ranges']}")

    # ---- 3 段階の候補(主な測り方ごと) ----
    labeled = set()
    for letter, v in vps.items():
        if letter == "raiiwa" or v["photo"]["role"] != "primary":
            continue
        chk = json.load(open(os.path.join(c.STAGE1_OUT, f"check_{v['stage1_key']}.json"), encoding="utf-8"))
        labeled |= {x["match"]["id"] for x in chk["rows"] if x.get("match")}
    ZC = "z14near_fine_skip30|z14"
    T3_SETS = {
        "T3_mixed": [BASE, "z11_uniform100_skip100|photo", ZC],        # 段階1の条件(写真の表示値)が 2 つ混ざる
        "T3_consistent": [ZC, "z14near_fine_skip100|z14", "z14near_u100_skip30|z14"],   # 視点の標高をそろえた 3 条件
    }
    VARIANTS = T3_SETS["T3_mixed"]
    tiers = {}
    for mm in ("saddle_20m", "saddle_d200", "fixed_3km", "frac_5pct"):
        t = {}
        cands_ = {f"T1_0.05deg|{BASE}": ([BASE], 0.05), f"T2_0.10deg|{BASE}": ([BASE], 0.10),
                  f"T1_0.05deg|{ZC}": ([ZC], 0.05), f"T2_0.10deg|{ZC}": ([ZC], 0.10)}
        for tn, keys in T3_SETS.items():
            cands_[f"{tn}_0.05deg"] = (keys, 0.05)
            cands_[f"{tn}_0.10deg"] = (keys, 0.10)
        for tn, (keys, thr) in cands_.items():
            cnt = {"見える": 0, "きわどい": 0, "隠れる": 0, "判定できない": 0}
            lab_cnt = dict(cnt)
            for row in rows:
                vals = [vh(row, k2, mm) for k2 in keys]
                if any(x is None for x in vals):
                    cl = "判定できない"
                elif all(x <= 0 for x in vals):
                    cl = "隠れる"
                elif all(x >= thr for x in vals):
                    cl = "見える"
                else:
                    cl = "きわどい"
                row.setdefault("tiers", {}).setdefault(mm, {})[tn] = cl
                cnt[cl] += 1
                if row["id"] in labeled:
                    lab_cnt[cl] += 1
            t[tn] = {"all": cnt, "photo_labeled": lab_cnt}
        tiers[mm] = t
    say("3 段階の候補(距離の 5%): " + "; ".join(f"{k} {v['all']}" for k, v in tiers["frac_5pct"].items()))

    out = {
        "note": "段階1.5 第1部。見えている高さ = 山頂の見上げ角 − ほかの山(外した範囲より手前)の見上げ角の最大。"
                "木は計算に入らない(地面の標高だけ)。",
        "params": {"eye_m": g.EYE_HEIGHT_M, "k": mt.REFRACTION_K, "methods": vis.METHODS,
                   "configs": {k: {kk: (str(vv) if callable(vv) else vv) for kk, vv in v.items()} for k, v in CONFIGS.items()},
                   "tail_m": vis.TAIL_M, "tail_step_m": vis.TAIL_STEP_M, "summit_search_m": vis.SUMMIT_SEARCH_M,
                   "tier_candidates": TIER_CANDIDATES, "T3_sets": T3_SETS},
        "viewpoints": {k: {"name": v["name"], "where": v["where"], "ele_photo": v["ele_photo"], "ele_gps": v["ele_gps"],
                           "ele_z11": v["ele_z11"], "ele_z14": v["ele_z14"], "z14_cells": v["z14_cells"],
                           "z11_cells": v["z11_cells"]} for k, v in vps.items()},
        "stage1_reproduction": repro,
        "check_mountains": check_rows,
        "step_changes": step_changes,
        "footing_stage1_changed": footing,
        "photo_viewpoints_labeled": photo_rows,
        "near_block_raiiwa": near_block, "far_skyline_raiiwa": far_sky, "open_ranges_raiiwa": open_ranges,
        "blocked_ranges_raiiwa": blocked_ranges, "near_points_15m": near_points, "photo_labeled_ids": sorted(labeled),
        "tiers": tiers,
        "raiiwa_targets": rows,
        "tiles": budget.report(),
        "elapsed_s": round(time.time() - t0, 1), "log": log,
    }
    p = c.dump(out, "visibility.json")
    say(f"書き出し: {p}(所要 {time.time() - t0:.0f} 秒)。タイル: {budget.report()}")


if __name__ == "__main__":
    main()
