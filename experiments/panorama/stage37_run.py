"""展望図の実証 段階3.7: 雲海を山並みの層の間に・影・雲の奥の稜線・名前のうすさ・空の分からない範囲(3 章)と、
時刻と「地形だけ」の切り替え(4 章)。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_run.py --verify             # 検証日の図(通信しない)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_run.py --tomorrow DAY       # 明日の図
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_run.py --shots DIR          # 図を headless のブラウザで画像に

個人の記録は C:/temp からだけ読む。出力は out/panorama/weather4/。
"""
from __future__ import annotations

import argparse
import glob
import html
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import mountain_weather_core as core  # noqa: E402
import stage15_draw as d15  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage25_summits as s25  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage36_clouds as c6  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage36_sky as sk6  # noqa: E402
import stage37_clouds as cl  # noqa: E402
import stage3_weather as w  # noqa: E402

OUT = os.path.join(c2.OUT_ROOT, "weather4")
LEDGER37 = os.path.join(c2.ROOT, "cache", "panorama", "weather", "ledger37.json")
DEFAULT_HOURS = (6, 8, 10, 12)          # 4.1 時刻の並び(設定で変えられる)
DEFAULT_HOUR = 8
TERRAIN = "terrain"
TERRAIN_SKY = 0.0                       # 「地形だけ」の空 = 雲量 0 の色


_CS36 = r6.compute_scene36      # 段階3.6 の計算(答え合わせの数え直しで r6 の名前を差し替えても、こちらは元のまま)


def state_of(hour_str):
    return "h" + hour_str[-5:-3]


# ---------------------------------------------------------------------------
# 1 つの視点・1 時刻の計算
# ---------------------------------------------------------------------------
def compute_scene37(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct=cl.START_PCT):
    sc = _CS36(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct)
    vs = sc["viewer"]["summary"]
    # 3.5 空の分からない範囲
    sc["grid36"] = sc["grid"]
    vals = {("viewer", None): None if vs is None else cl.sky_with_unknown(
        sk6.sky_value_above(vs["levels"], vs["mid"], vs["high"], viewer_m), vs["levels"], viewer_m, start_pct)}
    unknown_cells = 1 if vs is not None and cl.unknown_add(vs["levels"], viewer_m, start_pct) > 0 else 0
    by_d = {d: {} for d in cl.GRID_DISTS_KM}
    for (d, a), (fc, i) in sc["grid_fc"].items():
        ps = r.point_summary(fc, i)
        if ps is None:
            vals[(d, a)] = None
            by_d[d][a] = []
            continue
        base = sk6.sky_value_above(ps["levels"], ps["mid"], ps["high"], viewer_m)
        vals[(d, a)] = cl.sky_with_unknown(base, ps["levels"], viewer_m, start_pct)
        unknown_cells += cl.unknown_add(ps["levels"], viewer_m, start_pct) > 0
        by_d[d][a] = [(ps["levels"], ps["ground_m"])]
    sc["grid"] = sk.sky_grid(vals)
    sc["sky_unknown_cells"] = unknown_cells
    sc["sky_compare37"] = sk6.compare_grids(sc["grid36"], sc["grid"])
    # 3.1 距離ごとの雲の面(視点 = 0km。視点の点は地面で面を外さない)
    azs = sc["profile"]["azs"]
    profs = {0.0: c6.level_profile({a: [(vs["levels"] if vs else [], None)] for a in azs}, core.LEVEL_STACK_HPA)}
    for d in cl.GRID_DISTS_KM:
        profs[d] = c6.level_profile({a: by_d[d].get(a, []) for a in azs}, core.LEVEL_STACK_HPA)
    sea = []
    for bi, D in enumerate(cl.SEA_BOUNDARIES_M):
        prof = cl.interp_profile(profs, D / 1000.0)
        sea.append({"bi": bi, "D_m": D, "runs": cl.sea_runs(prof, viewer_m, start_pct)})
    sc["sea_bands"] = sea
    sc["upper_bands_all"] = cl.build_bands_filtered(sc["profile"], start_pct, None, cl.upper_segments_filter(viewer_m))
    # 3.4 名前のうすさ・山ごとの雲の「包む」範囲
    upper_cover = c6.cover_by_az(sc["upper_bands_all"], len(azs))
    for row in sc["rows"]:
        j = azs.index(sk.nearest_grid_az(row["az"]))
        d_m = row["dist_km"] * 1000.0
        hits, sea_cover = [], []
        for sb in sea:
            if sb["D_m"] >= d_m:
                continue
            col = next((c for run in sb["runs"] for c in run["cols"] if c["j"] == j), None)
            if col is None:
                continue
            sea_cover.append((-1e9, col["top"], col["thin_top"] if col["thin_top"] is not None else col["top"]))
            if row["elev_m"] is not None and c2.angle_deg(viewer_m, col["top"], sb["D_m"]) > \
                    c2.angle_deg(viewer_m, row["elev_m"], d_m):
                hits.append(col["c"])
        row["sea_hits"] = [w.r0(h) for h in hits]
        row["hide_amount"] = cl.hide_amount(row["summit_cloud"], hits)
        row["name_opacity"] = cl.name_opacity(row["hide_amount"])
        row["upper_cover"] = upper_cover[j]
        row["sea_cover"] = sea_cover
    return sc


