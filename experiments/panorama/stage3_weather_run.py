"""展望図の実証 段階3 第2部-C: 天気を重ねた展望図を作る(検証日の雷岩・明日の 6 つの視点)。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_weather_run.py --estimate
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_weather_run.py --verify-file C:/temp/panorama-weather/verification.json
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_weather_run.py --tomorrow [--viewers raiiwa,m003,m008,m002,m012,m039]

- 検証日の日付・時刻・体験は --verify-file の JSON からだけ読む(個人の記録。コード・文書には書かない)。
  出力は out/panorama/weather/raiiwa/(図 3 案 × 時刻 2・山ごとの表・facts.md)。
- 明日は、実行した日の翌日の 8 時と 12 時(案 1、仮の 50%)。出力は out/panorama/weather/tomorrow/(一覧 index.html)。
- 予報は stage3_weather の取り方(本体の get_with_retry、保存は cache/panorama/weather/、1 地点・1 モデル 1 回)。
  検証日を覆うよう、どの地点も同じ past_days・forecast_days で取り、視点のあいだで共有する(同じ山は同じ予報)。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import numpy as np  # noqa: E402

import mountain_weather_core as core  # noqa: E402
import mountain_weather_detail as detail  # noqa: E402
import stage2_common as c  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_place as pl  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage25_summits as s25  # noqa: E402
import stage3_draw as d3  # noqa: E402
import stage3_names as n3  # noqa: E402
import stage3_summits as s3  # noqa: E402
import stage3_weather as w  # noqa: E402
import viewpoints as vps  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

OUT = os.path.join(c.OUT_ROOT, "weather")
VIEWERS = {"raiiwa": ("m058", "viewpoint"), "m003": ("m003", "summit"), "m008": ("m008", "summit"),
           "m002": ("m002", "summit"), "m012": ("m012", "summit"), "m039": ("m039", "summit")}
REDUCE_ORDER = ["m039", "m012", "m002"]   # 上限を超えそうなら減らす順(唐松岳 → 富士山 → 赤岳)
TOMORROW_HOURS = (8, 12)
# 検証日に雲がかかる山が無いと 3 案が見分けられないため、明日の 1 つの図だけ案 2・3 も作る(案 1 の図はそのまま)。
COMPARE_PLANS_AT = (("raiiwa", 8),)
FORECAST_DAYS = 2   # 今日と明日


# ---------------------------------------------------------------------------
# 図の材料(stage3_summits.run_one と同じ作り方。描く前まで)
# ---------------------------------------------------------------------------
def figure_parts(v, ctx):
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
    named = [r for r in rows if r["tier"] in ("大", "中") and r["class"] in ("見える", "きわどい")]
    minor = pl.choose_minor(rows, named, 0.0, 360.0, sky, 1)
    peaks = d3.figure_peaks_v3(viewer, delev, sky, rows, 0.0, 360.0, minor, n3.figure_labels)
    return {"v": v, "viewer": viewer, "rows": rows, "sky": sky, "peaks": peaks, "res": res}


def peak_point(row, materials_by_id):
    """名前を出す山(赤・青)の予報の地点。76 座は MOUNTAINS の座標と標高、それ以外の百名山は 1003 山の点と標高。"""
    if row.get("m76_ids"):
        m = core.mountain_by_id(row["m76_ids"][0])
        return {"lat": m["lat"], "lon": m["lon"], "elev_m": float(m["elevation_m"]), "source": "MOUNTAINS"}
    mat = materials_by_id[row["id"]]
    return {"lat": mat["lat"], "lon": mat["lon"], "elev_m": float(mat["ele_m"]), "source": "1003"}


def named_peaks(parts):
    """図に赤・青で名前が出る山(大・中の見える/きわどい)。"""
    return [p for p in parts["peaks"] if p["tier"] in ("大", "中")]


# ---------------------------------------------------------------------------
# 予報
# ---------------------------------------------------------------------------
def load_forecast(lat, lon, past_days, ledger, fetched_on):
    out = {}
    for m in w.MODELS:
        out[m] = w.fetch_point(lat, lon, m, past_days, FORECAST_DAYS, ledger, fetched_on)
    if out["jma_msm"] is None and out["ecmwf_ifs025"] is None:
        return None
    return w.merge_models(out["jma_msm"] or {}, out["ecmwf_ifs025"] or {})


def table_rows(parts, points, forecasts, time_str, today):
    """山ごとの表の行(表と facts.md の数字は同じ丸め)。"""
    rows = []
    by_row = {r["id"]: r for r in parts["rows"]}
    for p in named_peaks(parts):
        pt = points[p["row_id"]]
        fc = forecasts.get(w.point_key(pt["lat"], pt["lon"]))
        vals = w.point_values(fc, pt["elev_m"], time_str, today) if fc else {"time_found": False}
        ok = vals.get("time_found")
        raw = w.r0(vals.get("summit_cloud_raw")) if ok else None
        cal = w.r0(vals.get("summit_cloud_cal")) if ok else None
        mid = w.r0(vals.get("mid")) if ok else None
        high = w.r0(vals.get("high")) if ok else None
        skyc = w.sky_cover(mid, high)
        rows.append({"label": p["label"], "tier": p["tier"], "row_id": p["row_id"], "az": round(p["az"], 2),
                     "dist_km": round(p["dist_km"], 1), "marginal": p["marginal"], "elev_m": pt["elev_m"],
                     "point_source": pt["source"], "model": vals.get("model") if ok else None,
                     "summit_cloud_raw": raw, "summit_cloud_cal": cal,
                     "total": w.r0(vals.get("total")) if ok else None, "low": w.r0(vals.get("low")) if ok else None,
                     "mid": mid, "high": high, "sky_cover": skyc,
                     "judge": {str(int(t)): w.judge_peak(raw, t) for t in w.THRESHOLDS},
                     "judge_cal": {str(int(t)): w.judge_peak(cal, t) for t in w.THRESHOLDS},
                     "sky_judge": {str(int(t)): w.judge_sky(skyc, t) for t in w.THRESHOLDS},
                     "material": by_row.get(p["row_id"], {}).get("material")})
    return rows


def viewer_row(parts, forecasts, vpoint, time_str, today):
    fc = forecasts.get(w.point_key(vpoint["lat"], vpoint["lon"]))
    vals = w.point_values(fc, vpoint["elev_m"], time_str, today) if fc else {"time_found": False}
    ok = vals.get("time_found")
    raw = w.r0(vals.get("summit_cloud_raw")) if ok else None
    cal = w.r0(vals.get("summit_cloud_cal")) if ok else None
    bands = {a: w.r0(v) for a, v in (vals.get("bands") or {}).items()} if ok else {}
    low = w.r0(vals.get("low")) if ok else None
    decks = w.cloud_sea_decks(vpoint["elev_m"], low, bands, detail.CLOUD_SEA_DECK_MIN_PCT) if ok else []
    return {"elev_m": round(vpoint["elev_m"], 1), "model": vals.get("model") if ok else None,
            "cloud_raw": raw, "cloud_cal": cal, "total": w.r0(vals.get("total")) if ok else None, "low": low,
            "mid": w.r0(vals.get("mid")) if ok else None, "high": w.r0(vals.get("high")) if ok else None,
            "bands": bands, "in_cloud": {str(int(t)): w.viewer_in_cloud(raw, t) for t in w.THRESHOLDS},
            "in_cloud_cal": {str(int(t)): w.viewer_in_cloud(cal, t) for t in w.THRESHOLDS},
            "cloud_sea_decks": decks, "cloud_sea": bool(decks) and (raw is not None and raw < w.DRAW_THRESHOLD)}


# ---------------------------------------------------------------------------
# 図(3 案)
# ---------------------------------------------------------------------------
def sky_color(cov):
    """雲量 0% = 青、100% = 白(線形)。"""
    t = max(0.0, min(1.0, cov / 100.0))
    h, s, l = 207.0, 72.0 * (1 - t), 74.0 + (96.0 - 74.0) * t
    return f"hsl({h:.0f} {s:.0f}% {l:.0f}%)"


NO_FORECAST_COLOR = "#d9d9d9"


def render_weather(parts, rows_by_id, vrow, variant, title, note=""):
    sky = parts["sky"]
    th = str(int(w.DRAW_THRESHOLD))
    peaks = []
    for p in parts["peaks"]:
        q = dict(p)
        r = rows_by_id.get(p["row_id"])
        q["title"] = p["title"] + f" #{w.short_hash(p['row_id'])}"
        if r is not None:
            j = r["judge"][th]
            if j == w.UNKNOWN:
                q["label"] = p["label"] + "?"
            elif j == w.CLOUDED:
                q["label"] = p["label"] + (f" ☁{r['summit_cloud_raw']}%" if variant in (1, 2) else f" {r['summit_cloud_raw']}%")
        peaks.append(q)
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra="、" + w.WEATHER_CREDIT + (s25.OSM_CREDIT if parts["v"].get("osm_used") else ""),
                            note=f"判定の線は仮({w.DRAW_THRESHOLD:.0f}%)。{w.NOTE_NOT_INCLUDED}。")
    px, v_ex = s25.PX360, 1.5
    top_sky = 24 * ch["rows"] + 14 + 8
    amin, amax = ch["angle_range"]
    H = ch["height"]
    bottom = H - 44

    def X(a):
        return 20 + a * px

    def Y(a):
        return top_sky + (amax - a) * px * v_ex
    # 空の背景(地形の後ろ)
    azs, covs = w.sky_by_azimuth([{"az": r["az"], "sky_cover": r["sky_cover"]} for r in rows_by_id.values()],
                                 w.DRAW_SKY_HALF_WIDTH)
    step = azs[1] - azs[0]
    bg = []
    for a, cov in zip(azs, covs):
        col = NO_FORECAST_COLOR if cov is None else sky_color(cov)
        bg.append(f'<rect x="{X(a) - step * px / 2:.1f}" y="{top_sky:.1f}" width="{step * px + 0.6:.1f}" '
                  f'height="{bottom - top_sky:.1f}" fill="{col}"/>')
    svg = svg.replace("</defs>", "</defs>" + "".join(bg), 1)
    over = []
    for p in peaks:
        r = rows_by_id.get(p["row_id"])
        if r is None or r["judge"][th] != w.CLOUDED:
            continue
        x, y = X(p["az"]), Y(p["draw_angle"])
        if variant == 1:     # 輪郭の上のほうを薄く
            over.append(f'<rect x="{x - 1.2 * px:.1f}" y="{y - 0.25 * px * v_ex:.1f}" width="{2.4 * px:.1f}" '
                        f'height="{0.7 * px * v_ex:.1f}" fill="#ffffff" fill-opacity="0.6"/>')
        elif variant == 3:   # 白い雲の帯
            over.append(f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="{1.6 * px:.1f}" ry="{0.22 * px * v_ex:.1f}" '
                        f'fill="#ffffff" fill-opacity="0.9" stroke="#bbbbbb" stroke-width="0.6"/>')
    if vrow.get("cloud_sea"):
        ytop = Y(amin + (amax - amin) * 0.3)
        over.append(f'<rect x="20" y="{ytop:.1f}" width="{360 * px:.1f}" height="{bottom - ytop:.1f}" '
                    f'fill="#ffffff" fill-opacity="0.55"/>')
        over.append(f'<text x="{X(2):.1f}" y="{bottom - 6:.1f}" class="nearlab">雲海の見込み(視点より下の雲 '
                    f'{html.escape("・".join(f"{n} {v}%" for n, v in vrow["cloud_sea_decks"]))})</text>')
    i = svg.find("<g><title>")
    if i < 0:
        i = svg.rfind("</svg>")
    svg = svg[:i] + "".join(over) + svg[i:]
    if variant == 2:   # 雲がかかる山の名前を灰色に
        for p in peaks:
            r = rows_by_id.get(p["row_id"])
            if r is None or r["judge"][th] != w.CLOUDED:
                continue
            tip = html.escape(p["title"])
            pat = re.compile(r'(<g><title>' + re.escape(tip) + r'</title>.*?<text [^>]*?)style="', re.S)
            svg = pat.sub(lambda m: m.group(1) + 'style="fill:#9a9a9a;', svg, count=1)
    banner = ""
    if vrow.get("in_cloud", {}).get(th):
        banner = (f'<text x="12" y="16" style="font-size:15px;font-weight:700;fill:#b00">視点が雲の中の見込み'
                  f'(視点の高さの雲量 {vrow["cloud_raw"]}%)。下の山ごとの判定より先に読んでください。</text>')
    elif vrow.get("cloud_raw") is None:
        banner = '<text x="12" y="16" style="font-size:13px;fill:#666">視点の高さの雲量が取れない(分からない)</text>'
    if banner:
        svg = svg.replace("</svg>", banner + "</svg>", 1)
    return svg, ch


LEGEND_NOTE = {
    1: "案 1: 雲がかかる見込みの山は、輪郭の上のほうを薄くし、名前の横に ☁ と山頂の高さの雲量。",
    2: "案 2: 山の絵は変えず、雲がかかる見込みの山の名前を灰色にし、☁ と雲量。",
    3: "案 3: 雲がかかる見込みの山の山頂のあたりに白い雲の帯を重ね、名前に雲量。",
}


def weather_legend():
    stops = "".join(f'<span style="display:inline-block;width:28px;height:12px;background:{sky_color(v)}"></span>'
                    for v in (0, 25, 50, 75, 100))
    return (f"<p>空の背景(その方角の山の上の中層雲・高層雲の大きいほう): {stops} 0%(青)〜100%(白)。"
            f'<span style="display:inline-block;width:28px;height:12px;background:{NO_FORECAST_COLOR}"></span> 予報なし'
            f"(名前の出る山が近くに無い方角。山の方位の左右 {w.DRAW_SKY_HALF_WIDTH:g}° を塗る(仮))。"
            "名前の「?」は予報が取れず分からない山。白い帯が下に重なっていれば雲海の見込み。"
            f"判定の線は仮({w.DRAW_THRESHOLD:.0f}%)。{w.NOTE_NOT_INCLUDED}(視点と山の間の雲・かすみ(視程)・木は計算に入らない)。</p>")


def table_html(rows, vrow, heading):
    th = "".join(f"<th>{t:.0f}%</th>" for t in w.THRESHOLDS)
    trs = []
    for r in sorted(rows, key=lambda r: r["az"]):
        jj = "".join(f"<td>{html.escape(r['judge'][str(int(t))])}</td>" for t in w.THRESHOLDS)
        jc = "".join(f"<td>{html.escape(r['judge_cal'][str(int(t))])}</td>" for t in w.THRESHOLDS)
        sj = "".join(f"<td>{html.escape(r['sky_judge'][str(int(t))])}</td>" for t in w.THRESHOLDS)
        trs.append(f"<tr><td>{html.escape(r['label'])}</td><td>{'百名山' if r['tier'] == '大' else '76座'}</td>"
                   f"<td>{r['az']:.0f}°</td><td>{r['dist_km']:.0f}km</td><td>{r['model'] or '—'}</td>"
                   f"<td>{fmt(r['summit_cloud_raw'])}</td><td>{fmt(r['summit_cloud_cal'])}</td><td>{fmt(r['total'])}</td>"
                   f"<td>{fmt(r['low'])}</td><td>{fmt(r['mid'])}</td><td>{fmt(r['high'])}</td>{jj}{jc}{sj}</tr>")
    v = vrow
    vline = (f"<p>視点: 高さ {v['elev_m']:.0f}m の雲量 {fmt(v['cloud_raw'])}(較正 {fmt(v['cloud_cal'])})、"
             f"総雲量 {fmt(v['total'])}・低層 {fmt(v['low'])}・中層 {fmt(v['mid'])}・高層 {fmt(v['high'])}。"
             f"1000/2000/3000m 帯 {'・'.join(fmt(v['bands'].get(a)) for a in core.FIXED_ALTITUDE_BANDS_M)}。"
             f"視点が雲の中(30/50/70%): {'・'.join(yn(v['in_cloud'][str(int(t))]) for t in w.THRESHOLDS)}。"
             f"雲海の見込み: {'あり(' + '・'.join(f'{n} {x}%' for n, x in v['cloud_sea_decks']) + ')' if v['cloud_sea'] else 'なし'}。</p>")
    return (f"<h2>{html.escape(heading)}</h2>{vline}<table><thead><tr><th rowspan=2>山</th><th rowspan=2>区分</th><th rowspan=2>方位</th>"
            f"<th rowspan=2>距離</th><th rowspan=2>モデル</th><th rowspan=2>山頂の高さの雲量</th><th rowspan=2>同 較正</th>"
            f"<th rowspan=2>総雲量</th><th rowspan=2>低層</th><th rowspan=2>中層</th><th rowspan=2>高層</th>"
            f"<th colspan=3>山の判定(生)</th><th colspan=3>山の判定(較正)</th><th colspan=3>空の背景</th></tr>"
            f"<tr>{th}{th}{th}</tr></thead><tbody>{''.join(trs)}</tbody></table>")


def fmt(v):
    return "—" if v is None else f"{v}%"


def yn(b):
    return "—" if b is None else ("はい" if b else "いいえ")


def changes_by_threshold(rows):
    """3 通りで判定が変わる山(生の雲量)と、較正した値で判定が変わる山。"""
    ch = [r["label"] for r in rows if len({r["judge"][k] for k in r["judge"]}) > 1]
    sk = [r["label"] for r in rows if len({r["sky_judge"][k] for k in r["sky_judge"]}) > 1]
    cal = [r["label"] for r in rows if any(r["judge"][k] != r["judge_cal"][k] for k in r["judge"])]
    return {"peak_judge_changes": ch, "sky_judge_changes": sk, "calibrated_differs": cal}


def facts_section(heading, vrow, rows):
    th = str(int(w.DRAW_THRESHOLD))
    lines = [f"## {heading}"]
    if vrow["cloud_raw"] is None:
        lines.append("- 視点: 視点の高さの雲量が取れない(分からない)")
    else:
        lines.append(f"- 視点: 視点の高さの雲量 {vrow['cloud_raw']}%"
                     + ("。視点が雲の中の見込み" if vrow["in_cloud"][th] else "。視点は雲の外の見込み"))
    if vrow["cloud_sea"]:
        lines.append("- 雲海: 見込みあり(" + "・".join(f"{n} {x}%" for n, x in vrow["cloud_sea_decks"]) + ")")
    else:
        lines.append("- 雲海: 見込みなし")
    for r in sorted(rows, key=lambda r: r["az"]):
        lines.append("- " + w.fact_line(r))
    return lines


def page_with(title, intro, svg, footer=""):
    return d25.page(title, intro, [f'<div class="scroll">{svg}</div>'], len(dw.DEFAULT_BANDS), footer)


# ---------------------------------------------------------------------------
def build_ctx():
    led = s3.ledger3()
    import stage21_osm_viewpoints as ov
    vp_all, _ = vps.build(ov.LocalElev())
    ctx = s3.build_ctx(vp_all, led)
    ctx["materials_by_id"] = {m["id"]: m for m in ctx["materials"]}
    return ctx, vp_all


def collect_points(parts):
    """視点と、名前の出る山の予報の地点。返り値: (視点の地点, {行の id: 地点})。"""
    v = parts["v"]
    vpoint = {"lat": v["lat"], "lon": v["lon"], "elev_m": float(parts["viewer"]["ele_m"]) + sv.EYE_M}
    pts = {p["row_id"]: peak_point(next(r for r in parts["rows"] if r["id"] == p["row_id"]), CTX["materials_by_id"])
           for p in named_peaks(parts)}
    return vpoint, pts


CTX = None


def main():
    global CTX
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify-file", default=None)
    ap.add_argument("--tomorrow", action="store_true")
    ap.add_argument("--viewers", default=",".join(VIEWERS))
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--past-days", type=int, default=None, help="既定は検証日を覆う日数(検証の JSON が無ければ 0)")
    args = ap.parse_args()
    today = date.today()
    ver = None
    if args.verify_file and os.path.exists(args.verify_file):
        with open(args.verify_file, encoding="utf-8") as fh:
            ver = json.load(fh)
    past = args.past_days
    if past is None:
        past = (today - date.fromisoformat(ver["date"])).days + 1 if ver else 0
    if past > 92:
        print("検証日が past_days の範囲(92 日)の外なので、検証日の図は作らない", flush=True)
        ver, past = None, 0
    CTX, vp_all = build_ctx()
    ids = [x for x in args.viewers.split(",") if x in VIEWERS]
    parts_all, points_all = {}, {}
    t0 = time.time()
    for key in ids:
        mid, kind = VIEWERS[key]
        v = vp_all[mid][kind]
        if v is None:
            print(key, "視点が無い", flush=True)
            continue
        parts_all[key] = figure_parts(v, CTX)
        points_all[key] = collect_points(parts_all[key])
        print(key, v["name"], "名前の出る山", len(points_all[key][1]), f"{time.time() - t0:.0f}s", flush=True)
    # 見積もり: 地点の和集合 × モデル 2
    union = {}
    for key, (vp, pts) in points_all.items():
        union[w.point_key(vp["lat"], vp["lon"])] = vp
        for pt in pts.values():
            union[w.point_key(pt["lat"], pt["lon"])] = pt
    led = w.Ledger()
    fetched_on = today.isoformat()
    have = sum(1 for k, p in union.items() for m in w.MODELS
               if os.path.exists(w.cache_path(m, p["lat"], p["lon"], past, FORECAST_DAYS, fetched_on)))
    need = len(union) * len(w.MODELS) - have
    est = {"viewers": ids, "points_union": len(union), "requests_needed": need, "already_saved": have,
           "per_viewer_points": {k: 1 + len(v[1]) for k, v in points_all.items()},
           "ledger_used": led.used, "limit": led.limit, "past_days": past}
    print(json.dumps(est, ensure_ascii=False), flush=True)
    led.d.setdefault("estimates", []).append(dict(est, time=datetime.now().isoformat(timespec="seconds")))
    led.save()
    # 上限を超えそうなら、減らす順に視点を外す(取り直しの余裕として 1 回 3 試行を見込む)
    while led.used + need * 1.0 > led.limit and any(k in parts_all for k in REDUCE_ORDER):
        drop = next(k for k in REDUCE_ORDER if k in parts_all)
        print("上限を超えそうなので外す:", drop, flush=True)
        parts_all.pop(drop)
        points_all.pop(drop)
        union = {}
        for key, (vp, pts) in points_all.items():
            union[w.point_key(vp["lat"], vp["lon"])] = vp
            for pt in pts.values():
                union[w.point_key(pt["lat"], pt["lon"])] = pt
        need = len(union) * len(w.MODELS)
    if args.estimate:
        return
    core.configure_open_meteo_pacing(True)
    forecasts, stopped = {}, None
    for k, p in union.items():
        try:
            fc = load_forecast(p["lat"], p["lon"], past, led, fetched_on)
        except w.StopWeather as e:
            stopped = str(e)
            print("止めた(T2-3):", e, flush=True)
            break
        if fc is not None:
            forecasts[k] = fc
    print("予報を取った地点", len(forecasts), "/", len(union), "台帳", led.used, flush=True)
    summary = {"stopped": stopped, "ledger_used": led.used, "points": len(union), "points_with_forecast": len(forecasts),
               "past_days": past, "run_stats_requests": core.open_meteo_run_stats().requests}
    if ver and "raiiwa" in parts_all:
        summary["raiiwa"] = make_verification(parts_all["raiiwa"], points_all["raiiwa"], forecasts, ver, today)
    if args.tomorrow:
        summary["tomorrow"] = make_tomorrow(parts_all, points_all, forecasts, today)
    os.makedirs(OUT, exist_ok=True)
    c.dump(summary, os.path.join(OUT, "summary.json"))
    print(json.dumps({k: v for k, v in summary.items() if k not in ("raiiwa", "tomorrow")}, ensure_ascii=False))


def make_set(parts, points, forecasts, time_str, today, heading):
    vp, pts = points
    rows = table_rows(parts, pts, forecasts, time_str, today)
    vrow = viewer_row(parts, forecasts, vp, time_str, today)
    return rows, vrow


def make_verification(parts, points, forecasts, ver, today):
    out_dir = os.path.join(OUT, "raiiwa")
    os.makedirs(out_dir, exist_ok=True)
    tables, facts, res = {}, ["# 案内文の材料(検証日・雷岩)", "",
                              "計算から言える事実だけ。判定の線は仮(50%)。" + w.NOTE_NOT_INCLUDED + "。", ""], {}
    links = []
    for k, t in enumerate(ver["times"], start=1):
        time_str = f"{ver['date']}T{t['time']}"
        heading = f"雷岩 時刻 {k}"
        rows, vrow = make_set(parts, points, forecasts, time_str, today, heading)
        by = {r["row_id"]: r for r in rows}
        tables[heading] = rows
        facts += facts_section(heading, vrow, rows) + [""]
        for variant in (1, 2, 3):
            svg, ch = render_weather(parts, by, vrow, variant, f"雷岩からの展望と天気(時刻 {k}・案 {variant})")
            fn = f"time{k}_plan{variant}.html"
            intro = (f"<p>{html.escape(vps.source_text(parts['v']))}。{LEGEND_NOTE[variant]}</p>" + weather_legend()
                     + dw.legend() + ' <p><a href="index.html">一覧へ</a></p>')
            with open(os.path.join(out_dir, fn), "w", encoding="utf-8") as fh:
                fh.write(page_with(f"雷岩 時刻 {k} 案 {variant}", intro, svg, html.escape("© OpenStreetMap contributors(ODbL)。")))
            links.append((k, variant, fn, ch["overlaps"], ch["unplaced_big_mid"]))
        with open(os.path.join(out_dir, f"time{k}_table.html"), "w", encoding="utf-8") as fh:
            fh.write(d25.page(f"雷岩 時刻 {k} 山ごとの表", table_html(rows, vrow, heading), [], len(dw.DEFAULT_BANDS)))
        res[heading] = {"viewer": vrow, "changes": changes_by_threshold(rows), "n_rows": len(rows),
                        "compare": compare_experience(k, rows, vrow)}
    c.dump({"tables": tables, "results": res}, os.path.join(out_dir, "tables.json"))
    text = "\n".join(facts) + "\n"
    with open(os.path.join(out_dir, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    problems = w.check_facts(text, tables)
    res["facts_check"] = problems
    lis = "".join(f'<li><a href="{fn}">時刻 {k} 案 {v}</a>(名前の重なり {ov}・収まらない {len(un)})</li>'
                  for k, v, fn, ov, un in links)
    lis += "".join(f'<li><a href="time{k}_table.html">時刻 {k} の表</a></li>' for k in range(1, len(ver["times"]) + 1))
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(d25.page("雷岩 検証日の天気の重ね合わせ(試作)", f"<ul>{lis}</ul><p>facts.md も同じフォルダ。</p>", [],
                          len(dw.DEFAULT_BANDS)))
    return res


def compare_experience(k, rows, vrow):
    """体験との比べ(8.5)。体験の文は使わず、数え上げだけ: 時刻 1 = 全部見える・空は青、時刻 2 = 富士山は見えるが背景が白。"""
    th = str(int(w.DRAW_THRESHOLD))
    out = {"viewer_in_cloud": vrow["in_cloud"][th]}
    out["n_visible"] = sum(1 for r in rows if r["judge"][th] == w.VISIBLE)
    out["n_clouded"] = [r["label"] for r in rows if r["judge"][th] == w.CLOUDED]
    out["n_unknown"] = [r["label"] for r in rows if r["judge"][th] == w.UNKNOWN]
    out["sky_white"] = [r["label"] for r in rows if r["sky_judge"][th] == w.SKY_WHITE]
    out["n_rows"] = len(rows)
    fuji = next((r for r in rows if r["label"] == "富士山"), None)
    if fuji:
        out["fuji"] = {"judge": fuji["judge"], "sky_judge": fuji["sky_judge"], "summit_cloud_raw": fuji["summit_cloud_raw"],
                       "mid": fuji["mid"], "high": fuji["high"], "total": fuji["total"], "low": fuji["low"],
                       "model": fuji["model"]}
    return out


def make_tomorrow(parts_all, points_all, forecasts, today):
    out_dir = os.path.join(OUT, "tomorrow")
    os.makedirs(out_dir, exist_ok=True)
    tm = today + timedelta(days=1)
    tables, facts, res, lis = {}, ["# 案内文の材料(明日の予報・6 つの視点)", "",
                                   f"{tm.isoformat()} の予報。答え合わせはしていない。判定の線は仮(50%)。{w.NOTE_NOT_INCLUDED}。", ""], {}, []
    same = {}
    for key, parts in parts_all.items():
        name = parts["v"]["label"] if parts["v"]["kind"] == "viewpoint" else parts["v"]["name"]
        for hh in TOMORROW_HOURS:
            time_str = f"{tm.isoformat()}T{hh:02d}:00"
            heading = f"{name} {hh}時"
            rows, vrow = make_set(parts, points_all[key], forecasts, time_str, today, heading)
            tables[heading] = rows
            facts += facts_section(heading, vrow, rows) + [""]
            by = {r["row_id"]: r for r in rows}
            svg, ch = render_weather(parts, by, vrow, 1, f"{name}からの展望と天気(明日 {hh} 時・案 1)")
            fn = f"{key}_{hh:02d}.html"
            intro = (f"<p>{html.escape(vps.source_text(parts['v']))}。{LEGEND_NOTE[1]} 明日 {hh} 時の予報。答え合わせはしていない。</p>"
                     + weather_legend() + dw.legend() + ' <p><a href="index.html">一覧へ</a></p>')
            foot = html.escape("© OpenStreetMap contributors(ODbL)。") if parts["v"].get("osm_used") else ""
            with open(os.path.join(out_dir, fn), "w", encoding="utf-8") as fh:
                fh.write(page_with(f"{name} 明日 {hh} 時", intro, svg, foot))
            with open(os.path.join(out_dir, f"{key}_{hh:02d}_table.html"), "w", encoding="utf-8") as fh:
                fh.write(d25.page(f"{name} 明日 {hh} 時 山ごとの表", table_html(rows, vrow, heading), [], len(dw.DEFAULT_BANDS)))
            th = str(int(w.DRAW_THRESHOLD))
            res[heading] = {"viewer_in_cloud": vrow["in_cloud"][th], "viewer_cloud": vrow["cloud_raw"],
                            "cloud_sea": vrow["cloud_sea"], "n_rows": len(rows),
                            "n_clouded": sum(1 for r in rows if r["judge"][th] == w.CLOUDED),
                            "n_unknown": sum(1 for r in rows if r["judge"][th] == w.UNKNOWN),
                            "changes": changes_by_threshold(rows), "overlaps": ch["overlaps"], "unplaced": ch["unplaced_big_mid"]}
            for r in rows:
                same.setdefault((r["row_id"], hh), set()).add((r["judge"][th], r["summit_cloud_raw"], r["sky_judge"][th]))
            extra = ""
            if (key, hh) in COMPARE_PLANS_AT:
                for variant in (2, 3):
                    svg_v, _ = render_weather(parts, by, vrow, variant, f"{name}からの展望と天気(明日 {hh} 時・案 {variant})")
                    fn_v = f"{key}_{hh:02d}_plan{variant}.html"
                    intro_v = (f"<p>{html.escape(vps.source_text(parts['v']))}。{LEGEND_NOTE[variant]} 明日 {hh} 時の予報。"
                               "3 案を見比べるための図(案 1 は同じ時刻の図)。答え合わせはしていない。</p>"
                               + weather_legend() + dw.legend() + ' <p><a href="index.html">一覧へ</a></p>')
                    with open(os.path.join(out_dir, fn_v), "w", encoding="utf-8") as fh:
                        fh.write(page_with(f"{name} 明日 {hh} 時 案 {variant}", intro_v, svg_v, foot))
                    extra += f'・<a href="{fn_v}">案 {variant}</a>'
            lis.append(f'<li><a href="{fn}">{html.escape(heading)}</a>(<a href="{key}_{hh:02d}_table.html">表</a>{extra})'
                       f"雲がかかる見込み {res[heading]['n_clouded']} / {len(rows)} 座"
                       + ("・<b>視点が雲の中の見込み</b>" if vrow["in_cloud"][th] else "")
                       + ("・雲海の見込み" if vrow["cloud_sea"] else "") + "</li>")
    text = "\n".join(facts) + "\n"
    with open(os.path.join(out_dir, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    c.dump({"tables": tables, "results": res}, os.path.join(out_dir, "tables.json"))
    problems = w.check_facts(text, tables)
    inconsistent = [{"row_id": k[0], "hour": k[1], "values": sorted(map(str, v))} for k, v in same.items() if len(v) > 1]
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(d25.page("明日の天気を重ねた展望図(試作)",
                          f"<p>{tm.isoformat()} の 8 時と 12 時の予報(気象庁 MSM を主、無い時間は ECMWF)。表し方は案 1、判定の線は仮(50%)。"
                          f"答え合わせはしていない。{w.NOTE_NOT_INCLUDED}。同じ山は、どの視点の図でも同じ地点・同じ時刻の予報。</p>"
                          f"<ul>{''.join(lis)}</ul><p>facts.md も同じフォルダ。</p>", [], len(dw.DEFAULT_BANDS)))
    return {"results": res, "facts_check": problems, "same_peak_inconsistent": inconsistent, "date": tm.isoformat()}


if __name__ == "__main__":
    main()
