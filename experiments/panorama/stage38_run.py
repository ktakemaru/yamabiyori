"""展望図の実証 段階3.8: 雲の境目をなくす(第1部)・スマートフォンでの見え方(第2部)・共通の格子で 76 座(第3部)。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_run.py --saved DAY          # 第1部: 段階3.7 と同じ保存済みの予報で 6 視点
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_run.py --edges DIR          # 3.3 縦の境目を数える(画像)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_run.py --phone DIR          # 5 章 幅 390 の画像

第3部は stage38_grid.py。出力は out/panorama/weather5/(commit しない)。個人の記録は C:/temp からだけ読む。
"""
from __future__ import annotations

import argparse
import html
import json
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
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage36_clouds as c6  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage37_clouds as c7  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage38_clouds as cl  # noqa: E402
import stage3_weather as w  # noqa: E402

OUT = os.path.join(c2.OUT_ROOT, "weather5")
TERRAIN = r7.TERRAIN
DEFAULT_HOURS = r7.DEFAULT_HOURS
DEFAULT_HOUR = r7.DEFAULT_HOUR
PHONE_W_PX = 390                 # 5 章: 開いたときの方角を数える画面の幅
PHONE_GUTTER_PX = 32             # 画面の左右の余白(main の 16px × 2)と図の枠
DIR_BUTTONS = (("北", 360.0), ("東", 90.0), ("南", 180.0), ("西", 270.0))


# ---------------------------------------------------------------------------
# 1 つの視点・1 時刻の計算(段階3.7 に、帯の外の隣の方位の雲量を足す)
# ---------------------------------------------------------------------------
_CS37 = r7.compute_scene37      # 元の計算(数え直しで r7.compute_scene37 を差し替えても、こちらは元のまま)


def compute_scene38(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct=cl.START_PCT):
    sc = _CS37(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct)
    vs = sc["viewer"]["summary"]
    azs = sc["profile"]["azs"]
    by_d = {d: {} for d in c7.GRID_DISTS_KM}
    for (d, a), (fc, i) in sc["grid_fc"].items():
        ps = r.point_summary(fc, i)
        by_d[d][a] = [] if ps is None else [(ps["levels"], ps["ground_m"])]
    profs = {0.0: c6.level_profile({a: [(vs["levels"] if vs else [], None)] for a in azs}, core.LEVEL_STACK_HPA)}
    for d in c7.GRID_DISTS_KM:
        profs[d] = c6.level_profile({a: by_d[d].get(a, []) for a in azs}, core.LEVEL_STACK_HPA)
    for sb in sc["sea_bands"]:
        prof = c7.interp_profile(profs, sb["D_m"] / 1000.0)
        cl.attach_neighbors_sea(sb["runs"], prof, viewer_m)
    return sc