# ---------------------------------------------------------------------------
# 図: 1 つの SVG に、地形の層(共通)と時刻ごとの天気の層
# ---------------------------------------------------------------------------
POLYLINE_RE = re.compile(r'<polyline points="([^"]*)" class="ridge R(\d+)"/>')
PEAK_G_RE = re.compile(r'<g><title>([^<]*)</title><line x1="([\d.\-]+)"(.*?)/><circle(.*?)/>(<text .*?</text>)</g>', re.S)
TEXT_RE = re.compile(r'<text x="([\d.\-]+)" y="([\d.\-]+)" text-anchor="middle" class="([^"]+)" '
                     r'style="font-size:([\d.]+)px;font-weight:(\d+)">(.*?)</text>', re.S)
HASH_RE = re.compile(r"#([0-9a-f]+)$")


def wx_group(st, default, body, extra_cls=""):
    if not body:
        return ""
    disp = "" if st == default else ' display="none"'
    return f'<g class="wx{extra_cls}" data-st="{st}"{disp}>{body}</g>'


def render37(parts, scenes, states, default, title, start_pct=cl.START_PCT, note_extra="", seed_key=""):
    """scenes: {状態: scene}(時刻の状態だけ。予報なしの時刻は入れない)。states: [(状態, ボタンの文字, 時刻 or None)]。
    返り値: (svg, ch, stats_by_state)。"""
    sky = parts["sky"]
    rows_by = {st: {x["key"]: x for x in sc["rows"]} for st, sc in scenes.items()}
    variants = {}
    peaks = []
    for p in parts["peaks"]:
        h = w.short_hash(p["row_id"])
        var = {TERRAIN: p["label"]}
        for st in scenes:
            x = rows_by[st].get(p["row_id"])
            var[st] = r6.label36(x, start_pct) if x is not None else p["label"]
        font = dw.FONT[p["tier"]]
        longest = max(var.values(), key=lambda s: d15.text_width(s, font))
        variants[h] = {"var": var, "longest": longest, "name": p["label"], "row_id": p["row_id"],
                       "marginal": p.get("marginal", False)}
        peaks.append(dict(p, label=longest, title=p["title"] + f" #{h}"))
    note = (f"雲は描き始め {start_pct:g}%(仮)。雲の高さは気圧面(1000〜600hPa の 7 面)のジオポテンシャル高度。"
            f"雲海の帯は図の層の区切りごと、視点の高さをまたぐ雲の帯は 50km 先に置いた記号。"
            f"かすみ(視程)・木・格子より細かい雲・面の間の雲の高さは入っていません。{note_extra}")
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra="、" + r.CREDIT35 + (s25.OSM_CREDIT if parts["v"].get("osm_used") else ""),
                            note=note)
    px, v_ex = s25.PX360, 1.5
    top_sky = 24 * ch["rows"] + 14 + 8
    amin, amax = ch["angle_range"]
    H, W = ch["height"], ch["width"]
    bottom = H - 44
    obs = parts["viewer"]["ele_m"] + sv.EYE_M

    def X(a):
        return 20 + a * px

    def Y(a):
        return top_sky + (amax - a) * px * v_ex

    def angle_fn(alt, d_m):
        return float(c2.angle_deg(obs, alt, d_m))
    # ---- 地形の層から、稜線の線と名前の文字を外す ----
    ridges = [(m.group(1), int(m.group(2))) for m in POLYLINE_RE.finditer(svg)]
    RIDGE_TOKEN = "<!--RIDGES-->"
    first = True

    def rid(mo):
        nonlocal first
        if first:
            first = False
            return RIDGE_TOKEN
        return ""
    svg = POLYLINE_RE.sub(rid, svg)
    names = []

    def peak_rep(mo):
        title_, x1, line_rest, circ, text = mo.groups()
        hm = HASH_RE.search(title_)
        tm = TEXT_RE.match(text)
        if not hm or not tm or hm.group(1) not in variants:
            return mo.group(0)
        v = variants[hm.group(1)]
        tx, ty, cls, fs, fw, content = tm.groups()
        fs_f = float(fs)
        wbox = d15.text_width(v["longest"], fs_f) + (fs_f * 0.6 if v["marginal"] else 0)
        x0 = float(tx) - wbox / 2.0
        name_w = d15.text_width(v["name"], fs_f)
        mark = ""
        mk = re.search(r'(<tspan class="mk".*?</tspan>)', content)
        if mk:
            mark = mk.group(1)
        names.append({"h": hm.group(1), "x0": x0, "y": ty, "cls": cls, "fs": fs, "fw": fw, "mark": mark, **v})
        lead_x = x0 + name_w / 2.0
        return f'<g><title>{title_}</title><line x1="{lead_x:.1f}"{line_rest}/><circle{circ}/></g>'
    svg = PEAK_G_RE.sub(peak_rep, svg)
    # ---- 状態ごとの層 ----
    sky_parts, ridge_parts, name_parts, banner_parts = [], [], [], []
    depth_items = {}
    stats = {}
    clip = (f'<clipPath id="cloudclip"><rect x="0" y="{top_sky:.1f}" width="{W:.1f}" height="{bottom - top_sky:.1f}"/>'
            f'</clipPath>')
    rep_m = c6.REP_DIST_KM * 1000.0
    rep_bi = r6.depth_index(rep_m)
    max_bottom = float(r6.alt_at_angle(obs, amax, rep_m))
    period = 360.0 * px
    all_states = [st for st, _, _ in states]
    for st in all_states:
        sc = scenes.get(st)
        if st == TERRAIN:
            sky_parts.append(wx_group(st, default, f'<rect x="20" y="{top_sky:.1f}" width="{period:.1f}" '
                                                   f'height="{bottom - top_sky:.1f}" fill="{sk.sky_color(TERRAIN_SKY)}"/>'))
            ridge_parts.append(wx_group(st, default, "".join(f'<polyline points="{pts}" class="ridge R{L}"/>'
                                                             for pts, L in ridges)))
            name_parts.append(wx_group(st, default, "".join(_name_text(n, n["name"], 1.0) for n in names), " wxn"))
            stats[st] = {"names_faded": 0}
            continue
        if sc is None:
            continue
        st_stats = {"sea_bands": 0, "sea_cols": 0, "upper_bands": 0, "clumps": 0, "thin_clumps": 0, "ridge_hidden_pts": 0,
                    "ridge_pts": 0}
        # 空
        runs, n_none = _sky_runs(sc, sky, X, Y, top_sky, bottom, px)
        body = sky_paths(runs, X, px)
        st_stats["sky_rects"] = len(runs)
        st_stats["sky_cells_no_forecast"] = n_none
        # 空の段の説明(段階3.6 と同じ)
        azs = np.asarray(sky["az"], dtype=float)
        top = np.asarray(sky["ang"])[:, -1]
        j0 = int(np.argmin(np.abs(azs - 0.5)))
        ys0 = min(max(Y(top[j0]) if np.isfinite(top[j0]) else bottom, top_sky + 8), bottom)
        rh0 = (ys0 - top_sky) / 4.0
        if rh0 >= 9:
            for k, nm in enumerate(r6.TIER_NAMES):
                body += (f'<text x="23" y="{top_sky + rh0 * (k + 0.5) + 3.5:.1f}" class="tier" '
                         f'style="font-size:9.5px;fill:#3d5266">{nm}</text>')
        sky_parts.append(wx_group(st, default, body))
        alpha_by_layer = []          # (挿入する層の番号, 不透明度の関数)
        # 雲海の帯(区切りごと)
        for sb in sc["sea_bands"]:
            D = sb["D_m"]
            for k, run in enumerate(sb["runs"]):
                sc_ = cl.sea_scale(D / 1000.0)
                pats = _sea_pats(seed_key, sb["bi"], period, sc_)
                geom = cl.sea_band_geometry(run, lambda alt, D=D: Y(angle_fn(alt, D)), X, px, bottom, pats, scale=sc_)
                wrap = _wrap(geom, period)
                tt = html.escape(f"雲海 {D / 1000:g}km の区切り 方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                                 f"上面 約{min(c['top'] for c in run['cols']):.0f}〜{max(c['top'] for c in run['cols']):.0f}m "
                                 f"雲量 最大 {w.r0(max(c['c'] for c in run['cols']))}%")
                depth_items.setdefault((sb["bi"], st), []).append(
                    cl.band_svg37(geom, f"{st}s{sb['bi']}_{k}", wrap, tt, "cloudclip"))
                alpha_by_layer.append((sb["bi"], cl.band_alpha_fn(geom, wrap)))
                st_stats["sea_bands"] += 1
                st_stats["sea_cols"] += len(run["cols"])
        # 視点の高さをまたぐ雲の帯(段階3.6 のまま 50km 先に置く)
        ubands = cl.build_bands_filtered(sc["profile"], start_pct, max_bottom, cl.upper_segments_filter(obs))
        for k, b in enumerate(ubands):
            pats = _upper_pats(seed_key, b["hpas"][0], period)
            geom = cl.upper_band_geometry(b, lambda alt: Y(angle_fn(alt, rep_m)), X, px, pats)
            wrap = _wrap(geom, period)
            tt = html.escape(f"雲の帯 {'・'.join(str(h) for h in b['hpas'])}hPa 方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                             f"雲量 最大 {w.r0(max(c['c'] for c in b['cols']))}%")
            depth_items.setdefault((rep_bi, st), []).append(cl.band_svg37(geom, f"{st}u{k}", wrap, tt, "cloudclip"))
            alpha_by_layer.append((rep_bi, cl.band_alpha_fn(geom, wrap)))
            st_stats["upper_bands"] += 1
        # 山ごとのかたまり(段階3.6 の決まり。包む範囲に雲海の帯を足した)
        fig_mts = {mm["key"]: mm for mm in r.figure_mountains(parts)}
        n_c = 0
        for x in sc["rows"]:
            if not x.get("levels") or x.get("elev_m") is None:
                continue
            lv = [(alt, c, hpa) for alt, c, hpa, _ in x["levels"]]
            fm = fig_mts.get(x["key"])
            d_m = x["dist_km"] * 1000.0
            behind_band = rep_bi >= 0 and d_m > dw.DEFAULT_BANDS[rep_bi]
            cover = (list(x["upper_cover"]) if behind_band else []) + list(x["sea_cover"])
            groups = c6.clump_levels(lv, x["elev_m"], start_pct, cover or None, core.LEVEL_STACK_HPA)
            xx = X(fm["fig_az"] if fm else x["az"])
            if not groups:
                th = c6.thin_at_summit(lv, x["elev_m"], start_pct, core.LEVEL_STACK_HPA)
                if th is not None and not behind_band and not c6.covered(cover, x["elev_m"]):
                    wpx = c6.width_deg(th["c"], x["dist_km"]) * px
                    yc = Y(angle_fn(x["elev_m"], d_m))
                    tt = html.escape(f"{x['label']} の山頂: うすい雲(雲があるか、予報の高さの刻みでは分からない範囲)")
                    depth_items.setdefault((r6.depth_index(d_m), st), []).append(
                        cl.clump_svg37(xx, yc, th["c"], wpx, wpx * c6.CLUMP_MAX_ASPECT, c6.seed_of("thin", seed_key, x["key"]),
                                       tt, f"{st}t{n_c}", thin=True))
                    n_c += 1
                    st_stats["thin_clumps"] += 1
                continue
            wpx = c6.width_deg(groups[0]["c"], x["dist_km"]) * px
            ab, hpx, gp = c6.clump_box(groups, angle_fn, d_m, wpx, px * v_ex)
            if ab > amax or Y(ab) - hpx > bottom:
                continue
            a_sum = angle_fn(x["elev_m"], d_m)
            yc = Y(a_sum) if gp["bottom"] < x["elev_m"] else Y(ab) - hpx / 2.0
            tt = html.escape(f"{x['label']} にかかる雲 {'・'.join(str(h) for h in gp['hpas'])}hPa "
                             f"約{gp['bottom']:.0f}〜{gp['top']:.0f}m 雲量 {w.r0(gp['c'])}%")
            depth_items.setdefault((r6.depth_index(d_m), st), []).append(
                cl.clump_svg37(xx, yc, gp["c"], wpx, hpx, c6.seed_of("clump", seed_key, x["key"]), tt, f"{st}c{n_c}"))
            n_c += 1
            st_stats["clumps"] += 1
        # 稜線の線(手前の帯が 0.5 以上で重なる区間は描かない)
        rl = []
        for pts, L in ridges:
            P = [tuple(map(float, q.split(","))) for q in pts.split()]
            fns = [fn for bi, fn in alpha_by_layer if bi < L]
            vis = cl.visible_ridge_runs(P, fns)
            st_stats["ridge_pts"] += len(P)
            st_stats["ridge_hidden_pts"] += len(P) - sum(len(v) for v in vis)
            rl += [f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in v)}" class="ridge R{L}"/>' for v in vis]
        ridge_parts.append(wx_group(st, default, "".join(rl)))
        # 名前(位置は固定。文字・うすさだけ時刻で変わる)
        rb = rows_by[st]
        txt, n_f = [], 0
        for n in names:
            row = rb.get(n["row_id"])
            op = 1.0 if row is None else row["name_opacity"]
            n_f += op < 1.0
            txt.append(_name_text(n, n["var"][st], op))
        name_parts.append(wx_group(st, default, "".join(txt), " wxn"))
        st_stats["names_faded"] = n_f
        st_stats["names_faded_below_0_8"] = sum(1 for n in names if rb.get(n["row_id"]) and rb[n["row_id"]]["name_opacity"] < 0.8)
        banner_parts.append(wx_group(st, default, r6.banner36(sc.get("viewer_state"))))
        stats[st] = st_stats
    # ---- 組み立て ----
    svg = svg.replace("</defs>", clip + "</defs>" + "".join(sky_parts), 1)
    items = []
    for (bi, st), lst in depth_items.items():
        items.append((bi, all_states.index(st), wx_group(st, default, "".join(lst))))
    items.sort(key=lambda t: t[1])
    svg = r6.insert_by_depth(svg, [(bi, s) for bi, _, s in items])
    svg = svg.replace(RIDGE_TOKEN, "".join(ridge_parts), 1) if RIDGE_TOKEN in svg else svg
    ci = svg.rfind('<text x="12" y="')
    svg = svg[:ci] + "".join(name_parts) + svg[ci:]
    svg = svg.replace("</svg>", "".join(banner_parts) + "</svg>", 1)
    stats["_question_marks"] = len(re.findall(r"<text[^>]*>[^<]*[?？]", svg))
    stats["_names"] = len(names)
    return svg, ch, stats


