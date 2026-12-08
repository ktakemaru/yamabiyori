"""ビヨリの地図を描く部品(Python の標準ライブラリだけ。通信しない。同じ入力なら同じ出力)。

正本はビヨリコンシェル(ktakemaru/biyori-concierge)の concierge/map.py・concierge/map_html.py(commit 791061d、PR #34)。
「各ビヨリは単体で動く」方針なので、コンシェルから読み込まず、描く部分だけを 2026-12-08 に写した。
写したもの: マークの絵(山・星空・出発地)、色、縦横の比、位置の計算、陸地の形の描き方、文字の幅の目安、ラベルの置き方、
近すぎるマークを離す計算、マークを縮めて縁を付ける描き方、雲のマス。
写していないもの: 資料・棚から置く場所を集める部分(コンシェルだけのもの)。
正本と違う所: (1) 枠は、渡した点が全部入るようにいつも計算で決める。(2) 近すぎるマークを離す計算は、枠を引数で受け取る
(正本は動かない図(幅 680)の枠で位置を直すので、幅 380 の図ではマークがずれる)。
見た目(マークの絵・色・比)が正本と同じかは tests/test_biyori_map_copy.py が確かめる(fingerprint)。説明は docs/report-map.md。"""
import hashlib
import json
import math
from html import escape
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
SOURCE = {"repo": "ktakemaru/biyori-concierge", "commit": "791061d", "copied_on": "2026-12-08"}

W, H = 380, 416                                   # 図の大きさ(正本の動かせる地図と同じ)
FX0, FX1, FY0, FY1 = 10.0, 370.0, 8.0, 408.2      # 枠(角の丸み 8)
ASPECT = 111.0 / 90.4                             # 緯度 1 度の長さ ÷ 経度 1 度の長さ(正本の見本の比)
K_MAX = (FX1 - FX0) / 3.7                         # 経度 1 度の幅の上限(正本の既定の枠 = 経度 3.7 度ぶん。点が少ないときに寄りすぎない)
PAD_DEG = 0.12                                    # 枠の外側のゆとり(度。仮置き)

SEA, LAND, COAST = "#D6E8F5", "#F4F1E6", "#8F8C7E"
RING, INK, TEXT = "#7A8FA6", "#5F5E5A", "#2C2C2A"
CLOUD, HATCH = "#7C8FB0", "#5F5E5A"
RIM = {"注意": "#EF9F27", "警戒": "#D9482B", "危険": "#D9482B"}

CELL_DEG = 0.25                                   # 雲のマスの大きさ(度。ECMWF の格子と同じ切り方)
CLOUD_LOW_PCT, CLOUD_MANY_PCT = 30, 60            # 雲の 3 段階の境(30 % 未満 = 塗らない、30〜60 % = 半分ほど、60 % 以上 = 多い)
CLOUD_OPACITY = {1: 0.34, 2: 0.66}

MARKS = {
    "mountain": '<circle r="12" fill="#FFFFFF" stroke="#5F5E5A" stroke-width="1"/><path d="M-9,6 L-3,-7 L1,0 L4,-4 L9,6 Z" fill="#4E8A6A"/><path d="M-3,-7 L-1.4,-4.2 L-2.6,-5 L-3.4,-3.9 L-4.8,-3.1 Z" fill="#FFFFFF" stroke="#4E8A6A" stroke-width="0.4"/>',
    "stars": '<circle r="12" fill="#26215C" stroke="#26215C" stroke-width="1"/><polygon points="0.0,-7.5 1.9,-2.6 7.1,-2.3 3.0,1.0 4.4,6.1 0.0,3.2 -4.4,6.1 -3.0,1.0 -7.1,-2.3 -1.9,-2.6" fill="#F6C945"/>',
    "origin": '<circle r="6" fill="#FFFFFF" stroke="#2C2C2A" stroke-width="1.5"/><circle r="2.2" fill="#2C2C2A"/>',
}


def fingerprint(marks=None, colors=None, aspect=None):
    """見た目の決まり(マークの絵・色・比)を 1 つの文字列にした sha256。正本と写しが同じかを確かめるのに使う。"""
    marks = MARKS if marks is None else marks
    colors = [SEA, LAND, COAST, RING, INK, TEXT, CLOUD, HATCH, RIM] if colors is None else colors
    doc = {"marks": {k: marks[k] for k in ("mountain", "stars", "origin")}, "colors": colors, "aspect": ASPECT if aspect is None else aspect}
    return hashlib.sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def f1(v):
    return f"{v:.1f}"


