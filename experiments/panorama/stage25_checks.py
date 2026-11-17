"""展望図の実証 段階2.5: 確かめ(通信しない。stage25_summits.py の後に)。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_checks.py

1. 山頂の視点の標高: z14 のマスの値と公称の標高の差(15m 以上低い山の一覧。15m は報告用の目安)。
   1003 山に無い 12 座: MOUNTAINS の座標から 300m 以内で z14 がいちばん高いマスまでの距離と標高差(参考。視点には使わない)。
2. 足もとの壁: 76 座の幅(外す距離 30・50・100・200m)、幅の大きい 10 座の隠している地形の距離と、そこに材料の峰があるか。
   横岳・木曽駒ヶ岳は、段階2 の視点(MOUNTAINS の座標)でも同じ測り方で数えて並べる。
3. 対称性(76 座の山頂の視点どうし)。4. 富士山。5. 大菩薩嶺(山頂・OSM の雷岩・段階2 の雷岩の図)。
6. 呼び名の表 out/panorama/dictionary_names.md(commit しない)。
出力: out/panorama/summits_v2/checks.json
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import geometry as g  # noqa: E402
import stage2_common as c  # noqa: E402
import stage15_common as c15  # noqa: E402
import stage2_place as pl  # noqa: E402
import stage2_symmetry as sym  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage25_names as nm  # noqa: E402
import stage25_summits as s25  # noqa: E402
import peak_dictionary as pdict  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

OUT = s25.OUT
LOW_REPORT_M = 15.0


def load_runs():
    with open(os.path.join(OUT, "summary.json"), encoding="utf-8") as fh:
        return {(s["id"], s["kind"]): s for s in json.load(fh)["runs"]}


def load_vis(mid, kind):
    p = os.path.join(OUT, mid, kind, "visible.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def summit_heights(vp_all, z14):
    low, best12 = [], []
    for m in MOUNTAINS:
        v = vp_all[m["id"]]["summit"]
        cell = z14.sample(np.array([v["lat"]]), np.array([v["lon"]]))[0]
        diff = float(cell - v["nominal_ele_m"])
        if diff <= -LOW_REPORT_M:
            low.append({"id": m["id"], "name": m["name"], "source": v["source"], "nominal_m": v["nominal_ele_m"],
                        "z14_m": round(float(cell), 1), "diff_m": round(diff, 1)})
        if v["source"] == "mountains_coord":
            az = np.arange(0, 360, 2.0)
            rr = np.arange(5.0, 300.0 + 1e-9, 5.0)
            A, R = np.meshgrid(az, rr)
            la, lo = c.dest_points(v["lat"], v["lon"], A.ravel(), R.ravel())
            h = z14.sample(la, lo)
            k = int(np.nanargmax(h))
            best12.append({"id": m["id"], "name": m["name"], "z14_at_coord_m": round(float(cell), 1),
                           "max_z14_within_300m": round(float(h[k]), 1), "dist_m": float(R.ravel()[k]),
                           "az": float(A.ravel()[k]), "diff_m": round(float(h[k] - cell), 1)})
    return sorted(low, key=lambda x: x["diff_m"]), best12


def walls(runs, vp_all, materials, z11, z14):
    rows = []
    for m in MOUNTAINS:
        s = runs.get((m["id"], "summit"))
        if s:
            rows.append({"id": m["id"], "name": m["name"], **{f"w{k}": v for k, v in s["wall_width_deg"].items()}})
    top = sorted(rows, key=lambda r: -r["w30"])[:10]
    for r in top:
        with open(os.path.join(OUT, r["id"], "summit", "check.json"), encoding="utf-8") as fh:
            ch = json.load(fh)
        v = vp_all[r["id"]]["summit"]
        near_mats = []
        for mat in materials:
            d, az = g.vincenty_inverse(v["lat"], v["lon"], mat["lat"], mat["lon"])
            if 1.0 < d <= 3200.0:
                near_mats.append((mat, d, az % 360.0))
        rr = []
        for run in ch["wall_runs_skip30"][:3]:
            a0, a1 = run["az_from"], run["az_to"]
            lo, hi = run["dist_m"]
            inside = [(mt["name"], round(d), round(az, 1)) for mt, d, az in near_mats
                      if ((a0 <= az <= a1) if a0 <= a1 else (az >= a0 or az <= a1)) and lo * 0.5 <= d <= hi * 1.5]
            rr.append({**run, "material_peaks_in_run": inside})
        r["runs"] = rr
    # 段階2 の視点(MOUNTAINS の座標)で同じ測り方
    before = {}
    for mid in ("m003", "m008"):
        m = next(x for x in MOUNTAINS if x["id"] == mid)
        ele = z14.sample(np.array([m["lat"]]), np.array([m["lon"]]))[0]
        viewer = {"lat": m["lat"], "lon": m["lon"], "ele_m": float(ele)}
        azs = np.round(np.arange(0.0, 360.0, pl.SKY_AZ_STEP), 4)
        sk = d25.split_skyline(viewer, d25.DrawElev(z11, z14), azs)
        before[mid] = {"viewer": "MOUNTAINS の座標(段階2)", "ele_z14_m": round(float(ele), 1),
                       **{f"w{int(s)}": round(d25.wall_width(sk["near_top"][s], sk["far_top"], pl.SKY_AZ_STEP), 1) for s in d25.SKIPS_M}}
    return {"all": rows, "top10": top, "stage2_viewpoint": before,
            "n_zero_w30": sum(1 for r in rows if r["w30"] == 0), "n_ge90_w30": sum(1 for r in rows if r["w30"] >= 90)}


def symmetry(pts):
    vis = {}
    for mid in pts:
        j = load_vis(mid, "summit")
        if j:
            vis[mid] = {r["id"]: r for r in j["rows"]}
    done = list(vis)
    pairs, hard, soft = 0, [], []
    for i, a in enumerate(done):
        for b in done[i + 1:]:
            ra, rb = vis[a].get(pts[b]["mat_id"]), vis[b].get(pts[a]["mat_id"])
            if ra is None or rb is None:
                continue
            pairs += 1
            if ra["class"] == rb["class"]:
                continue
            it = {"a": pts[a]["name"], "b": pts[b]["name"], "a_sees_b": ra["class"], "b_sees_a": rb["class"],
                  "a_how": ra["how"], "b_how": rb["how"], "dist_km": round(ra["dist_km"], 1),
                  "a_center_vh": round(ra["vh_deg"], 3), "b_center_vh": round(rb["vh_deg"], 3)}
            (hard if {ra["class"], rb["class"]} == {"見える", "隠れる"} else soft).append(it)
    cause = Counter()
    for x in hard:
        seen_how = x["a_how"] if x["a_sees_b"] == "見える" else x["b_how"]
        vh_hidden = x["b_center_vh"] if x["a_sees_b"] == "見える" else x["a_center_vh"]
        if seen_how == "動けば見える":
            cause["見える側が周り 25m の点で見える(場所として扱う)"] += 1
        elif abs(vh_hidden) < 0.05:
            cause["隠れる側の見えている高さが ±0.05° 未満(境目)"] += 1
        else:
            cause["そのほか(両端の高さ・目の高さ・距離の 5% の外し方の差)"] += 1
    return {"summits": len(done), "pairs": pairs, "mismatch_hard": len(hard), "mismatch_soft": len(soft),
            "hard_cause": dict(cause), "soft_by_kind": dict(Counter(f"{x['a_sees_b']}/{x['b_sees_a']}" for x in soft)),
            "hard_examples": sorted(hard, key=lambda x: -x["dist_km"])[:10]}


def daibosatsu():
    s, v = load_vis("m058", "summit"), load_vis("m058", "viewpoint")
    p = os.path.join(c.OUT_ROOT, "daibosatsu", "stage2", "visible.json")
    old = None
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            old = json.load(fh)["rows"]

    def cnt(rows, excl=()):
        rows = [r for r in rows if r["id"] not in excl]
        return {"big": sum(1 for r in rows if r["tier"] == "大" and r["class"] == "見える"),
                "mid": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "見える"),
                "big_marginal": sum(1 for r in rows if r["tier"] == "大" and r["class"] == "きわどい"),
                "mid_marginal": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "きわどい")}
    out = {"summit": cnt(s["rows"]), "osm_raiiwa": cnt(v["rows"])}
    names = lambda rows: {r["display"] for r in rows if r["tier"] in ("大", "中") and r["class"] == "見える"}  # noqa: E731
    out["only_summit"] = sorted(names(s["rows"]) - names(v["rows"]))
    out["only_osm_raiiwa"] = sorted(names(v["rows"]) - names(s["rows"]))
    if old is not None:
        excl = set(v["excluded_own"])
        out["stage2_raiiwa_file"] = cnt(old)
        out["stage2_raiiwa_excluding_own"] = cnt(old, excl)
        out["stage2_raiiwa_has_own"] = sorted(r["material"] for r in old if r["id"] in excl)
        ov = {r["id"]: r["class"] for r in v["rows"]}
        common = [r for r in old if r["id"] in ov and r["tier"] in ("大", "中")]
        out["named_class_diff_vs_stage2_raiiwa"] = sum(1 for r in common if r["class"] != ov[r["id"]])
        out["named_common"] = len(common)
    return out


def fuji(runs):
    j = load_vis("m012", "summit")
    pos = [r for r in j["rows"] if r["summit_angle"] > 0]
    return {"positive_summit_angle": len(pos), "names": [r["display"] for r in pos],
            "max_summit_angle_visible": runs[("m012", "summit")]["max_summit_angle_visible"]}


def yokodake_ne():
    j = load_vis("m003", "summit")
    with open(os.path.join(OUT, "m003", "summit", "check.json"), encoding="utf-8") as fh:
        ch = json.load(fh)
    peaks = {p["label"]: p for p in ch["peaks"]}
    out = []
    for r in j["rows"]:
        if 15.0 <= r["az"] <= 60.0 and r["tier"] in ("大", "中"):
            out.append({"display": r["display"], "az": round(r["az"], 1), "dist_km": round(r["dist_km"], 1), "class": r["class"],
                        "drawn": r["display"] in peaks, "buried": peaks.get(r["display"], {}).get("buried")})
    old = os.path.join(c.OUT_ROOT, "summits", "m003", "visible.json")
    prev = None
    if os.path.exists(old):
        with open(old, encoding="utf-8") as fh:
            prev = {r["id"]: r["class"] for r in json.load(fh)["rows"]}
    for x, r in zip(out, [r for r in j["rows"] if 15.0 <= r["az"] <= 60.0 and r["tier"] in ("大", "中")]):
        x["stage2_class"] = prev.get(r["id"]) if prev else None
    return {"near_wall_NE_15_60": [w for w in ch["wall_runs_skip30"] if w["az_from"] < 60 and w["az_to"] > 15],
            "named_NE_15_60": out}


def compare_gsi1003():
    out = {}
    for mid in ("m002", "m046", "m012", "m057", "m058"):
        p = os.path.join(c.OUT_ROOT, "summits_gsi1003", mid, "visible.json")
        j = load_vis(mid, "summit")
        if not os.path.exists(p) or j is None:
            continue
        with open(p, encoding="utf-8") as fh:
            a = {r["id"]: r for r in json.load(fh)["rows"]}
        b = {r["id"]: r for r in j["rows"]}
        out[mid] = {"rows": len(a), "same_ids": set(a) == set(b),
                    "class_diff": sum(1 for i in a if i in b and a[i]["class"] != b[i]["class"]),
                    "max_vh_diff_deg": max(abs(a[i]["vh_deg"] - b[i]["vh_deg"]) for i in a if i in b)}
    return out


def names_md(D, materials):
    rows = nm.names_table(D, materials)
    L = ["# 百名山 100 座の呼び名(段階2.5)", "",
         "利用者が見て直す用(commit しない)。「今回図に出す名前」の決まりは experiments/panorama/stage25_names.py。", "",
         "| No | 百名山の呼び名 | 1003 山の山名 | 今回図に出す名前 | 決め方 |", "|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['no']} | {r['hyakumeizan']} | {r['material']} | {'**' + r['label'] + '**' if r['changed'] else r['label']} | {r['why']} |")
    with open(os.path.join(c.OUT_ROOT, "dictionary_names.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    return rows


def main():
    import stage21_osm_viewpoints as ov
    import viewpoints as vps
    runs = load_runs()
    led = s25.ledger25()
    z11, z14 = c.Dem(led, 11, allow_fetch=False), c.Dem(led, 14, allow_fetch=False)
    vp_all, _ = vps.build(ov.LocalElev())
    materials, _ = c15.load_materials()
    D = pdict.PeakDictionary()
    marks0 = D.attach(materials)
    marks, changed = nm.apply(marks0, materials, D)
    pts = sym.summit_points(materials, marks0)
    low, best12 = summit_heights(vp_all, z14)
    name_rows = names_md(D, materials)
    s2 = s25.load_stage2_summary()
    summ = [s for (i, k), s in runs.items() if k == "summit"]
    out = {
        "n_runs": len(runs), "n_summit": len(summ), "n_viewpoint": sum(1 for (i, k) in runs if k == "viewpoint"),
        "summit_low_vs_nominal": low, "mountains_coord_best_within_300m": best12,
        "walls": walls(runs, vp_all, materials, z11, z14),
        "symmetry": symmetry(pts), "fuji": fuji(runs), "daibosatsu": daibosatsu(), "yokodake_NE": yokodake_ne(),
        "vs_gsi1003": compare_gsi1003(),
        "kisokoma": {"stage2": {k: s2.get("m008", {}).get(k) for k in ("big_visible", "mid_visible")},
                     "v2": {k: runs[("m008", "summit")][k] for k in ("big_visible", "mid_visible", "wall_width_deg", "big_visible_names")}},
        "unplaced": [{"id": s["id"], "kind": s["kind"], "unplaced": s["unplaced"]} for s in runs.values() if s["unplaced"]],
        "overlaps_total": sum(s["overlaps"] for s in runs.values()),
        "lead_crossings_total": sum(s["lead_crossings"] or 0 for s in runs.values()),
        "peaks_below_frame": [{"id": s["id"], "kind": s["kind"], "labels": s["peaks_below_frame"]} for s in runs.values() if s["peaks_below_frame"]],
        "labels_out_of_frame": [{"id": s["id"], "labels": s["labels_out_of_frame"]} for s in runs.values() if s["labels_out_of_frame"]],
        "clipped": [{"id": s["id"], "kind": s["kind"], "runs": s["clipped_runs"]} for s in runs.values() if s["clipped_runs"]],
        "class_changed_if_bilinear": {"runs_with_change": sum(1 for s in runs.values() if s["class_changed_if_bilinear"]),
                                      "total_rows": sum(s["class_changed_if_bilinear"] for s in runs.values())},
        "big_mid_vs_stage2": [{"id": s["id"], "name": s["name"], "v2": [s["big_visible"], s["mid_visible"]],
                               "stage2": [s2.get(s["id"], {}).get("big_visible"), s2.get(s["id"], {}).get("mid_visible")]}
                              for s in sorted(summ, key=lambda x: x["id"])],
        "names_changed_in_figures": changed, "names_table_changed": sum(1 for r in name_rows if r["changed"]),
        "missing_rows": sum(s["missing_rows"] for s in runs.values()),
    }
    # 展望地の図と山頂の図の違い
    vd = []
    for (mid, k), s in runs.items():
        if k == "viewpoint" and (mid, "summit") in runs:
            a = runs[(mid, "summit")]
            sa = set(a["big_visible_names"] + a["mid_visible_names"])
            sb = set(s["big_visible_names"] + s["mid_visible_names"])
            vd.append({"id": mid, "name": s["name"], "viewpoint": vp_all[mid]["viewpoint"]["label"],
                       "dist_m": round(vp_all[mid]["viewpoint"]["dist_m"]), "az_name": vp_all[mid]["viewpoint"]["az_name"],
                       "dem_diff_m": vp_all[mid]["viewpoint"]["dem_diff_m"],
                       "summit": [a["big_visible"], a["mid_visible"]], "viewpoint_counts": [s["big_visible"], s["mid_visible"]],
                       "wall_summit": a["wall_width_deg"], "wall_viewpoint": s["wall_width_deg"],
                       "only_summit": sorted(sa - sb), "only_viewpoint": sorted(sb - sa)})
    out["viewpoint_vs_summit"] = sorted(vd, key=lambda x: x["id"])
    c.dump(out, os.path.join(OUT, "checks.json"))
    for k in ("n_runs", "summit_low_vs_nominal", "mountains_coord_best_within_300m", "symmetry", "fuji", "daibosatsu",
              "yokodake_NE", "vs_gsi1003", "kisokoma", "unplaced", "overlaps_total", "class_changed_if_bilinear",
              "viewpoint_vs_summit", "names_table_changed", "missing_rows", "peaks_below_frame", "labels_out_of_frame"):
        print(k, json.dumps(out[k], ensure_ascii=False, default=str)[:1500])
    w = out["walls"]
    print("walls", {k: w[k] for k in ("stage2_viewpoint", "n_zero_w30", "n_ge90_w30")})
    for r in w["top10"]:
        print("  ", r["id"], r["name"], r["w30"], r["w50"], r["w100"], r["w200"], [(x["az_from"], x["az_to"], x["dist_m"], x["material_peaks_in_run"]) for x in r["runs"]])


if __name__ == "__main__":
    main()