def _name_text(n, label, op):
    op_s = "" if op >= 0.999 else f"opacity:{op:.3f};"
    return (f'<text x="{n["x0"]:.1f}" y="{n["y"]}" text-anchor="start" class="{n["cls"]}" '
            f'style="{op_s}font-size:{n["fs"]}px;font-weight:{n["fw"]}">{html.escape(label)}{n["mark"]}</text>')


def sky_paths(runs, X, px):
    """空の区画を、色ごとに 1 つの path にまとめる(区画の形・色・重なりの幅は段階3.6 の長方形と同じ)。"""
    by = {}
    for a, y0, y1, col in runs:
        by.setdefault(col, []).append(f"M{X(a):.1f} {y0:.1f}h{px + 0.6:.1f}v{y1 - y0:.1f}h-{px + 0.6:.1f}z")
    return "".join(f'<path class="skyc" d="{"".join(v)}" fill="{k}"/>' for k, v in by.items())


def _sky_runs(scene, sky, X, Y, top_sky, bottom, px):
    azs = np.asarray(sky["az"], dtype=float)
    top = np.asarray(sky["ang"])[:, -1]
    out, n_none, n_sub = [], 0, 8
    for a in range(0, 360):
        j = int(np.argmin(np.abs(azs - (a + 0.5))))
        ys = Y(top[j]) if np.isfinite(top[j]) else bottom
        ys = min(max(ys, top_sky + 8), bottom)
        rh = (ys - top_sky) / 4.0
        run = None
        for s in range(4 * n_sub):
            y0 = top_sky + s * rh / n_sub
            rf = (s + 0.5) / n_sub - 0.5
            v = sk.sky_value_at(scene["grid"], a + 0.5, rf)
            col = r.NO_FORECAST_COLOR if v is None else sk.sky_color(v)
            n_none += v is None
            y1 = y0 + rh / n_sub + 0.6 if s < 4 * n_sub - 1 else bottom
            if run is not None and run[3] == col:
                run[2] = y1
            else:
                if run is not None:
                    out.append(tuple(run))
                run = [a, y0, y1, col]
        out.append(tuple(run))
    return out, n_none


