"""展望図の実証 段階2 第3部: 雷岩で作った仕組みを、ヤマビヨリの 76 座の山頂に広げる。

使い方(リポジトリのルートで。通信しない。手元の標高タイルだけ。タイルは stage2_fetch_tiles.py で前もって取る):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_summits.py [--ids m012,m046,...] [--far-km 200]
        [--skip-done] [--index-only]

視点: 各山の MOUNTAINS の座標(山頂)。標高は z14 のマス + 目の高さ 1.6m。周り 25m の 8 点でも計算し、どれか 1 点で
「見える」なら見える(雷岩と同じ)。展望地そのものの山(辞書でその id に対応する材料)は候補から外す。
出力: out/panorama/summits/<id>/panorama_360_x15.html・visible.json・check.json、out/panorama/summits/index.html・summary.json
手元に標高タイルが足りない山は計算しない(summary に「タイル不足」と書く)。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c  # noqa: E402
import stage15_common as c15  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_place as pl  # noqa: E402
import stage2_view as sv  # noqa: E402
import peak_dictionary as pdict  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

OUT = os.path.join(c.OUT_ROOT, "summits")
PX360 = 24.0
TRIAL = ["m012", "m046", "m002", "m057", "m058"]


def tiles_ready(z11, z14, lat, lon, far_m, near_m=3000.0):
    t11 = c.disc_tiles(z11, lat, lon, far_m, n_az=360, n_r=80)
    t14 = c.disc_tiles(z14, lat, lon, near_m + 100.0, n_az=72, n_r=10)
    miss11 = [t for t in t11 if not z11.have(*t)]
    miss14 = [t for t in t14 if not z14.have(*t)]
    return {"z11": len(t11), "z14": len(t14), "missing_z11": len(miss11), "missing_z14": len(miss14)}


def own_material_ids(mid, materials, marks):
    return {m["id"] for m in materials if mid in marks.get(m["id"], {}).get("m76_ids", []) or m["id"] == mid}


def run_one(m, materials, marks, elev, z14, far_m):
    t0 = time.time()
    place = {"lat": m["lat"], "lon": m["lon"]}
    excl = own_material_ids(m["id"], materials, marks)
    targets = pl.candidates(place, materials, exclude_ids=excl, max_m=far_m)
    res = sv.evaluate_place(place, targets, elev, z14)
    rows = pl.rows_for(res, targets, marks)
    viewer = dict(place, ele_m=res["viewer_ele_m"])
    t1 = time.time()
    sky = pl.skyline(viewer, elev)
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    minor = pl.choose_minor(rows, named, 0.0, 360.0, sky, 1)
    peaks = pl.figure_peaks(viewer, elev, sky, rows, 0.0, 360.0, minor)
    title = f"{m['name']}の山頂からの展望(全周、縦 1.5 倍)"
    svg, ch = dw.render(sky, peaks, az0=0.0, az1=360.0, px_per_deg=PX360, v_exag=1.5, title=title)
    runs = pl.near_runs(sky, ch["angle_range"][0])
    if runs:
        svg, ch = dw.render(sky, peaks, az0=0.0, az1=360.0, px_per_deg=PX360, v_exag=1.5, title=title,
                            near_label=pl.near_labels(runs, rows))
    t_fig = time.time() - t1
    intro = (f"<p>{html.escape(m['name'])}(ヤマビヨリ {m['id']}、{m['elevation_m']}m)の山頂の座標から全周。"
             f"視点の標高は標高タイル(細かいほう)の値 {res['viewer_ele_m']:.0f}m + 目の高さ 1.6m。"
             "距離で層に分け、遠い層ほど薄い色で重ねた。日本百名山(赤)とヤマビヨリの 76 座(青)は、見えていれば必ず名前を出す。"
             "灰色は、名前の無い区間(8° 以上)を埋める山。木は計算に入らないので、樹林の山頂では実際には見えない方角がある。"
             '横にスクロールできます。 <a href="../index.html">一覧へ</a></p>')
    d = os.path.join(OUT, m["id"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "panorama_360_x15.html"), "w", encoding="utf-8") as fh:
        fh.write(dw.page(title, intro + dw.legend(), [f'<div class="scroll">{svg}</div>'], len(dw.DEFAULT_BANDS)))
    c.dump({"viewpoint": {"id": m["id"], "name": m["name"], "ele_z14_m": res["viewer_ele_m"]},
            "ring": res["ring"], "excluded_own": sorted(excl), "rows": rows}, os.path.join(d, "visible.json"))
    ch["near_runs"] = runs
    ch["peaks"] = [{"label": p["label"], "tier": p["tier"], "marginal": p["marginal"], "az": round(p["az"], 2),
                    "dist_km": round(p["dist_km"], 1), "buried": p["buried"], "snap_deg": round(p["snap_deg"], 4),
                    "float_unsnapped_deg": p.get("float_unsnapped_deg")} for p in peaks]
    c.dump(ch, os.path.join(d, "check.json"))
    from collections import Counter
    big_vis = [r for r in rows if r["tier"] == "大" and r["class"] == "見える"]
    far_big = max(big_vis, key=lambda r: r["dist_km"]) if big_vis else None
    # 名前がいちばん混む方位(10° の窓に入る大・中の名前の数)
    azs = sorted(p["az"] for p in peaks if p["tier"] in ("大", "中"))
    dense = (0, None)
    for a in azs:
        n = sum(1 for b in azs if 0 <= (b - a) % 360 < 10)
        if n > dense[0]:
            dense = (n, a)
    return {"id": m["id"], "name": m["name"], "ele_m": m["elevation_m"], "viewer_ele_z14_m": res["viewer_ele_m"],
            "n_targets": len(targets), "class": dict(Counter(r["class"] for r in rows)),
            "how": dict(Counter(r["how"] for r in rows)),
            "big_visible": len(big_vis), "big_marginal": sum(1 for r in rows if r["tier"] == "大" and r["class"] == "きわどい"),
            "mid_visible": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "見える"),
            "mid_marginal": sum(1 for r in rows if r["tier"] == "中" and r["class"] == "きわどい"),
            "farthest_big": None if far_big is None else {"name": far_big["display"], "km": round(far_big["dist_km"], 1)},
            "farthest_visible_any_km": round(max([r["dist_km"] for r in rows if r["class"] == "見える"] or [0]), 1),
            "max_summit_angle_visible": round(max([r["summit_angle"] for r in rows if r["class"] in ("見える", "きわどい")] or [-99]), 3),
            "unplaced": ch["unplaced_big_mid"], "dropped_small": len(ch["dropped_small"]), "rows_used": ch["rows"],
            "lead_crossings": ch["correspondence"].get("lead_crossings"), "overlaps": ch["overlaps"],
            "densest_10deg": {"n": dense[0], "from_az": None if dense[1] is None else round(dense[1], 1)},
            "n_names": ch["n_names"], "width": ch["width"], "height": ch["height"],
            "floating_unsnapped": [p["label"] for p in peaks if p.get("float_unsnapped_deg")],
            "missing_rows": sum(1 for r in rows if any(r["missing"].values())),
            "sec_total": round(time.time() - t0, 1), "sec_figure": round(t_fig, 1)}


def write_index(summary):
    rows = []
    for s in summary:
        if s.get("status") != "done":
            rows.append(f"<tr><td>{s['id']}</td><td>{html.escape(s['name'])}</td><td colspan=5>{html.escape(s.get('status', ''))}</td></tr>")
            continue
        fb = s["farthest_big"]
        big = str(s["big_visible"]) + (f"(+境目 {s['big_marginal']})" if s["big_marginal"] else "")
        mid = str(s["mid_visible"]) + (f"(+境目 {s['mid_marginal']})" if s["mid_marginal"] else "")
        far = f"{html.escape(fb['name'])}({fb['km']:.0f}km)" if fb else "—"
        rows.append(f"<tr><td>{s['id']}</td><td><a href=\"{s['id']}/panorama_360_x15.html\">{html.escape(s['name'])}</a></td>"
                    f"<td>{big}</td><td>{mid}</td><td>{far}</td></tr>")
    body = ("<p>ヤマビヨリの 76 座の山頂から、計算で見える日本百名山と 76 座の数。山名を押すと全周の展望図を開く。"
            "「見える」は計算の条件を 3 通り変えてもどれでも見える山。境目の山は(+境目)の数。"
            "76 座のうち百名山にも入る 42 座は、百名山の列で数える。自分自身(その山)は数えない。木は計算に入らない。</p>"
            "<table><thead><tr><th>id</th><th>山</th><th>見える百名山</th><th>見える 76 座(百名山を除く)</th><th>いちばん遠くに見える百名山</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>")
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(dw.page("76 座の山頂からの展望図(試作)", body, [], len(dw.DEFAULT_BANDS)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=None)
    ap.add_argument("--far-km", type=float, default=200.0)
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--viewer", choices=["mountains", "gsi1003"], default="mountains",
                    help="比べ用: gsi1003 は、辞書でその山に対応する 1003 山の点を視点にする(出力は out/panorama/summits_gsi1003/)")
    args = ap.parse_args()
    global OUT
    if args.viewer == "gsi1003":
        OUT = os.path.join(c.OUT_ROOT, "summits_gsi1003")
    os.makedirs(OUT, exist_ok=True)
    spath = os.path.join(OUT, "summary.json")
    prev = {}
    if os.path.exists(spath):
        with open(spath, encoding="utf-8") as fh:
            prev = {s["id"]: s for s in json.load(fh)["summits"]}
    by_id = {m["id"]: m for m in MOUNTAINS}
    ids = args.ids.split(",") if args.ids else [m["id"] for m in MOUNTAINS]
    if not args.index_only:
        materials, _ = c15.load_materials()
        marks = pdict.PeakDictionary().attach(materials)
        led = c.TileLedger()
        z11, z14 = c.Dem(led, 11, allow_fetch=False), c.Dem(led, 14, allow_fetch=False)
        elev = sv.Elev(z11, z14)
        for mid in ids:
            m = by_id[mid]
            if args.viewer == "gsi1003":
                q = [x for x in materials if mid in marks.get(x["id"], {}).get("m76_ids", []) and x["src"] == "gsi1003"]
                if not q:
                    print(mid, "1003 山に対応が無い", flush=True)
                    continue
                m = dict(m, lat=q[0]["lat"], lon=q[0]["lon"])
            if args.skip_done and prev.get(mid, {}).get("status") == "done":
                continue
            tr = tiles_ready(z11, z14, m["lat"], m["lon"], args.far_km * 1000)
            if tr["missing_z11"] or tr["missing_z14"]:
                prev[mid] = {"id": mid, "name": m["name"], "status": f"タイル不足(z11 {tr['missing_z11']} 枚・z14 {tr['missing_z14']} 枚)", "tiles": tr}
                print(mid, prev[mid]["status"], flush=True)
                continue
            s = run_one(m, materials, marks, elev, z14, args.far_km * 1000)
            s.update({"status": "done", "tiles": tr, "far_km": args.far_km})
            prev[mid] = s
            print(mid, m["name"], {k: s[k] for k in ("n_targets", "big_visible", "mid_visible", "unplaced", "rows_used", "sec_total")}, flush=True)
            c.dump({"summits": [prev[k] for k in [x["id"] for x in MOUNTAINS] if k in prev]}, spath)
    summary = [prev[k] for k in [x["id"] for x in MOUNTAINS] if k in prev]
    c.dump({"summits": summary}, spath)
    write_index(summary)


if __name__ == "__main__":
    main()
