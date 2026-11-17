"""展望図の実証 段階2.5 第4部: 視点を直した 76 座の全周の図(山頂の視点と、OSM の展望地の視点)。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_summits.py --plan-tiles [--fetch] [--ids ...]
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_summits.py [--ids m003,m008,...] [--kinds summit,viewpoint] [--skip-done]
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_summits.py --index-only

- 視点は viewpoints.py(山頂=1003 山の点、無ければ MOUNTAINS の座標。300m 以内の OSM の展望地)。
- 見える・見えないの区分は段階2 と同じ(stage2_view.evaluate_place。標高はマスの値)。
- 描き方は stage25_draw(3km 以内は双線形補間・図の上端・上は省略)、呼び名は stage25_names。
- 標高タイル: 通信は --plan-tiles --fetch のときだけ(段階2.5 の台帳 cache/panorama/stage25_tile_ledger.json、
  z14 1500 枚・z11 300 枚まで、1 枚ごとに 1 秒以上)。図を作るときは手元のタイルだけを使う。
出力: out/panorama/summits_v2/<id>/summit/・<id>/viewpoint/(panorama_360_x15.html・visible.json・check.json)、
      out/panorama/summits_v2/index.html・summary.json・viewpoints.json
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import stage2_common as c  # noqa: E402
import stage15_common as c15  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_place as pl  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage25_names as nm  # noqa: E402
import peak_dictionary as pdict  # noqa: E402
import viewpoints as vps  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

OUT = os.path.join(c.OUT_ROOT, "summits_v2")
STAGE2_OUT = os.path.join(c.OUT_ROOT, "summits")
LEDGER25 = os.path.join(c.ROOT, "cache", "panorama", "stage25_tile_ledger.json")
FETCH_LOG = os.path.join(c.ROOT, "cache", "panorama", "stage25_fetch_log.json")
LIMITS25 = {11: 300, 14: 1500}
PX360 = 24.0
FAR_M = 200000.0
NEAR_TILE_M = 3100.0
OSM_CREDIT = "、© OpenStreetMap contributors(ODbL)"
OSM_DIRECTION_NOTE = "開けている方角は登録されていません。木などで見えない方角がありえます。"
TRIAL = ["m003", "m008", "m002", "m058", "m012"]


def ledger25():
    if not os.path.exists(LEDGER25):
        os.makedirs(os.path.dirname(LEDGER25), exist_ok=True)
        base = {str(z): c.TileLedger.files(z) for z in (11, 14)}
        with open(LEDGER25, "w", encoding="utf-8") as fh:
            json.dump({"note": "段階2.5 で新しく取った標高タイルの数え方: 各ズームの枚数 − ここに書いた作業前の枚数。"
                               "z14 は 1500 枚・z11 は 300 枚まで。", "baseline_files": base,
                       "created": datetime.now().isoformat(timespec="minutes")}, fh, ensure_ascii=False, indent=1)
    return c.TileLedger(LEDGER25, LIMITS25)


def viewer_list(vp_all, ids, kinds):
    out = []
    for mid in ids:
        e = vp_all[mid]
        if "summit" in kinds:
            out.append(e["summit"])
        if "viewpoint" in kinds and e["viewpoint"]:
            out.append(e["viewpoint"])
    return out


def tiles_needed(z11, z14, v, far_m=FAR_M):
    t11 = c.disc_tiles(z11, v["lat"], v["lon"], far_m, n_az=360, n_r=80)
    t14 = c.disc_tiles(z14, v["lat"], v["lon"], NEAR_TILE_M, n_az=72, n_r=10)
    return t11, t14


def plan_tiles(vp_all, ids, fetch=False):
    led = ledger25()
    z11, z14 = c.Dem(led, 11, allow_fetch=fetch), c.Dem(led, 14, allow_fetch=fetch)
    # 減らす順: 展望地の図 → 1003 山に無い 12 座 → 残り。なので取る順は逆(残り → 12 座 → 展望地)
    groups = [("山頂(1003 山の点)", [v for v in viewer_list(vp_all, ids, ["summit"]) if v["source"] == vps.SRC_SUMMIT]),
              ("山頂(MOUNTAINS の座標)", [v for v in viewer_list(vp_all, ids, ["summit"]) if v["source"] == vps.SRC_MOUNTAINS]),
              ("展望地", viewer_list(vp_all, ids, ["viewpoint"]))]
    log = {"started": datetime.now().isoformat(timespec="seconds"), "groups": []}
    seen11, seen14 = set(), set()
    for name, vs in groups:
        m11, m14 = set(), set()
        for v in vs:
            t11, t14 = tiles_needed(z11, z14, v)
            m11 |= {t for t in t11 if not z11.have(*t)} - seen11
            m14 |= {t for t in t14 if not z14.have(*t)} - seen14
        seen11 |= m11
        seen14 |= m14
        g = {"group": name, "n_viewers": len(vs), "missing_z11": len(m11), "missing_z14": len(m14)}
        print(g, flush=True)
        if fetch:
            for z, dem, miss in ((14, z14, m14), (11, z11, m11)):
                if led.used(z) + len(miss) > led.limits[z]:
                    g[f"skipped_z{z}"] = f"上限 {led.limits[z]} 枚を超えるので取らない(今 {led.used(z)} 枚)"
                    print(g[f"skipped_z{z}"], flush=True)
                    continue
                if c.free_gb() < c.MIN_FREE_GB:
                    g["stopped"] = "ディスクの空き"
                    break
                r = dem.ensure(sorted(miss))
                g[f"ensure_z{z}"] = r
                g[f"fetched_z{z}"] = dem.fetched
                g[f"failed_z{z}"] = dem.failed
                if dem.stopped:
                    g[f"stopped_z{z}"] = dem.stopped
                    print("止めた:", z, dem.stopped, flush=True)
        log["groups"].append(g)
    log["report"] = led.report()
    log["statuses"] = {"z11": dict(Counter(map(str, z11.session.statuses))), "z14": dict(Counter(map(str, z14.session.statuses)))}
    log["finished"] = datetime.now().isoformat(timespec="seconds")
    if fetch:
        prev = []
        if os.path.exists(FETCH_LOG):
            with open(FETCH_LOG, encoding="utf-8") as fh:
                prev = json.load(fh)
        prev.append(log)
        c.dump(prev, FETCH_LOG)
    print("台帳:", led.report(), log["statuses"], flush=True)
    return log


def own_material_ids(mid, materials, marks):
    return {m["id"] for m in materials if mid in marks.get(m["id"], {}).get("m76_ids", []) or m["id"] == mid}


def vp_dir(v):
    return os.path.join(OUT, v["id"], v["kind"])


def run_one(v, ctx):
    t0 = time.time()
    materials, marks, elev, delev, z14 = ctx["materials"], ctx["marks"], ctx["elev"], ctx["delev"], ctx["z14"]
    place = {"lat": v["lat"], "lon": v["lon"]}
    excl = own_material_ids(v["id"], materials, marks)
    targets = pl.candidates(place, materials, exclude_ids=excl, max_m=FAR_M)
    res = sv.evaluate_place(place, targets, elev, z14)
    rows = pl.rows_for(res, targets, marks)
    viewer = dict(place, ele_m=res["viewer_ele_m"])
    # 補間した地形で区分すると変わるか(代表点だけ。区分は段階2 のやり方のまま残す)
    rb = sv.evaluate_point(viewer, targets, delev)
    changed_bilinear = [{"display": rows[i]["display"], "tier": rows[i]["tier"], "cell": res["center"]["class"][i],
                         "bilinear": rb["class"][i], "dist_km": round(rows[i]["dist_km"], 2)}
                        for i in range(len(rows)) if rb["class"][i] != res["center"]["class"][i]]
    bil_center = float(d25.bilinear_sample(z14, np.array([v["lat"]]), np.array([v["lon"]]))[0])
    t1 = time.time()
    azs = np.round(np.arange(0.0, 360.0 + 1e-9, pl.SKY_AZ_STEP), 4)
    sky = d25.split_skyline(viewer, delev, azs % 360.0)
    sky["az"] = azs
    walls = {int(s): round(d25.wall_width(sky["near_top"][s][:-1], sky["far_top"][:-1], pl.SKY_AZ_STEP), 1) for s in d25.SKIPS_M}
    runs30 = d25.wall_runs(azs[:-1], sky["near_top"][30.0][:-1], sky["far_top"][:-1], sky["near_dist"][30.0][:-1])
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    minor = pl.choose_minor(rows, named, 0.0, 360.0, sky, 1)
    peaks = pl.figure_peaks(viewer, delev, sky, rows, 0.0, 360.0, minor)
    title = (f"{v['name']}の山頂からの展望(全周、縦 1.5 倍)" if v["kind"] == "summit"
             else f"{v['name']}の{v['label']}からの展望(全周、縦 1.5 倍)")
    credit_extra = OSM_CREDIT if v.get("osm_used") else ""
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=PX360, v_exag=1.5, title=title,
                            credit_extra=credit_extra)
    runs = pl.near_runs(sky, ch["angle_range"][0])
    if runs:
        svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=PX360, v_exag=1.5, title=title,
                                near_label=pl.near_labels(runs, rows), credit_extra=credit_extra)
    t_fig = time.time() - t1
    src = vps.source_text(v)
    nominal = v.get("nominal_ele_m")
    intro = (f"<p><b>{html.escape(src)}</b>。視点の標高は標高タイル(細かいほう)のマスの値 {res['viewer_ele_m']:.0f}m"
             + (f"(公称の標高 {nominal:.0f}m)" if nominal else "") + " + 目の高さ 1.6m。")
    if v["kind"] == "viewpoint" and not v.get("direction_raw"):
        intro += html.escape(OSM_DIRECTION_NOTE)
    intro += ("距離で層に分け、遠い層ほど薄い色で重ねた。日本百名山(赤)とヤマビヨリの 76 座(青)は、見えていれば必ず名前を出す。"
              "灰色は、名前の無い区間(8° 以上)を埋める山。3km 以内の足もとの地形は斜線で、高さはマスの値を補間して描いた"
              "(見える・見えないの判定はマスの値のまま)。足もとの地形が図の上端を超える所は切って「上は省略」とした。"
              "木は計算に入らないので、樹林では実際には見えない方角がある。横にスクロールできます。")
    if v["kind"] == "viewpoint":
        intro += ' <a href="../summit/panorama_360_x15.html">山頂の図へ</a>'
    elif ctx["vp_all"][v["id"]]["viewpoint"] is not None:
        intro += ' <a href="../viewpoint/panorama_360_x15.html">展望地の図へ</a>'
    intro += ' <a href="../../index.html">一覧へ</a></p>'
    d = vp_dir(v)
    os.makedirs(d, exist_ok=True)
    footer = html.escape("© OpenStreetMap contributors(ODbL)。") if v.get("osm_used") else ""
    with open(os.path.join(d, "panorama_360_x15.html"), "w", encoding="utf-8") as fh:
        fh.write(d25.page(title, intro + dw.legend(), [f'<div class="scroll">{svg}</div>'], len(dw.DEFAULT_BANDS), footer))
    vinfo = {k: v.get(k) for k in ("id", "name", "kind", "source", "label", "center_name", "nominal_ele_m",
                                   "dist_m", "az_deg", "az_name", "dem_diff_m", "borrowed_name", "name_unverified")}
    vinfo.update(ele_z14_m=res["viewer_ele_m"], ele_bilinear_m=round(bil_center, 2), source_text=src)
    c.dump({"viewpoint": vinfo, "ring": res["ring"], "excluded_own": sorted(excl), "rows": rows},
           os.path.join(d, "visible.json"))
    ch["near_runs"] = runs
    ch["wall_width_deg"] = walls
    ch["wall_runs_skip30"] = runs30[:8]
    ch["smooth_near"] = d25.smoothness(sky["ang"][:, 0])
    ch["bilinear_fallback_samples"] = delev.fallback
    ch["class_changed_if_bilinear"] = changed_bilinear
    ch["viewer_bilinear_minus_cell_m"] = round(bil_center - res["viewer_ele_m"], 2)
    ch["peaks"] = [{"label": p["label"], "tier": p["tier"], "marginal": p["marginal"], "az": round(p["az"], 2),
                    "dist_km": round(p["dist_km"], 1), "buried": p["buried"], "snap_deg": round(p["snap_deg"], 4),
                    "float_unsnapped_deg": p.get("float_unsnapped_deg")} for p in peaks]
    c.dump(ch, os.path.join(d, "check.json"))
    big_vis = [r for r in rows if r["tier"] == "大" and r["class"] == "見える"]
    far_big = max(big_vis, key=lambda r: r["dist_km"]) if big_vis else None
    return {"id": v["id"], "name": v["name"], "kind": v["kind"], "source": v["source"], "source_text": src,
            "nominal_ele_m": nominal, "viewer_ele_z14_m": res["viewer_ele_m"], "n_targets": len(targets),
            "class": dict(Counter(r["class"] for r in rows)),
            "big_visible": len(big_vis), "big_marginal": sum(1 for r in rows if r["tier"] == "大" and r["class"] == "きわどい"),
            "mid_visible": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "見える"),
            "mid_marginal": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "きわどい"),
            "big_visible_names": sorted(r["display"] for r in big_vis),
            "mid_visible_names": sorted(r["display"] for r in rows if r["tier"] == "中" and r["class"] == "見える"),
            "farthest_big": None if far_big is None else {"name": far_big["display"], "km": round(far_big["dist_km"], 1)},
            "max_summit_angle_visible": round(max([r["summit_angle"] for r in rows if r["class"] in ("見える", "きわどい")] or [-99]), 3),
            "n_positive_angle_visible": sum(1 for r in rows if r["class"] in ("見える", "きわどい") and r["summit_angle"] > 0),
            "wall_width_deg": walls, "wall_top_run": runs30[0] if runs30 else None,
            "clipped_runs": ch["clipped_runs"], "class_changed_if_bilinear": len(changed_bilinear),
            "unplaced": ch["unplaced_big_mid"], "overlaps": ch["overlaps"], "n_names": ch["n_names"],
            "lead_crossings": ch["correspondence"].get("lead_crossings"),
            "peaks_below_frame": ch["peaks_below_frame"], "labels_out_of_frame": ch["labels_out_of_frame"],
            "missing_rows": sum(1 for r in rows if any(r["missing"].values())),
            "sec_total": round(time.time() - t0, 1), "sec_figure": round(t_fig, 1)}


def load_stage2_summary():
    p = os.path.join(STAGE2_OUT, "summary.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return {s["id"]: s for s in json.load(fh)["summits"]}


def wall30(s):
    w = s["wall_width_deg"]
    return w.get(30, w.get("30"))


def write_index(summary, vp_all):
    s2 = load_stage2_summary()
    by = {}
    for s in summary:
        by.setdefault(s["id"], {})[s["kind"]] = s
    trs = []
    for m in MOUNTAINS:
        e = by.get(m["id"], {})
        su, vw = e.get("summit"), e.get("viewpoint")
        old = s2.get(m["id"], {})
        if not su:
            trs.append(f"<tr><td>{m['id']}</td><td>{html.escape(m['name'])}</td><td colspan=8>未計算</td></tr>")
            continue
        sv_ = vp_all[m["id"]]["summit"]
        srcs = {"summit_gsi": "山頂の点", "mountains_coord": "ヤマビヨリの座標(山頂の点ではない)"}[su["source"]]
        if sv_.get("borrowed_name"):
            srcs += f"・展望地「{html.escape(sv_['borrowed_name']['name'])}」と同じ場所"
        big = f"{su['big_visible']}" + (f"(+{su['big_marginal']})" if su["big_marginal"] else "")
        mid = f"{su['mid_visible']}" + (f"(+{su['mid_marginal']})" if su["mid_marginal"] else "")
        oldbm = f"{old.get('big_visible', '—')} / {old.get('mid_visible', '—')}"
        vlink = "—"
        if vw:
            vv = vp_all[m["id"]]["viewpoint"]
            vlink = (f'<a href="{m["id"]}/viewpoint/panorama_360_x15.html">{html.escape(vv["label"])}</a>'
                     f"({vv['az_name']} {vv['dist_m']:.0f}m・百 {vw['big_visible']} / 76 {vw['mid_visible']})")
        trs.append(f"<tr><td>{m['id']}</td><td><a href=\"{m['id']}/summit/panorama_360_x15.html\">{html.escape(m['name'])}</a></td>"
                   f"<td>{srcs}</td><td class=n>{su['viewer_ele_z14_m']:.0f}m / {su['nominal_ele_m']:.0f}m</td>"
                   f"<td class=n>{big} / {mid}</td><td class=n>{oldbm}</td><td class=n>{wall30(su):.0f}°</td>"
                   f"<td>{vlink}</td></tr>")
    diff_rows = []
    for mid_, e in by.items():
        if "summit" in e and "viewpoint" in e:
            a, b = e["summit"], e["viewpoint"]
            only_s = sorted(set(a["big_visible_names"] + a["mid_visible_names"]) - set(b["big_visible_names"] + b["mid_visible_names"]))
            only_v = sorted(set(b["big_visible_names"] + b["mid_visible_names"]) - set(a["big_visible_names"] + a["mid_visible_names"]))
            diff_rows.append(f"<tr><td>{html.escape(a['name'])}</td><td>{html.escape(vp_all[mid_]['viewpoint']['label'])}</td>"
                             f"<td>{html.escape('、'.join(only_s)) or '—'}</td><td>{html.escape('、'.join(only_v)) or '—'}</td></tr>")
    body = ("<p>ヤマビヨリの 76 座の展望図(段階2.5)。視点を山頂の点(国土地理院)に直し、山頂から 300m 以内に OpenStreetMap の"
            "展望地(山頂より 50m を超えて低くないもの)があれば、その図も作った。数は「見える」(計算の条件を 3 通り変えてもどれでも見える)。"
            "(+n) は境目。百名山にも入る 76 座は百名山の数に入れる。自分自身は数えない。木は計算に入らない。"
            "足もとの壁 = 3km 以内の地形が、その先の地形より高く出る方位の幅(視点から 30m を外す)。</p>"
            "<table><thead><tr><th>id</th><th>山(山頂の図)</th><th>視点の出どころ</th><th>視点の標高 / 公称</th>"
            "<th>見える 百名山 / 76 座</th><th>段階2</th><th>足もとの壁</th><th>展望地の図</th></tr></thead><tbody>"
            + "".join(trs) + "</tbody></table>")
    if diff_rows:
        body += ("<h2>山頂の図と展望地の図の違い(見える百名山・76 座)</h2><table><thead><tr><th>山</th><th>展望地</th>"
                 "<th>山頂だけで見える</th><th>展望地だけで見える</th></tr></thead><tbody>" + "".join(diff_rows) + "</tbody></table>")
    body = body.replace("<td class=n>", '<td style="text-align:right;font-variant-numeric:tabular-nums">')
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(d25.page("76 座の展望図 段階2.5(試作)", body, [], len(dw.DEFAULT_BANDS),
                          html.escape("展望地: © OpenStreetMap contributors(ODbL)。")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=None)
    ap.add_argument("--kinds", default="summit,viewpoint")
    ap.add_argument("--plan-tiles", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--index-only", action="store_true")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    led = ledger25()
    import stage21_osm_viewpoints as ov
    vp_all, meta = vps.build(ov.LocalElev())
    c.dump({"osm_meta": meta, "viewpoints": vp_all}, os.path.join(OUT, "viewpoints.json"))
    ids = args.ids.split(",") if args.ids else [m["id"] for m in MOUNTAINS]
    if args.plan_tiles:
        plan_tiles(vp_all, ids, fetch=args.fetch)
        return
    spath = os.path.join(OUT, "summary.json")
    prev = {}
    if os.path.exists(spath):
        with open(spath, encoding="utf-8") as fh:
            prev = {(s["id"], s["kind"]): s for s in json.load(fh)["runs"]}
    if not args.index_only:
        materials, _ = c15.load_materials()
        D = pdict.PeakDictionary()
        marks0 = D.attach(materials)
        marks, changed = nm.apply(marks0, materials, D)
        z11, z14 = c.Dem(led, 11, allow_fetch=False), c.Dem(led, 14, allow_fetch=False)
        ctx = {"materials": materials, "marks": marks, "elev": sv.Elev(z11, z14), "z14": z14, "vp_all": vp_all}
        for v in viewer_list(vp_all, ids, args.kinds.split(",")):
            if args.skip_done and (v["id"], v["kind"]) in prev:
                continue
            t11, t14 = tiles_needed(z11, z14, v)
            m11 = sum(1 for t in t11 if not z11.have(*t))
            m14 = sum(1 for t in t14 if not z14.have(*t))
            if m11 or m14:
                print(v["id"], v["kind"], f"タイル不足 z11 {m11}・z14 {m14}", flush=True)
                continue
            ctx["delev"] = d25.DrawElev(z11, z14)
            s = run_one(v, ctx)
            prev[(v["id"], v["kind"])] = s
            print(v["id"], v["kind"], v["name"], {k: s[k] for k in ("big_visible", "mid_visible", "wall_width_deg", "unplaced",
                                                                    "class_changed_if_bilinear", "sec_total")}, flush=True)
            c.dump({"runs": list(prev.values())}, spath)
    order = {m["id"]: i for i, m in enumerate(MOUNTAINS)}
    runs = sorted(prev.values(), key=lambda s: (order[s["id"]], s["kind"] != "summit"))
    c.dump({"runs": runs}, spath)
    write_index(runs, vp_all)


if __name__ == "__main__":
    main()