def _sea_pats(seed_key, bi, period, scale=1.0):
    k = cl.ARC_W_SCALE * scale
    return {"up": cl.ArcPattern(c6.seed_of("sea-up", seed_key, bi), cl.UP_ARC_PX, cl.UP_ARC_H, period, scale=k),
            # 雲海のうすい雲は、弧を下げない(高さの幅が大きく、下げた所が櫛のような長方形に見えたため)
            "thin": cl.ArcPattern(c6.seed_of("sea-thin", seed_key, bi), cl.THIN_ARC_PX, cl.UP_ARC_H, period, scale=k),
            "shadow": cl.ArcPattern(c6.seed_of("sea-sh", seed_key, bi), cl.UP_ARC_PX, cl.UP_ARC_H, period, scale=k)}


def _upper_pats(seed_key, hpa, period):
    return {"up": cl.ArcPattern(c6.seed_of("up-up", seed_key, hpa), cl.UP_ARC_PX, cl.UP_ARC_H, period),
            "lo": cl.ArcPattern(c6.seed_of("up-lo", seed_key, hpa), cl.LO_ARC_PX, cl.LO_ARC_H, period),
            "thin": cl.ArcPattern(c6.seed_of("up-thin", seed_key, hpa), cl.THIN_ARC_PX, cl.UP_ARC_H, period, dip_ratio=0.45),
            "shadow": cl.ArcPattern(c6.seed_of("up-sh", seed_key, hpa), cl.UP_ARC_PX, cl.UP_ARC_H, period)}


