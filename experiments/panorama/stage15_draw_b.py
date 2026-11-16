"""展望図の実証 段階1.5 の続き: 案B(遠近を重ねた図)の縦の強調の倍率だけを変えた版と、名前と頂の対応の確かめ。

使い方(リポジトリのルートで。stage15_draw.py の後に。通信しない。手元の標高タイルだけ):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_draw_b.py [--data-dir C:/temp/daibosatsu]

出力(out/panorama/daibosatsu/stage15/。draft_B.html(4 倍)は書き換えない):
    draft_B_x15.html・draft_B_x20.html・draft_B_x30.html  縦の強調 1.5・2・3 倍。倍率のほかは案B と同じ
    draft_B_compare.html  3 つを縦に並べたページ
    draft_B_exag_check.json  倍率ごとの名前の重なり・名前と頂の対応の数字と、右端(北西)の輪郭を作る地形
"""
from __future__ import annotations

import argparse
import html
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage15_common as c  # noqa: E402
import stage15_draw as d  # noqa: E402
import geometry as g  # noqa: E402
import mountain_terrain as mt  # noqa: E402

EXAGS = [(1.5, "x15"), (2.0, "x20"), (3.0, "x30")]
BASE_EXAG = 4          # 今の案B(draft_B.html)
LEAD_HALF_W = 0.35     # 引き出し線の太さ(0.7px)の半分。線が点に「触れる」の判定に使う


# ---------------------------------------------------------------------------
# 名前と頂の対応の数え方(テストあり)
# ---------------------------------------------------------------------------
def _orient(a, b, c_):
    v = (b[0] - a[0]) * (c_[1] - a[1]) - (b[1] - a[1]) * (c_[0] - a[0])
    return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)


def segments_cross(p1, p2, q1, q2) -> bool:
    """2 本の線分が交わるか(端の点どうしが触れるだけ・平行で重なるものは数えない)。"""
    o1, o2, o3, o4 = _orient(p1, p2, q1), _orient(p1, p2, q2), _orient(q1, q2, p1), _orient(q1, q2, p2)
    return o1 * o2 < 0 and o3 * o4 < 0


