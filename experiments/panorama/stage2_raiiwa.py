"""展望図の実証 段階2 第2部: 雷岩の展望図(本番の形)と案内文を作り直す。

使い方(リポジトリのルートで。通信しない。手元の標高タイルだけ):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_raiiwa.py [--data-dir C:/temp/daibosatsu]

入力: --data-dir の labels JSON(雷岩の位置。読むだけ)、cache/panorama/gsi_1003/、dictionary/、手元の標高タイル、
      (数を数えるだけ)段階1.5 の out/panorama/daibosatsu/stage15/map_check.json と visibility.json。
出力: out/panorama/daibosatsu/stage2/ に
      panorama_x15.html・panorama_x20.html(方位 180〜300°)・panorama_360_x15.html(全周)・
      panorama_x15_minor2.html(小の山を案2 で選んだ版)・panorama_x15_ridgecheck.html(段階1.5 で埋もれた 4 座を出した確かめ用)・
      visible.json・check.json・guide.md・guide_check.md
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import stage2_common as c  # noqa: E402
import stage15_common as c15  # noqa: E402
import stage15_guide as gd  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_place as pl  # noqa: E402
import stage2_view as sv  # noqa: E402
import peak_dictionary as pdict  # noqa: E402

OUT = os.path.join(c.OUT_ROOT, "daibosatsu", "stage2")
STAGE15 = os.path.join(c.OUT_ROOT, "daibosatsu", "stage15")
AZ = (180.0, 300.0)
PX = 28.0
PX360 = 24.0
RIDGE_CHECK = ["身延山", "茅ヶ岳", "櫛形山", "小楢山"]    # 段階1.5 で頂が同じ色の面に埋もれた 4 座
SECTORS = [(180.0, 222.0), (222.0, 250.0), (250.0, 275.0), (275.0, 300.0)]
HIDDEN_MAX_KM = 200.0
HIDDEN_PER_SECTOR = 3


def load_place(data_dir):
    vps = c15.load_viewpoints(data_dir)
    b = vps["raiiwa"]
    return {"lat": b["lat"], "lon": b["lon"]}


def html_page(title, intro, svg, n_bands, footer=""):
    return dw.page(title, intro + dw.legend(), [f'<div class="scroll">{svg}</div>'], n_bands, footer)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def map_overlap(minor_rows, rows):
    """登山地図の展望図の山(百名山・76 座でないもの)のうち、選んだ小に入った数(数だけ。山名は出さない)。
    地図の山の対応は段階1.5 の map_check.json(地名検索で補った山は、ここの材料に無いので数に入らない)。"""
    p = os.path.join(STAGE15, "map_check.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        mrows = json.load(fh)["rows"]
    tier = {r["id"]: r["tier"] for r in rows}
    chosen = {r["chosen"] for r in mrows if r.get("chosen")}
    other = {i for i in chosen if i in tier and tier[i] is None}
    return {"map_points": len(chosen), "map_points_not_big_mid_in_materials": len(other),
            "map_points_from_search": sum(1 for i in chosen if i not in tier),
            "selected": sum(1 for r in minor_rows if r["id"] in other)}


def dir16(az):
    return gd.dir16(az % 360.0)


def make_guide(rows, figpeaks_by_id):
    """計算から言える事実だけの案内文と、その主張。表は visible.json の行(呼び名は図と同じ)。"""
    gl = pl.global_labels(rows)
    label = {r["id"]: gl.get(r["id"], figpeaks_by_id[r["id"]]["label"] if r["id"] in figpeaks_by_id else r["display"])
             for r in rows}
    t = {}
    for r in rows:
        t[label[r["id"]]] = {"az": r["az"], "dist": r["dist_km"], "angle": r["summit_angle"], "visible": r["class"] == "見える",
                             "visible_deg": r["vh_deg"], "blocker_km": r["blocker_km"], "class": r["class"],
                             "vh_m": r["vh_m"]}
    secs = []
    for a0, a1 in SECTORS:
        title = f"方位 {a0:.0f}〜{a1:.0f}°({dir16(a0)}〜{dir16(a1)})"
        big = [r for r in rows if r["tier"] == "大" and r["class"] == "見える" and a0 <= r["az"] < a1]
        mid = [r for r in rows if r["tier"] == "中" and r["class"] == "見える" and a0 <= r["az"] < a1]
        marg = [r for r in rows if r["tier"] in ("大", "中") and r["class"] == "きわどい" and a0 <= r["az"] < a1]
        hid = [r for r in rows if r["tier"] in ("大", "中") and r["class"] == "隠れる" and a0 <= r["az"] < a1
               and r["dist_km"] <= HIDDEN_MAX_KM]
        sents = []
        if big:
            top = max(big, key=lambda r: r["vh_m"])
            L = label[top["id"]]
            sents.append({"text": f"この方角でいちばん大きく見える百名山は{L}(方位 {top['az']:.0f}°、{top['dist_km']:.0f}km 先)で、"
                                  f"手前の山並みの上に約 {round(top['vh_m'], -1):.0f}m ぶん出て見える。",
                          "claims": [["dist", L, round(top["dist_km"]), 0.6], ["max_vh", L, [label[r["id"]] for r in big]],
                                     ["vh_m", L, round(top["vh_m"], -1), 6], ["visible", L]]})
            others = sorted([r for r in big if r is not top], key=lambda r: r["az"])
            if others:
                names = [label[r["id"]] for r in others]
                sents.append({"text": "ほかの百名山は、左から順に" + "、".join(f"{label[r['id']]}({r['dist_km']:.0f}km)" for r in others) + "。",
                              "claims": ([["order_right", names]] if len(names) > 1 else []) +
                                        [["dist", label[r["id"]], round(r["dist_km"]), 0.6] for r in others]})
            if len(big) >= 2:
                near = min(big, key=lambda r: r["dist_km"])
                far = max(big, key=lambda r: r["dist_km"])
                ns = [label[r["id"]] for r in big]
                sents.append({"text": f"この中でいちばん近いのは{label[near['id']]}、いちばん遠いのは{label[far['id']]}。",
                              "claims": [["nearest", label[near["id"]], ns], ["farthest", label[far["id"]], ns]]})
        if mid:
            mids = sorted(mid, key=lambda r: r["az"])
            sents.append({"text": "ヤマビヨリの 76 座では、" + "、".join(label[r["id"]] for r in mids) + "も見える(左から順)。",
                          "claims": [["visible", label[r["id"]]] for r in mids] +
                                    ([["order_right", [label[r["id"]] for r in mids]]] if len(mids) > 1 else [])})
        if marg:
            sents.append({"text": "、".join(label[r["id"]] for r in marg) + "は、見えるかどうかが境目にある(計算の条件で結論が変わる)。",
                          "claims": [["marginal", label[r["id"]]] for r in marg]})
        if hid:
            hid.sort(key=lambda r: r["dist_km"])
            vis_named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] == "見える" and a0 - 5 <= r["az"] < a1 + 5]
            for h in hid[:HIDDEN_PER_SECTOR]:
                H = label[h["id"]]
                claims = [["hidden", H]]
                txt = f"{H}({h['dist_km']:.0f}km)"
                if vis_named:
                    ref = min(vis_named, key=lambda r: abs(r["az"] - h["az"]))
                    R = label[ref["id"]]
                    dd = h["az"] - ref["az"]
                    side = "右" if dd > 0 else "左"
                    depth = "奥" if h["dist_km"] > ref["dist_km"] else "手前"
                    txt += f"は{R}の{abs(dd):.1f}°{side}の{depth}にあるが"
                    claims += [["right_of" if dd > 0 else "left_of", H, R], ["az_diff", H, R, round(dd, 1), 0.06],
                               ["farther" if depth == "奥" else "nearer", H, R]]
                else:
                    txt += "はこの方角にあるが"
                if h["blocker_km"] is not None:
                    txt += f"、約 {h['blocker_km']:.0f}km 先の稜線に隠れて、ここからは見えない。"
                    claims.append(["blocker_at", H, round(h["blocker_km"]), 0.6])
                else:
                    txt += "、手前の地形に隠れて、ここからは見えない。"
                sents.append({"text": txt, "claims": claims})
            if len(hid) > HIDDEN_PER_SECTOR:
                sents.append({"text": f"(この方角で隠れる百名山・76 座は、ほかに {len(hid) - HIDDEN_PER_SECTOR} 座ある。近い順に 3 座まで書いた)",
                              "claims": [["count_hidden", a0, a1, len(hid)]]})
        secs.append({"title": title, "sentences": sents})
    return secs, t


def check_claim(cl, t, rows):
    kind = cl[0]
    try:
        if kind == "max_vh":
            _, a, names = cl
            vals = {n: t[n]["vh_m"] for n in names}
            return max(vals, key=vals.get) == a, "、".join(f"{n} {v:.0f}m" for n, v in sorted(vals.items(), key=lambda x: -x[1])[:3])
        if kind == "vh_m":
            _, a, m, tol = cl
            return abs(t[a]["vh_m"] - m) <= tol, f"{a} 見えている高さ {t[a]['vh_m']:.0f}m"
        if kind == "nearest":
            _, a, names = cl
            ds = {n: t[n]["dist"] for n in names}
            return min(ds, key=ds.get) == a, "、".join(f"{n} {d:.1f}km" for n, d in sorted(ds.items(), key=lambda x: x[1])[:3])
        if kind == "marginal":
            return t[cl[1]]["class"] == "きわどい", f"{cl[1]} 区分 {t[cl[1]]['class']}"
        if kind in ("visible", "hidden"):
            k = t[cl[1]]["class"]
            return (k == "見える") if kind == "visible" else (k == "隠れる"), f"{cl[1]} 区分 {k}(見えている高さ {t[cl[1]]['visible_deg']:+.3f}°)"
        if kind == "count_hidden":
            _, a0, a1, n = cl
            m = sum(1 for r in rows if r["tier"] in ("大", "中") and r["class"] == "隠れる" and a0 <= r["az"] < a1 and r["dist_km"] <= HIDDEN_MAX_KM)
            return m - HIDDEN_PER_SECTOR == n - HIDDEN_PER_SECTOR, f"隠れる百名山・76 座 {m} 座"
    except KeyError as e:
        return False, f"表に無い: {e}"
    return gd.check_claim(cl, t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c15.DEFAULT_DATA_DIR)
    args = ap.parse_args()
    t0 = time.time()
    place = load_place(args.data_dir)
    materials, info = c15.load_materials()
    pdc = pdict.PeakDictionary()
    marks = pdc.attach(materials)
    led = c.TileLedger()
    z11, z14 = c.Dem(led, 11, allow_fetch=False), c.Dem(led, 14, allow_fetch=False)
    elev = sv.Elev(z11, z14)
    targets = pl.candidates(place, materials)
    res = sv.evaluate_place(place, targets, elev, z14)
    rows = pl.rows_for(res, targets, marks)
    viewer = dict(place, ele_m=res["viewer_ele_m"])
    t1 = time.time()
    sky = pl.skyline(viewer, elev)
    t_sky = time.time() - t1
    # ---- 名前を出す山と小の 2 つの案(180〜300°) ----
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい") and pl.in_range(r["az"], *AZ)]
    minor1 = pl.choose_minor(rows, named, *AZ, sky, 1)
    minor2 = pl.choose_minor(rows, named, *AZ, sky, 2)
    named360 = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    minor360 = pl.choose_minor(rows, named360, 0.0, 360.0, sky, 1)
    checks = {"viewer_ele_z14_m": res["viewer_ele_m"], "n_targets": len(targets), "figures": {},
              "skyline_missing_samples": sky["missing"], "skyline_sec": round(t_sky, 1)}
    figs = {}
    for name, a0, a1, px, ex, minor, extra in [
            ("panorama_x15", *AZ, PX, 1.5, minor1, []), ("panorama_x20", *AZ, PX, 2.0, minor1, []),
            ("panorama_x15_minor2", *AZ, PX, 1.5, minor2, []),
            ("panorama_360_x15", 0.0, 360.0, PX360, 1.5, minor360, []),
            ("panorama_x15_ridgecheck", *AZ, PX, 1.5, minor1, RIDGE_CHECK)]:
        add = [r for r in rows if r["display"] in extra and r["tier"] is None and r["class"] == "見える"
               and pl.in_range(r["az"], a0, a1)]
        peaks = pl.figure_peaks(viewer, elev, sky, rows, a0, a1, minor + [r for r in add if r not in minor])
        s = pl.slice_sky(sky, a0, a1)
        title = f"雷岩からの展望({'全周' if a1 - a0 >= 360 else f'方位 {a0:.0f}〜{a1:.0f}°'}、縦 {ex:g} 倍)"
        svg, ch = dw.render(s, peaks, az0=a0, az1=a1, px_per_deg=px, v_exag=ex, title=title)
        runs = pl.near_runs(s, ch["angle_range"][0])
        if runs:
            svg, ch = dw.render(s, peaks, az0=a0, az1=a1, px_per_deg=px, v_exag=ex, title=title,
                                near_label=pl.near_labels(runs, rows))
        ch["near_runs"] = runs
        intro = (f"<p>雷岩から{'全周' if a1 - a0 >= 360 else f'方位 {a0:.0f}〜{a1:.0f}°'}。距離で層に分け、遠い層ほど薄い色で重ねた。"
                 "日本百名山(赤)とヤマビヨリの 76 座(青)は、見えていれば必ず名前を出す。灰色は、名前の無い区間を埋める山"
                 f"({'案2: 近くで輪郭を作る目立つ山' if name.endswith('minor2') else '案1: 8° 以上あいた区間で、いちばん大きく見える山'})。"
                 "横にスクロールできます。</p>")
        if name.endswith("ridgecheck"):
            intro = "<p>確かめ用: 段階1.5 で頂が同じ色の面に埋もれた 4 座(身延山・茅ヶ岳・櫛形山・小楢山)にも名前を出し、その山の稜線を描いた。</p>" + intro
        write(os.path.join(OUT, f"{name}.html"), html_page(title, intro, svg, len(dw.DEFAULT_BANDS)))
        ch["peaks"] = [{"label": p["label"], "tier": p["tier"], "marginal": p["marginal"], "az": round(p["az"], 2),
                        "dist_km": round(p["dist_km"], 1), "band": p["band"], "buried": p["buried"],
                        "snap_deg": round(p["snap_deg"], 4), "float_unsnapped_deg": p.get("float_unsnapped_deg"),
                        "ridge_vs_outline_deg": (round(min(abs(v - p["own_outline"]) for _, v in p["ridge"]), 3)
                                                 if p.get("ridge") else None)} for p in peaks]
        checks["figures"][name] = ch
        figs[name] = peaks
    checks["band_order"] = pl.band_order_check(pl.slice_sky(sky, *AZ))
    checks["band_order_360"] = pl.band_order_check(sky)
    checks["near_terrain_on_top"] = checks["figures"]["panorama_360_x15"]["near_runs"]
    # ---- 小の 2 つの案の比べ ----
    checks["minor"] = {
        "scheme1": {"n": len(minor1), "names": [r["display"] for r in minor1], "map_overlap": map_overlap(minor1, rows)},
        "scheme2": {"n": len(minor2), "names": [r["display"] for r in minor2], "map_overlap": map_overlap(minor2, rows)},
        "scheme1_360": {"n": len(minor360)},
        "params": {"gap_deg": pl.GAP_DEG, "near_km": pl.NEAR_PROMINENT_KM, "prominent_deg": pl.PROMINENT_DEG,
                   "on_skyline_deg": pl.ON_SKYLINE_DEG, "min_sep_deg": pl.MINOR_MIN_SEP_DEG}}
    # ---- 場所として扱った結果 ----
    from collections import Counter
    checks["place"] = {"how": dict(Counter(r["how"] for r in rows)), "class": dict(Counter(r["class"] for r in rows)),
                       "center_class": dict(Counter(r["center_class"] for r in rows)), "ring": res["ring"],
                       "moved_visible": [r["display"] for r in rows if r["how"] == "動けば見える"],
                       "named_moved_visible": [r["display"] for r in rows if r["how"] == "動けば見える" and r["tier"]]}
    # ---- 必ず出す山 ----
    must = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    checks["must_show"] = {"in_180_300": len(named), "all_360": len(must),
                           "unplaced_180_300": checks["figures"]["panorama_x15"]["unplaced_big_mid"],
                           "unplaced_360": checks["figures"]["panorama_360_x15"]["unplaced_big_mid"]}
    hidden = [r for r in rows if r["tier"] in ("大", "中") and r["class"] == "隠れる" and pl.in_range(r["az"], *AZ)
              and r["dist_km"] <= HIDDEN_MAX_KM]
    checks["hidden_named_180_300"] = [{"display": r["display"], "tier": r["tier"], "az": round(r["az"], 1),
                                       "dist_km": round(r["dist_km"], 1), "vh_deg": round(r["vh_deg"], 3),
                                       "blocker_km": None if r["blocker_km"] is None else round(r["blocker_km"], 1)}
                                      for r in sorted(hidden, key=lambda r: r["az"])]
    checks["split_methods"] = [r["display"] for r in rows if r["tier"] and r["center_class"] == "きわどい"
                               and all(v >= sv.MARGINAL_DEG for v in r["vh_by_config"].values())]
    checks["missing_rows"] = sum(1 for r in rows if any(r["missing"].values()))
    # 段階1.5 の計算(Vincenty)との差
    p15 = os.path.join(STAGE15, "visibility.json")
    if os.path.exists(p15):
        with open(p15, encoding="utf-8") as fh:
            old = {r["id"]: r for r in json.load(fh)["raiiwa_targets"]}
        diffs = []
        for r in rows:
            o = old.get(r["id"])
            if o:
                ov = o["results"]["z14near_fine_skip30|z14"]["frac_5pct"]["visible_deg"]
                if ov is not None:
                    diffs.append((abs(r["vh_deg"] - ov), r["display"], r["dist_km"]))
        diffs.sort(reverse=True)
        checks["vs_stage15"] = {"n": len(diffs), "median_abs_deg": round(float(np.median([x[0] for x in diffs])), 5),
                                "max": [[round(x[0], 4), x[1], round(x[2], 1)] for x in diffs[:3]]}
    # ---- 案内文 ----
    fp = {p["row_id"]: p for p in figs["panorama_x15"]}
    secs, table = make_guide(rows, fp)
    md = ["# 雷岩からの展望 案内文(段階2)\n",
          "計算から言える事実だけを書いた(方位・距離・見えている高さ・隠れるかどうか)。山の形や由来は書いていない。"
          "「百名山」は日本百名山、「76 座」はヤマビヨリの山。見えている高さは、山頂の手前の地形より上に出ている高さ(距離の 5% を、その山自身として外して測った)。\n"]
    ck = ["# 案内文の突き合わせ(段階2)\n", "文が言っていること(主張)を、計算の表(visible.json と同じ値)と 1 つずつ照らした。"
          "この突き合わせは、主張と計算を照らすもので、文と主張が同じことを言っているかは人が読んで確かめる。\n",
          "| 方角 | 文 | 主張 | 計算の値 | 結果 |", "|---|---|---|---|---|"]
    n_ok = n_all = 0
    for sec in secs:
        md.append(f"\n## {sec['title']}\n")
        for i, s in enumerate(sec["sentences"], 1):
            md.append(s["text"])
            for cl in s["claims"]:
                ok, why = check_claim(cl, table, rows)
                n_all += 1
                n_ok += int(ok)
                ck.append(f"| {sec['title']} | {i} | `{json.dumps(cl, ensure_ascii=False)}` | {why} | {'合う' if ok else '**合わない**'} |")
        md.append("")
    ck.insert(2, f"\n結果: {n_ok} / {n_all} 合う。\n")
    write(os.path.join(OUT, "guide.md"), "\n".join(md) + "\n")
    write(os.path.join(OUT, "guide_check.md"), "\n".join(ck) + "\n")
    checks["guide"] = {"claims": n_all, "ok": n_ok}
    checks["elapsed_sec"] = round(time.time() - t0, 1)
    checks["tiles"] = led.report()
    c.dump(checks, os.path.join(OUT, "check.json"))
    c.dump({"note": "雷岩から 200km 以内の材料の山。視点の標高は z14 のマス + 目の高さ 1.6m。区分は場所として(周り 25m の 8 点)。",
            "rows": rows}, os.path.join(OUT, "visible.json"))
    print(json.dumps({k: v for k, v in checks.items() if k not in ("figures",)}, ensure_ascii=False, indent=1)[:6000])
    for k, ch in checks["figures"].items():
        print(k, {x: ch[x] for x in ("width", "height", "rows", "n_names", "by_tier", "overlaps", "unplaced_big_mid",
                                     "dropped_small", "labels_out_of_frame", "peaks_below_frame", "credit_fits", "correspondence")})


if __name__ == "__main__":
    main()