def _wrap(geom, period):
    out = []
    if geom["a0"] < 0:
        out.append(period)
    if geom["a1"] > 360.0:
        out.append(-period)
    return out


# ---------------------------------------------------------------------------
# ページ(ボタンと短いスクリプト。外の読み込みなし)
# ---------------------------------------------------------------------------
SCRIPT = ("<script>(function(){var bar=document.querySelector('.stbar');if(!bar)return;"
          "function show(s){var b=bar.querySelector('button[data-st=\"'+s+'\"]');if(!b||b.disabled)return false;"
          "bar.querySelectorAll('button[data-st]').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});"
          "document.querySelectorAll('.wx[data-st],.wxt[data-st]').forEach(function(e){"
          "e.style.display=(e.getAttribute('data-st')===s)?'inline':'none'});return true}"
          "bar.addEventListener('click',function(ev){var b=ev.target.closest('button[data-st]');if(b)show(b.getAttribute('data-st'))});"
          "var m=location.hash.match(/st=([a-z0-9]+)/);if(m)show(m[1]);})();</script>")
BAR_CSS = (".stbar{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}"
           ".stbar button{min-height:44px;min-width:64px;padding:4px 12px;border:1px solid var(--line);border-radius:8px;"
           "background:var(--card);color:var(--fg);font-size:15px;cursor:pointer;line-height:1.2}"
           ".stbar button small{display:block;font-size:11px;color:var(--mut)}"
           ".stbar button[aria-pressed=true]{background:var(--sub);border-color:var(--sub);color:#fff}"
           ".stbar button[aria-pressed=true] small{color:#fff}"
           ".stbar button:disabled{opacity:.45;cursor:not-allowed}")


