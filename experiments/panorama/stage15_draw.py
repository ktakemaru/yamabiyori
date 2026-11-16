"""展望図の実証 段階1.5 第3部: 雷岩からの展望図の試作(見た目の案 A・B・C)と、確かめの数字。

使い方(リポジトリのルートで。第2部の後に):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_draw.py [--data-dir C:/temp/daibosatsu]

入力: --data-dir の labels JSON・登山地図の展望図の表(脇役の山名はここから実行時に読む)、
      provisional_names.json(仮の格と呼び名)、第2部の out/.../stage15/map_check.json・supplement_materials.json、
      cache/panorama/gsi_1003/、手元の標高タイル(このスクリプトは新しく取らない)。
出力: out/panorama/daibosatsu/stage15/draft_A.html・draft_B.html・draft_C.html・draft_check.json・draft_table.json
図は 1 つの HTML で完結(外部のスクリプト・CDN を読まない)。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage15_common as c  # noqa: E402
import visibility as vis  # noqa: E402
import geometry as g  # noqa: E402
import mountain_terrain as mt  # noqa: E402
import stage1_daibosatsu as s1  # noqa: E402

PRIMARY_CFG = "z14near_fine_skip30"
PRIMARY_HEIGHT = "z14"
PRIMARY_METHOD = "frac_5pct"
AZ_RANGE = (180.0, 300.0)
AZ_STEP = 0.1
SKY_MAX_M = 150000.0
# 図の輪郭を取る刻み。見え方の計算(visibility.FINE_NEAR_STEPS: 20km より先は 500m)より細かくする:
# 500m だと 20〜30km 先の山の頂のマスを飛ばし、輪郭が頂より低く描かれたため
SKY_STEPS = ((3000.0, 10.0), (30000.0, 100.0), (70000.0, 200.0), (float("inf"), 300.0))
BANDS = [(10000.0, "10km まで"), (30000.0, "30km まで"), (70000.0, "70km まで"), (SKY_MAX_M, "その先(150km まで)")]
TIER_RANK = {"主役": 0, "準主役": 1, "脇役": 2}
FONT = {"主役": 18, "準主役": 14, "脇役": 11}
WEIGHT = {"主役": 700, "準主役": 600, "脇役": 400}
PANELS_C = [("富士山と御坂の山", 180.0, 222.0), ("南アルプス南部", 222.0, 250.0),
            ("白峰三山と甲斐駒ヶ岳", 250.0, 275.0), ("御嶽山・乗鞍岳方面", 275.0, 300.0)]
DIR_TICKS = {180.0: "南", 225.0: "南西", 270.0: "西", 315.0: "北西"}
CREDIT = "出典: 国土地理院(標高タイル、日本の主な山岳標高)をもとに作成"
DRAFT_NOTE = "試作。山の格と呼び名は仮"


# ---------------------------------------------------------------------------
# 名前の幅と重なり(テストあり)
# ---------------------------------------------------------------------------
def text_width(text: str, font_px: float) -> float:
    """CJK は 1 文字 = 文字の大きさ、ASCII・数字は 0.6 倍として幅を見積もる。"""
    return sum(font_px if ord(ch) > 0x2E7F else font_px * 0.6 for ch in text)


def boxes_overlap(a: dict, b: dict, gap: float = 3.0) -> bool:
    return not (a["x1"] + gap <= b["x0"] or b["x1"] + gap <= a["x0"] or a["y1"] <= b["y0"] or b["y1"] <= a["y0"])


def count_overlaps(boxes: list) -> int:
    n = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes_overlap(boxes[i], boxes[j], gap=0.0):
                n += 1
    return n


def layout_labels(items: list, width: float, row_ys: list, *, shrink_px: float = 2.0, min_font: float = 9.0) -> tuple:
    """items: [{"text","x","tier","font"}]。格の高い順に、下の段から空いている段に置く。
    置けなければ(主役以外は)文字を shrink_px 小さくして試し、なお置けなければ出さない。
    返り値: (置いたもの [{..., "row","font","box"}], 出さなかったもの)。"""
    placed, dropped = [], []
    order = sorted(items, key=lambda it: (TIER_RANK[it["tier"]], -it.get("priority", 0.0)))
    for it in order:
        font = it["font"]
        done = False
        while not done:
            w = text_width(it["text"], font)
            x0 = min(max(it["x"] - w / 2, 2.0), width - 2.0 - w)
            for r, y in enumerate(row_ys):
                box = {"x0": x0, "x1": x0 + w, "y0": y - font, "y1": y + 3}
                if all(not boxes_overlap(box, p["box"]) for p in placed):
                    placed.append({**it, "row": r, "font": font, "box": box, "text_x": x0 + w / 2, "text_y": y})
                    done = True
                    break
            if done:
                break
            if it["tier"] == "主役" or font - shrink_px < min_font:
                dropped.append({**it, "reason": "名前を置く場所が無い(ほかの名前と重なる)"})
                break
            font -= shrink_px
    return placed, dropped


# ---------------------------------------------------------------------------
# 材料と表
# ---------------------------------------------------------------------------
def load_all(data_dir):
    vps = c.load_viewpoints(data_dir)
    base = vps["raiiwa"]
    materials, _ = c.load_materials()
    sup_path = os.path.join(c.OUT_DIR, "supplement_materials.json")
    sup = []
    if os.path.exists(sup_path):
        with open(sup_path, encoding="utf-8") as fh:
            sup = json.load(fh)["materials_added"]
        for m in sup:
            m["variants"] = set(m["variants"])
    with open(os.path.join(HERE, "provisional_names.json"), encoding="utf-8") as fh:
        prov = json.load(fh)
    with open(os.path.join(c.OUT_DIR, "map_check.json"), encoding="utf-8") as fh:
        mapc = json.load(fh)
    return vps, base, materials, sup, prov, mapc


def resolve_tiers(base, materials, sup, prov, mapc):
    """表示する山の一覧(格・呼び名・材料)。"""
    disp = prov["display_names"]
    rev = {}
    for k, v in disp.items():
        rev.setdefault(v, []).append(k)
    all_m = materials + sup
    out, notes = [], []

    def find(display):
        keys = rev.get(display, [display])
        for key in keys:
            ele = None
            name = key
            if key.endswith("m)") and "(" in key:
                name, ele = key.split("(")[0], float(key.split("(")[1].rstrip("m)"))
            hint = ele or s1.FAMOUS_HINT_ELE.get(display)
            m, hits = c.find_material(all_m, name, hint, base)
            hits = [h for h in hits if g.vincenty_inverse(base["lat"], base["lon"], h["lat"], h["lon"])[0] <= c.FAR_MAX_M]
            if hits:
                return hits[0], len(hits)
        return None, 0
    seen, seen_disp = set(), set()
    for tier in ("主役", "準主役"):
        for d in prov["tiers"][tier]:
            m, n = find(d)
            if m is None:
                notes.append(f"{tier} {d}: 材料にも補った山にも無い")
                continue
            out.append({"display": d, "tier": tier, "m": m, "n_same_name": n})
            seen.add(m["id"])
            seen_disp.add(d)
    by_id = {m["id"]: m for m in all_m}
    for r in mapc["rows"]:
        if r.get("chosen") is None:
            notes.append(f"脇役 {r['map_name']}: {r['status']}のため図に出さない")
            continue
        if r["chosen"] in seen:
            continue
        if r["map_name"] in seen_disp:
            notes.append(f"脇役 {r['map_name']}: 同じ呼び名の山が主役・準主役にあるため出さない(材料 {r['chosen']})")
            continue
        m = by_id.get(r["chosen"])
        if m is None:
            notes.append(f"脇役 {r['map_name']}: 材料が見つからない")
            continue
        out.append({"display": r["map_name"], "tier": "脇役", "m": m, "n_same_name": len(r["candidates"])})
        seen.add(m["id"])
    return out, notes


def compute_table(vps, base, shown, budget):
    z11 = c.CappedDem(budget, 11, allow_fetch=False)
    z14 = c.CappedDem(budget, 14, allow_fetch=False)
    v = dict(base)
    v["ele_z14"] = z14(base["lat"], base["lon"])
    cfg = c.make_configs(z11, z14)[PRIMARY_CFG]
    rows = []
    for s in shown:
        prof = vis.ray_profile(c.vp(v, PRIMARY_HEIGHT), s["m"], **cfg)
        res = vis.all_methods(prof)
        r = res[PRIMARY_METHOD]
        rows.append({"display": s["display"], "tier": s["tier"], "material": s["m"]["name"], "src": s["m"]["src"],
                     "ele_m": s["m"]["ele_m"], "azimuth_deg": prof["azimuth_deg"], "distance_km": prof["dist_m"] / 1000,
                     "summit_angle_deg": prof["summit_angle_deg"], "visible_deg": r["visible_deg"],
                     "visible_m": r["visible_m"], "visible": r["visible"],
                     "visible_deg_by_method": {k: res[k]["visible_deg"] for k in ("stage1_300m", "fixed_3km", "frac_5pct",
                                                                                 "saddle_20m", "saddle_d200")}})
    return rows, v, z11, z14


def layered_skyline(v, z11, z14):
    """方位ごと(0.1°)に、距離の層ごとの見上げ角の最大(層は手前からの累積)。手元のタイルだけ。"""
    obs = c.vp(v, PRIMARY_HEIGHT)
    obs_m = obs["ele_m"] + g.EYE_HEIGHT_M
    dists = g.sample_distances(SKY_MAX_M, SKY_STEPS, 30.0)
    n = int(round((AZ_RANGE[1] - AZ_RANGE[0]) / AZ_STEP))
    out = []
    missing = 0
    for i in range(n + 1):
        az = AZ_RANGE[0] + i * AZ_STEP
        best = [None] * len(BANDS)
        bi = 0
        cur = None
        for d in dists:
            while d > BANDS[bi][0]:
                best[bi] = cur
                bi += 1
            la, lo = mt.vincenty_direct(obs["lat"], obs["lon"], az, d)
            h = z14(la, lo) if d <= c.NEAR_MAX_M else z11(la, lo)
            if h is None:
                missing += 1
                continue
            ang = mt.apparent_elevation_angle_deg(obs_m, h, d, mt.REFRACTION_K)
            if cur is None or ang > cur:
                cur = ang
        for j in range(bi, len(BANDS)):
            best[j] = cur
        out.append({"az": round(az, 4), "bands": best})
    return out, missing


# ---------------------------------------------------------------------------
# 図
# ---------------------------------------------------------------------------
# スマホの幅 360px の画面で、ページの余白(左右 16px)と枠を除いた図の幅
PHONE_CONTENT_PX = 360 - 2 * 16 - 2


def render_panel(sky, rows, az0, az1, *, px_per_deg, v_exag, layered, title, max_names=None, rows_n=4,
                 fit_to_width=False):
    """1 枚の SVG。返り値: (svg 文字列, 確かめの数字)。"""
    W = (az1 - az0) * px_per_deg + 40
    sel = [s for s in sky if az0 - 1e-9 <= s["az"] <= az1 + 1e-9]
    allang = [b for s in sel for b in s["bands"] if b is not None]
    amax = max(allang)
    # 縦の範囲: いちばん遠い層の輪郭の最低点の少し下まで(名前を出す山の頂は必ず入れる)。手前の層はそこで切る
    far_min = min(s["bands"][-1] for s in sel if s["bands"][-1] is not None)
    peak_min = min([r["summit_angle_deg"] for r in rows if az0 <= r["azimuth_deg"] <= az1 and r["visible"]] or [far_min])
    amin = max(min(far_min - 0.6, peak_min - 0.2), amax - 4.0)
    px_v = px_per_deg * v_exag
    label_h = 26 * rows_n + 16
    credit_lines = [f"{CREDIT}。{DRAFT_NOTE}。縦は横の {v_exag:g} 倍に強調。"]
    if text_width(credit_lines[0], 10) > W - 24:     # 狭い図では 2 行に分ける
        credit_lines = [f"{CREDIT}。", f"{DRAFT_NOTE}。縦は横の {v_exag:g} 倍に強調。"]
        if az1 >= 299:                                 # 北西の案内も、目盛りと重ならないよう別の行に
            credit_lines.insert(0, "→ 北西(315°)は右の外")
    H = label_h + (amax - amin) * px_v + 60 + 13 * (len(credit_lines) - 1)
    top_sky = label_h + 8

    def X(az):
        return 20 + (az - az0) * px_per_deg

    def Y(a):
        return top_sky + (amax - a) * px_v

    bottom = H - 40 - 13 * (len(credit_lines) - 1)
    parts = []
    colors = ["#2f4a5f", "#55718a", "#8aa2b8", "#bccbd8"]   # 手前ほど濃い(濃 → 薄 = 10km → 150km)
    if layered:
        for bi in range(len(BANDS) - 1, -1, -1):
            pts = [f"{X(s['az']):.1f},{min(max(Y(s['bands'][bi]), top_sky - 4), bottom) if s['bands'][bi] is not None else bottom:.1f}" for s in sel]
            poly = f"{X(sel[0]['az']):.1f},{bottom:.1f} " + " ".join(pts) + f" {X(sel[-1]['az']):.1f},{bottom:.1f}"
            parts.append(f'<polygon points="{poly}" class="L{bi}"/>')
    else:
        pts = [f"{X(s['az']):.1f},{min(Y(s['bands'][-1]), bottom):.1f}" for s in sel]
        poly = f"{X(sel[0]['az']):.1f},{bottom:.1f} " + " ".join(pts) + f" {X(sel[-1]['az']):.1f},{bottom:.1f}"
        parts.append(f'<polygon points="{poly}" class="fill1"/>')
        parts.append(f'<polyline points="{" ".join(pts)}" class="ridge"/>')
    # 方位の目盛り
    for a in range(int(az0), int(az1) + 1):
        if a % 5:
            continue
        x = X(a)
        lab = DIR_TICKS.get(float(a))
        parts.append(f'<line x1="{x:.1f}" y1="{bottom:.1f}" x2="{x:.1f}" y2="{bottom + (8 if lab else 4):.1f}" class="tick"/>')
        if a % 10 == 0 or lab:
            text = f'{html.escape(lab) + " " if lab else ""}{a}°'
            anchor = "middle"
            if a == int(az0):                      # 両端の目盛りの文字は枠の中に寄せる
                anchor, x = "start", x - 2
            elif a == int(az1):
                anchor, x = "end", x + 2
            parts.append(f'<text x="{x:.1f}" y="{bottom + 20:.1f}" class="tickt" text-anchor="{anchor}">{text}</text>')
    if az1 >= 299 and not fit_to_width:
        parts.append(f'<text x="{X(az1) - 2:.1f}" y="{bottom + 34:.1f}" class="tickt" text-anchor="end">北西(315°)は右の外 →</text>')
    # 山の名前
    cand = [r for r in rows if az0 <= r["azimuth_deg"] <= az1 and r["visible"]]
    cand.sort(key=lambda r: (TIER_RANK[r["tier"]], -(r["visible_deg"] or 0)))
    over_limit = []
    if max_names is not None and len(cand) > max_names:
        over_limit = [{"display": r["display"], "tier": r["tier"], "reason": f"この面は {max_names} 座まで"} for r in cand[max_names:]]
        cand = cand[:max_names]
    items = [{"text": r["display"], "x": X(r["azimuth_deg"]), "tier": r["tier"], "font": FONT[r["tier"]],
              "priority": r["visible_deg"] or 0.0, "row_ref": r} for r in cand]
    row_ys = [label_h - 6 - i * 26 for i in range(rows_n)]
    placed, dropped = layout_labels(items, W, row_ys)
    for p in placed:
        r = p["row_ref"]
        x = X(r["azimuth_deg"])
        y_peak = Y(r["summit_angle_deg"])
        parts.append(f'<line x1="{p["text_x"]:.1f}" y1="{p["box"]["y1"] + 1:.1f}" x2="{x:.1f}" y2="{y_peak - 3:.1f}" class="lead {r["tier"]}"/>'
                     f'<circle cx="{x:.1f}" cy="{y_peak:.1f}" r="{2.6 if r["tier"] == "主役" else 1.8}" class="dot {r["tier"]}"/>'
                     f'<text x="{p["text_x"]:.1f}" y="{p["text_y"]:.1f}" text-anchor="middle" class="nm {r["tier"]}" '
                     f'style="font-size:{p["font"]}px;font-weight:{WEIGHT[r["tier"]]}">{html.escape(r["display"])}</text>')
    hidden = [r for r in rows if az0 <= r["azimuth_deg"] <= az1 and not r["visible"]]
    for i, line in enumerate(credit_lines):
        y = H - 6 - 13 * (len(credit_lines) - 1 - i)
        parts.append(f'<text x="12" y="{y:.1f}" class="credit">{html.escape(line)}</text>')
    credit_over = [line for line in credit_lines if 12 + text_width(line, 10) > W]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" '
           f'role="img" aria-label="{html.escape(title)}">' + "".join(parts) + "</svg>")
    # 確かめの数字: 枠の中に収まっているか・名前の重なり・文字の数
    boxes = [p["box"] for p in placed]
    out_of_frame = [p["text"] for p in placed if p["box"]["x0"] < 0 or p["box"]["x1"] > W or p["box"]["y0"] < 0 or p["box"]["y1"] > H]
    out_of_frame += [f"出典の行: {line[:12]}…" for line in credit_over]
    peaks_out = [r["display"] for r in cand if not (0 <= X(r["azimuth_deg"]) <= W and 0 <= Y(r["summit_angle_deg"]) <= H)]
    sky_y = [Y(b) for s in sel for b in s["bands"] if b is not None]
    float_above = []
    for r in cand:
        near = min(sel, key=lambda s: abs(s["az"] - r["azimuth_deg"]))
        top = near["bands"][-1]
        if top is not None and r["summit_angle_deg"] - top > 0.02:
            float_above.append({"display": r["display"], "deg_above_skyline": round(r["summit_angle_deg"] - top, 3)})
    # 画面の幅に合わせて縮める図(案C)は、幅 360px のスマホで実際に見える文字の大きさ。横スクロールの図は等倍
    scale = min(1.0, PHONE_CONTENT_PX / W) if fit_to_width else 1.0
    eff = {t: round(FONT[t] * scale, 1) for t in FONT}
    eff["目盛り・出典"] = [round(11 * scale, 1), round(10 * scale, 1)]
    check = {"title": title, "width": round(W), "height": round(H), "px_per_deg": round(px_per_deg, 2), "v_exag": v_exag,
             "fit_to_width": fit_to_width, "eff_font_px_at_360": eff,
             "n_names": len(placed), "n_chars": sum(len(p["text"]) for p in placed),
             "overlaps": count_overlaps(boxes), "labels_out_of_frame": out_of_frame, "peaks_out_of_frame": peaks_out,
             "skyline_y_range": [round(min(sky_y), 1), round(max(sky_y), 1)],
             "skyline_clipped_points": sum(1 for y in sky_y if y < top_sky - 4),
             "peaks_above_skyline": float_above,
             "dropped": [{"display": d["text"], "tier": d["tier"], "reason": d["reason"]} for d in dropped] + over_limit,
             "hidden_not_drawn": [r["display"] for r in hidden],
             "shrunk": [{"display": p["text"], "font": p["font"], "tier": p["tier"]} for p in placed if p["font"] != FONT[p["tier"]]],
             # 名前と頂の位置(SVG の座標)。名前と頂の対応を数える(stage15_draw_b.py)ため。図そのものは変えない
             "label_geom": [{"display": p["text"], "tier": p["tier"], "box": {k: round(v_, 2) for k, v_ in p["box"].items()},
                             "lead_from": [round(p["text_x"], 2), round(p["box"]["y1"] + 1, 2)],
                             "peak": [round(X(p["row_ref"]["azimuth_deg"]), 2), round(Y(p["row_ref"]["summit_angle_deg"]), 2)],
                             "dot_r": 2.6 if p["tier"] == "主役" else 1.8} for p in placed]}
    return svg, check


STYLE = """
:root{--bg:#f7f8fa;--fg:#1d2733;--mut:#5b6876;--card:#fff;--line:#d8dee6;
 --L0:#2f4a5f;--L1:#55718a;--L2:#8aa2b8;--L3:#c3d0dc;--fill1:#5d7488;--ridge:#22313f;
 --main:#b4232c;--sub:#1f4f8a;--side:#3d4a57}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#11161c;--fg:#e6ebf0;--mut:#9aa7b4;--card:#18202a;--line:#2a3542;
 --L0:#9fb4c7;--L1:#7890a6;--L2:#566c80;--L3:#3a4b5b;--fill1:#6c8396;--ridge:#c9d6e2;--main:#ff7a7f;--sub:#8cb8ff;--side:#c2ccd6}}
:root[data-theme="dark"]{--bg:#11161c;--fg:#e6ebf0;--mut:#9aa7b4;--card:#18202a;--line:#2a3542;
 --L0:#9fb4c7;--L1:#7890a6;--L2:#566c80;--L3:#3a4b5b;--fill1:#6c8396;--ridge:#c9d6e2;--main:#ff7a7f;--sub:#8cb8ff;--side:#c2ccd6}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,-apple-system,"Hiragino Sans","Yu Gothic UI",sans-serif;line-height:1.6}
main{max-width:1100px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:8px 0 4px} h2{font-size:16px;margin:20px 0 6px}
p{margin:4px 0;color:var(--mut);font-size:14px}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;background:var(--card);border:1px solid var(--line);border-radius:8px;margin:8px 0}
.scroll svg{display:block;max-width:none}
.fit{max-width:600px} .fit svg{width:100%;height:auto}
polygon.L0{fill:var(--L0)} polygon.L1{fill:var(--L1)} polygon.L2{fill:var(--L2)} polygon.L3{fill:var(--L3)}
polygon.fill1{fill:var(--fill1);opacity:.35} polyline.ridge{fill:none;stroke:var(--ridge);stroke-width:1.4}
line.tick{stroke:var(--mut);stroke-width:1} text.tickt{fill:var(--mut);font-size:11px}
text.nm{fill:var(--side)} text.nm.主役{fill:var(--main)} text.nm.準主役{fill:var(--sub)}
line.lead{stroke:var(--mut);stroke-width:.7;opacity:.8} line.lead.主役{stroke:var(--main);opacity:.9}
circle.dot{fill:var(--side)} circle.dot.主役{fill:var(--main)} circle.dot.準主役{fill:var(--sub)}
text.credit{fill:var(--mut);font-size:10px}
.legend span{display:inline-block;margin-right:14px;font-size:13px}
.k{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px;vertical-align:-1px}
"""


def page(title, intro, bodies):
    return (f'<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>'
            f'<style>{STYLE}</style></head><body><main><h1>{html.escape(title)}</h1>{intro}{"".join(bodies)}'
            f'<p style="font-size:12px">{html.escape(CREDIT)}。{html.escape(DRAFT_NOTE)}。'
            f'計算で手前の山に隠れる山は出していない。木は計算に入らない。</p></main></body></html>')


def legend_html(layered):
    s = ('<p class="legend"><span style="color:var(--main);font-weight:700">主役</span>'
         '<span style="color:var(--sub);font-weight:600">準主役</span><span style="color:var(--side)">脇役</span>')
    if layered:
        s += "".join(f'<span><i class="k" style="background:var(--L{i})"></i>{html.escape(lab)}</span>'
                     for i, (_, lab) in enumerate(BANDS))
    return s + "</p>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c.DEFAULT_DATA_DIR)
    args = ap.parse_args()
    vps, base, materials, sup, prov, mapc = load_all(args.data_dir)
    shown, notes = resolve_tiers(base, materials, sup, prov, mapc)
    budget = c.TileBudget()
    rows, v, z11, z14 = compute_table(vps, base, shown, budget)
    sky, missing = layered_skyline(v, z11, z14)
    out_range = [r["display"] for r in rows if not (AZ_RANGE[0] <= r["azimuth_deg"] <= AZ_RANGE[1])]
    checks = {"notes": notes, "outside_az_range": out_range, "skyline_missing_samples": missing,
              "primary": {"cfg": PRIMARY_CFG, "height": PRIMARY_HEIGHT, "method": PRIMARY_METHOD,
                          "viewer_ele_m": v["ele_z14"]}, "drafts": {}}
    # 案A: 1 本の帯
    svgA, chA = render_panel(sky, rows, *AZ_RANGE, px_per_deg=28, v_exag=4, layered=False,
                             title="案A 1本の帯(方位180〜300°)", rows_n=4)
    introA = ('<p>雷岩から南〜北西(方位 180〜300°)を 1 枚の帯で。輪郭は 1 本の線。全体の並びが分かる。'
              '横にスクロールできます。</p>' + legend_html(False))
    with open(os.path.join(c.OUT_DIR, "draft_A.html"), "w", encoding="utf-8") as fh:
        fh.write(page("展望図の試作 案A 1本の帯", introA, [f'<div class="scroll">{svgA}</div>']))
    checks["drafts"]["A"] = [chA]
    # 案B: 遠近を重ねた図
    svgB, chB = render_panel(sky, rows, *AZ_RANGE, px_per_deg=28, v_exag=4, layered=True,
                             title="案B 遠近を重ねた図(方位180〜300°)", rows_n=4)
    introB = ('<p>距離で 4 つの層に分け、遠い層ほど薄い色で重ねた。手前の山並みの上に、奥の山がどれだけ出ているかが分かる。'
              '横にスクロールできます。</p>' + legend_html(True))
    with open(os.path.join(c.OUT_DIR, "draft_B.html"), "w", encoding="utf-8") as fh:
        fh.write(page("展望図の試作 案B 遠近を重ねた図", introB, [f'<div class="scroll">{svgB}</div>']))
    checks["drafts"]["B"] = [chB]
    # 案C: 方角ごとの 4 枚(主役と準主役を中心に 5 座まで)
    bodies, chC = [], []
    for title, a0, a1 in PANELS_C:
        # スマホの幅に合わせて作る: 横 360px に方位の幅を収め、縦は 1° が約 80px になるよう強調
        ppd = 360.0 / (a1 - a0)
        svg, ch = render_panel(sky, rows, a0, a1, px_per_deg=ppd, v_exag=max(1, round(80.0 / ppd)), layered=True,
                               title=f"案C {title}", max_names=5, rows_n=3, fit_to_width=True)
        bodies.append(f'<h2>{html.escape(title)}(方位 {a0:.0f}〜{a1:.0f}°)</h2><div class="scroll fit">{svg}</div>')
        chC.append(ch)
    introC = ('<p>4 つの方角に分け、1 枚に 5 座まで(主役 → 準主役 → 脇役の順)に絞った。スマホで 1 枚ずつ見る想定。</p>'
              + legend_html(True))
    with open(os.path.join(c.OUT_DIR, "draft_C.html"), "w", encoding="utf-8") as fh:
        fh.write(page("展望図の試作 案C 方角ごとの4枚", introC, bodies))
    checks["drafts"]["C"] = chC
    c.dump(checks, "draft_check.json")
    c.dump({"note": "図に使った山の表(雷岩から。視点の標高は z14 のセル+目の高さ1.6m)。",
            "rows": [{k: (round(v_, 4) if isinstance(v_, float) else v_) for k, v_ in r.items()} for r in rows]},
           "draft_table.json")
    for k, chs in checks["drafts"].items():
        for ch in chs:
            print(f"{ch['title']}: 名前 {ch['n_names']}(文字 {ch['n_chars']})、重なり {ch['overlaps']}、"
                  f"枠の外 {ch['labels_out_of_frame'] + ch['peaks_out_of_frame']}、出さなかった {[d['display'] for d in ch['dropped']]}、"
                  f"小さくした {[s['display'] for s in ch['shrunk']]}、幅 {ch['width']}px")
    print("範囲の外:", out_range, " 注:", notes, " 輪郭の取れなかった標本:", missing)


if __name__ == "__main__":
    main()