def point_segment_dist(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def segment_hits_box(a, b, box) -> bool:
    """線分が名前の枠(x0,x1,y0,y1)の中を通るか。"""
    x0, x1, y0, y1 = box["x0"], box["x1"], box["y0"], box["y1"]
    if any(x0 < p[0] < x1 and y0 < p[1] < y1 for p in (a, b)):
        return True
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return any(segments_cross(a, b, corners[i], corners[(i + 1) % 4]) for i in range(4))


def correspondence(geom: list) -> dict:
    """geom: render_panel の check["label_geom"]。名前と頂の対応が分かりにくくなる形を数える。
    - 線の交差: 2 つの名前の引き出し線が交わる
    - 線がほかの名前を通る: 引き出し線が、ほかの名前の文字の枠の中を通る
    - 線がほかの頂に触れる: 引き出し線が、ほかの山の頂の点に触れる(点の半径+線の太さの半分より近い)
    - 点の重なり: 2 つの頂の点が重なる(中心の距離 < 半径の和)
    - 寝た線: 引き出し線が水平に近い(横のずれ > 縦の長さ)。どの頂を指すか読みにくい
    """
    n = len(geom)
    segs = []
    for e in geom:
        px, py = e["peak"]
        segs.append(((e["lead_from"][0], e["lead_from"][1]), (px, py - 3.0)))
    crossings, through_label, touch_dot, dot_overlap, flat = [], [], [], [], []
    pairs = []
    for i in range(n):
        a, b = segs[i]
        if abs(a[0] - b[0]) > abs(a[1] - b[1]):
            flat.append(geom[i]["display"])
        for j in range(n):
            if i == j:
                continue
            if j > i and segments_cross(a, b, *segs[j]):
                crossings.append([geom[i]["display"], geom[j]["display"]])
            if segment_hits_box(a, b, geom[j]["box"]):
                through_label.append([geom[i]["display"], geom[j]["display"]])
            if point_segment_dist(geom[j]["peak"], a, b) < geom[j]["dot_r"] + LEAD_HALF_W:
                touch_dot.append([geom[i]["display"], geom[j]["display"]])
            if j > i:
                dist = math.hypot(geom[i]["peak"][0] - geom[j]["peak"][0], geom[i]["peak"][1] - geom[j]["peak"][1])
                pairs.append((dist, geom[i]["display"], geom[j]["display"]))
                if dist < geom[i]["dot_r"] + geom[j]["dot_r"]:
                    dot_overlap.append([geom[i]["display"], geom[j]["display"]])
    pairs.sort()
    lens = [math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in segs]
    return {"n_labels": n, "lead_crossings": crossings, "lead_through_other_label": through_label,
            "lead_touches_other_peak": touch_dot, "dot_overlaps": dot_overlap, "flat_leads": flat,
            "closest_peak_pairs_px": [[round(p[0], 1), p[1], p[2]] for p in pairs[:5]],
            "lead_len_px": {"min": round(min(lens), 1), "max": round(max(lens), 1)} if lens else None}


# ---------------------------------------------------------------------------
# 右端(北西)の輪郭を作る地形
# ---------------------------------------------------------------------------
def edge_terrain(v, z11, z14, materials, az_list, amin):
    """方位ごとに、距離の層ごとの見上げ角の最大と、それを作る地点(距離・標高・近い材料の山)。
    大菩薩嶺の山頂の方位・距離も返す(右端の盛り上がりがその尾根かを確かめるため)。"""
    obs = c.vp(v, d.PRIMARY_HEIGHT)
    obs_m = obs["ele_m"] + g.EYE_HEIGHT_M
    dists = g.sample_distances(d.SKY_MAX_M, d.SKY_STEPS, 30.0)
    rows = []
    for az in az_list:
        best = [None] * len(d.BANDS)
        for dd in dists:
            bi = next(i for i, (lim, _) in enumerate(d.BANDS) if dd <= lim)
            la, lo = mt.vincenty_direct(obs["lat"], obs["lon"], az, dd)
            h = z14(la, lo) if dd <= c.NEAR_MAX_M else z11(la, lo)
            if h is None:
                continue
            a = mt.apparent_elevation_angle_deg(obs_m, h, dd, mt.REFRACTION_K)
            if best[bi] is None or a > best[bi][0]:
                best[bi] = (a, dd, h, la, lo)
        layers = []
        for bi, b in enumerate(best):
            if b is None:
                layers.append(None)
                continue
            a, dd, h, la, lo = b
            near = sorted(((g.vincenty_inverse(la, lo, m["lat"], m["lon"])[0], m) for m in materials), key=lambda x: x[0])[:2]
            layers.append({"layer": d.BANDS[bi][1], "angle_deg": round(a, 3), "drawn": a > amin,
                           "dist_km": round(dd / 1000, 2), "ele_m": round(h),
                           "nearest_materials": [{"name": m["name"], "ele_m": m["ele_m"], "km": round(x / 1000, 1)}
                                                 for x, m in near]})
        # 図でいちばん上に見える層(手前の層ほど上に重ねて描くので、同じ見上げ角なら手前)
        top = max((i for i, b in enumerate(best) if b is not None), key=lambda i: (best[i][0], -i))
        rows.append({"az": az, "top_layer": d.BANDS[top][1], "layers": layers})
    summits = []
    for m in materials:
        if m["name"] == "大菩薩嶺":
            dm, az = g.vincenty_inverse(obs["lat"], obs["lon"], m["lat"], m["lon"])[:2]
            summits.append({"name": m["name"], "dist_km": round(dm / 1000, 2), "azimuth_deg": round(az, 1)})
    return rows, summits


def visible_px(rows, geom, ex, px_per_deg=28):
    """名前を出した山ごとの、見えている高さ(図の測り方)× 縦の 1° の px。小さい順。"""
    by = {r["display"]: r for r in rows}
    out = []
    for e in geom:
        r = by[e["display"]]
        out.append({"display": e["display"], "tier": e["tier"], "visible_deg": round(r["visible_deg"], 3),
                    "px": round(r["visible_deg"] * px_per_deg * ex, 1), "dot_diameter_px": 2 * e["dot_r"]})
    return sorted(out, key=lambda x: x["px"])


def dot_to_outline(sky, rows, geom, ex, amin, amax, px_per_deg=28):
    """名前を出した頂の点から、いちばん近い層の輪郭の線(図に描かれるもの)までの縦の px。
    点の直径より離れていると、点は同じ色の面の中にあり、頂の形としては見えない(奥の同じ層の山が高く、輪郭がそちらで決まる)。"""
    by = {r["display"]: r for r in rows}
    out = []
    for e in geom:
        r = by[e["display"]]
        near = min(sky, key=lambda s: abs(s["az"] - r["azimuth_deg"]))
        gaps = [(abs(b - r["summit_angle_deg"]) * px_per_deg * ex, i) for i, b in enumerate(near["bands"])
                if b is not None and amin <= b <= amax]
        gap, bi = min(gaps) if gaps else (None, None)
        out.append({"display": e["display"], "tier": e["tier"], "gap_px": round(gap, 1) if gap is not None else None,
                    "nearest_outline": d.BANDS[bi][1] if bi is not None else None,
                    # 上: いちばん上の輪郭より上に浮く(輪郭を 0.1° ごとに取るため、頂のマスの間で輪郭が低く描かれる)。
                    # 面の中: 輪郭より下で、同じ色の面に埋もれる
                    "where": "上" if r["summit_angle_deg"] > max(b for b in near["bands"] if b is not None) else "面の中",
                    "dot_diameter_px": 2 * e["dot_r"], "on_outline": gap is not None and gap <= 2 * e["dot_r"]})
    return sorted(out, key=lambda x: -(x["gap_px"] or 0))


def vertical_range(sky, rows, az0, az1):
    """render_panel と同じ縦の範囲(見上げ角の上と下)。"""
    sel = [s for s in sky if az0 - 1e-9 <= s["az"] <= az1 + 1e-9]
    amax = max(b for s in sel for b in s["bands"] if b is not None)
    far_min = min(s["bands"][-1] for s in sel if s["bands"][-1] is not None)
    peak_min = min([r["summit_angle_deg"] for r in rows if az0 <= r["azimuth_deg"] <= az1 and r["visible"]] or [far_min])
    return max(min(far_min - 0.6, peak_min - 0.2), amax - 4.0), amax


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c.DEFAULT_DATA_DIR)
    args = ap.parse_args()
    vps, base, materials, sup, prov, mapc = d.load_all(args.data_dir)
    shown, notes = d.resolve_tiers(base, materials, sup, prov, mapc)
    budget = c.TileBudget()
    tiles_before = budget.report()
    rows, v, z11, z14 = d.compute_table(vps, base, shown, budget)
    sky, missing = d.layered_skyline(v, z11, z14)

    def render(ex):
        return d.render_panel(sky, rows, *d.AZ_RANGE, px_per_deg=28, v_exag=ex, layered=True,
                              title="案B 遠近を重ねた図(方位180〜300°)", rows_n=4)
    out = {"notes": notes, "skyline_missing_samples": missing, "by_exag": {}}
    # 4 倍は書き出さず、今の draft_B.html の図と同じになるかだけ確かめる(倍率のほかを変えていない証拠)
    svg4, ch4 = render(BASE_EXAG)
    pB = os.path.join(c.OUT_DIR, "draft_B.html")
    if os.path.exists(pB):
        with open(pB, encoding="utf-8") as fh:
            m = re.search(r"<svg.*?</svg>", fh.read(), re.S)
        out["x4_same_as_draft_B_html"] = bool(m) and m.group(0) == svg4
    introB = ('<p>距離で 4 つの層に分け、遠い層ほど薄い色で重ねた。手前の山並みの上に、奥の山がどれだけ出ているかが分かる。'
              '横にスクロールできます。</p>' + d.legend_html(True))
    amin, amax = vertical_range(sky, rows, *d.AZ_RANGE)
    compare = []
    for ex, tag in [(BASE_EXAG, "x40")] + EXAGS:
        svg, ch = (svg4, ch4) if ex == BASE_EXAG else render(ex)
        cor = correspondence(ch["label_geom"])
        out["by_exag"][f"{ex:g}"] = {"height_px": ch["height"], "n_names": ch["n_names"], "overlaps": ch["overlaps"],
                                     "dropped": ch["dropped"], "shrunk": ch["shrunk"],
                                     "labels_out_of_frame": ch["labels_out_of_frame"],
                                     "peaks_out_of_frame": ch["peaks_out_of_frame"],
                                     "peaks_above_skyline": ch["peaks_above_skyline"],
                                     "skyline_clipped_points": ch["skyline_clipped_points"],
                                     "correspondence": cor,
                                     # 名前を出した山の「見えている高さ」を図の上の px に(縦の倍率で変わる)。
                                     # 頂の点の直径(脇役 3.6px・主役 5.2px)より小さいと、点で頂の盛り上がりが隠れる
                                     "visible_height_px_smallest": visible_px(rows, ch["label_geom"], ex)[:5],
                                     "dot_off_outline": [x for x in dot_to_outline(sky, rows, ch["label_geom"], ex, amin, amax)
                                                         if not x["on_outline"]]}
        if ex == BASE_EXAG:
            continue
        title = f"展望図の試作 案B 遠近を重ねた図(縦の強調 {ex:g} 倍)"
        with open(os.path.join(c.OUT_DIR, f"draft_B_{tag}.html"), "w", encoding="utf-8") as fh:
            fh.write(d.page(title, introB, [f'<div class="scroll">{svg}</div>']))
        # 3 つを 1 つの横スクロールの中に入れ、同じ方位を同時に見比べられるようにする。倍率の札は左に貼り付けて、スクロールしても見える
        compare.append(f'<div class="cmp-row"><div class="cmp-tag">縦の強調 {ex:g} 倍(高さ {ch["height"]}px)</div>{svg}</div>')
    introC = ('<style>.cmp-row{width:max-content;border-top:1px solid var(--line);padding-top:4px}.cmp-row:first-child{border-top:0}'
              '.cmp-tag{position:sticky;left:0;display:inline-block;padding:2px 10px;margin:4px 0 0 4px;font-size:15px;'
              'font-weight:700;background:var(--card);border:1px solid var(--line);border-radius:6px}</style>'
              '<p>案B の縦の強調の倍率だけを変えた 3 つを、上から 1.5 倍・2 倍・3 倍の順に並べた。'
              '色・層の分け方・名前の大きさは案B(4 倍、draft_B.html)と同じ。'
              '3 つは一緒に横にスクロールするので、同じ方位を上下で見比べられます。</p>' + d.legend_html(True))
    with open(os.path.join(c.OUT_DIR, "draft_B_compare.html"), "w", encoding="utf-8") as fh:
        fh.write(d.page("展望図の試作 案B 縦の強調の比べ", introC, [f'<div class="scroll">{"".join(compare)}</div>']))
    # 右端(北西)の輪郭
    az_list = [round(286.0 + 0.5 * i, 1) for i in range(29)]
    edge, summits = edge_terrain(v, z11, z14, materials + sup, az_list, amin)
    out["edge_nw"] = {"note": "方位 286〜300°。drawn は図の縦の範囲(下端の見上げ角)より上か。層は手前からの累積でなく、その層の距離だけの最大",
                      "figure_angle_range_deg": [round(amin, 3), round(amax, 3)], "daibosatsu_summit": summits,
                      "rows": edge}
    out["tiles"] = {"before": tiles_before, "after": budget.report()}   # 通信しないので同じになるはず
    c.dump(out, "draft_B_exag_check.json")
    print("4 倍の図が draft_B.html と同じ:", out.get("x4_same_as_draft_B_html"))
    for k, e in out["by_exag"].items():
        cor = e["correspondence"]
        print(f"{k} 倍: 高さ {e['height_px']}px 名前 {e['n_names']} 重なり {e['overlaps']} 出さなかった {[x['display'] for x in e['dropped']]} "
              f"線の交差 {len(cor['lead_crossings'])} 線が名前を通る {len(cor['lead_through_other_label'])} "
              f"線が他の頂に触れる {len(cor['lead_touches_other_peak'])} 点の重なり {len(cor['dot_overlaps'])} "
              f"寝た線 {len(cor['flat_leads'])} 見えている高さの最小 {e['visible_height_px_smallest'][0]['px']}px 点が輪郭から離れる {[(x['display'], x['where'], x['gap_px']) for x in e['dot_off_outline']]} 近い頂 {cor['closest_peak_pairs_px'][:2]} 頂が輪郭の上 {len(e['peaks_above_skyline'])}")
    print("大菩薩嶺:", summits, " 図の見上げ角の範囲:", round(amin, 2), round(amax, 2))
    for r in edge[::4]:
        print(r["az"], r["top_layer"], [(L["layer"], L["angle_deg"], L["dist_km"], L["drawn"]) for L in r["layers"] if L])


if __name__ == "__main__":
    main()