def button_bar(states, default, notes):
    """notes: {状態: 添える小さな文字}。予報の無い時刻は notes に「予報なし」があり、押せない。"""
    out = []
    for st, label, _ in states:
        note = notes.get(st, "")
        dis = " disabled" if note == "予報なし" else ""
        sm = f"<small>{html.escape(note)}</small>" if note else ""
        out.append(f'<button type="button" data-st="{st}" aria-pressed="{"true" if st == default else "false"}"{dis}>'
                   f'{html.escape(label)}{sm}</button>')
    return f'<div class="stbar" role="group" aria-label="表示の切り替え">{"".join(out)}</div>'


def write_page37(path, title_base, states, default, title_suffix, intro, svg, footer, notes):
    """title_suffix: {状態: 題の後ろに付ける文字(時刻など)}。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = [button_bar(states, default, notes), f'<div class="scroll">{svg}</div>']
    s = d25.page(title_base, intro, body, len(dw.DEFAULT_BANDS), footer)
    s = s.replace("</style>", BAR_CSS + "</style>", 1)
    spans = "".join(f'<span class="wxt" data-st="{st}"{"" if st == default else " style=" + chr(34) + "display:none" + chr(34)}>'
                    f'{html.escape(title_suffix.get(st, ""))}</span>' for st, _, _ in states)
    s = s.replace(f"<h1>{html.escape(title_base)}</h1>", f"<h1>{html.escape(title_base)}{spans}</h1>", 1)
    s = s.replace("</body>", SCRIPT + "</body>", 1)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(s)
    return os.path.getsize(path)


def legend37(start_pct):
    stops = "".join(f'<span style="display:inline-block;width:28px;height:12px;background:{sk.sky_color(v)}"></span>'
                    for v in (0, 25, 50, 75, 100))

    def swatch(alpha, shadow=False):
        inner = (f'<span style="display:block;width:34px;height:8px;background:rgba(255,255,255,{alpha:.2f})"></span>'
                 f'<span style="display:block;width:34px;height:4px;background:{cl.SHADOW_FILL};opacity:{alpha:.2f}"></span>'
                 if shadow else f'<span style="display:block;width:34px;height:12px;background:rgba(255,255,255,{alpha:.2f})"></span>')
        return f'<span style="display:inline-block;width:34px;height:12px;background:{sk.sky_color(20)}">{inner}</span>'
    sw = "".join(f"{swatch(c6.opacity(c), True)} {c}% " for c in (10, 40, 70, 100))
    return (f"<p>ボタン: 「地形だけ」は天気を重ねない図(空は雲量 0 の色)。時刻のボタンは、その時刻の予報の雲・空・名前の雲量。"
            f"山並み・名前の位置・引き出し線・方位の目盛りは、どのボタンでも同じ。</p>"
            f"<p>空の背景: 方位 10° ごと × 縦 4 段(上から 真上・20km 先・50km 先・100km 先)の点の、視点より上にある雲すべての最大"
            f"(視点のすぐ下の面に雲があり、すぐ上の面に雲が無い点は、下の面の雲量 × {cl.SKY_UNKNOWN_RATIO:g}(仮)を足す)"
            f"{stops} 0%(青)〜100%(白)。境目は補間。"
            f'<span style="display:inline-block;width:28px;height:12px;background:{r.NO_FORECAST_COLOR}"></span> その点の予報なし。</p>'
            f"<p>雲海の帯: 視点より低い雲(気圧面の雲量 {start_pct:g}%(仮)以上)を、山並みの層の区切り(3・10・20・35・60・100・150km)"
            f"ごとに 1 本。上の縁はその区切りの距離で雲の上面を見た高さで、雲の上面より高い山は帯の上に頭を出す。"
            f"雲の帯: 視点の高さをまたぐ雲は、段階3.6 のまま 50km 先に置いた記号。濃さと厚みは雲量に比例、下のほうはうすい影の色 {sw}。</p>"
            f"<p>{swatch(c6.THIN_RATIO * c6.opacity(70))} うすい雲: 雲があるか、予報の高さの刻みでは分からない範囲。</p>"
            f"<p>山にかかる雲: 名前の出る山の位置の予報で、山頂 − {c6.CLUMP_BELOW_SUMMIT_M:g}m(仮)より上の面に雲があり、"
            f"帯が包んでいないとき。名前の「雲 NN%」は山頂の高さの雲量({start_pct:g}% 以上のとき)。名前の濃さは、"
            f"山頂を隠す雲の量(手前の雲海の帯と、山頂の高さの雲量の大きいほう)に比例してうすくなる"
            f"(不透明度 = 1 − {cl.NAME_FADE_SPAN:g} × 雲量/100、仮)。雲の帯の奥の稜線の線は、帯が濃い所では描かない。"
            f"途中の雲は表と facts.md にだけ。</p>")


# ---------------------------------------------------------------------------
# 日の出(本体のキャッシュにある予報の値 daily.sunrise を読むだけ。書かない・取らない)
# ---------------------------------------------------------------------------
SUN_RE = re.compile(r"ecmwf_ifs025_(-?\d+\.\d+)_(-?\d+\.\d+)_\d+d\.json$")


def sunrise_from_main_cache(lat, lon, day, max_km=40.0):
    """本体の cache/ の ECMWF の応答(daily.sunrise を含む)のうち、いちばん近い地点のその日の日の出。無ければ None。"""
    import geometry as g
    best = None
    for p in glob.glob(os.path.join(c2.ROOT, "cache", "ecmwf_ifs025_*_*d.json")):
        m = SUN_RE.search(os.path.basename(p))
        if not m:
            continue
        la, lo = float(m.group(1)), float(m.group(2))
        dkm = g.vincenty_inverse(lat, lon, la, lo)[0] / 1000.0
        if dkm > max_km or (best and dkm >= best[0]):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh).get("daily") or {}
        except (OSError, ValueError):
            continue
        times, sr = d.get("time") or [], d.get("sunrise") or []
        if day in times and times.index(day) < len(sr) and sr[times.index(day)]:
            best = (dkm, sr[times.index(day)])
    return None if best is None else best[1]


def state_notes(states, scenes, sunrise):
    notes = {}
    for st, _, hour in states:
        if hour is None:
            continue
        if scenes.get(st) is None:
            notes[st] = "予報なし"
        elif sunrise and hour < sunrise:
            notes[st] = "日の出前"
    return notes


# ---------------------------------------------------------------------------
# 図を画像に(本物のページの、ボタンとスクリプトをそのまま使う写し。#st=… で状態を選ぶ)
# ---------------------------------------------------------------------------
def preview_page(page_path, out_path, n_crops=6, crop_deg=60.0):
    with open(page_path, encoding="utf-8") as fh:
        s = fh.read()
    st = re.search(r"<style>(.*?)</style>", s, re.S)
    bar = re.search(r'<div class="stbar".*?</div>', s, re.S)
    sv_ = re.search(r"<svg .*?</svg>", s, re.S)
    scr = re.search(r"<script>.*?</script>", s, re.S)
    hh = float(re.search(r'height="([\d.]+)"', sv_.group(0)).group(1))
    px = s25.PX360
    cw = int(crop_deg * px + 40)
    divs = "".join(f'<div style="width:{cw}px;height:{hh:.0f}px;overflow:hidden;position:relative;'
                   f'border-bottom:2px solid #000"><div style="position:absolute;left:{-k * crop_deg * px:.0f}px;top:0">'
                   f'{sv_.group(0)}</div></div>' for k in range(n_crops))
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html><head><meta charset="utf-8"><style>{st.group(1)}body{{margin:0;background:#fff}}'
                 f'</style></head><body>{bar.group(0)}{divs}{scr.group(0)}</body></html>')
    return cw, int(n_crops * (hh + 2) + 60)


def shoot_states(page_path, shots_dir, states_avail):
    os.makedirs(shots_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(page_path))[0]
    pv = os.path.join(shots_dir, base + "_preview.html")
    wpx, hpx = preview_page(page_path, pv)
    res = {}
    for st in states_avail:
        png = os.path.join(shots_dir, f"{base}_{st}.png")
        if os.path.exists(png):
            os.remove(png)
        res[st] = _shoot_url(pv, f"#st={st}", png, wpx, hpx)
    return res


def _shoot_url(html_path, frag, png_path, w_px, h_px):
    import subprocess
    exe = r6.browser()
    if exe is None:
        return "ブラウザが見つからない"
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/") + frag
    try:
        p = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                            "--hide-scrollbars", f"--window-size={w_px},{h_px}", "--virtual-time-budget=3000",
                            f"--screenshot={os.path.abspath(png_path)}", url], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "60 秒で打ち切った"
    return "ok" if os.path.exists(png_path) else f"画像ができない(終了コード {p.returncode})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--tomorrow", default=None)
    ap.add_argument("--keys", default=None)
    ap.add_argument("--hours", default=None, help="時刻の並び(, で。既定 6,8,10,12)")
    ap.add_argument("--shots", default=None)
    args = ap.parse_args()
    hours = tuple(int(x) for x in args.hours.split(",")) if args.hours else DEFAULT_HOURS
    m = f.load_map()
    os.makedirs(OUT, exist_ok=True)
    import stage37_report as rp
    if args.verify:
        rp.verify37(m, hours)
    if args.tomorrow:
        rp.tomorrow37(m, args.tomorrow, hours, args.keys.split(",") if args.keys else None)
    if args.shots:
        rp.shots37(args.shots)


if __name__ == "__main__":
    main()