# ---------------------------------------------------------------------------
# 図
# ---------------------------------------------------------------------------
def render38(parts, scenes, states, default, title, start_pct=cl.START_PCT, note_extra="", seed_key=""):
    """段階3.7 の render37 と同じ組み立て。違うのは: 帯の端(3.1)・近い区切りのうすい雲(3.2)・縦の範囲(4 章)・
    視点の状態の 1 行を図の外(HTML)に出す(5 章)。返り値: (svg, ch, stats, banners {状態: 文字})。"""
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
    # 4 章: 縦の範囲は 3km より遠い地形と山の点で決める(3km 以内の山の点は上端に置く)
    peaks, top_deg, clamped = cl.clamp_near_peaks(peaks, float(np.nanmax(sky["far_top"])))
    note = (f"雲は描き始め {start_pct:g}%(仮)。雲の高さは気圧面(1000〜600hPa の 7 面)のジオポテンシャル高度。"
            f"雲海の帯は図の層の区切りごと({cl.NEAR_THIN_KM:g}km 以下の区切りはうすい雲)、視点の高さをまたぐ雲の帯は 50km 先に置いた記号。"
            f"かすみ(視程)・木・格子より細かい雲・面の間の雲の高さは入っていません。{note_extra}")
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra="、" + r.CREDIT35 + (s25.OSM_CREDIT if parts["v"].get("osm_used") else ""),
                            note=note)
    svg = svg.replace(f">{d25.CLIP_MARK}</text>", f">{cl.NEAR_CLIP_TEXT}</text>")
    ch["near_peaks_clamped"] = clamped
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
    ridges = [(m.group(1), int(m.group(2))) for m in r7.POLYLINE_RE.finditer(svg)]
    RIDGE_TOKEN = "<!--RIDGES-->"
    first = [True]

    def rid(mo):
        if first[0]:
            first[0] = False
            return RIDGE_TOKEN
        return ""
    svg = r7.POLYLINE_RE.sub(rid, svg)
    names = []

    def peak_rep(mo):
        title_, x1, line_rest, circ, text = mo.groups()
        hm = r7.HASH_RE.search(title_)
        tm = r7.TEXT_RE.match(text)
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
    svg = r7.PEAK_G_RE.sub(peak_rep, svg)
    sky_parts, ridge_parts, name_parts = [], [], []
    banners = {}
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
            sky_parts.append(r7.wx_group(st, default, f'<rect x="20" y="{top_sky:.1f}" width="{period:.1f}" '
                                                      f'height="{bottom - top_sky:.1f}" fill="{sk.sky_color(r7.TERRAIN_SKY)}"/>'))
            ridge_parts.append(r7.wx_group(st, default, "".join(f'<polyline points="{pts}" class="ridge R{L}"/>'
                                                                for pts, L in ridges)))
            name_parts.append(r7.wx_group(st, default, "".join(r7._name_text(n, n["name"], 1.0) for n in names), " wxn"))
            stats[st] = {"names_faded": 0}
            continue
        if sc is None:
            continue
        st_stats = {"sea_bands": 0, "sea_bands_thin": 0, "sea_cols": 0, "upper_bands": 0, "clumps": 0, "thin_clumps": 0,
                    "ridge_hidden_pts": 0, "ridge_pts": 0}
        runs, n_none = r7._sky_runs(sc, sky, X, Y, top_sky, bottom, px)
        body = r7.sky_paths(runs, X, px)
        st_stats["sky_cells_no_forecast"] = n_none
        azs = np.asarray(sky["az"], dtype=float)
        top = np.asarray(sky["ang"])[:, -1]
        j0 = int(np.argmin(np.abs(azs - 0.5)))
        ys0 = min(max(Y(top[j0]) if np.isfinite(top[j0]) else bottom, top_sky + 8), bottom)
        rh0 = (ys0 - top_sky) / 4.0
        if rh0 >= 9:
            for k, nm in enumerate(r6.TIER_NAMES):
                body += (f'<text x="23" y="{top_sky + rh0 * (k + 0.5) + 3.5:.1f}" class="tier" '
                         f'style="font-size:9.5px;fill:#3d5266">{nm}</text>')
        sky_parts.append(r7.wx_group(st, default, body))
        alpha_by_layer = []
        for sb in sc["sea_bands"]:
            D = sb["D_m"]
            near_thin = D / 1000.0 <= cl.NEAR_THIN_KM
            for k, run in enumerate(sb["runs"]):
                sc_ = c7.sea_scale(D / 1000.0)
                pats = r7._sea_pats(seed_key, sb["bi"], period, sc_)
                geom = cl.sea_band_geometry38(run, lambda alt, D=D: Y(angle_fn(alt, D)), X, px, bottom, pats, scale=sc_,
                                              near_thin=near_thin)
                wrap = r7._wrap(geom, period)
                tt = html.escape(f"雲海 {D / 1000:g}km の区切り{'(うすい雲で表示)' if near_thin else ''} "
                                 f"方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                                 f"上面 約{min(c['top'] for c in run['cols']):.0f}〜{max(c['top'] for c in run['cols']):.0f}m "
                                 f"雲量 最大 {w.r0(max(c['c'] for c in run['cols']))}%")
                svg_b = c7.band_svg37(geom, f"{st}s{sb['bi']}_{k}", wrap, tt, "cloudclip")
                if near_thin:
                    svg_b = svg_b.replace('class="cloud-band cloud-sea"', 'class="cloud-band cloud-sea cloud-sea-thin"', 1)
                    st_stats["sea_bands_thin"] += 1
                depth_items.setdefault((sb["bi"], st), []).append(svg_b)
                alpha_by_layer.append((sb["bi"], c7.band_alpha_fn(geom, wrap)))
                st_stats["sea_bands"] += 1
                st_stats["sea_cols"] += len(run["cols"])
        ubands = c7.build_bands_filtered(sc["profile"], start_pct, max_bottom, c7.upper_segments_filter(obs))
        cl.attach_neighbors_band(ubands, sc["profile"])
        for k, b in enumerate(ubands):
            pats = r7._upper_pats(seed_key, b["hpas"][0], period)
            geom = cl.upper_band_geometry38(b, lambda alt: Y(angle_fn(alt, rep_m)), X, px, pats)
            wrap = r7._wrap(geom, period)
            tt = html.escape(f"雲の帯 {'・'.join(str(h) for h in b['hpas'])}hPa 方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                             f"雲量 最大 {w.r0(max(c['c'] for c in b['cols']))}%")
            depth_items.setdefault((rep_bi, st), []).append(c7.band_svg37(geom, f"{st}u{k}", wrap, tt, "cloudclip"))
            alpha_by_layer.append((rep_bi, c7.band_alpha_fn(geom, wrap)))
            st_stats["upper_bands"] += 1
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
                        c7.clump_svg37(xx, yc, th["c"], wpx, wpx * c6.CLUMP_MAX_ASPECT, c6.seed_of("thin", seed_key, x["key"]),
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
                c7.clump_svg37(xx, yc, gp["c"], wpx, hpx, c6.seed_of("clump", seed_key, x["key"]), tt, f"{st}c{n_c}"))
            n_c += 1
            st_stats["clumps"] += 1
        rl = []
        for pts, L in ridges:
            P = [tuple(map(float, q.split(","))) for q in pts.split()]
            fns = [fn for bi, fn in alpha_by_layer if bi < L]
            vis = c7.visible_ridge_runs(P, fns)
            st_stats["ridge_pts"] += len(P)
            st_stats["ridge_hidden_pts"] += len(P) - sum(len(v) for v in vis)
            rl += [f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in v)}" class="ridge R{L}"/>' for v in vis]
        ridge_parts.append(r7.wx_group(st, default, "".join(rl)))
        rb = rows_by[st]
        txt, n_f = [], 0
        for n in names:
            row = rb.get(n["row_id"])
            op = 1.0 if row is None else row["name_opacity"]
            n_f += op < 1.0
            txt.append(r7._name_text(n, n["var"][st], op))
        name_parts.append(r7.wx_group(st, default, "".join(txt), " wxn"))
        st_stats["names_faded"] = n_f
        banners[st] = (sc.get("viewer_state") or {}).get("text") or ""
        stats[st] = st_stats
    svg = svg.replace("</defs>", clip + "</defs>" + "".join(sky_parts), 1)
    items = []
    for (bi, st), lst in depth_items.items():
        items.append((bi, all_states.index(st), r7.wx_group(st, default, "".join(lst))))
    items.sort(key=lambda t: t[1])
    svg = r6.insert_by_depth(svg, [(bi, s) for bi, _, s in items])
    svg = svg.replace(RIDGE_TOKEN, "".join(ridge_parts), 1) if RIDGE_TOKEN in svg else svg
    ci = svg.rfind('<text x="12" y="')
    svg = svg[:ci] + "".join(name_parts) + svg[ci:]
    stats["_question_marks"] = len(re.findall(r"<text[^>]*>[^<]*[?？]", svg))
    stats["_names"] = len(names)
    return svg, ch, stats, banners


