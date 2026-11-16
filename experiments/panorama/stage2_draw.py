"""展望図の実証 段階2: 遠近を重ねた展望図(段階1.5 の案B が土台)の本番の形を描く部品(通信しない)。

段階1.5 から変えたところ(指示書 8 章):
- 距離の層を細かくし(DEFAULT_BANDS)、色の濃さを距離で連続に変える(近いほど濃く、遠いほど薄い)。
  4 層だと、10〜30km の層が図でいちばん濃い色になる方位で、18km 先の山並みが手前の尾根に見えたため。
- 百名山(大)と 76 座(中)は、見えていれば(きわどいを含む)必ず名前を出す。段を増やす → 横にずらして引き出し線 →
  文字を少し小さく、の順で収め、それでも収まらなければ「収まらなかった」として返す(削らない)。削るのは小だけ。
- 名前を出す山のうち、頂が自分の層の輪郭の線より下に埋もれる山は、その山の距離の前後(RIDGE_DIST_FRAC)の地形だけで
  輪郭を取り、山頂の左右(RIDGE_HALF_DEG)に、その山の稜線を 1 本、層の色より少し濃い線で描く。
- 頂の点が輪郭から浮く件: 点のある方位の輪郭を細かい刻み(PEAK_AZ_FINE)で取り直し、点を輪郭の高さに合わせる
  (下げた量を記録する)。輪郭より下の点(埋もれる山)は動かさず、その山の稜線の高さに合わせる。
- 視点から NEAR_BAND_M 以内の地形(自分の立つ尾根)は、斜線の模様で、遠くの山と分けて描く。
- 方位の目盛り(16 方位の 8 つ)・縦の強調の倍率・出典・「試作」の表示。
"""
from __future__ import annotations

import html
import math

import numpy as np

import stage2_common as c
import stage15_draw as d15
import stage15_draw_b as db

SKY_STEPS = ((3000.0, 10.0), (30000.0, 50.0), (70000.0, 150.0), (float("inf"), 300.0))   # 3〜30km を 100m にすると近い山の頂を飛ばした
DEFAULT_BANDS = [3000.0, 10000.0, 20000.0, 35000.0, 60000.0, 100000.0, 150000.0, 200000.0]
NEAR_BAND_M = 3000.0
RIDGE_DIST_FRAC = (0.15, 0.05)   # その山までの距離の手前 15%〜奥 5%(奥を広く取ると、奥の高い地形で稜線が埋まる)
RIDGE_HALF_DEG = 3.0
RIDGE_STEP_DEG = 0.05
BURIED_DEG = 0.02          # 自分の層の輪郭より、これ以上下にある頂は「埋もれる」
SNAP_MAX_DEG = 0.15        # 点を輪郭に合わせるのは、この差までの浮き(それより大きければ動かさず記録)
SNAP_MAX_M = 40.0          # または、浮きを山頂の距離で m に直して 40m 以内(近い山。材料の標高と標高タイルのマスの差の範囲)
PEAK_AZ_FINE = 0.01
FONT = {"大": 16, "中": 13, "小": 11}
MIN_FONT = {"大": 13, "中": 11, "小": 9}
WEIGHT = {"大": 700, "中": 600, "小": 400}
DOT_R = {"大": 2.8, "中": 2.2, "小": 1.7}
MAX_SHIFT = {"大": 90.0, "中": 90.0, "小": 24.0}
DIR8 = {0: "北", 45: "北東", 90: "東", 135: "南東", 180: "南", 225: "南西", 270: "西", 315: "北西", 360: "北"}
CREDIT = "国土地理院(標高タイル、日本の主な山岳標高)をもとに作成"
DRAFT_NOTE = "試作"
MARGINAL_MARK = "◇"