class Frame:
    """位置の計算(正本と同じ式)。渡した点 [(緯度, 経度)…] が全部、枠の中(margin ピクセルぶん内側)に入るように決める。"""

    def __init__(self, pts, pad_deg=PAD_DEG, margin=0.0):
        pts = list(pts)
        if not pts:
            raise ValueError("枠を決める点がありません")
        w, h = (FX1 - FX0) - 2 * margin, (FY1 - FY0) - 2 * margin
        a, b = min(p[1] for p in pts) - pad_deg, max(p[1] for p in pts) + pad_deg
        s, n = min(p[0] for p in pts) - pad_deg, max(p[0] for p in pts) + pad_deg
        self.k = min(w / (b - a), h / ((n - s) * ASPECT), K_MAX)
        cx, cy = (a + b) / 2, (s + n) / 2
        self.lon0 = cx - (FX1 - FX0) / (2 * self.k)
        self.lat0 = cy + (FY1 - FY0) / (2 * self.k * ASPECT)

    def xy(self, lat, lon):
        return FX0 + (lon - self.lon0) * self.k, FY0 + (self.lat0 - lat) * self.k * ASPECT

    def inside(self, lat, lon, m=0.0):
        x, y = self.xy(lat, lon)
        return FX0 + m <= x <= FX1 - m and FY0 + m <= y <= FY1 - m

    def bounds(self):
        """→ (経度の西, 経度の東, 緯度の南, 緯度の北)。"""
        return self.lon0, self.lon0 + (FX1 - FX0) / self.k, self.lat0 - (FY1 - FY0) / (self.k * ASPECT), self.lat0

    def km_px(self):
        return self.k / 90.4                      # 1 km の長さ(ピクセル)


def _load(name, key, path=None):
    p = Path(path) if path else DATA / name
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get(key), list) or not isinstance(d.get("bbox"), list):
        return None
    return d


def load_land(path=None):
    """陸地の形(data/land.json)。無い・読めないときは None(背景なしの模式図にする)。"""
    return _load("land.json", "rings", path)


def load_cities(path=None):
    """都市の点(data/cities.json)の一覧。無い・読めないときは []。"""
    d = _load("cities.json", "cities", path)
    return d["cities"] if d else []


def land_covers(land, fr):
    """枠が、陸地のデータの範囲に収まっているか(収まらないときは、背景なしにする。正本と同じ決まり)。"""
    if not land:
        return False
    a, b, s, n = fr.bounds()
    bx = land["bbox"]
    return bx[0] <= a and b <= bx[2] and bx[1] <= s and n <= bx[3]


def land_path_d(land, fr):
    """陸地の輪 → path の d(全部を描き、clipPath で枠に切り抜く)。枠から完全に外れる輪は省く。"""
    out = []
    for ring in land["rings"]:
        pts = [fr.xy(lat, lon) for lon, lat in ring]
        if len(pts) < 3:
            continue
        if max(p[0] for p in pts) < FX0 or min(p[0] for p in pts) > FX1 or max(p[1] for p in pts) < FY0 or min(p[1] for p in pts) > FY1:
            continue
        out.append("M" + " L".join(f"{f1(x)},{f1(y)}" for x, y in pts) + " Z")
    return " ".join(out)


def text_w(s, px):
    """文字の幅の目安(全角 1 字 = px、半角 = 0.6 px)。重なりの判定だけに使う。"""
    return sum(px if ord(ch) > 0x2E7F else px * 0.6 for ch in s)


def overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def spread(pts, fixed, min_px, bounds, rounds=120):
    """マークの中心が min_px より近い組を、互いに離す向きにずらす(決まった順で。同じ入力なら同じ結果)。
    pts: [[x, y]…](動かす)、fixed: [[x, y]…](出発地など、動かさない)、bounds: (x0, x1, y0, y1)(この中に収める)。"""
    lo_x, hi_x, lo_y, hi_y = bounds
    for _ in range(rounds):
        moved = False
        allp = [(p, True) for p in pts] + [(p, False) for p in fixed]
        for i in range(len(allp)):
            for j in range(i + 1, len(allp)):
                (a, ma), (b, mb) = allp[i], allp[j]
                if not (ma or mb):
                    continue
                dx, dy = b[0] - a[0], b[1] - a[1]
                dist = math.hypot(dx, dy)
                if dist >= min_px - 1e-6:
                    continue
                if dist < 1e-6:                   # 同じ位置: 決まった向き(右下)に離す
                    dx, dy, dist = 1.0, 0.6, math.hypot(1.0, 0.6)
                push = (min_px - dist) / (2 if ma and mb else 1)
                ux, uy = dx / dist, dy / dist
                if ma:
                    a[0], a[1] = a[0] - ux * push, a[1] - uy * push
                if mb:
                    b[0], b[1] = b[0] + ux * push, b[1] + uy * push
                moved = True
        for p in pts:
            p[0], p[1] = min(max(p[0], lo_x), hi_x), min(max(p[1], lo_y), hi_y)
        if not moved:
            break
    return pts


def place_label(x, y, label, r, taken, px=11):
    """ラベルを、右 → 左 → 上 → 下の順に、ほかのマーク・ラベル(taken の箱)と重ならず、枠の中に入る所へ置く。
    → (x, y, text-anchor, 箱)。どこにも置けなければ None(名前を出さない)。"""
    w, h = text_w(label, px), px * 1.2
    g = r + 3
    cands = [(x + g, y + px * 0.35, "start", (x + g, y - h / 2, x + g + w, y + h / 2)),
             (x - g, y + px * 0.35, "end", (x - g - w, y - h / 2, x - g, y + h / 2)),
             (x, y - g - 1, "middle", (x - w / 2, y - g - 1 - h * 0.8, x + w / 2, y - g - 1 + h * 0.2)),
             (x, y + g + 1 + px * 0.8, "middle", (x - w / 2, y + g + 1, x + w / 2, y + g + 1 + h))]
    for cx, cy, anchor, box in cands:
        if FX0 <= box[0] and box[2] <= FX1 and FY0 <= box[1] and box[3] <= FY1 and not any(overlap(box, o) for o in taken):
            return cx, cy, anchor, box
    return None


def cell_id(lat, lon, cell=CELL_DEG):
    """緯度・経度 → その点が入る雲のマスの名前(変わらない名前。例 g138_546)。"""
    return f"g{math.floor(lat / cell)}_{math.floor(lon / cell)}"


def frame_cells(fr, cell=CELL_DEG):
    """枠にかかる雲のマスの全部 → [{"id", "lat", "lon"}](lat・lon はマスの中心。南から北、西から東の順)。"""
    a, b, s, n = fr.bounds()
    out = []
    for j in range(math.floor(s / cell), math.floor(n / cell) + 1):
        for i in range(math.floor(a / cell), math.floor(b / cell) + 1):
            out.append({"id": f"g{j}_{i}", "lat": round((j + 0.5) * cell, 4), "lon": round((i + 0.5) * cell, 4)})
    return out


def cloud_cells(values, index, fr, low=CLOUD_LOW_PCT, many=CLOUD_MANY_PCT, cell=CELL_DEG):
    """雲のマス(正本の cloud_cells と同じ考え方)。values: {地点の id: 雲量 %}、index: {地点の id: {"lat", "lon"}}。
    地点の値をマスごとに平均し、3 段階にする。→ [(x, y, 幅, 高さ, 段階 0/1/2 か None = 値が無い)](枠にかかるマスの全部)。"""
    acc = {}
    for sid, v in (values or {}).items():
        s = index.get(sid)
        if s is None or isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        acc.setdefault((math.floor(s["lat"] / cell), math.floor(s["lon"] / cell)), []).append(float(v))
    a, b, s_, n = fr.bounds()
    out = []
    for j in range(math.floor(s_ / cell), math.floor(n / cell) + 1):
        for i in range(math.floor(a / cell), math.floor(b / cell) + 1):
            x0, y1 = fr.xy(j * cell, i * cell)
            x1, y0 = fr.xy((j + 1) * cell, (i + 1) * cell)
            vs = acc.get((j, i))
            mean = sum(vs) / len(vs) if vs else None
            lv = None if mean is None else (0 if mean < low else 1 if mean < many else 2)
            out.append((x0, y0, x1 - x0, y1 - y0, lv))
    return out