# ---------------------------------------------------------------------------
# 5 章 開いたときの方角
# ---------------------------------------------------------------------------
def open_direction(peaks, window_deg, step=1.0, fuji="富士山"):
    """画面の幅(window_deg)の範囲に入る百名山(tier 大)がいちばん多くなる、範囲の真ん中の方位。全周でつなぐ。
    同じ数なら、富士山が入るほう。それも同じなら、方位の小さいほう。返り値: (方位 0〜360, 数, 富士山が入るか)。"""
    hy = [(p["az"] % 360.0, p["label"]) for p in peaks if p.get("tier") == "大"]
    best = None
    k = 0.0
    while k < 360.0 - 1e-9:
        n = 0
        has_f = False
        for a, lab in hy:
            d = ((a - k) + 180.0) % 360.0 - 180.0
            if abs(d) <= window_deg / 2.0:
                n += 1
                has_f = has_f or lab == fuji
        key = (n, has_f)
        if best is None or key > best[0]:
            best = (key, k)
        k += step
    (n, has_f), az = best
    return az, n, has_f


def dir_name(az):
    names = ("北", "北東", "東", "南東", "南", "南西", "西", "北西")
    return names[int(((az % 360.0) + 22.5) // 45.0) % 8]


def phone_window_deg(width_px=PHONE_W_PX, gutter=PHONE_GUTTER_PX, px_per_deg=s25.PX360):
    return (width_px - gutter) / px_per_deg


# ---------------------------------------------------------------------------
# 5 章 ページ: ボタンの列・方角のボタン・視点の状態の 1 行は、図を横に送っても残る(図だけが横に動く)
# ---------------------------------------------------------------------------
SCRIPT38 = (
    "<script>(function(){var bar=document.querySelector('.stbar');var fig=document.getElementById('fig');"
    "if(!bar||!fig)return;var x0=+fig.getAttribute('data-x0'),px=+fig.getAttribute('data-px');"
    "function show(s){var b=bar.querySelector('button[data-st=\"'+s+'\"]');if(!b||b.disabled)return false;"
    "bar.querySelectorAll('button[data-st]').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});"
    "document.querySelectorAll('.wx[data-st],.wxt[data-st]').forEach(function(e){"
    "e.style.display=(e.getAttribute('data-st')===s)?(e instanceof SVGElement?'inline':''):'none'});return true}"
    "function go(az){fig.scrollLeft=Math.max(0,x0+az*px-fig.clientWidth/2)}"
    "bar.addEventListener('click',function(ev){var b=ev.target.closest('button[data-st]');if(b)show(b.getAttribute('data-st'))});"
    "var db=document.querySelector('.dirbar');if(db)db.addEventListener('click',function(ev){"
    "var b=ev.target.closest('button[data-az]');if(b)go(+b.getAttribute('data-az'))});"
    "var h=location.hash,m=h.match(/st=([a-z0-9]+)/);if(m)show(m[1]);"
    "var a=h.match(/az=([0-9.]+)/);go(a?+a[1]:+fig.getAttribute('data-open-az'));})();</script>")
CSS38 = (".sticky{position:sticky;top:0;z-index:5;background:var(--bg);padding:4px 0 2px;border-bottom:1px solid var(--line)}"
         ".dirbar{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 4px}"
         ".dirbar button{min-height:40px;min-width:52px;padding:4px 10px;border:1px solid var(--line);border-radius:8px;"
         "background:var(--card);color:var(--fg);font-size:15px;cursor:pointer}"
         ".dirbar .lab{font-size:12px;color:var(--mut);align-self:center;margin-right:2px}"
         ".vstate{margin:2px 0;font-size:13px;color:var(--fg);overflow-wrap:anywhere}"
         ".opendir{font-size:12px;color:var(--mut);margin:0 0 4px}"
         "main{overflow-wrap:anywhere}"
         "details.howto{margin:8px 0}details.howto summary{cursor:pointer;font-size:14px;color:var(--sub);min-height:40px;"
         "display:flex;align-items:center}"
         "@media (max-width:480px){.stbar button{min-width:56px;padding:4px 8px;font-size:14px}.stbar{gap:4px}}")


def dir_bar():
    btn = "".join(f'<button type="button" data-az="{az:g}">{html.escape(n)}</button>' for n, az in DIR_BUTTONS)
    return f'<div class="dirbar" role="group" aria-label="方角へ移る"><span class="lab">方角</span>{btn}</div>'


def write_page38(path, title_base, states, default, title_suffix, intro, svg, legend_html, footer, notes, banners,
                 open_az, open_text):
    """図の上に固定の帯(ボタンの列・方角のボタン・視点の状態)。図だけが横に動く。凡例は押すと開く。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    vs = "".join(
        f'<p class="vstate wxt" data-st="{st}"{"" if st == default else " style=" + chr(34) + "display:none" + chr(34)}>'
        f'<b>視点の状態:</b> {html.escape(banners.get(st) or "とくになし")}</p>'
        for st, _, h in states if h and st in banners)
    if any(st == TERRAIN for st, _, _ in states):
        vs += (f'<p class="vstate wxt" data-st="{TERRAIN}"{"" if default == TERRAIN else " style=" + chr(34) + "display:none" + chr(34)}>'
               f'地形だけ(天気を重ねない図)</p>')
    sticky = f'<div class="sticky">{r7.button_bar(states, default, notes)}{dir_bar()}{vs}</div>'
    fig = (f'<div class="scroll" id="fig" data-x0="20" data-px="{s25.PX360:g}" data-open-az="{open_az:g}">{svg}</div>')
    how = f'<details class="howto"><summary>図の見方(凡例・注記)</summary>{legend_html}</details>'
    s = d25.page(title_base, intro, [sticky, fig, how], len(dw.DEFAULT_BANDS), footer)
    s = s.replace("</style>", r7.BAR_CSS + CSS38 + "</style>", 1)
    spans = "".join(f'<span class="wxt" data-st="{st}"{"" if st == default else " style=" + chr(34) + "display:none" + chr(34)}>'
                    f'{html.escape(title_suffix.get(st, ""))}</span>' for st, _, _ in states)
    s = s.replace(f"<h1>{html.escape(title_base)}</h1>",
                  f'<h1>{html.escape(title_base)}{spans}</h1><p class="opendir">{html.escape(open_text)}</p>', 1)
    s = s.replace("</body>", SCRIPT38 + "</body>", 1)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(s)
    return os.path.getsize(path)


def figure38(parts, scenes, states, default, path, title_base, intro, sunrise, note_extra="", seed_key="", fact_lines=None):
    ok = {st: sc for st, sc in scenes.items() if sc is not None and sc["viewer"]["summary"] is not None}
    svg, ch, stats, banners = render38(parts, ok, states, default, title_base, note_extra=note_extra, seed_key=seed_key)
    notes = r7.state_notes(states, ok, sunrise)
    foot = html.escape("© OpenStreetMap contributors(ODbL)。") if parts["v"].get("osm_used") else ""
    suffix = {st: (f"・{int(h[-5:-3])} 時" if h else "・地形だけ") for st, _, h in states}
    az, n, has_f = open_direction(parts["peaks"], phone_window_deg())
    open_text = (f"開いたときの方角: {dir_name(az)}(方位 {az:.0f}°。画面の幅 {PHONE_W_PX}px に入る百名山がいちばん多い方角、"
                 f"{n} 座{'・富士山を含む' if has_f else ''})")
    legend_html = legend38(cl.START_PCT) + dw.legend()
    size = write_page38(path, title_base, states, default, suffix, intro, svg, legend_html, foot, notes, banners, az, open_text)
    return {"file": os.path.basename(path), "size": size, "height": ch["height"], "angle_range": ch["angle_range"],
            "near_peaks_clamped": ch.get("near_peaks_clamped", []), "overlaps": ch["overlaps"],
            "unplaced": ch["unplaced_big_mid"], "n_names": ch["n_names"], "states": [s for s, _, _ in states],
            "default": default, "notes": notes, "stats": stats, "open_az": az, "open_dir": dir_name(az), "open_n": n,
            "open_has_fuji": has_f, "banners": banners}


def legend38(start_pct):
    s = r7.legend37(start_pct)
    s = s.replace("ごとに 1 本。", f"ごとに 1 本({cl.NEAR_THIN_KM:g}km 以下の区切りは、手前の山並みが透けるうすい雲で)。", 1)
    return s + (f"<p>雲の端: 雲量は方位 10° の格子の間を線形につなぎ、雲が終わる所は {cl.FADE_DEG:g}°(仮)かけて、"
                f"濃さと厚みをゆっくり 0 まで下げる。</p>"
                f"<p>図の縦の範囲: 視点から {cl.NEAR_TOP_KM:g}km より遠い地形と山で決める。足もとの地形が上の端を超える所は"
                f"「{cl.NEAR_CLIP_TEXT}」。</p>")


# ---------------------------------------------------------------------------
# 第1部: 段階3.7 と同じ保存済みの予報で、6 視点を作り直す
# ---------------------------------------------------------------------------
def scene_set38(lat, lon, day, states, viewer_m, center, mountains):
    out = {}
    for st, _, h in states:
        if h is None:
            continue
        sc = compute_scene38(lat, lon, viewer_m, day, h, center, mountains)
        out[st] = sc if sc["viewer"]["summary"] is not None else None
    return out


def saved38(day, hours=DEFAULT_HOURS, keys=None, out_dir=None):
    """第1部の確かめ: 段階3.7 と同じ保存済みの予報(cache/panorama/weather/om35/。取り直さない)で 6 視点。"""
    import stage37_report as rp7
    out_dir = out_dir or os.path.join(OUT, "part1")
    os.makedirs(out_dir, exist_ok=True)
    r6.use_archive(False)
    _no_fetch()
    states = rp7.make_states(day, hours)
    default = r7.state_of(f"{day}T{DEFAULT_HOUR:02d}:00")
    res = {}
    for key, name in r6.TOMORROW_VIEWS:
        if keys and key not in keys:
            continue
        parts = r6.load_parts36(key)
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        ll = (parts["v"]["lat"], parts["v"]["lon"])
        scenes = scene_set38(ll[0], ll[1], day, states, obs, ll, r.figure_mountains(parts))
        sunrise = r7.sunrise_from_main_cache(ll[0], ll[1], day)
        fn = f"{key.lower()}.html"
        fg = figure38(parts, scenes, states, default, os.path.join(out_dir, fn), f"{name}からの展望と雲(明日 {day})",
                      f"<p>{html.escape(r.source_text(parts['v']))}。明日 {day} の予報(段階3.7 と同じ保存済みの値)。"
                      "<b>答え合わせはしていない。</b></p>", sunrise, note_extra="答え合わせはしていない", seed_key=key)
        res[key] = dict(fg, name=name)
        print(key, json.dumps({k: fg[k] for k in ("size", "height", "angle_range", "near_peaks_clamped", "open_dir")},
                              ensure_ascii=False), flush=True)
    c2.dump(res, os.path.join(out_dir, "part1.json"))
    return res


def _no_fetch():
    """第1部・検証日は通信しない(保存済みの値だけ)。"""
    import stage35_fetch as f

    def no(*a, **k):
        raise RuntimeError("段階3.8 の第1部では通信しない")
    f.core.get_with_retry = no


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saved", default=None)
    ap.add_argument("--keys", default=None)
    ap.add_argument("--edges", default=None)
    ap.add_argument("--phone", default=None)
    args = ap.parse_args()
    if args.saved:
        saved38(args.saved, keys=args.keys.split(",") if args.keys else None)
    if args.edges:
        import stage38_edges as ed
        print(json.dumps(ed.edges_folder(args.edges), ensure_ascii=False))
    if args.phone:
        import stage38_edges as ed
        print(json.dumps(ed.phone_folder(args.phone), ensure_ascii=False))


if __name__ == "__main__":
    main()
