"""展望図の実証 段階3.6: 縁のない雲・ひと続きの雲の帯・うすい雲・空の色の元の値・視点の状態・短い名前の文字。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_run.py --parts m003       # 図の地形(重い。1 つずつ)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_run.py --estimate DAY     # 明日の通信の見積もり
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_run.py --fetch DAY KEY    # 明日の予報を取る(1 視点ずつ)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_run.py --verify           # 検証日の図・表(通信しない)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_run.py --tomorrow DAY     # 明日の図
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_run.py --shots DIR        # 図を headless のブラウザで画像に

視点の KEY: RAI(雷岩)・KOMA(木曽駒ヶ岳)・P2(写真の地点)・山の id(m002 など。その山の山頂)。
個人の記録は C:/temp からだけ読む。出力は out/panorama/weather3/。
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import pickle
import re
import subprocess
import sys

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
import stage35_fetch as f  # noqa: E402
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage36_clouds as cl  # noqa: E402
import stage36_sky as sk6  # noqa: E402
import stage3_weather as w  # noqa: E402

OUT = os.path.join(c2.OUT_ROOT, "weather3")
PARTS_DIR = os.path.join(OUT, "_parts")
LEDGER36 = os.path.join(c2.ROOT, "cache", "panorama", "weather", "ledger36.json")
TOMORROW_REQUEST_LIMIT = 1300      # 指示書 8 章
TOMORROW_WEIGHT_LIMIT = 2600.0
TOMORROW_VIEWS = (("RAI", "雷岩"), ("KOMA", "木曽駒ヶ岳"), ("m003", "横岳"), ("m002", "赤岳"), ("m012", "富士山"),
                  ("m039", "唐松岳"))
REDUCE_ORDER = ("m039", "m012", "m002", "m003")     # 超えそうなら減らす順(唐松岳 → 富士山 → 赤岳 → 横岳)
EDGE = ("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
        "C:/Program Files/Google/Chrome/Application/chrome.exe")


# ---------------------------------------------------------------------------
# 視点と図の地形
# ---------------------------------------------------------------------------
_orig_viewer_def = r.viewer_def
PARTS35 = r.PARTS_DIR


def viewer_def36(key, m):
    if key in ("RAI", "KOMA", "P2"):
        return _orig_viewer_def(key, m)
    import stage21_osm_viewpoints as ov
    import viewpoints as vps
    vp_all, _ = vps.build(ov.LocalElev())
    return vp_all[key]["summit"]


def compute_parts36(key, m):
    r.viewer_def = viewer_def36
    r.PARTS_DIR = PARTS_DIR
    r.compute_parts(key, m)


def load_parts36(key):
    for d in (PARTS_DIR, PARTS35):
        p = os.path.join(d, f"{key}.pkl")
        if os.path.exists(p):
            with open(p, "rb") as fh:
                return pickle.load(fh)
    return None


# ---------------------------------------------------------------------------
# 予報: 保存の写し(C:/temp/panorama-weather/archive/)を先に読む(6 章。通信しない)
# ---------------------------------------------------------------------------
_orig_get_fc = r.get_fc
SOURCES = {"archive": 0, "archive_stage3": 0, "cache": 0, "none": 0}


def _read(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def get_fc36(lat, lon, day, hours, ledger=None, purpose="", use_stage3=True):
    am = os.path.join(f.ARCHIVE, os.path.basename(f.cache_path35("jma_msm", lat, lon, day)))
    if os.path.exists(am):
        msm = _read(am)
        ae = os.path.join(f.ARCHIVE, os.path.basename(f.cache_path35("ecmwf_ifs025", lat, lon, day)))
        ec = _read(ae) if os.path.exists(ae) else None
        SOURCES["archive"] += 1
        return f.merge35(msm, ec)
    if use_stage3:
        a3 = os.path.join(f.ARCHIVE, os.path.basename(w.cache_path("jma_msm", lat, lon, 5, 2, r.STAGE3_FETCHED_ON)))
        if os.path.exists(a3):
            msm = _read(a3)
            if any(t.startswith(day) for t in (msm.get("hourly") or {}).get("time", [])):
                e3 = os.path.join(f.ARCHIVE, os.path.basename(w.cache_path("ecmwf_ifs025", lat, lon, 5, 2,
                                                                           r.STAGE3_FETCHED_ON)))
                out = f.merge35(msm, _read(e3) if os.path.exists(e3) else None)
                out["_source"] = "段階3 の保存(past_days)の写し"
                SOURCES["archive_stage3"] += 1
                return out
    fc = _orig_get_fc(lat, lon, day, hours, ledger, purpose, use_stage3)
    SOURCES["cache" if fc is not None else "none"] += 1
    return fc


def use_archive(on=True):
    r.get_fc = get_fc36 if on else _orig_get_fc


# ---------------------------------------------------------------------------
# 1 つの視点・1 時刻の計算(段階3.5 の compute_scene に、空の新しい値・方位ごとの雲の面・視点の状態を足す)
# ---------------------------------------------------------------------------
def compute_scene36(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct=cl.START_PCT):
    sc = r.compute_scene(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct)
    vs = sc["viewer"]["summary"]
    # 空の値と視点の状態は、応答の elevation(地点の標高。モデルの地面ではない)で面を外さない(指示書 5.1・5.3 のとおり)
    vals = {("viewer", None): None if vs is None else sk6.sky_value_above(vs["levels"], vs["mid"], vs["high"], viewer_m)}
    pts = {}
    for (d, a), (fc, i) in sc["grid_fc"].items():
        ps = r.point_summary(fc, i)
        vals[(d, a)] = None if ps is None else sk6.sky_value_above(ps["levels"], ps["mid"], ps["high"], viewer_m)
        pts.setdefault(a, [])
        if ps is not None:
            pts[a].append((ps["levels"], ps["ground_m"]))
    sc["grid_old"] = sc["grid"]
    sc["grid"] = sk.sky_grid(vals)
    sc["sky_compare"] = sk6.compare_grids(sc["grid_old"], sc["grid"])
    sc["profile"] = cl.level_profile(pts, core.LEVEL_STACK_HPA)
    sc["viewer_state"] = (sk6.viewer_state(vs["levels"], viewer_m, None, start_pct) if vs is not None
                          else {"code": None, "text": "", "lower": None, "upper": None})
    sc["start_pct"] = start_pct
    sc["bands_all"] = cl.build_bands(sc["profile"], start_pct)
    covers = cl.cover_by_az(sc["bands_all"], len(sc["profile"]["azs"]))
    for row in sc["rows"]:
        j = sc["profile"]["azs"].index(sk.nearest_grid_az(row["az"]))
        row["band_cover"] = covers[j]
        row["hidden_by_band"] = (row["elev_m"] is not None and cl.hidden_by_band(covers[j], row["elev_m"], viewer_m))
    sc["viewer_m"] = viewer_m
    return sc


# ---------------------------------------------------------------------------
# 図
# ---------------------------------------------------------------------------
NOTE36 = ("雲の高さは気圧面(1000〜600hPa の 7 面)のジオポテンシャル高度。帯は 20・50・100km 先の平均を 50km 先に置いた記号。"
          "かすみ(視程)・木・格子より細かい雲・面の間の雲の高さは入っていません")
TIER_NAMES = ("真上", "20km 先", "50km 先", "100km 先")
FADE_MARK = "(雲の帯の下)"
FADE_OPACITY = 0.4


def label36(row, start_pct):
    """名前の横の文字: 「山名 雲 NN%」だけ(山頂の高さの雲量が描き始め以上のとき)。予報が無い山は名前だけ。"""
    lab = row["label"]
    if row.get("summit_cloud") is not None and row["summit_cloud"] >= start_pct:
        lab += f" 雲 {w.r0(row['summit_cloud'])}%"
    return lab


def alt_at_angle(obs_m, angle_deg, d_m):
    """c2.angle_deg の逆(その距離でその見上げ角になる高さ)。"""
    import mountain_terrain as mt
    drop = (1 - mt.REFRACTION_K) * d_m * d_m / (2 * mt.EARTH_RADIUS_M)
    return obs_m + drop + d_m * math.tan(math.radians(angle_deg))


def depth_index(dist_m, bands=dw.DEFAULT_BANDS):
    """その距離の雲を、どの層の多角形の直前に入れるか: 層の端が dist_m より近い層のうち、いちばん遠い層。
    無ければ -1(すべての層の後 = 地形のいちばん手前の上)。"""
    ok = [b for b, e in enumerate(bands) if e < dist_m]
    return ok[-1] if ok else -1


POLY_RE = re.compile(r'<polygon points="[^"]*" class="([^"]+)"/>')


def insert_by_depth(svg, items, n_b=len(dw.DEFAULT_BANDS)):
    """items: [(層の番号 bi or -1, svg)]。bi の多角形の直前に入れる(-1 は最後の多角形の直後)。
    render_v2 は遠い層(n_b − 1)から近い層(0)の順に多角形を描く。同じ場所に入れるものは items の順。"""
    polys = list(POLY_RE.finditer(svg))
    pos = {n_b - 1 - i: mo.start() for i, mo in enumerate(polys)}
    end = polys[-1].end() if polys else svg.rfind("</svg>")
    buckets = {}
    for bi, s in items:
        p = pos.get(bi, end) if bi >= 0 else end
        buckets.setdefault(p, []).append(s)
    out, last = [], 0
    for p in sorted(buckets):
        out.append(svg[last:p])
        out.append("".join(buckets[p]))
        last = p
    out.append(svg[last:])
    return "".join(out)


GROUP_RE = re.compile(r"<g><title>([^<]*)</title>(.*?)</g>", re.S)


def fade_labels(svg):
    """雲の帯の下に隠れる山(title に FADE_MARK)の名前の文字だけを、うすくする(印と引き出し線はそのまま)。"""
    def rep(mo):
        if FADE_MARK not in mo.group(1):
            return mo.group(0)
        body = mo.group(2).replace('style="font-size', f'style="opacity:{FADE_OPACITY};font-size', 1)
        return f"<g><title>{mo.group(1)}</title>{body}</g>"
    return GROUP_RE.sub(rep, svg)


def banner36(state):
    if not state or not state.get("code"):
        return ""
    col = {"in": "#b00", "near_top": "#8a4b00", "below": "#24527a"}[state["code"]]
    return f'<text x="12" y="16" style="font-size:14px;font-weight:700;fill:{col}">{html.escape(state["text"])}</text>'


def render36(parts, scene, title, start_pct=cl.START_PCT, note_extra="", seed_key=""):
    sky = parts["sky"]
    rows_by = {x["key"]: x for x in scene["rows"]}
    peaks = []
    n_fade = 0
    for p in parts["peaks"]:
        q = dict(p)
        x = rows_by.get(p["row_id"])
        extra = ""
        if x is not None:
            q["label"] = label36(x, start_pct)
            if x.get("hidden_by_band"):
                extra = FADE_MARK
                n_fade += 1
        q["title"] = p["title"] + extra + f" #{w.short_hash(p['row_id'])}"
        peaks.append(q)
    note = f"雲は描き始め {start_pct:g}%(仮)。{NOTE36}。{note_extra}"
    svg, ch = d25.render_v2(sky, peaks, az0=0.0, az1=360.0, px_per_deg=s25.PX360, v_exag=1.5, title=title,
                            credit_extra="、" + r.CREDIT35 + (s25.OSM_CREDIT if parts["v"].get("osm_used") else ""),
                            note=note)
    px, v_ex = s25.PX360, 1.5
    top_sky = 24 * ch["rows"] + 14 + 8
    amin, amax = ch["angle_range"]
    H = ch["height"]
    W = ch["width"]
    bottom = H - 44
    obs = parts["viewer"]["ele_m"] + sv.EYE_M

    def X(a):
        return 20 + a * px

    def Y(a):
        return top_sky + (amax - a) * px * v_ex

    def angle_fn(alt, d_m):
        return float(c2.angle_deg(obs, alt, d_m))
    # 空の 4 段(見た目は段階3.5 のまま。値だけ新しい)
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
            col = r.NO_FORECAST_COLOR if v is None else sk.sky_color(v)
            n_none += v is None
            hgt = rh / n_sub + 0.6 if s < 4 * n_sub - 1 else bottom - y0
            bg.append(f'<rect x="{X(a):.1f}" y="{y0:.1f}" width="{px + 0.6:.1f}" height="{hgt:.1f}" fill="{col}"/>')
    # 空の段の説明(左端。0° の列の段の中ほど)
    j0 = int(np.argmin(np.abs(azs - 0.5)))
    ys0 = min(max(Y(top[j0]) if np.isfinite(top[j0]) else bottom, top_sky + 8), bottom)
    rh0 = (ys0 - top_sky) / 4.0
    tiers = 0
    if rh0 >= 9:
        for k, nm in enumerate(TIER_NAMES):
            bg.append(f'<text x="23" y="{top_sky + rh0 * (k + 0.5) + 3.5:.1f}" class="tier" '
                      f'style="font-size:9.5px;fill:#3d5266">{nm}</text>')
            tiers += 1
    clip = (f'<clipPath id="cloudclip"><rect x="0" y="{top_sky:.1f}" width="{W:.1f}" height="{bottom - top_sky:.1f}"/>'
            f'</clipPath>')
    svg = svg.replace("</defs>", clip + "</defs>" + "".join(bg), 1)
    # 層の雲(帯)
    rep_m = cl.REP_DIST_KM * 1000.0
    max_bottom = float(alt_at_angle(obs, amax, rep_m))
    bands = cl.build_bands(scene["profile"], start_pct, max_bottom)

    def y_of_alt(alt):
        return Y(angle_fn(alt, rep_m))
    items = []
    stats = {"bands": len(bands), "band_cols": sum(len(b["cols"]) for b in bands),
             "thin_cols": sum(1 for b in bands for c in b["cols"] if c["thin_top"] is not None),
             "band_levels": [b["hpas"] for b in bands], "clumps": 0, "clump_levels_covered": 0,
             "clumps_out_of_frame": 0, "clump_groups_above_skipped": 0, "thin_clumps": 0, "faded_names": n_fade, "tier_captions": tiers}
    rep_bi = depth_index(rep_m)
    for k, b in enumerate(bands):
        geom = cl.band_geometry(b, y_of_alt, X, px, cl.seed_of("band", seed_key, title, k, b["cols"][0]["az"]))
        wrap = []
        if geom["a0"] < 0:
            wrap.append(360.0 * px)
        if geom["a1"] > 360.0:
            wrap.append(-360.0 * px)
        tt = html.escape(f"雲の帯 {'・'.join(str(h) for h in b['hpas'])}hPa 方位 {geom['a0'] % 360:.0f}°〜{geom['a1'] % 360:.0f}° "
                         f"雲量 最大 {w.r0(max(c['c'] for c in b['cols']))}%")
        items.append((rep_bi, cl.band_svg(geom, f"{k}", wrap, tt, "cloudclip")))
    # 山ごとのかたまり
    fig_mts = {mm["key"]: mm for mm in r.figure_mountains(parts)}
    for x in scene["rows"]:
        if not x.get("levels") or x.get("elev_m") is None:
            continue
        lv = [(alt, c, hpa) for alt, c, hpa, _ in x["levels"]]
        n_all = len(cl.clump_levels(lv, x["elev_m"], start_pct, None, core.LEVEL_STACK_HPA))
        fm = fig_mts.get(x["key"])
        d_m = x["dist_km"] * 1000.0
        # 帯は代表の距離の層に入るので、それより手前の山(帯が山の奥に描かれる山)は、帯に包まれているとみなさない
        behind_band = rep_bi >= 0 and d_m > dw.DEFAULT_BANDS[rep_bi]
        groups = cl.clump_levels(lv, x["elev_m"], start_pct, x.get("band_cover") if behind_band else None,
                                 core.LEVEL_STACK_HPA)
        stats["clump_levels_covered"] += max(0, n_all - len(groups))
        if not groups:
            th = None if behind_band else cl.thin_at_summit(lv, x["elev_m"], start_pct, core.LEVEL_STACK_HPA)
            if th is not None:
                wpx = cl.width_deg(th["c"], x["dist_km"]) * px
                hpx = wpx * cl.CLUMP_MAX_ASPECT
                yc = Y(angle_fn(x["elev_m"], d_m))
                tt = html.escape(f"{x['label']} の山頂: うすい雲(雲があるか、予報の高さの刻みでは分からない範囲。"
                                 f"約{th['bottom']:.0f}m は雲量 {w.r0(th['c'])}%、約{th['top']:.0f}m は雲なし)")
                items.append((depth_index(d_m), cl.thin_clump_svg(X(fm["fig_az"] if fm else x["az"]), yc, th["c"], wpx, hpx,
                                                                  cl.seed_of("thin", seed_key, x["key"]), tt)))
                stats["thin_clumps"] += 1
            continue
        wpx = cl.width_deg(groups[0]["c"], x["dist_km"]) * px
        ab, hpx, gp = cl.clump_box(groups, angle_fn, d_m, wpx, px * v_ex)
        stats["clump_groups_above_skipped"] += len(groups) - 1
        if ab > amax or Y(ab) - hpx > bottom:
            stats["clumps_out_of_frame"] += 1
            continue
        a_sum = angle_fn(x["elev_m"], d_m)
        # 雲の下の面が山頂より低いときは、かたまりを山頂の位置に置く(山腹に浮かせない。指示書 4.4)
        yc = Y(a_sum) if gp["bottom"] < x["elev_m"] else Y(ab) - hpx / 2.0
        tt = html.escape(f"{x['label']} にかかる雲 {'・'.join(str(h) for h in gp['hpas'])}hPa "
                         f"約{gp['bottom']:.0f}〜{gp['top']:.0f}m 雲量 {w.r0(gp['c'])}%")
        items.append((depth_index(d_m), cl.clump_svg(X(fm["fig_az"] if fm else x["az"]), yc, gp["c"], wpx, hpx,
                                                     cl.seed_of("clump", seed_key, x["key"], *gp["hpas"]), tt)))
        stats["clumps"] += 1
    svg = insert_by_depth(svg, items)
    svg = fade_labels(svg)
    bn = banner36(scene.get("viewer_state"))
    if bn:
        svg = svg.replace("</svg>", bn + "</svg>", 1)
    stats["sky_cells_no_forecast"] = n_none
    stats["question_marks_in_text"] = len(re.findall(r"<text[^>]*>[^<]*[?？]", svg))
    return svg, ch, stats


def legend36(start_pct):
    stops = "".join(f'<span style="display:inline-block;width:28px;height:12px;background:{sk.sky_color(v)}"></span>'
                    for v in (0, 25, 50, 75, 100))

    def swatch(alpha):
        return (f'<span style="display:inline-block;width:34px;height:12px;background:{sk.sky_color(20)}">'
                f'<span style="display:block;width:34px;height:12px;background:rgba(255,255,255,{alpha:.2f})"></span></span>')
    sw = "".join(f"{swatch(cl.opacity(c))} {c}% " for c in (10, 40, 70, 100))
    return (f"<p>空の背景: 方位 10° ごと × 縦 4 段(上から 真上・20km 先・50km 先・100km 先。図の左端に小さく書いた)の点の、"
            f"視点より上にある雲すべての最大(視点より上の気圧面の雲量と、中層雲・高層雲){stops} 0%(青)〜100%(白)。境目は補間。"
            f'<span style="display:inline-block;width:28px;height:12px;background:{r.NO_FORECAST_COLOR}"></span> その点の予報なし。</p>'
            f"<p>雲の帯: 20・50・100km 先の格子の点の平均で、気圧面の雲量が {start_pct:g}%(仮)以上の方位が続く範囲を 1 本の帯に"
            f"(上下に続く面は 1 本に)。高さは 50km 先に置いたときの見上げ角。濃さと厚みは雲量に比例 {sw}。"
            f"50km より近い山並みが帯の手前、遠い山並みが帯の奥。</p>"
            f"<p>{swatch(cl.THIN_RATIO * cl.opacity(70))} うすい雲: 雲があるか、予報の高さの刻みでは分からない範囲(50km より手前の山では、山頂を包むうすいかたまり)。</p>"
            f"<p>山にかかる雲: 名前の出る山の位置の予報で、山頂 − {cl.CLUMP_BELOW_SUMMIT_M:g}m(仮)より上の面に雲があり、"
            f"帯が包んでいないとき。名前の「雲 NN%」は山頂の高さの雲量({start_pct:g}% 以上のとき)。"
            f'<span style="opacity:{FADE_OPACITY}">うすい色の名前</span>は雲の帯の下に隠れる見込みの山。'
            f"途中の雲は表と facts.md にだけ。</p>")


# ---------------------------------------------------------------------------
# 図を画像に(headless のブラウザ。手元のファイルだけ・1 回 60 秒まで)
# ---------------------------------------------------------------------------
def browser():
    return next((p for p in EDGE if os.path.exists(p)), None)


def preview_html(page_path, out_path, n_crops=6, crop_deg=60.0):
    with open(page_path, encoding="utf-8") as fh:
        s = fh.read()
    st = re.search(r"<style>(.*?)</style>", s, re.S)
    sv_ = re.search(r"<svg .*?</svg>", s, re.S)
    if not sv_:
        return None
    hh = float(re.search(r'height="([\d.]+)"', sv_.group(0)).group(1))
    px = s25.PX360
    cw = int(crop_deg * px + 40)
    divs = "".join(f'<div style="width:{cw}px;height:{hh:.0f}px;overflow:hidden;position:relative;'
                   f'border-bottom:2px solid #000"><div style="position:absolute;left:{-k * crop_deg * px:.0f}px;top:0">'
                   f'{sv_.group(0)}</div></div>' for k in range(n_crops))
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html><head><meta charset="utf-8"><style>{st.group(1) if st else ""}'
                 f'body{{margin:0;background:#fff}}</style></head><body>{divs}</body></html>')
    return cw, int(n_crops * (hh + 2))


def shoot(html_path, png_path, w_px, h_px):
    exe = browser()
    if exe is None:
        return "ブラウザが見つからない"
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/")
    try:
        p = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                            "--hide-scrollbars", f"--window-size={w_px},{h_px}",
                            f"--screenshot={os.path.abspath(png_path)}", url], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "60 秒で打ち切った"
    return "ok" if os.path.exists(png_path) else f"画像ができない(終了コード {p.returncode})"


def shots(folder):
    sd = os.path.join(folder, "_shots")
    os.makedirs(sd, exist_ok=True)
    res = {}
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".html") or fn in ("index.html", "tables.html"):
            continue
        pv = os.path.join(sd, fn.replace(".html", "_preview.html"))
        dims = preview_html(os.path.join(folder, fn), pv)
        if dims is None:
            continue
        png = os.path.join(sd, fn.replace(".html", ".png"))
        if os.path.exists(png):
            os.remove(png)
        res[fn] = shoot(pv, png, *dims)
        print(fn, res[fn], flush=True)
    c2.dump(res, os.path.join(sd, "shots.json"))
    return res


# ---------------------------------------------------------------------------
# 明日の予報の見積もりと取得(8 章)
# ---------------------------------------------------------------------------
def view_points(parts):
    pts = list(parts["points"].values())
    pts += [dict(g, elev_m=None) for g in f.grid_points(parts["v"]["lat"], parts["v"]["lon"])]
    pts.append({"lat": parts["v"]["lat"], "lon": parts["v"]["lon"]})
    return pts


def estimate(day, keys=None):
    seen, rows = set(), []
    wt = core.request_weight(f.params_for(0.0, 0.0, "jma_msm", day))
    for key, name in TOMORROW_VIEWS:
        if keys and key not in keys:
            continue
        parts = load_parts36(key)
        if parts is None:
            rows.append({"key": key, "name": name, "parts": False})
            continue
        n_new = 0
        vp = view_points(parts)
        for p in vp:
            k = w.point_key(p["lat"], p["lon"])
            if k in seen:
                continue
            seen.add(k)
            if not os.path.exists(f.cache_path35("jma_msm", p["lat"], p["lon"], day)):
                n_new += 1
        rows.append({"key": key, "name": name, "points": len(vp), "new_calls": n_new, "new_weight": round(n_new * wt, 1)})
    tot = sum(x.get("new_calls", 0) for x in rows)
    return {"rows": rows, "calls": tot, "weight": round(tot * wt, 1), "weight_per_call": wt}


def tomorrow_used(led):
    calls = [c for c in led.d["calls"] if str(c.get("purpose", "")).startswith("8章")]
    return sum(c["attempts"] for c in calls), sum(c["attempts"] * c["weight"] for c in calls)


def fetch36(day, key):
    parts = load_parts36(key)
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35(LEDGER36)
    n0, w0 = tomorrow_used(led)
    f.RUN_REQUEST_LIMIT = TOMORROW_REQUEST_LIMIT - n0
    f.RUN_WEIGHT_LIMIT = TOMORROW_WEIGHT_LIMIT - w0
    ok = fail = 0
    stopped = None
    hour = f"{day}T08:00"
    try:
        for p in view_points(parts):
            fc = f.load_point(p["lat"], p["lon"], day, [hour], led, f"8章 {key}", allow_fetch=True)
            ok += fc is not None
            fail += fc is None
    except w.StopWeather as e:
        stopped = str(e)
        print("止めた(T3):", e)
    n1, w1 = tomorrow_used(led)
    print(key, day, "取れた", ok, "取れない", fail, "この実行", led.run_requests, "回", f"{led.run_weight:.1f}",
          "8 章の合計", n1, "回", f"{w1:.1f}", flush=True)
    return {"ok": ok, "fail": fail, "stopped": stopped}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", default=None)
    ap.add_argument("--estimate", default=None)
    ap.add_argument("--fetch", nargs=2, default=None)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--tomorrow", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--keys", default=None)
    args = ap.parse_args()
    m = f.load_map()
    os.makedirs(OUT, exist_ok=True)
    if args.parts:
        compute_parts36(args.parts, m)
    if args.estimate:
        print(json.dumps(estimate(args.estimate), ensure_ascii=False, indent=1))
    if args.fetch:
        fetch36(*args.fetch)
    if args.verify or args.tomorrow:
        import stage36_report as rp
        if args.verify:
            rp.verify36(m)
        if args.tomorrow:
            rp.tomorrow36(m, args.tomorrow, args.keys.split(",") if args.keys else None)
    if args.shots:
        shots(args.shots)


if __name__ == "__main__":
    main()