def cloud_svg(cells):
    """雲のマス → SVG(値の無いマスは斜線、少ないマスは塗らない)。斜線の模様 #bmhx は defs() が入れる。"""
    hatch = "".join(f"M{f1(x)},{f1(y)}h{f1(w + 0.4)}v{f1(h + 0.4)}h-{f1(w + 0.4)}z" for x, y, w, h, lv in cells if lv is None)
    out = [f'<path class="bm-hx" d="{hatch}" fill="url(#bmhx)"/>'] if hatch else []
    for x, y, w, h, lv in cells:
        if lv:
            out.append(f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w + 0.4)}" height="{f1(h + 0.4)}" fill="{CLOUD}" fill-opacity="{CLOUD_OPACITY[lv]}"/>')
    return "".join(out)


def mark_svg(kind, r, rim=None, rim_width=2.0, opacity=None):
    """マークを半径 r に縮める。rim に色を渡すと縁を付ける(正本の _mark_svg と同じ計算)。"""
    s = r / 12.0
    rim_svg = f'<circle r="{12 + 1.2 / s:.1f}" fill="none" stroke="{rim}" stroke-width="{rim_width / s:.2f}"/>' if rim else ""
    op = f' opacity="{opacity}"' if opacity is not None else ""
    return f'<g transform="scale({s:.3f})"{op}>{MARKS[kind]}{rim_svg}</g>'


def defs(clip_id="bmfc"):
    """枠の切り抜きと、斜線の模様。"""
    return (f'<defs><clipPath id="{clip_id}"><rect x="{f1(FX0)}" y="{f1(FY0)}" width="{f1(FX1 - FX0)}" height="{f1(FY1 - FY0)}" rx="8"/></clipPath>'
            f'<pattern id="bmhx" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<line x1="0" y1="0" x2="0" y2="6" stroke="{HATCH}" stroke-opacity="0.45" stroke-width="0.9"/></pattern></defs>')


def background(land, fr):
    """海と陸地(枠が陸地のデータの範囲から出るとき・データが無いときは、白い背景の模式図)。→ (SVG, 陸地の path の d か "")。"""
    ok = land_covers(land, fr)
    rect = f'<rect x="{f1(FX0)}" y="{f1(FY0)}" width="{f1(FX1 - FX0)}" height="{f1(FY1 - FY0)}" fill="{SEA if ok else "#FFFFFF"}"/>'
    if not ok:
        return rect, ""
    d = land_path_d(land, fr)
    return rect + f'<path d="{d}" fill="{LAND}" stroke="{COAST}" stroke-width="0.7"/>', d


def coast_again(d):
    """海岸線を雲の上にもう一度描く(正本と同じ)。"""
    return f'<path d="{d}" fill="none" stroke="{COAST}" stroke-width="0.7"/>' if d else ""


def rings_svg(fr, ox, oy, kms, taken=()):
    """出発地からの輪(点線)と、距離の文字。文字は輪の北 → 北西 → 北東 → 南 → 南西 → 南東 → 西 → 東の順に、枠の中で、taken の箱(都市の名前・マークなど)と重ならない所へ置く
    (どこにも置けなければ文字は出さない)。"""
    out = []
    for km in kms:
        r = km * fr.km_px()
        out.append(f'<circle cx="{f1(ox)}" cy="{f1(oy)}" r="{f1(r)}" fill="none" stroke="{RING}" stroke-width="0.8" stroke-dasharray="4 4"/>')
        label = f"{km}km"
        w = text_w(label, 10)
        d = r * 0.7071
        cands = [(ox, oy - r - 3, "middle", (ox - w / 2, oy - r - 13, ox + w / 2, oy - r - 1)),   # 北
                 (ox - d - 3, oy - d - 3, "end", (ox - d - 3 - w, oy - d - 13, ox - d - 3, oy - d - 1)),   # 北西
                 (ox + d + 3, oy - d - 3, "start", (ox + d + 3, oy - d - 13, ox + d + 3 + w, oy - d - 1)),   # 北東
                 (ox, oy + r + 11, "middle", (ox - w / 2, oy + r + 1, ox + w / 2, oy + r + 13)),   # 南
                 (ox - d - 3, oy + d + 11, "end", (ox - d - 3 - w, oy + d + 1, ox - d - 3, oy + d + 13)),   # 南西
                 (ox + d + 3, oy + d + 11, "start", (ox + d + 3, oy + d + 1, ox + d + 3 + w, oy + d + 13)),   # 南東
                 (ox - r - 3, oy + 3.5, "end", (ox - r - 3 - w, oy - 6, ox - r - 3, oy + 6)),   # 西
                 (ox + r + 3, oy + 3.5, "start", (ox + r + 3, oy - 6, ox + r + 3 + w, oy + 6))]   # 東
        for x, y, anchor, box in cands:
            if FX0 + 2 <= box[0] and box[2] <= FX1 - 2 and FY0 + 2 <= box[1] and box[3] <= FY1 - 2 and not any(overlap(box, t) for t in taken):
                out.append(f'<text class="bm-rl" x="{f1(x)}" y="{f1(y)}" text-anchor="{anchor}" font-size="10" fill="{INK}">{label}</text>')
                break
    return "".join(out)


