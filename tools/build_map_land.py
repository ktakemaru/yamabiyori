"""地図の背景(陸地の形)を作る道具。ビヨリコンシェル tools/build_map_land.py(791061d)の写しで、変えたのは範囲と出力先だけ(2026-12-08)。
範囲を広げた理由: ヤマビヨリの蔵王山(北緯 38.14 度)と、ホシビヨリの西の端の地点(東経 135.87 度)を入れるため。

もとの説明: 答えの地図の背景(陸地の形)を作る道具(2026-12-07 第3部。答える側からは呼ばない。Python の標準ライブラリだけ)。

Natural Earth の 10m の陸地(パブリックドメイン。https://www.naturalearthdata.com/about/terms-of-use/)を、
経度 135.5〜142.8・緯度 32.8〜39.0 で切り出し、線を間引いて(図の上で 0.5 ピクセルほど)、biyori_map/data/land.json に書く。
県境・湖は描かないので、陸地の外側の輪だけを使う(穴の輪は捨てる)。

使い方(リポジトリの直下で):
  python -X utf8 tools/build_map_land.py --src <ne_10m_land.geojson のパス>      # 手元のファイルから(通信しない)
  python -X utf8 tools/build_map_land.py --fetch                                   # 取得元から 1 回取得して作る
出典の記録は biyori_map/data/README.md(取得元・取得した日・版・利用条件・切り出しと間引き)。
版の番号はファイルに無いので記録しない(取得したファイルの sha256 を land.json の source に入れる)。"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson"
BBOX = (135.5, 32.8, 142.8, 39.0)              # 経度の西・緯度の南・経度の東・緯度の北(ヤマビヨリの全部の山とホシビヨリの全部の地点が入る範囲)
K = 170.0                                      # 見本の位置の計算の 170(経度 1 度 = 170 ピクセル)
TOL_PX = 0.5                                   # 間引きの粗さ(図の上のピクセル)
OUT = Path(__file__).resolve().parent.parent / "biyori_map" / "data" / "land.json"
ASPECT = 111.0 / 90.4


def clip(ring, box):
    """輪を長方形で切る(Sutherland–Hodgman)。→ 切ったあとの輪(点が 3 つ未満なら空)。"""
    x0, y0, x1, y1 = box

    def cut(pts, inside, cross):
        out = []
        for i, p in enumerate(pts):
            q = pts[i - 1]
            if inside(p):
                if not inside(q):
                    out.append(cross(q, p))
                out.append(p)
            elif inside(q):
                out.append(cross(q, p))
        return out

    def at_x(x):
        return lambda a, b: (x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]))

    def at_y(y):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]), y)
    pts = [tuple(p[:2]) for p in ring]
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    for inside, cross in ((lambda p: p[0] >= x0, at_x(x0)), (lambda p: p[0] <= x1, at_x(x1)),
                          (lambda p: p[1] >= y0, at_y(y0)), (lambda p: p[1] <= y1, at_y(y1))):
        if not pts:
            break
        pts = cut(pts, inside, cross)
    return pts if len(pts) >= 3 else []


def simplify(pts, tol):
    """Douglas–Peucker(図の上の距離で。経度は K、緯度は K × ASPECT 倍)。輪の始めと終わりは残す。"""
    if len(pts) < 4:
        return pts

    def px(p):
        return p[0] * K, p[1] * K * ASPECT

    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = px(pts[a])
        bx, by = px(pts[b])
        dx, dy = bx - ax, by - ay
        n = (dx * dx + dy * dy) ** 0.5
        best, at = -1.0, None
        for i in range(a + 1, b):
            x, y = px(pts[i])
            d = abs(dy * x - dx * y + bx * ay - by * ax) / n if n else ((x - ax) ** 2 + (y - ay) ** 2) ** 0.5
            if d > best:
                best, at = d, i
        if at is not None and best > tol:
            keep[at] = True
            stack += [(a, at), (at, b)]
    return [p for p, k in zip(pts, keep) if k]


def build(doc):
    rings = []
    for feat in doc.get("features") or []:
        g = feat.get("geometry") or {}
        polys = g.get("coordinates") or []
        if g.get("type") == "Polygon":
            polys = [polys]
        elif g.get("type") != "MultiPolygon":
            continue
        for poly in polys:
            if not poly:
                continue
            outer = clip(poly[0], BBOX)                 # 外側の輪だけ(穴の輪 = 湖などは描かない)
            if not outer:
                continue
            s = simplify(outer + [outer[0]], TOL_PX)[:-1]
            if len(s) >= 3:
                rings.append([[round(x, 3), round(y, 3)] for x, y in s])
    rings.sort(key=lambda r: (-len(r), r[0]))
    return rings


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--src", help="手元の ne_10m_land.geojson")
    g.add_argument("--fetch", action="store_true", help=f"{URL} から 1 回取得する")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--fetched-on", help="取得した日(YYYY-MM-DD。--src のときに記録へ入れる)")
    a = ap.parse_args(argv)
    if a.fetch:
        with urllib.request.urlopen(URL, timeout=120) as r:
            raw = r.read()
    else:
        raw = Path(a.src).read_bytes()
    doc = json.loads(raw.decode("utf-8"))
    rings = build(doc)
    out = {"source": {"name": "Natural Earth 1:10m Land(ne_10m_land)", "url": URL, "fetched_on": a.fetched_on,
                      "sha256": hashlib.sha256(raw).hexdigest(), "terms": "https://www.naturalearthdata.com/about/terms-of-use/"},
           "bbox": list(BBOX), "tolerance_px": TOL_PX, "scale_px_per_deg": K, "rings": rings}
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(f"{a.out}: 輪 {len(rings)}・点 {sum(len(r) for r in rings)}・{len(text.encode('utf-8'))} バイト")
    return 0


if __name__ == "__main__":
    sys.exit(main())