# ---------------------------------------------------------------------------
# 輪郭(方位ごと・距離の層ごと)
# ---------------------------------------------------------------------------
def band_skyline(viewer, elev, az_list, bands=DEFAULT_BANDS, steps=SKY_STEPS, start_m=30.0, max_m=None):
    """方位ごとに、距離の層ごとの見上げ角の最大(手前からの累積)と、それを作る地形の距離。
    返り値: ang[n_az, n_band]・dist[n_az, n_band]・missing(欠けた標本の数)。"""
    import geometry as g
    max_m = max_m or bands[-1]
    ds = np.asarray(g.sample_distances(max_m, steps, start_m))
    az = np.asarray(az_list, dtype=float)
    obs_m = viewer["ele_m"] + 1.6
    band_of = np.searchsorted(np.asarray(bands), ds, side="left")
    n_b = len(bands)
    ang_out = np.full((len(az), n_b), np.nan)
    dist_out = np.full((len(az), n_b), np.nan)
    missing = 0
    CH = max(1, 400000 // len(ds))
    for s in range(0, len(az), CH):
        A = az[s:s + CH]
        AA, DD = np.meshgrid(A, ds, indexing="ij")
        la, lo = c.dest_points(viewer["lat"], viewer["lon"], AA.ravel(), DD.ravel())
        h = elev.at(la, lo, DD.ravel()).reshape(AA.shape)
        missing += int(np.isnan(h).sum())
        ang = c.angle_deg(obs_m, h, DD)
        ang = np.where(np.isnan(ang), -np.inf, ang)
        for b in range(n_b):
            sub = np.where(band_of[None, :] <= b, ang, -np.inf)
            j = np.argmax(sub, axis=1)
            v = sub[np.arange(len(A)), j]
            ang_out[s:s + len(A), b] = np.where(np.isfinite(v), v, np.nan)
            dist_out[s:s + len(A), b] = np.where(np.isfinite(v), ds[j], np.nan)
    return ang_out, dist_out, missing


def ridge_line(viewer, elev, az0, dist_m, half_deg=RIDGE_HALF_DEG, frac=RIDGE_DIST_FRAC, step=RIDGE_STEP_DEG):
    """その山までの距離の前後(手前 frac[0]・奥 frac[1])にある地形だけで取った輪郭。返り値: [(方位, 見上げ角)]。"""
    azs = np.arange(az0 - half_deg, az0 + half_deg + 1e-9, step)
    lo_d, hi_d = dist_m * (1 - frac[0]), dist_m * (1 + frac[1])
    st = max(20.0, dist_m / 1500.0)
    ds = np.arange(lo_d, hi_d + 1e-9, st)
    AA, DD = np.meshgrid(azs, ds, indexing="ij")
    la, lo = c.dest_points(viewer["lat"], viewer["lon"], AA.ravel(), DD.ravel())
    h = elev.at(la, lo, DD.ravel()).reshape(AA.shape)
    ang = c.angle_deg(viewer["ele_m"] + 1.6, h, DD)
    ang = np.where(np.isnan(ang), -np.inf, ang)
    top = ang.max(axis=1)
    return [(float(a), float(t)) for a, t in zip(azs, top) if np.isfinite(t)]


def band_color(i, n, dark):
    """距離の層 i(0 が手前)の色。手前ほど濃く、遠いほど薄い(どの方位でも同じ順)。"""
    t = i / max(1, n - 1)
    if dark:
        l0, l1 = 62.0, 24.0       # 暗い画面: 手前ほど明るく(前に出る)、遠いほど背景に近い
    else:
        l0, l1 = 30.0, 84.0
    lum = l0 + (l1 - l0) * t
    return f"hsl(208 {22 + 8 * (1 - t):.0f}% {lum:.0f}%)"


# ---------------------------------------------------------------------------
# 名前の置き方(大・中は削らない)
# ---------------------------------------------------------------------------
def layout(items, width, row_ys, *, gap=3.0):
    """items: [{"text","x","tier","prio"}]。格の高い順に置く。各段で、まず真上、だめなら左右にずらす。
    なお置けなければ文字を 1px ずつ小さくする。大・中で置けなかったものは unplaced、小は dropped。"""
    placed, unplaced, dropped = [], [], []
    order = sorted(items, key=lambda it: (0 if it["tier"] == "大" else 1 if it["tier"] == "中" else 2, -it["prio"]))

    def seg(p):
        return ((p["text_x"], p["box"]["y1"] + 1), (p["x"], p["py"] - 3))

    def clean(box, cx, it):
        """引き出し線が、ほかの線と交わらず、ほかの名前を通らず、ほかの線が新しい名前を通らない。"""
        if "py" not in it:
            return True
        s = ((cx, box["y1"] + 1), (it["x"], it["py"] - 3))
        for p in placed:
            ps = seg(p)
            if db.segments_cross(s[0], s[1], ps[0], ps[1]) or db.segment_hits_box(s[0], s[1], p["box"]) \
                    or db.segment_hits_box(ps[0], ps[1], box):
                return False
        return True
    for it in order:
        done = False
        for strict in (True, False):
            font = FONT[it["tier"]]
            while True:
                w = d15.text_width(it["label"], font) + (font * 0.6 if it.get("marginal") else 0)
                shifts = [0.0]
                k = 6.0
                while k <= MAX_SHIFT[it["tier"]]:
                    shifts += [k, -k]
                    k += 6.0
                # 横にずらすより先に、上の段へ積む(引き出し線が寝ないように)。ずらす量を少しずつ増やす
                for sh in shifts:
                    for r, y in enumerate(row_ys):
                        cx = it["x"] + sh
                        x0 = min(max(cx - w / 2, 2.0), width - 2.0 - w)
                        box = {"x0": x0, "x1": x0 + w, "y0": y - font, "y1": y + 3}
                        if all(not d15.boxes_overlap(box, p["box"], gap) for p in placed) and                                 (not strict or clean(box, x0 + w / 2, it)):
                            placed.append({**it, "row": r, "font": font, "box": box, "text_x": x0 + w / 2, "text_y": y,
                                           "shift": round(x0 + w / 2 - it["x"], 1), "strict": strict})
                            done = True
                            break
                    if done:
                        break
                if done or font - 1 < MIN_FONT[it["tier"]]:
                    break
                font -= 1
            if done:
                break
            if it["tier"] == "小":      # 小は、交わらない置き場所が無ければ出さない
                break
        if not done:
            (dropped if it["tier"] == "小" else unplaced).append(it)
    return placed, unplaced, dropped


# ---------------------------------------------------------------------------
# 図
# ---------------------------------------------------------------------------
def render(sky, peaks, *, az0, az1, px_per_deg, v_exag, title, bands=DEFAULT_BANDS, near_label=None,
           min_rows=3, max_rows=12, note=""):
    """sky: {"az": [...], "ang": [n_az, n_band], "dist": [...]}。peaks: 名前を出す候補
    [{"label","tier","marginal","az","angle","dist_km","buried","ridge","snap_deg"}]。返り値 (svg, check)。"""
    az = np.asarray(sky["az"])
    ang = np.asarray(sky["ang"])
    n_b = ang.shape[1]
    W = (az1 - az0) * px_per_deg + 40

    def X(a):
        return 20 + (a - az0) * px_per_deg
    far = ang[:, 1:] if n_b > 1 else ang
    finite = far[np.isfinite(far)]
    amax = float(np.nanmax(ang[:, -1]))
    top_far = ang[:, -1]
    far_min = float(np.nanmin(top_far))
    peak_min = min([p["draw_angle"] for p in peaks] or [far_min])
    amin = min(max(far_min - 0.6, amax - 4.0), peak_min - 0.25)   # 名前を出す山の点は必ず入れる
    px_v = px_per_deg * v_exag
    # 名前を出す。段の数は、大・中が全部入り、引き出し線の交わりが無くなるまで増やす
    res = None
    for rows_n in range(min_rows, max_rows + 1):
        label_h = 24 * rows_n + 14
        row_ys = [label_h - 6 - i * 24 for i in range(rows_n)]
        ts = label_h + 8
        items = [{"label": p["label"], "x": X(p["az"]), "py": ts + (amax - p["draw_angle"]) * px_v, "tier": p["tier"],
                  "prio": p.get("prio", 0.0), "marginal": p.get("marginal", False), "ref": p} for p in peaks]
        placed, unplaced, dropped = layout(items, W, row_ys)
        loose = sum(1 for p_ in placed if not p_["strict"]) + len(dropped)
        if res is None or (len(unplaced), loose) < (len(res[3]), res[5]):
            res = (rows_n, label_h, placed, unplaced, dropped, loose)
        if not unplaced and loose == 0:
            break
        # 大・中が全部入ってから、段を 3 つ足しても線の交わりが減らなければ打ち切る(名前の多い図で時間がかかるため)
        if not res[3] and rows_n - res[0] >= 3:
            break
    rows_n, label_h, placed, unplaced, dropped, _ = res
    top_sky = label_h + 8
    H = top_sky + (amax - amin) * px_v + 56

    def Y(a):
        return top_sky + (amax - a) * px_v
    bottom = H - 44
    parts = ['<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
             '<rect width="6" height="6" class="nearbg"/><line x1="0" y1="0" x2="0" y2="6" class="nearln"/></pattern></defs>']
    for bi in range(n_b - 1, -1, -1):
        ys = np.where(np.isfinite(ang[:, bi]), np.clip(Y(ang[:, bi]), top_sky - 4, bottom), bottom)
        pts = " ".join(f"{X(a):.1f},{y:.1f}" for a, y in zip(az, ys))
        poly = f"{X(az[0]):.1f},{bottom:.1f} {pts} {X(az[-1]):.1f},{bottom:.1f}"
        cls = "near" if bands[bi] <= NEAR_BAND_M else f"B{bi}"
        parts.append(f'<polygon points="{poly}" class="{cls}"/>')
    # 埋もれる山の稜線
    for p in peaks:
        if p.get("ridge"):
            pts = " ".join(f"{X(a):.1f},{min(Y(v), bottom):.1f}" for a, v in p["ridge"])
            parts.append(f'<polyline points="{pts}" class="ridge R{p["band"]}"/>')
    # 方位の目盛り
    for a in range(int(math.ceil(az0)), int(math.floor(az1)) + 1):
        if a % 5:
            continue
        x = X(a)
        lab = DIR8.get(a % 360 if a != 360 else 360)
        parts.append(f'<line x1="{x:.1f}" y1="{bottom:.1f}" x2="{x:.1f}" y2="{bottom + (9 if lab else 4):.1f}" class="tick"/>')
        if a % 10 == 0 or lab:
            text = f'{html.escape(lab) + " " if lab else ""}{a % 360}°'
            anchor = "middle"
            if a == int(math.ceil(az0)):
                anchor, x = "start", x - 2
            elif a == int(math.floor(az1)):
                anchor, x = "end", x + 2
            parts.append(f'<text x="{x:.1f}" y="{bottom + 21:.1f}" class="tickt{" dir" if lab else ""}" text-anchor="{anchor}">{text}</text>')
    geom = []
    for pl in placed:
        p = pl["ref"]
        x, yp = X(p["az"]), Y(p["draw_angle"])
        t = p["tier"]
        mark = (f'<tspan class="mk" style="font-size:{pl["font"] * 0.6:.1f}px">{MARGINAL_MARK}</tspan>'
                if p.get("marginal") else "")
        tip = html.escape(p.get("title", p["label"]))
        parts.append(f'<g><title>{tip}</title><line x1="{pl["text_x"]:.1f}" y1="{pl["box"]["y1"] + 1:.1f}" x2="{x:.1f}" '
                     f'y2="{yp - 3:.1f}" class="lead {t}"/><circle cx="{x:.1f}" cy="{yp:.1f}" r="{DOT_R[t]}" class="dot {t}"/>'
                     f'<text x="{pl["text_x"]:.1f}" y="{pl["text_y"]:.1f}" text-anchor="middle" class="nm {t}" '
                     f'style="font-size:{pl["font"]}px;font-weight:{WEIGHT[t]}">{html.escape(p["label"])}{mark}</text></g>')
        geom.append({"display": p["label"], "tier": t, "box": pl["box"], "lead_from": [pl["text_x"], pl["box"]["y1"] + 1],
                     "peak": [x, yp], "dot_r": DOT_R[t]})
    for a_from, a_to, text in (near_label or []):
        parts.append(f'<text x="{X((a_from + a_to) / 2):.1f}" y="{bottom - 8:.1f}" text-anchor="middle" class="nearlab">{html.escape(text)}</text>')
    cred = f"出典: {CREDIT}。{DRAFT_NOTE}。縦は横の {v_exag:g} 倍に強調。{note}"
    parts.append(f'<text x="12" y="{H - 8:.1f}" class="credit">{html.escape(cred)}</text>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" '
           f'role="img" aria-label="{html.escape(title)}">' + "".join(parts) + "</svg>")
    corr = db.correspondence(geom) if geom else {}
    boxes = [pl["box"] for pl in placed]
    check = {"title": title, "width": round(W), "height": round(H), "rows": rows_n, "v_exag": v_exag,
             "px_per_deg": px_per_deg, "angle_range": [round(amin, 3), round(amax, 3)],
             "n_names": len(placed), "by_tier": {t: sum(1 for pl in placed if pl["tier"] == t) for t in FONT},
             "overlaps": d15.count_overlaps(boxes),
             "unplaced_big_mid": [it["label"] for it in unplaced], "dropped_small": [it["label"] for it in dropped],
             "shrunk": [{"label": pl["label"], "font": pl["font"]} for pl in placed if pl["font"] != FONT[pl["tier"]]],
             "shifted": [{"label": pl["label"], "px": pl["shift"]} for pl in placed if abs(pl["shift"]) > 1],
             "labels_out_of_frame": [pl["label"] for pl in placed if pl["box"]["x0"] < 0 or pl["box"]["x1"] > W],
             "peaks_below_frame": [p["label"] for p in peaks if Y(p["draw_angle"]) > bottom],
             "credit_fits": 12 + d15.text_width(cred, 10) <= W,
             "correspondence": {k: (len(v) if isinstance(v, list) else v) for k, v in corr.items()},
             "correspondence_detail": {k: v for k, v in corr.items() if isinstance(v, list) and v and k != "closest_peak_pairs_px"}}
    return svg, check


def style(n_bands, bands=DEFAULT_BANDS):
    lv = "".join(f"--B{i}:{band_color(i, n_bands, False)};--R{i}:{band_color(max(0, i - 2), n_bands, False)};" for i in range(n_bands))
    dv = "".join(f"--B{i}:{band_color(i, n_bands, True)};--R{i}:{band_color(max(0, i - 2), n_bands, True)};" for i in range(n_bands))
    rules = "".join(f"polygon.B{i}{{fill:var(--B{i})}}polyline.R{i}{{stroke:var(--R{i})}}" for i in range(n_bands))
    dark_vars = ("--bg:#11161c;--fg:#e6ebf0;--mut:#9aa7b4;--card:#18202a;--line:#2a3542;"
                 "--main:#ff7a7f;--sub:#8cb8ff;--side:#c2ccd6;--nearbg:#7d6a52;--nearln:#5c4d3b;" + dv)
    base = (":root{--bg:#f7f8fa;--fg:#1d2733;--mut:#5b6876;--card:#fff;--line:#d8dee6;--main:#b4232c;--sub:#1f4f8a;"
            "--side:#3d4a57;--nearbg:#6b5a45;--nearln:#4a3d2e;" + lv + "}\n"
            '@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){' + dark_vars + "}}\n"
            ':root[data-theme="dark"]{' + dark_vars + "}\n" + rules + "\n")
    base += """
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,-apple-system,"Hiragino Sans","Yu Gothic UI",sans-serif;line-height:1.6}
main{max-width:1100px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:8px 0 4px} h2{font-size:16px;margin:20px 0 6px}
p{margin:4px 0;color:var(--mut);font-size:14px}
table{border-collapse:collapse;font-size:13px;margin:8px 0;width:100%} td,th{border-bottom:1px solid var(--line);padding:4px 6px;text-align:left}
a{color:var(--sub)}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;background:var(--card);border:1px solid var(--line);border-radius:8px;margin:8px 0}
.scroll svg{display:block;max-width:none}
polygon.near{fill:url(#hatch)} rect.nearbg{fill:var(--nearbg)} line.nearln{stroke:var(--nearln);stroke-width:2}
polyline.ridge{fill:none;stroke-width:1.6}
line.tick{stroke:var(--mut);stroke-width:1} text.tickt{fill:var(--mut);font-size:11px} text.tickt.dir{fill:var(--fg);font-weight:600}
text.nm{fill:var(--side)} text.nm.大{fill:var(--main)} text.nm.中{fill:var(--sub)} tspan.mk{fill:var(--mut)}
line.lead{stroke:var(--mut);stroke-width:.7;opacity:.8} line.lead.大{stroke:var(--main);opacity:.9}
circle.dot{fill:var(--side)} circle.dot.大{fill:var(--main)} circle.dot.中{fill:var(--sub)}
text.credit{fill:var(--mut);font-size:10px} text.nearlab{fill:#fff;font-size:11px;paint-order:stroke;stroke:#0006;stroke-width:3px}
.legend span{display:inline-block;margin-right:14px;font-size:13px}
.k{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px;vertical-align:-1px}
"""
    return base


def legend(bands=DEFAULT_BANDS, has_near=True):
    s = ('<p class="legend"><span style="color:var(--main);font-weight:700">日本百名山</span>'
         '<span style="color:var(--sub);font-weight:600">ヤマビヨリの 76 座</span><span style="color:var(--side)">そのほか(見つけやすい山)</span>'
         f'<span>{MARGINAL_MARK} 見えるかどうかが境目の山</span></p><p class="legend">')
    prev = 0
    for i, b in enumerate(bands):
        if b <= NEAR_BAND_M:
            if has_near:
                s += f'<span><i class="k" style="background:var(--nearbg)"></i>{b / 1000:g}km まで(足もと)</span>'
        else:
            s += f'<span><i class="k" style="background:var(--B{i})"></i>{prev / 1000:g}〜{b / 1000:g}km</span>'
        prev = b
    return s + "</p>"


def page(title, intro, bodies, n_bands, footer=""):
    return (f'<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>'
            f'<style>{style(n_bands)}</style></head><body><main><h1>{html.escape(title)}</h1>{intro}{"".join(bodies)}'
            f'<p style="font-size:12px">出典: {html.escape(CREDIT)}。{html.escape(DRAFT_NOTE)}。'
            f'計算で手前の山に隠れる山は名前を出していない。木・建物は計算に入らない。{footer}</p></main></body></html>')