def cities_svg(fr, cities, taken, ox=None, oy=None):
    """都市の点と名前。マーク・出発地(taken の箱)と重なる都市、枠からはみ出す都市は出さない。→ (SVG, 置いた名前の箱)。"""
    out, boxes = [], []
    for ct in cities:
        x, y = fr.xy(ct["lat"], ct["lon"])
        w = text_w(ct["name"], 10)
        box = (x - 3, y - 13, x + 4 + w, y + 3)
        if not (FX0 + 4 <= x and box[2] <= FX1 - 2 and FY0 + 14 <= y <= FY1 - 4):
            continue
        if any(overlap(box, b) for b in taken) or (ox is not None and math.hypot(x - ox, y - oy) < 10):
            continue
        boxes.append(box)
        out.append(f'<circle cx="{f1(x)}" cy="{f1(y)}" r="2" fill="{INK}"/>'
                   f'<text class="bm-rl" x="{f1(x + 4)}" y="{f1(y - 3)}" font-size="10" fill="{INK}">{escape(ct["name"])}</text>')
    return "".join(out), boxes


def origin_svg(ox, oy, name):
    """出発地(二重丸と名前)。名前は右、入らなければ左。"""
    w = text_w(name, 11)
    if ox + 9 + w <= FX1 - 2:
        label = f'<text class="bm-lb" x="{f1(ox + 9)}" y="{f1(oy + 4)}">{escape(name)}</text>'
    else:
        label = f'<text class="bm-lb" x="{f1(ox - 9)}" y="{f1(oy + 4)}" text-anchor="end">{escape(name)}</text>'
    return f'<g transform="translate({f1(ox)},{f1(oy)})">{MARKS["origin"]}</g>' + label


def border():
    return f'<rect x="{f1(FX0)}" y="{f1(FY0)}" width="{f1(FX1 - FX0)}" height="{f1(FY1 - FY0)}" rx="8" fill="none" stroke="{INK}" stroke-width="1"/>'


def swatch(level):
    """凡例の色見本(level: 0 = 少ない、1 = 半分ほど、2 = 多い、None = 値が無い(斜線))。"""
    if level is None:
        inner = ('<defs><pattern id="bmhx2" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<line x1="0" y1="0" x2="0" y2="6" stroke="{HATCH}" stroke-opacity="0.45" stroke-width="0.9"/></pattern></defs>'
                 '<rect width="14" height="14" fill="url(#bmhx2)" stroke="#5F5E5A" stroke-width="0.5"/>')
    else:
        fill, op = ("#FFFFFF", 0) if level == 0 else (CLOUD, CLOUD_OPACITY[level])
        inner = f'<rect width="14" height="14" fill="{fill}" fill-opacity="{op}" stroke="#5F5E5A" stroke-width="0.5"/>'
    return f'<svg width="14" height="14" aria-hidden="true">{inner}</svg>'


def legend_mark(inner, box=14):
    return f'<svg width="18" height="18" viewBox="-{box} -{box} {2 * box} {2 * box}" aria-hidden="true">{inner}</svg>'


# 地図の文字の見た目(正本と同じ: 11 px の本文に白いふちどり)。地図を入れるページの <style> に足す。
CSS = (".bm-lb{paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round;fill:#2C2C2A;font-size:11px}"
       ".bm-rl{paint-order:stroke;stroke:#F4F1E6;stroke-width:3px;stroke-linejoin:round}")
