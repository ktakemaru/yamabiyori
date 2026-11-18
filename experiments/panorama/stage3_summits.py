"""展望図の実証 段階3 第2部-B: 76 座の全周の図を、手直し(3km より先の補間・稜線・呼び名)を入れて作り直す。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_summits.py --plan-tiles [--fetch] [--ids ...]
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_summits.py [--ids m003,...] [--kinds summit,viewpoint] [--skip-done]
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_summits.py --index-only

- 視点は viewpoints.py(段階2.5 と同じ決まり。main の取り込みで 14 座の座標が国土地理院の山頂の点になった)。
- 見える・見えないの区分は段階2 と同じ(stage2_view.evaluate_place。標高はマスの値)。変えていない。
- 描き方は stage3_draw(3km より先も z11 の補間・稜線を輪郭と同じ距離の標本で)、呼び名は stage3_names。
- 標高タイル: 通信は --plan-tiles --fetch のときだけ。段階3 の台帳 cache/panorama/stage3_tile_ledger.json
  (z14 300 枚・z11 100 枚まで、1 枚ごとに 1 秒以上)。図を作るときは手元のタイルだけを使う。
出力: out/panorama/summits_v3/<id>/summit/・<id>/viewpoint/(panorama_360_x15.html・visible.json・check.json)、
      out/panorama/summits_v3/index.html・summary.json・viewpoints.json(段階2.5 の summits_v2 は消さない)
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
import stage25_summits as s25  # noqa: E402
import stage3_draw as d3  # noqa: E402
import stage3_names as n3  # noqa: E402
import peak_dictionary as pdict  # noqa: E402
import viewpoints as vps  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

OUT = os.path.join(c.OUT_ROOT, "summits_v3")
V2_OUT = os.path.join(c.OUT_ROOT, "summits_v2")
LEDGER3 = os.path.join(c.ROOT, "cache", "panorama", "stage3_tile_ledger.json")
FETCH_LOG3 = os.path.join(c.ROOT, "cache", "panorama", "stage3_fetch_log.json")
LIMITS3 = {11: 100, 14: 300}
TRIAL = ["m003", "m008", "m032", "m039", "m050"]   # 横岳・木曽駒ヶ岳・棒ノ折山・唐松岳・金峰山
BAND_3_10 = (3000.0, 10000.0)


def ledger3():
    if not os.path.exists(LEDGER3):
        os.makedirs(os.path.dirname(LEDGER3), exist_ok=True)
        base = {str(z): c.TileLedger.files(z) for z in (11, 14)}
        with open(LEDGER3, "w", encoding="utf-8") as fh:
            json.dump({"note": "段階3 で新しく取った標高タイルの数え方: 各ズームの枚数 − ここに書いた作業前の枚数。"
                               "z14 は 300 枚・z11 は 100 枚まで。", "baseline_files": base,
                       "created": datetime.now().isoformat(timespec="minutes")}, fh, ensure_ascii=False, indent=1)
    return c.TileLedger(LEDGER3, LIMITS3)


def plan_tiles(vp_all, ids, fetch=False):
    led = ledger3()
    z11, z14 = c.Dem(led, 11, allow_fetch=fetch), c.Dem(led, 14, allow_fetch=fetch)
    vs = s25.viewer_list(vp_all, ids, ["summit", "viewpoint"])
    m11, m14 = set(), set()
    for v in vs:
        t11, t14 = s25.tiles_needed(z11, z14, v)
        m11 |= {t for t in t11 if not z11.have(*t)}
        m14 |= {t for t in t14 if not z14.have(*t)}
    log = {"started": datetime.now().isoformat(timespec="seconds"), "n_viewers": len(vs),
           "missing_z11": len(m11), "missing_z14": len(m14)}
    print(log, flush=True)
    if fetch:
        for z, dem, miss in ((14, z14, m14), (11, z11, m11)):
            if led.used(z) + len(miss) > led.limits[z]:
                log[f"skipped_z{z}"] = f"上限 {led.limits[z]} 枚を超えるので取らない(今 {led.used(z)} 枚)"
                print(log[f"skipped_z{z}"], flush=True)
                continue
            r = dem.ensure(sorted(miss))
            log[f"ensure_z{z}"] = r
            log[f"fetched_z{z}"] = dem.fetched
            log[f"failed_z{z}"] = dem.failed
            if dem.stopped:
                log[f"stopped_z{z}"] = dem.stopped
        log["statuses"] = {"z11": dict(Counter(map(str, z11.session.statuses))),
                           "z14": dict(Counter(map(str, z14.session.statuses)))}
        prev = []
        if os.path.exists(FETCH_LOG3):
            with open(FETCH_LOG3, encoding="utf-8") as fh:
                prev = json.load(fh)
        prev.append(log)
        c.dump(prev, FETCH_LOG3)
    log["report"] = led.report()
    print("台帳:", led.report(), flush=True)
    return log


def vp_dir(v):
    return os.path.join(OUT, v["id"], v["kind"])


def load_v2_visible(v):
    p = os.path.join(V2_OUT, v["id"], v["kind"], "visible.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def class_table(rows):
    """材料の id → 区分(見える・きわどい・隠れる …)。呼び名は変わるので id で持つ。"""
    return {r["id"]: r["class"] for r in rows}


def float_counts(peaks):
    return {"float_unsnapped": sum(1 for p in peaks if p.get("float_unsnapped_deg")),
            "buried": sum(1 for p in peaks if p.get("buried")),
            "snapped": sum(1 for p in peaks if abs(p.get("snap_deg") or 0.0) > 1e-9)}


def run_one(v, ctx, compare_old=True):
    t0 = time.time()
    materials, marks, elev, z11, z14 = ctx["materials"], ctx["marks"], ctx["elev"], ctx["z11"], ctx["z14"]
    place = {"lat": v["lat"], "lon": v["lon"]}
    excl = s25.own_material_ids(v["id"], materials, marks)
    targets = pl.candidates(place, materials, exclude_ids=excl, max_m=s25.FAR_M)
    res = sv.evaluate_place(place, targets, elev, z14)
    rows = pl.rows_for(res, targets, marks)
    viewer = dict(place, ele_m=res["viewer_ele_m"])
    delev = d3.DrawElev3(z11, z14)
    azs = np.round(np.arange(0.0, 360.0 + 1e-9, pl.SKY_AZ_STEP), 4)
    sky = d25.split_skyline(viewer, delev, azs % 360.0)
    sky["az"] = azs
    walls = {int(s): round(d25.wall_width(sky["near_top"][s][:-1], sky["far_top"][:-1], pl.SKY_AZ_STEP), 1) for s in d25.SKIPS_M}
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    minor = pl.choose_minor(rows, named, 0.0, 360.0, sky, 1)
    peaks = d3.figure_peaks_v3(viewer, delev, sky, rows, 0.0, 360.0, minor, n3.figure_labels)
    # 前後の比べ(段階2.5 の描き方: 3km より先はマスの値・稜線は 20m 刻み・呼び名は全部の候補で括弧)
    cmp = {}
    t_cmp = time.time()
    if compare_old:
        old_elev = d3.DrawElev3(z11, z14, far_bilinear=False)
        o310_old = d3.outline_between(viewer, old_elev, azs % 360.0, *BAND_3_10)
        o310_new = d3.outline_between(viewer, delev, azs % 360.0, *BAND_3_10)
        sky_old = d25.split_skyline(viewer, old_elev, azs % 360.0)
        sky_old["az"] = azs
        minor_old = pl.choose_minor(rows, named, 0.0, 360.0, sky_old, 1)
        peaks_old = pl.figure_peaks(viewer, old_elev, sky_old, rows, 0.0, 360.0, minor_old)
        cmp = {"step_3_10km": {"cell": d3.step_stats(o310_old), "bilinear": d3.step_stats(o310_new)},
               "float": {"stage25": float_counts(peaks_old), "stage3": float_counts(peaks)},
               "ridge_excess": {"stage25": d3.ridge_excess(peaks_old, sky_old), "stage3": d3.ridge_excess(peaks, sky)},
               "labels_with_bracket": {"stage25": sorted(p["label"] for p in peaks_old if n3.has_bracket(p["label"])),
                                       "stage3": sorted(p["label"] for p in peaks if n3.has_bracket(p["label"]))}}
    else:
        cmp = {"ridge_excess": {"stage3": d3.ridge_excess(peaks, sky)}}
    t_cmp = time.time() - t_cmp
    t1 = time.time()
    title = (f"{v['name']}の山頂からの展望(全周、縦 1.5 倍)" if v["kind"] == "summit"
             else f"{v['name']}の{v['label']}からの展望(全周、縦 1.5 倍)")
    credit_extra = s25.OSM_CREDIT if v.get("osm_used") else ""
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra=credit_extra)
    runs = pl.near_runs(sky, ch["angle_range"][0])
    if runs:
        svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                                near_label=pl.near_labels(runs, rows), credit_extra=credit_extra)
    t_fig = time.time() - t1
    src = vps.source_text(v)
    nominal = v.get("nominal_ele_m")
    intro = (f"<p><b>{html.escape(src)}</b>。視点の標高は標高タイル(細かいほう)のマスの値 {res['viewer_ele_m']:.0f}m"
             + (f"(公称の標高 {nominal:.0f}m)" if nominal else "") + " + 目の高さ 1.6m。")
    if v["kind"] == "viewpoint" and not v.get("direction_raw"):
        intro += html.escape(s25.OSM_DIRECTION_NOTE)
    intro += ("距離で層に分け、遠い層ほど薄い色で重ねた。日本百名山(赤)とヤマビヨリの 76 座(青)は、見えていれば必ず名前を出す。"
              "灰色は、名前の無い区間(8° 以上)を埋める山。3km 以内の足もとの地形は斜線。地形の高さは、3km 以内も 3km より先も"
              "マスの値を補間して描いた(見える・見えないの判定はマスの値のまま)。足もとの地形が図の上端を超える所は切って「上は省略」とした。"
              "名前の括弧は、同じ図に同じ名前の山が 2 つ以上あるときだけ付けた。"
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
    vinfo.update(ele_z14_m=res["viewer_ele_m"], source_text=src)
    c.dump({"viewpoint": vinfo, "ring": res["ring"], "excluded_own": sorted(excl), "rows": rows,
            "labels": {p["row_id"]: p["label"] for p in peaks}},
           os.path.join(d, "visible.json"))
    # 段階2.5 の図との区分の一致(視点が同じ山だけ意味がある。呼び名ではなく材料の id で比べる)
    v2 = load_v2_visible(v)
    cls_now = class_table(rows)
    class_vs_v2 = None
    if v2 is not None:
        cls_v2 = class_table(v2["rows"])
        same_vp = (abs(v2["viewpoint"].get("ele_z14_m", -1) - res["viewer_ele_m"]) < 1e-6)
        both = set(cls_now) & set(cls_v2)
        diff = sorted(k for k in both if cls_now[k] != cls_v2[k])
        class_vs_v2 = {"same_viewer_height": same_vp, "n_diff": len(diff), "diff_ids": diff[:20],
                       "only_v3": sorted(set(cls_now) - set(cls_v2)), "only_v2": sorted(set(cls_v2) - set(cls_now))}
    ch["near_runs"] = runs
    ch["wall_width_deg"] = walls
    ch["fallback"] = {"near": delev.fallback_near, "far": delev.fallback_far}
    ch["compare"] = cmp
    ch["class_vs_v2"] = class_vs_v2
    ch["bracket_check"] = n3.bracket_check([p["label"] for p in peaks])
    ch["peaks"] = [{"label": p["label"], "tier": p["tier"], "marginal": p["marginal"], "az": round(p["az"], 2),
                    "dist_km": round(p["dist_km"], 1), "buried": p["buried"], "snap_deg": round(p["snap_deg"], 4),
                    "float_unsnapped_deg": p.get("float_unsnapped_deg"), "row_id": p["row_id"]} for p in peaks]
    c.dump(ch, os.path.join(d, "check.json"))
    big_vis = [r for r in rows if r["tier"] == "大" and r["class"] == "見える"]
    labels = {p["row_id"]: p["label"] for p in peaks}
    big_names = sorted(labels.get(r["id"], r["display"]) for r in big_vis)
    mid_names = sorted(labels.get(r["id"], r["display"]) for r in rows if r["tier"] == "中" and r["class"] == "見える")
    shown = [p["label"] for p in peaks]
    return {"id": v["id"], "name": v["name"], "kind": v["kind"], "source": v["source"], "source_text": src,
            "nominal_ele_m": nominal, "viewer_ele_z14_m": res["viewer_ele_m"], "n_targets": len(targets),
            "class": dict(Counter(r["class"] for r in rows)),
            "big_visible": len(big_vis), "big_marginal": sum(1 for r in rows if r["tier"] == "大" and r["class"] == "きわどい"),
            "mid_visible": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "見える"),
            "mid_marginal": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "きわどい"),
            "big_visible_names": big_names, "mid_visible_names": mid_names,
            "big_visible_ids": sorted(r["id"] for r in big_vis),
            "wall_width_deg": walls, "unplaced": ch["unplaced_big_mid"], "overlaps": ch["overlaps"], "n_names": ch["n_names"],
            "labels_out_of_frame": ch["labels_out_of_frame"], "peaks_below_frame": ch["peaks_below_frame"],
            "hiru_and_tanzawa": ("蛭ヶ岳" in shown and "丹沢山" in shown),
            "compare": cmp, "class_vs_v2": class_vs_v2, "bracket_without_pair": ch["bracket_check"]["without_pair"],
            "fallback": ch["fallback"],
            "sec_total": round(time.time() - t0, 1), "sec_figure": round(t_fig, 1), "sec_compare": round(t_cmp, 1)}


def load_v2_summary():
    p = os.path.join(V2_OUT, "summary.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return {(s["id"], s["kind"]): s for s in json.load(fh)["runs"]}


def write_index(summary, vp_all):
    v2 = load_v2_summary()
    v2vp = {}
    p = os.path.join(V2_OUT, "viewpoints.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            v2vp = json.load(fh)["viewpoints"]
    by = {}
    for s in summary:
        by.setdefault(s["id"], {})[s["kind"]] = s
    src_name = {"summit_gsi": "山頂の点", "mountains_coord": "ヤマビヨリの座標(山頂の点ではない)"}
    trs = []
    for m in MOUNTAINS:
        e = by.get(m["id"], {})
        su, vw = e.get("summit"), e.get("viewpoint")
        if not su:
            trs.append(f"<tr><td>{m['id']}</td><td>{html.escape(m['name'])}</td><td colspan=7>未計算</td></tr>")
            continue
        old = v2.get((m["id"], "summit"), {})
        oldsrc = (v2vp.get(m["id"], {}).get("summit") or {}).get("source")
        srcs = src_name[su["source"]]
        vp_changed = ""
        oldv = (v2vp.get(m["id"], {}).get("summit") or {})
        if oldv and (oldsrc != su["source"] or abs(oldv.get("lat", 0) - vp_all[m["id"]]["summit"]["lat"]) > 1e-6
                     or abs(oldv.get("lon", 0) - vp_all[m["id"]]["summit"]["lon"]) > 1e-6):
            vp_changed = f"変わった(段階2.5: {src_name.get(oldsrc, oldsrc)} の別の点)" if oldsrc == su["source"] else \
                f"変わった(段階2.5: {src_name.get(oldsrc, oldsrc)})"
        big = f"{su['big_visible']}" + (f"(+{su['big_marginal']})" if su["big_marginal"] else "")
        mid = f"{su['mid_visible']}" + (f"(+{su['mid_marginal']})" if su["mid_marginal"] else "")
        oldbm = f"{old.get('big_visible', '—')} / {old.get('mid_visible', '—')}"
        vlink = "—"
        if vw:
            vv = vp_all[m["id"]]["viewpoint"]
            ov_ = v2.get((m["id"], "viewpoint"), {})
            vlink = (f'<a href="{m["id"]}/viewpoint/panorama_360_x15.html">{html.escape(vv["label"])}</a>'
                     f"({vv['az_name']} {vv['dist_m']:.0f}m・百 {vw['big_visible']} / 76 {vw['mid_visible']}、"
                     f"段階2.5 {ov_.get('big_visible', '—')} / {ov_.get('mid_visible', '—')})")
        trs.append(f"<tr><td>{m['id']}</td><td><a href=\"{m['id']}/summit/panorama_360_x15.html\">{html.escape(m['name'])}</a></td>"
                   f"<td>{srcs}</td><td>{html.escape(vp_changed) or '同じ'}</td>"
                   f"<td class=n>{su['viewer_ele_z14_m']:.0f}m / {su['nominal_ele_m']:.0f}m</td>"
                   f"<td class=n>{big} / {mid}</td><td class=n>{oldbm}</td><td>{vlink}</td></tr>")
    body = ("<p>ヤマビヨリの 76 座の展望図(段階3)。段階2.5 からの変更: ① main の取り込みで 14 座の座標が国土地理院の山頂の点になり、"
            "唐松岳が国土地理院の唐松岳の点を視点にした ② 3km より先の地形も補間して描いた ③ 埋もれた山の稜線を輪郭と同じ標本で描いた"
            "(輪郭の上にはみ出さない) ④ 名前の括弧は同じ図に同じ名前があるときだけ、木曽御嶽山は「御嶽山」と出す。"
            "見える・見えないの区分の決まりは変えていない。数は「見える」(+n は境目)。自分自身は数えない。木は計算に入らない。</p>"
            "<table><thead><tr><th>id</th><th>山(山頂の図)</th><th>視点の出どころ</th><th>視点(段階2.5 から)</th><th>視点の標高 / 公称</th>"
            "<th>見える 百名山 / 76 座</th><th>段階2.5</th><th>展望地の図</th></tr></thead><tbody>"
            + "".join(trs) + "</tbody></table>")
    body = body.replace("<td class=n>", '<td style="text-align:right;font-variant-numeric:tabular-nums">')
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(d25.page("76 座の展望図 段階3(試作)", body, [], len(dw.DEFAULT_BANDS),
                          html.escape("展望地: © OpenStreetMap contributors(ODbL)。")))


def build_ctx(vp_all, led):
    materials, _ = c15.load_materials()
    D = pdict.PeakDictionary()
    marks25, _ = nm.apply(D.attach(materials), materials, D)
    marks, changed = n3.apply_overrides(marks25)
    z11, z14 = c.Dem(led, 11, allow_fetch=False), c.Dem(led, 14, allow_fetch=False)
    return {"materials": materials, "marks": marks, "elev": sv.Elev(z11, z14), "z11": z11, "z14": z14,
            "vp_all": vp_all, "name_changes": changed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=None)
    ap.add_argument("--kinds", default="summit,viewpoint")
    ap.add_argument("--plan-tiles", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--no-compare", action="store_true", help="段階2.5 の描き方との前後の比べを省く(時間の節約)")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    led = ledger3()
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
        ctx = build_ctx(vp_all, led)
        for v in s25.viewer_list(vp_all, ids, args.kinds.split(",")):
            if args.skip_done and (v["id"], v["kind"]) in prev:
                continue
            t11, t14 = s25.tiles_needed(ctx["z11"], ctx["z14"], v)
            m11 = sum(1 for t in t11 if not ctx["z11"].have(*t))
            m14 = sum(1 for t in t14 if not ctx["z14"].have(*t))
            if m11 or m14:
                print(v["id"], v["kind"], f"タイル不足 z11 {m11}・z14 {m14}", flush=True)
                continue
            s = run_one(v, ctx, compare_old=not args.no_compare)
            prev[(v["id"], v["kind"])] = s
            print(v["id"], v["kind"], v["name"], {k: s[k] for k in ("big_visible", "mid_visible", "unplaced", "overlaps",
                                                                    "sec_total")}, flush=True)
            c.dump({"runs": list(prev.values()), "name_changes": ctx["name_changes"]}, spath)
    order = {m["id"]: i for i, m in enumerate(MOUNTAINS)}
    runs = sorted(prev.values(), key=lambda s: (order[s["id"]], s["kind"] != "summit"))
    c.dump({"runs": runs}, spath)
    write_index(runs, vp_all)


if __name__ == "__main__":
    main()
