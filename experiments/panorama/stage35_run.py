"""展望図の実証 段階3.5: 雲の絵・空の 4 段・雲海・途中の雲を重ねた図と、写真での答え合わせ(第B〜E部)。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_run.py --tiles P2          # 八方尾根の標高タイル
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_run.py --parts RAI         # 図の地形(重い。1 つずつ)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_run.py --fetch-peaks P2    # 図に名前の出る山の予報
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_run.py --verify            # 表・答え合わせ・図
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_run.py --tomorrow DAY      # 明日の図(DAY = 年-月-日)

個人の記録(緯度経度・日付・時刻・写真の表)は C:/temp からだけ読む(stage35_fetch の対応表)。出力は out/panorama/weather2/。
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import pickle
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import mountain_weather_core as core  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage25_summits as s25  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage35_clouds as cl  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage3_weather as w  # noqa: E402

OUT = os.path.join(c2.OUT_ROOT, "weather2")
PARTS_DIR = os.path.join(OUT, "_parts")
TILE_LEDGER35 = os.path.join(c2.ROOT, "cache", "panorama", "stage35_tile_ledger.json")
TILE_LIMITS35 = {11: 300, 14: 100}
RULES = os.path.join(f.TEMP, "check_rules.json")      # 写真の確かめの決まり(個人の記録から作る。commit しない)
STAGE3_FETCHED_ON = "2026-11-18"                       # 段階3 の保存の名前(cache/panorama/weather/om/)
THRESHOLDS = (30.0, 50.0, 70.0)
NOTE_LEVELS = "雲の高さは気圧面(1000〜600hPa の 7 面。数百 m〜1000m おき)のジオポテンシャル高度。隣り合う高さの雲は 1 つのかたまりに見えてよい"
NOTE_NOT = "かすみ(視程)・木・格子より細かい雲は入っていません"
CREDIT35 = "気象データ出典: Open-Meteo(気象庁MSM、無い時間は ECMWF IFS 0.25)"
PATH_MARK = "◇"


# ---------------------------------------------------------------------------
# 視点と図の地形
# ---------------------------------------------------------------------------
def viewer_def(key: str, m: dict):
    """図を描く視点: RAI(雷岩 OSM)・KOMA(木曽駒ヶ岳 山頂)・P2(写真の地点)。"""
    import stage21_osm_viewpoints as ov
    import viewpoints as vps
    if key in ("RAI", "KOMA"):
        vp_all, _ = vps.build(ov.LocalElev())
        return vp_all["m058"]["viewpoint"] if key == "RAI" else vp_all["m008"]["summit"]
    vp = next(v for v in m["viewpoints"] if v["id"] == key)
    return {"id": key, "kind": "photo", "lat": vp["lat"], "lon": vp["lon"], "name": key, "label": key,
            "source": "photo"}


def source_text(v):
    import viewpoints as vps
    if v.get("source") == "photo":
        return "視点: 写真の撮影地点(標高は標高タイルの値)"
    return vps.source_text(v)


def tile_ledger35():
    if not os.path.exists(TILE_LEDGER35):
        base = {str(z): c2.TileLedger.files(z) for z in (11, 14)}
        c2.dump({"note": "段階3.5 で新しく取った標高タイル: 各ズームの枚数 − 作業前の枚数。z14 は 100 枚・z11 は 300 枚まで。",
                 "baseline_files": base, "created": datetime.now().isoformat(timespec="minutes")}, TILE_LEDGER35)
    return c2.TileLedger(TILE_LEDGER35, TILE_LIMITS35)


def fetch_tiles(key, m):
    v = viewer_def(key, m)
    led = tile_ledger35()
    z11, z14 = c2.Dem(led, 11, allow_fetch=False), c2.Dem(led, 14, allow_fetch=False)
    t11, t14 = s25.tiles_needed(z11, z14, v)
    m11 = [t for t in t11 if not z11.have(*t)]
    m14 = [t for t in t14 if not z14.have(*t)]
    log = {"viewer": key, "missing_z11": len(m11), "missing_z14": len(m14)}
    print(log, flush=True)
    if len(m14) > TILE_LIMITS35[14] - led.used(14) or len(m11) > TILE_LIMITS35[11] - led.used(11):
        log["skipped"] = "上限を超えるので取らない(図は描かず表だけ)"
        print(log["skipped"])
        return log
    for z, miss in ((14, m14), (11, m11)):
        if miss:
            dem = c2.Dem(led, z, allow_fetch=True)
            log[f"ensure_z{z}"] = dem.ensure(miss)
            log[f"fetched_z{z}"], log[f"failed_z{z}"] = dem.fetched, dem.failed
            log[f"statuses_z{z}"] = [str(s) for s in dem.session.statuses]
    log["report"] = led.report()
    c2.dump(log, os.path.join(OUT, f"_tiles_{key}.json"))
    print(log, flush=True)
    return log


def compute_parts(key, m):
    import stage3_weather_run as r3
    v = viewer_def(key, m)
    ctx, _ = r3.build_ctx()
    t0 = time.time()
    parts = r3.figure_parts(v, ctx)
    named = [p for p in parts["peaks"] if p["tier"] in ("大", "中")]
    pts = {}
    for p in named:
        row = next(r for r in parts["rows"] if r["id"] == p["row_id"])
        pts[p["row_id"]] = r3.peak_point(row, ctx["materials_by_id"])
    parts["points"] = pts
    parts.pop("res", None)
    os.makedirs(PARTS_DIR, exist_ok=True)
    with open(os.path.join(PARTS_DIR, f"{key}.pkl"), "wb") as fh:
        pickle.dump(parts, fh)
    print(key, "名前の出る山", len(named), "ほかの山", len(parts["peaks"]) - len(named),
          "視点の標高", round(parts["viewer"]["ele_m"], 1), f"{time.time() - t0:.0f}s", flush=True)


def load_parts(key):
    p = os.path.join(PARTS_DIR, f"{key}.pkl")
    if not os.path.exists(p):
        return None
    with open(p, "rb") as fh:
        return pickle.load(fh)


# ---------------------------------------------------------------------------
# 予報(om35 の保存 → 段階3 の保存 → 取る)
# ---------------------------------------------------------------------------
def stage3_forecast(lat, lon, day):
    pm = w.cache_path("jma_msm", lat, lon, 5, 2, STAGE3_FETCHED_ON)
    pe = w.cache_path("ecmwf_ifs025", lat, lon, 5, 2, STAGE3_FETCHED_ON)
    if not os.path.exists(pm):
        return None
    with open(pm, encoding="utf-8") as fh:
        msm = json.load(fh)
    if not any(t.startswith(day) for t in (msm.get("hourly") or {}).get("time", [])):
        return None
    ec = None
    if os.path.exists(pe):
        with open(pe, encoding="utf-8") as fh:
            ec = json.load(fh)
    out = f.merge35(msm, ec)
    out["_source"] = "段階3 の保存(past_days)"
    return out


def get_fc(lat, lon, day, hours, ledger=None, purpose="", use_stage3=True):
    if os.path.exists(f.cache_path35("jma_msm", lat, lon, day)):
        return f.load_point(lat, lon, day, hours, ledger, purpose, allow_fetch=ledger is not None)
    if use_stage3:
        fc = stage3_forecast(lat, lon, day)
        if fc is not None:
            return fc
    if ledger is None:
        return None
    return f.load_point(lat, lon, day, hours, ledger, purpose, allow_fetch=True)


def idx_of(fc, hour):
    if fc is None:
        return None
    try:
        return fc["time"].index(hour)
    except ValueError:
        return None


def fetch_figure_peaks(key, day, hours, use_stage3=True, with_grid=False):
    m = f.load_map()
    parts = load_parts(key)
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35()
    n_ok = n_fail = 0
    pts = list(parts["points"].values())
    if with_grid:
        pts += [dict(g, elev_m=None) for g in f.grid_points(parts["v"]["lat"], parts["v"]["lon"])]
        pts.append({"lat": parts["v"]["lat"], "lon": parts["v"]["lon"]})
    try:
        for pt in pts:
            fc = get_fc(pt["lat"], pt["lon"], day, hours, led, f"{key} 図の山", use_stage3)
            if fc is None:
                n_fail += 1
            else:
                n_ok += 1
    except w.StopWeather as e:
        print("止めた(T3):", e)
    print(key, day, "取れた", n_ok, "取れない", n_fail, "この実行", led.run_requests, "回", f"{led.run_weight:.0f}",
          "台帳の合計", led.totals(), flush=True)


# ---------------------------------------------------------------------------
# 1 つの視点・1 時刻の計算(表と図の両方の材料)
# ---------------------------------------------------------------------------
def grid_forecasts(lat, lon, day, hour):
    """格子の 108 点の予報。{(距離, 方位): (hourly, idx)}。"""
    out = {}
    for g in f.grid_points(lat, lon):
        fc = get_fc(g["lat"], g["lon"], day, [hour])
        out[(g["dist_km"], g["az"])] = (fc, idx_of(fc, hour))
    return out


def point_summary(fc, idx):
    if fc is None or idx is None:
        return None
    h = fc
    sc = sk.sky_cover(h["cloudcover_mid"][idx], h["cloudcover_high"][idx])
    return {"total": h["cloudcover"][idx], "low": h["cloudcover_low"][idx], "mid": h["cloudcover_mid"][idx],
            "high": h["cloudcover_high"][idx], "sky": sc, "model": (h.get("_model") or ["MSM"] * (idx + 1))[idx],
            "levels": sk.levels_at(h, idx), "ground_m": h.get("_grid_elevation_m")}


def compute_scene(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct=cl.START_PCT):
    """mountains: [{"key", "label", "lat", "lon", "elev_m", "az", "dist_km"}](az は視点から、0〜360)。
    返り値: 視点・空の 4 段・雲海・山ごとの値(表と図の材料)。"""
    vfc = get_fc(viewer_lat, viewer_lon, day, [hour])
    vi = idx_of(vfc, hour)
    vs = point_summary(vfc, vi)
    gfc = grid_forecasts(grid_center[0], grid_center[1], day, hour)
    vals = {("viewer", None): None if vs is None else vs["sky"]}
    for (d, a), (fc, i) in gfc.items():
        ps = point_summary(fc, i)
        vals[(d, a)] = None if ps is None else ps["sky"]
    grid = sk.sky_grid(vals)
    viewer_cloud = None if vfc is None or vi is None else sk.cloud_at_altitude(vfc, vi, viewer_m)
    # 雲海(20・50km)
    sea = {}
    for (d, a), (fc, i) in gfc.items():
        if d not in sk.SEA_DISTS_KM:
            continue
        ps = point_summary(fc, i)
        if ps is None:
            sea[(d, a)] = None
            continue
        sea[(d, a)] = {"decks": sk.sea_levels(ps["levels"], viewer_m, ps["ground_m"], start_pct),
                       "ground_m": ps["ground_m"], "levels": ps["levels"]}
    rows = []
    for mt in mountains:
        fc = get_fc(mt["lat"], mt["lon"], day, [hour]) if mt.get("lat") is not None else None
        i = idx_of(fc, hour)
        ps = point_summary(fc, i)
        summit = None if ps is None else sk.cloud_at_altitude(fc, i, mt["elev_m"])
        gaz = sk.nearest_grid_az(mt["az"])
        path_pts = [(d, gfc[(d, gaz)][0], gfc[(d, gaz)][1]) for d in f.GRID_DISTS_KM if (d, gaz) in gfc]
        pc = sk.path_cloud(viewer_m, mt["elev_m"], mt["dist_km"], path_pts)
        # 雲海の上面: 山にいちばん近い方位・距離(20/50km)の格子の点
        dnear = min(sk.SEA_DISTS_KM, key=lambda d: abs(d - mt["dist_km"]))
        sp = sea.get((dnear, gaz))
        top = None if not sp else sk.sea_top(sp["decks"])
        top_all = None if not sp else sk.sea_top(sp["decks"], include_below_ground=True)
        rows.append(dict(mt, model=None if ps is None else ps["model"], summit_cloud=summit,
                         total=None if ps is None else ps["total"], low=None if ps is None else ps["low"],
                         mid=None if ps is None else ps["mid"], high=None if ps is None else ps["high"],
                         sky=None if ps is None else ps["sky"], levels=None if ps is None else ps["levels"],
                         path=pc, sea_point=(dnear, gaz), sea_top=top, sea_top_with_underground=top_all,
                         under_sea=sk.under_sea(mt["elev_m"], top), _sea_point_data=sp))
    sea_any = any(sp and any(not dk["below_ground"] for dk in sp["decks"]) for sp in sea.values())
    sea_any_ug = any(sp and sp["decks"] for sp in sea.values())
    return {"hour": hour, "viewer": {"elev_m": viewer_m, "summary": vs, "cloud": viewer_cloud},
            "grid": grid, "grid_fc": gfc, "sea": sea, "sea_any": sea_any, "sea_any_with_underground": sea_any_ug,
            "rows": rows}


# ---------------------------------------------------------------------------
# 図
# ---------------------------------------------------------------------------
def figure_mountains(parts):
    out = []
    for p in parts["peaks"]:
        if p["tier"] not in ("大", "中"):
            continue
        pt = parts["points"].get(p["row_id"])
        out.append({"key": p["row_id"], "label": p["label"], "lat": pt["lat"] if pt else None,
                    "lon": pt["lon"] if pt else None, "elev_m": pt["elev_m"] if pt else None,
                    "az": p["az"] % 360.0, "dist_km": p["dist_km"], "fig_az": p["az"], "draw_angle": p["draw_angle"]})
    return out


def occlusion_angle(sky, az, dist_km, bands=dw.DEFAULT_BANDS):
    """その方位で、dist_km より手前(層の端が dist_km より近い層まで)の地形の見上げ角。手前の層が無ければ None。"""
    ok = [b for b, e in enumerate(bands) if e < dist_km * 1000.0]
    # 足もとの層(3km まで)より近い山は、足もとの層の輪郭(その山自身を含む)で隠す(その山の中腹より下の雲は、山の中)
    col = np.asarray(sky["ang"])[:, ok[-1] if ok else 0]
    azs = np.asarray(sky["az"], dtype=float) % 360.0
    j = int(np.argmin(np.abs(((azs - az % 360.0) + 180.0) % 360.0 - 180.0)))
    v = col[j]
    return None if not np.isfinite(v) else float(v)


def label_for(row, start_pct, path_mark_pct=sk.PATH_MARK_PCT):
    lab = row["label"]
    if row["summit_cloud"] is None:
        return lab + " ?"
    if row["summit_cloud"] >= start_pct:
        lab += f" 雲 {w.r0(row['summit_cloud'])}%"
    if row.get("under_sea"):
        lab += " 雲の下"
    if row["path"]["max"] is not None and row["path"]["max"] >= path_mark_pct:
        lab += " " + PATH_MARK
    return lab


def render(parts, scene, title, start_pct=cl.START_PCT, note_extra=""):
    """段階2.5 の描き方(render_v2)に、空の 4 段(地形の後ろ)・雲(地形の上、名前と山頂の印の下)を重ねる。"""
    sky = parts["sky"]
    rows_by = {r["key"]: r for r in scene["rows"]}
    peaks = []
    for p in parts["peaks"]:
        q = dict(p)
        r = rows_by.get(p["row_id"])
        if r is not None:
            q["label"] = label_for(r, start_pct)
        q["title"] = p["title"] + f" #{w.short_hash(p['row_id'])}"
        peaks.append(q)
    note = f"雲は描き始め {start_pct:g}%(仮)。{NOTE_LEVELS}。{NOTE_NOT}。{note_extra}"
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra="、" + CREDIT35 + (s25.OSM_CREDIT if parts["v"].get("osm_used") else ""), note=note)
    px, v_ex = s25.PX360, 1.5
    top_sky = 24 * ch["rows"] + 14 + 8
    amin, amax = ch["angle_range"]
    H = ch["height"]
    bottom = H - 44
    obs = parts["viewer"]["ele_m"] + sv.EYE_M

    def X(a):
        return 20 + a * px

    def Y(a):
        return top_sky + (amax - a) * px * v_ex
    # 空の 4 段: 方位ごとに、上端から輪郭までを 4 段に分ける(下ほど遠い)
    azs = np.asarray(sky["az"], dtype=float)
    top = np.asarray(sky["ang"])[:, -1]
    bg = []
    n_sub = 8
    n_none = 0
    for a in range(0, 360):
        j = int(np.argmin(np.abs(azs - (a + 0.5))))
        ys = Y(top[j]) if np.isfinite(top[j]) else bottom
        ys = min(max(ys, top_sky + 8), bottom)
        rh = (ys - top_sky) / 4.0
        for s in range(4 * n_sub):
            y0 = top_sky + s * rh / n_sub
            rf = (s + 0.5) / n_sub - 0.5
            v = sk.sky_value_at(scene["grid"], a + 0.5, rf)
            col = NO_FORECAST_COLOR if v is None else sk.sky_color(v)
            n_none += v is None
            hgt = rh / n_sub + 0.6 if s < 4 * n_sub - 1 else bottom - y0
            bg.append(f'<rect x="{X(a):.1f}" y="{y0:.1f}" width="{px + 0.6:.1f}" height="{hgt:.1f}" fill="{col}"/>')
    svg = svg.replace("</defs>", "</defs>" + "".join(bg), 1)
    # 雲(山ごと・気圧面ごと)
    clouds, stats = [], {"drawn": 0, "hidden": 0, "out_of_frame": 0, "sea_drawn": 0, "sea_hidden": 0,
                         "sea_out_of_frame": 0, "sea_underground_skipped": 0}

    def angle_fn(alt, d_m):
        return float(c2.angle_deg(obs, alt, d_m))
    fig_mts = {m["key"]: m for m in figure_mountains(parts)}
    for r in scene["rows"]:
        if not r.get("levels"):
            continue
        fm = fig_mts.get(r["key"])
        occ = occlusion_angle(sky, r["az"], r["dist_km"])
        items = cl.cloud_items({"row_id": r["key"], "dist_km": r["dist_km"]},
                               [(alt, c, hpa) for alt, c, hpa, _ in r["levels"]], obs, angle_fn, occ, start_pct, px)
        for it in items:
            if it["hidden"]:
                stats["hidden"] += 1
                continue
            if it["angle"] > amax or it["angle"] < amin:
                stats["out_of_frame"] += 1
                continue
            x = X(fm["fig_az"] if fm else r["az"])
            clouds.append(cl.cloud_svg(x, Y(it["angle"]), it["c"], it["width_px"], it["seed"],
                                       html.escape(f"{r['label']} の上の雲 {it['hpa']}hPa 約{it['alt_m']:.0f}m 雲量 {w.r0(it['c'])}%")))
            stats["drawn"] += 1
    # 雲海: 格子の 20・50km の点の、視点より低い雲(1 区画に 3 つ横に並べる)
    for (d, a), sp in sorted(scene["sea"].items()):
        if not sp:
            continue
        for dk in sp["decks"]:
            if dk["below_ground"]:
                stats["sea_underground_skipped"] += 1
                continue
            ang = angle_fn(dk["alt_m"], d * 1000.0)
            occ = occlusion_angle(sky, a, d)
            if occ is not None and ang < occ:
                stats["sea_hidden"] += 1
                continue
            if ang > amax or ang < amin:
                stats["sea_out_of_frame"] += 1
                continue
            for k, off in enumerate((-3.3, 0.0, 3.3)):
                wd = cl.width_deg(dk["c"], d) * px
                clouds.append(cl.cloud_svg(X((a + off) % 360.0), Y(ang), dk["c"], wd, cl.seed_of("sea", d, a, dk["hpa"], k),
                                           html.escape(f"雲海 方位 {a:.0f}° {d:.0f}km {dk['hpa']}hPa 約{dk['alt_m']:.0f}m 雲量 {w.r0(dk['c'])}%")))
            stats["sea_drawn"] += 1
    i = svg.find("<g><title>")
    if i < 0:
        i = svg.rfind("</svg>")
    svg = svg[:i] + "".join(clouds) + svg[i:]
    banner = ""
    vc = scene["viewer"]["cloud"]
    if vc is not None and vc >= 50.0:
        banner = (f'<text x="12" y="16" style="font-size:15px;font-weight:700;fill:#b00">視点が雲の中の見込み'
                  f'(視点の高さの雲量 {w.r0(vc)}%。目安の線は仮 50%)</text>')
    elif vc is None:
        banner = '<text x="12" y="16" style="font-size:13px;fill:#666">視点の高さの雲量が取れない(分からない)</text>'
    if banner:
        svg = svg.replace("</svg>", banner + "</svg>", 1)
    stats["sky_cells_no_forecast"] = n_none
    return svg, ch, stats


NO_FORECAST_COLOR = "#d9d9d9"


def legend35(start_pct):
    stops = "".join(f'<span style="display:inline-block;width:28px;height:12px;background:{sk.sky_color(v)}"></span>'
                    for v in (0, 25, 50, 75, 100))
    demo = "".join(f'<svg width="70" height="34" viewBox="-35 -24 70 34" style="vertical-align:middle;background:{sk.sky_color(0)}">'
                   f'{cl.cloud_svg(0, 0, c, cl.width_deg(c, 30) * s25.PX360, cl.seed_of("legend", c))}</svg> {c}% '
                   for c in (10, 40, 70, 100))
    return (f"<p>空の背景: 方位 10° ごと × 縦 4 段(上から 視点の真上・20km 先・50km 先・100km 先)の点の、中層雲・高層雲の大きいほう "
            f"{stops} 0%(青)〜100%(白)。境目は補間。"
            f'<span style="display:inline-block;width:28px;height:12px;background:{NO_FORECAST_COLOR}"></span> その点の予報なし。</p>'
            f"<p>雲: 名前の出る山の位置の予報で、気圧面ごとに雲量が {start_pct:g}%(仮)以上なら、その高さに雲を 1 つ。"
            f"大きさと濃さは雲量に比例(遠い山ほど小さい)。例(30km 先): {demo}</p>"
            f"<p>名前の「雲 NN%」は山頂の高さの雲量({start_pct:g}% 以上のとき)。「?」は予報が取れない山。「雲の下」は雲海の上面より山頂が低い山。"
            f"{PATH_MARK} は途中の雲(視点と山の間の視線の高さの雲量)が {sk.PATH_MARK_PCT:g}%(仮)以上。"
            f"雲海は 20・50km 先の格子の点の、視点より低い気圧面の雲(地面より下の面は描かない)。{NOTE_LEVELS}。{NOTE_NOT}。</p>")


# ---------------------------------------------------------------------------
# 表・facts.md
# ---------------------------------------------------------------------------
def fmt(v):
    return "—" if v is None else f"{w.r0(v)}%"


def levels_text(levels):
    if not levels:
        return "—"
    return " ".join(f"{hpa}:{alt:.0f}m{'*' if std else ''}={w.r0(c)}" for alt, c, hpa, std in levels)


def sky_rows_text(grid, az):
    a = sk.nearest_grid_az(az)
    i = grid["azs"].index(a)
    return "・".join(fmt(grid["rows"][r][i]) for r in range(4))


def scene_table(scene, heading, dir_az=None):
    v = scene["viewer"]
    vs = v["summary"] or {}
    sea_dirs = sorted({a for (d, a), sp in scene["sea"].items() if sp and any(not dk["below_ground"] for dk in sp["decks"])})
    sea_ug = sorted({a for (d, a), sp in scene["sea"].items() if sp and any(dk["below_ground"] for dk in sp["decks"])})
    head = (f"<h2>{html.escape(heading)}</h2><p>視点: 高さ {v['elev_m']:.0f}m の雲量 {fmt(v['cloud'])}、"
            f"総雲量 {fmt(vs.get('total'))}・低層 {fmt(vs.get('low'))}・中層 {fmt(vs.get('mid'))}・高層 {fmt(vs.get('high'))}。"
            f"気圧面: {html.escape(levels_text(vs.get('levels')))}(* は標準大気の高さ)。"
            f"雲海(20・50km、視点より低い面に描き始めの値以上の雲、地面より上): "
            f"{'あり(方位 ' + '・'.join(f'{a:.0f}°' for a in sea_dirs) + ')' if sea_dirs else 'なし'}。"
            f"地面より下の面だけの方位: {'・'.join(f'{a:.0f}°' for a in sea_ug if a not in sea_dirs) or 'なし'}。</p>")
    if dir_az is not None:
        head += f"<p>写真の方角(写真の山の方位の平均){dir_az:.0f}° の空の 4 段(真上・20・50・100km): {sky_rows_text(scene['grid'], dir_az)}</p>"
    trs = []
    for r in sorted(scene["rows"], key=lambda r: r["az"]):
        pc = r["path"]
        pct = "途中の点なし" if not pc["used"] else fmt(pc["max"])
        ele = "—" if r["elev_m"] is None else f"{r['elev_m']:.0f}m"
        top = "—" if r["sea_top"] is None else f"{r['sea_top']:.0f}m"
        trs.append(f"<tr><td>{html.escape(r['label'])}</td><td>{r['az']:.0f}°</td><td>{r['dist_km']:.1f}km</td>"
                   f"<td>{ele}</td>"
                   f"<td>{r['model'] or '—'}</td><td>{fmt(r['summit_cloud'])}</td><td>{fmt(r['total'])}</td><td>{fmt(r['low'])}</td>"
                   f"<td>{fmt(r['mid'])}</td><td>{fmt(r['high'])}</td><td>{pct}</td>"
                   f"<td>{top}</td>"
                   f"<td>{'はい' if r['under_sea'] else 'いいえ'}</td><td style='font-size:11px'>{html.escape(levels_text(r['levels']))}</td></tr>")
    return (head + "<table><thead><tr><th>山</th><th>方位</th><th>距離</th><th>標高</th><th>モデル</th><th>山頂の高さの雲量</th>"
            "<th>総雲量</th><th>低層</th><th>中層</th><th>高層</th><th>途中の雲</th><th>雲海の上面</th><th>雲の下</th>"
            "<th>気圧面ごと(hPa:高さ=雲量)</th></tr></thead><tbody>" + "".join(trs) + "</tbody></table>")


def fact_lines(scene, heading, start_pct=cl.START_PCT):
    v = scene["viewer"]
    lines = [f"## {heading}"]
    lines.append(f"- 視点: 視点の高さの雲量 {'取れない' if v['cloud'] is None else str(w.r0(v['cloud'])) + '%'}")
    sea_dirs = sorted({a for (d, a), sp in scene["sea"].items() if sp and any(not dk["below_ground"] for dk in sp["decks"])})
    lines.append(f"- 雲海: {'見込みあり(方位 ' + str(len(sea_dirs)) + ' 区画)' if sea_dirs else '見込みなし'}")
    for r in sorted(scene["rows"], key=lambda r: r["az"]):
        lines.append("- " + fact_line(r))
    return lines


def fact_line(r):
    s = f"{r['label']}: "
    s += "山頂の高さの雲量が取れない" if r["summit_cloud"] is None else f"山頂の高さの雲量 {w.r0(r['summit_cloud'])}%"
    pc = r["path"]
    s += "。途中の点なし" if not pc["used"] else ("。途中の雲が取れない" if pc["max"] is None else f"。途中の雲 {w.r0(pc['max'])}%")
    s += "。雲の下" if r["under_sea"] else ""
    return s


import re as _re  # noqa: E402

FACT_RE = _re.compile(r"^- (?P<label>.+?): (?:山頂の高さの雲量 (?P<cloud>\d+)%|山頂の高さの雲量が取れない)"
                      r"。(?:途中の点なし|途中の雲が取れない|途中の雲 (?P<path>\d+)%)(?P<under>。雲の下)?$")
VIEW_RE = _re.compile(r"^- 視点: 視点の高さの雲量 (?:(?P<cloud>\d+)%|取れない)$")
SEA_RE = _re.compile(r"^- 雲海: (?:見込みあり\(方位 (?P<n>\d+) 区画\)|見込みなし)$")


def check_facts(text: str, scenes: dict) -> list:
    """facts.md の数字が表の材料(scenes: {見出し: scene})と一致するか。山の行・視点の行・雲海の行。食い違いの一覧。"""
    problems, section, seen = [], None, {}
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            seen[section] = {"peaks": 0, "viewer": 0, "sea": 0}
            continue
        if section is None or section not in scenes:
            continue
        sc = scenes[section]
        m = VIEW_RE.match(line)
        if m:
            seen[section]["viewer"] += 1
            want = sc["viewer"]["cloud"]
            got = None if m["cloud"] is None else int(m["cloud"])
            if got != (None if want is None else w.r0(want)):
                problems.append(f"{section} 視点: {got} ≠ {want}")
            continue
        m = SEA_RE.match(line)
        if m:
            seen[section]["sea"] += 1
            n = len({a for (d, a), sp in sc["sea"].items() if sp and any(not dk["below_ground"] for dk in sp["decks"])})
            if (0 if m["n"] is None else int(m["n"])) != n:
                problems.append(f"{section} 雲海: {m['n']} ≠ {n}")
            continue
        m = FACT_RE.match(line)
        if not m:
            continue
        seen[section]["peaks"] += 1
        r = next((x for x in sc["rows"] if x["label"] == m["label"]), None)
        if r is None:
            problems.append(f"{section}: 表に無い山 {m['label']}")
            continue
        want = None if r["summit_cloud"] is None else w.r0(r["summit_cloud"])
        if (None if m["cloud"] is None else int(m["cloud"])) != want:
            problems.append(f"{section} {m['label']}: 雲量 {m['cloud']} ≠ {want}")
        pw = None if r["path"]["max"] is None else w.r0(r["path"]["max"])
        if (None if m["path"] is None else int(m["path"])) != pw:
            problems.append(f"{section} {m['label']}: 途中の雲 {m['path']} ≠ {pw}")
        if bool(m["under"]) != bool(r["under_sea"]):
            problems.append(f"{section} {m['label']}: 雲の下 {bool(m['under'])} ≠ {r['under_sea']}")
    for sec, sc in scenes.items():
        s = seen.get(sec, {"peaks": 0, "viewer": 0, "sea": 0})
        if s["peaks"] != len(sc["rows"]) or s["viewer"] != 1 or s["sea"] != 1:
            problems.append(f"{sec}: facts の行の数 {s} ≠ 表(山 {len(sc['rows'])}・視点 1・雲海 1)")
    return problems


# ---------------------------------------------------------------------------
# 答え合わせ(6 章)
# ---------------------------------------------------------------------------
def circ_mean(azs):
    if not azs:
        return None
    s = sum(math.sin(math.radians(a)) for a in azs)
    c_ = sum(math.cos(math.radians(a)) for a in azs)
    return math.degrees(math.atan2(s, c_)) % 360.0


def judge_state(row, state, T, sea_T=None):
    """写真の state と予報の比べ。返り値: True(合う)/ False(合わない)/ None(数えない・確かめられない)。"""
    sc = row.get("summit_cloud")
    if state == "見える":
        return None if sc is None else sc < T
    if state == "雲がかかる":
        return None if sc is None else sc >= T
    if state == "雲の下":
        return under_sea_T(row, T)
    return None


def under_sea_T(row, T, scene=None):
    """雲海の上面(山に近い格子の点の、視点より低く地面より上の面のうち雲量 ≥ T のいちばん高い面)が山頂より上か。"""
    sp = row.get("_sea_point_data")
    if sp is None:
        return None
    tops = [dk["alt_m"] for dk in sp["decks"] if not dk["below_ground"] and dk["c"] >= T]
    if not tops:
        return False
    return row["elev_m"] < max(tops)


def cloud_base(fc, idx, T, lo=500.0, hi=5000.0, step=25.0):
    """その点の高さごとの雲量(本体の内挿)が T 以上になる、いちばん低い高さ(目安)。無ければ None。"""
    if fc is None or idx is None:
        return None
    a = lo
    while a <= hi:
        v = sk.cloud_at_altitude(fc, idx, a)
        if v is not None and v >= T:
            return a
        a += step
    return None


def run_rule(rule, ctx, T):
    """確かめの決まり 1 つ(check_rules.json。個人の記録から作り C:/temp に置く)。返り値: (結果, 説明)。結果は
    "合った" / "合わなかった" / "確かめられない"。"""
    sc, rows = ctx["scene"], {r["label"]: r for r in ctx["scene"]["rows"]}
    t = rule["type"]

    def res(ok, why):
        return ("確かめられない" if ok is None else ("合った" if ok else "合わなかった")), why
    if t in ("visible", "clouded"):
        vals = []
        for n in rule["names"]:
            r = rows.get(n)
            if r is None or r["summit_cloud"] is None:
                vals.append((n, None))
            else:
                vals.append((n, r["summit_cloud"]))
        got = [(n, v) for n, v in vals if v is not None]
        if not got:
            return res(None, "山の予報が無い(位置が分からない)")
        ok = all((v < T) if t == "visible" else (v >= T) for _, v in got)
        why = "・".join(f"{n} {fmt(v)}" for n, v in vals)
        return res(ok, why)
    if t == "all_figure_visible":
        got = [r for r in sc["rows"] if r["summit_cloud"] is not None]
        bad = [r["label"] for r in got if r["summit_cloud"] >= T]
        return res(not bad if got else None, f"{len(got)} 座のうち雲量 ≥ {T:g}% は {len(bad)} 座" + (f"({'・'.join(bad[:6])})" if bad else ""))
    if t == "more_clouded":
        a = [rows[n]["summit_cloud"] for n in rule["a"] if n in rows and rows[n]["summit_cloud"] is not None]
        b = [rows[n]["summit_cloud"] for n in rule["b"] if n in rows and rows[n]["summit_cloud"] is not None]
        if not a or not b:
            return res(None, "山の予報が足りない")
        return res(min(a) > max(b), f"{'・'.join(rule['a'])} {'・'.join(fmt(x) for x in a)} / {'・'.join(rule['b'])} {'・'.join(fmt(x) for x in b)}"
                   "(いちばん少ない側がもう一方のいちばん多い側より多ければ合った)")
    if t == "sky":
        cand = ctx["sky_candidates"][rule.get("candidate", "その方角の 4 点の最大")]
        if cand is None:
            return res(None, "空の値が無い")
        exp = rule["expect"]
        if exp == "白":
            ok = cand >= T
        elif exp == "青":
            ok = cand < T
        else:   # 混じる: 0 でも一面でもない
            ok = 0 < cand < 100
        return res(ok, f"{rule.get('candidate', 'その方角の 4 点の最大')} {fmt(cand)}")
    if t == "sea":
        decks = [(d, a, dk) for (d, a), sp in sc["sea"].items() if sp for dk in sp["decks"]
                 if not dk["below_ground"] and dk["c"] >= T]
        ok = bool(decks) == bool(rule["expect"])
        tops = sorted({round(dk["alt_m"]) for _, _, dk in decks})
        return res(ok, f"視点より低く地面より上の面で雲量 ≥ {T:g}% の格子の点 {len(decks)} 面" + (f"(高さ {tops[0]}〜{tops[-1]}m)" if tops else ""))
    if t == "viewer_in_cloud":
        vc = sc["viewer"]["cloud"]
        if vc is None:
            return res(None, "視点の雲量が無い")
        return res((vc >= T) == bool(rule["expect"]), f"視点の高さの雲量 {fmt(vc)}")
    if t == "under_sea_split":
        hi = [rows[n] for n in rule["above"] if n in rows]
        lo = [rows[n] for n in rule["below"] if n in rows]
        r_hi = [judge_state(r, "見える", T) for r in hi]
        r_lo = [under_sea_T(r, T) for r in lo]
        if not hi or not lo:
            return res(None, f"位置が分かる山: 高い側 {len(hi)}・低い側 {len(lo)}")
        ok = all(x is True for x in r_hi) and all(x is True for x in r_lo)
        return res(ok, "高い側 " + "・".join(f"{r['label']} {fmt(r['summit_cloud'])}" for r in hi)
                   + " / 低い側(雲の下か) " + "・".join(f"{r['label']} {'はい' if x else 'いいえ'}" for r, x in zip(lo, r_lo)))
    if t == "cloud_base":
        out = []
        for n in rule["names"]:
            r = rows.get(n)
            if r is None:
                continue
            fc = get_fc(r["lat"], r["lon"], ctx["day"], [sc["hour"]])
            out.append((n, cloud_base(fc, idx_of(fc, sc["hour"]), T)))
        got = [b for _, b in out if b is not None]
        if not out:
            return res(None, "山の予報が無い")
        ok = bool(got) and all(rule["lo"] <= b <= rule["hi"] for b in got) and len(got) == len(out)
        return res(ok, "雲の底の目安 " + "・".join(f"{n} {'—' if b is None else f'{b:.0f}m'}" for n, b in out))
    return res(None, f"決まりの種類が分からない {t}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiles", default=None)
    ap.add_argument("--parts", default=None)
    ap.add_argument("--fetch-peaks", default=None)
    ap.add_argument("--day", default=None)
    ap.add_argument("--hours", default=None)
    ap.add_argument("--with-grid", action="store_true")
    ap.add_argument("--no-stage3", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--tomorrow", default=None)
    args = ap.parse_args()
    m = f.load_map()
    os.makedirs(OUT, exist_ok=True)
    if args.tiles:
        fetch_tiles(args.tiles, m)
        return
    if args.parts:
        compute_parts(args.parts, m)
        return
    if args.fetch_peaks:
        fetch_figure_peaks(args.fetch_peaks, args.day, args.hours.split(","), use_stage3=not args.no_stage3,
                           with_grid=args.with_grid)
        return
    import stage35_report as rp
    if args.verify:
        rp.verify(m)
    if args.tomorrow:
        rp.tomorrow(m, args.tomorrow)


if __name__ == "__main__":
    main()
