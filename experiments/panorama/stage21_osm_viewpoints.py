"""展望図の実証 段階2.1: 76 座の山頂の近くに OpenStreetMap の展望地(tourism=viewpoint)があるかを数える。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage21_osm_viewpoints.py [--offline]

- 中心の点: 段階2 の辞書で 1003 山の点がある山はその点(山頂)。無い 12 座は MOUNTAINS の座標(「山頂の点ではない」の印)。
- 通信: overpass-api.de へ 1 回(76 座の中心を全部含む四角 + 0.02° の余白)。応答は cache/panorama/osm/ に保存し、
  同じ問い合わせは保存済みを使う。回数・時刻・状態・大きさは cache/panorama/osm/ledger.json(合計 6 回まで・30 秒以上あける)。
- 標高: 手元の標高タイルだけ(z14、無ければ z11)。新しいタイルは取らない。
- 出力(commit しない): out/panorama/osm_viewpoints/survey.json・survey.html・m058.md・m003.md・m008.md
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import geometry as g  # noqa: E402

RADII_M = (150, 300, 500, 1000)
BASE_RADIUS_M = 300
SAME_PLACE_M = 30.0
LOWER_M = 100.0
BBOX_MARGIN_DEG = 0.02
OSM_DIR = os.path.join(ROOT, "cache", "panorama", "osm")
LEDGER_PATH = os.path.join(OSM_DIR, "ledger.json")
OUT = os.path.join(ROOT, "out", "panorama", "osm_viewpoints")
ENDPOINT = "https://overpass-api.de/api/interpreter"
USER_AGENT = "yamabiyori-panorama-experiment (github.com/ktakemaru/yamabiyori)"
MAX_QUERIES = 6
MIN_GAP_SEC = 30.0
RETRY_WAIT_SEC = 120.0
DETAIL_IDS = ("m058", "m003", "m008")
OTHER_TAGS = ("natural", "man_made", "tower:type", "description", "access")
ATTRIBUTION = "© OpenStreetMap contributors(ODbL)"

# ---------------------------------------------------------------------------
# direction の読み取り(通信しない)
# ---------------------------------------------------------------------------
CARDINALS = {n: i * 22.5 for i, n in enumerate(
    ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"])}
_NUM = re.compile(r"^-?\d+(?:\.\d+)?$")


def _one(tok: str):
    t = tok.strip().upper()
    if t in CARDINALS:
        return CARDINALS[t]
    if _NUM.match(t):
        return float(t) % 360.0 if float(t) != 360.0 else 360.0
    return None


def parse_direction(raw):
    """OSM の direction の値を、度の範囲のリストにする。読めなければ None。

    範囲は {"from": 始まり, "to": 終わり, "width": 幅} で、from から時計回りに to まで(0〜360)。
    - 1 つの値(数値・16 方位)は幅 0(向きだけ。扇の広さは作らない)。
    - "a-b" は a から時計回りに b まで("330-30" は 60 度、"S-W" は 180→270)。"0-360" は全周(幅 360)。
    - ";" か "," で区切った複数の値・範囲。
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    out = []
    for part in re.split(r"[;,]", s):
        part = part.strip()
        if not part:
            continue
        # 負の数の "-" と範囲の "-" を分ける: 先頭の "-" は数の一部として扱う
        m = re.match(r"^\s*(-?[^-\s]+)\s*-\s*([^-\s]+)\s*$", part)
        if m:
            a, b = _one(m.group(1)), _one(m.group(2))
            if a is None or b is None:
                return None
            a = a % 360.0
            if b == 360.0 and a == 0.0:
                out.append({"from": 0.0, "to": 360.0, "width": 360.0})
                continue
            b = b % 360.0
            w = (b - a) % 360.0
            if w == 0.0:
                w = 360.0
            out.append({"from": a, "to": b if w < 360.0 else a, "width": w})
        else:
            v = _one(part)
            if v is None:
                return None
            v = v % 360.0
            out.append({"from": v, "to": v, "width": 0.0})
    return out or None


def direction_text(ranges) -> str:
    if not ranges:
        return ""
    parts = []
    for r in ranges:
        if r["width"] >= 360.0:
            parts.append("全周")
        elif r["width"] == 0.0:
            parts.append(f"{r['from']:g}°")
        else:
            parts.append(f"{r['from']:g}°→{r['to']:g}°(幅{r['width']:g}°)")
    return "・".join(parts)


AZ_NAMES = ["北", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東",
            "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西"]


def az_name(az: float) -> str:
    return AZ_NAMES[int(((az % 360.0) + 11.25) // 22.5) % 16]


# ---------------------------------------------------------------------------
# 距離での絞り込み(通信しない)
# ---------------------------------------------------------------------------
def element_point(el: dict):
    """Overpass の要素から (lat, lon)。way は out center の center。無ければ None。"""
    if "lat" in el and "lon" in el:
        return el["lat"], el["lon"]
    c = el.get("center")
    if c and "lat" in c and "lon" in c:
        return c["lat"], c["lon"]
    return None


def within(center: dict, elements: list, max_m: float) -> list:
    """center から max_m 以内の要素を、距離の近い順に。各要素に dist_m・az_deg を付けた写しを返す。"""
    lat0, lon0 = center["lat"], center["lon"]
    dlat = max_m / 111000.0 * 1.2 + 1e-6
    dlon = dlat / max(0.1, math.cos(math.radians(lat0)))
    out = []
    for el in elements:
        pt = element_point(el)
        if pt is None:
            continue
        la, lo = pt
        if abs(la - lat0) > dlat or abs(lo - lon0) > dlon:
            continue
        d, az = g.vincenty_inverse(lat0, lon0, la, lo)
        if d <= max_m:
            out.append(dict(el, lat=la, lon=lo, dist_m=float(d), az_deg=float(az) % 360.0))
    out.sort(key=lambda e: e["dist_m"])
    return out


def is_same_place(dist_m: float, tol_m: float = SAME_PLACE_M) -> bool:
    return dist_m <= tol_m


def count_by_radius(hits: list, radii=RADII_M) -> dict:
    return {int(r): sum(1 for h in hits if h["dist_m"] <= r) for r in radii}


def bbox(centers: list, margin: float = BBOX_MARGIN_DEG):
    lats = [c["lat"] for c in centers]
    lons = [c["lon"] for c in centers]
    return (round(min(lats) - margin, 4), round(min(lons) - margin, 4),
            round(max(lats) + margin, 4), round(max(lons) + margin, 4))


def overpass_query(bb) -> str:
    s, w, n, e = bb
    q = f"{s},{w},{n},{e}"
    return f"[out:json][timeout:120];(node[tourism=viewpoint]({q});way[tourism=viewpoint]({q}););out center tags;"


# ---------------------------------------------------------------------------
# 通信(Overpass。台帳つき)
# ---------------------------------------------------------------------------
def _load_ledger():
    if os.path.exists(LEDGER_PATH):
        with open(LEDGER_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"limit": MAX_QUERIES, "queries": []}


def _save_ledger(led):
    os.makedirs(OSM_DIR, exist_ok=True)
    with open(LEDGER_PATH, "w", encoding="utf-8") as fh:
        json.dump(led, fh, ensure_ascii=False, indent=1)


def fetch_cached(query: str, offline: bool = False):
    """保存済みがあればそれを返す。無ければ 1 回問い合わせる(429・504 は 120 秒待って 1 回だけ取り直す)。
    返り値 (data, meta)。失敗は SystemExit(T3)。"""
    key = hashlib.sha256(query.encode("utf-8")).hexdigest()[:16]
    path = os.path.join(OSM_DIR, f"viewpoints_{key}.json")
    meta_path = os.path.join(OSM_DIR, f"viewpoints_{key}.meta.json")
    if os.path.exists(path) and os.path.exists(meta_path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        meta["from_cache"] = True
        return data, meta
    if offline:
        raise SystemExit("保存済みの応答が無い(--offline)。")
    import requests  # 通信するときだけ

    led = _load_ledger()
    attempt = 0
    while True:
        if len(led["queries"]) >= MAX_QUERIES:
            raise SystemExit(f"T3: 問い合わせの上限 {MAX_QUERIES} 回に達した(台帳 {LEDGER_PATH})。")
        if led["queries"]:
            last = led["queries"][-1]["sent_epoch"]
            wait = MIN_GAP_SEC - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
        sent = time.time()
        rec = {"n": len(led["queries"]) + 1, "sent_epoch": sent,
               "sent_utc": datetime.fromtimestamp(sent, timezone.utc).isoformat(timespec="seconds"),
               "endpoint": ENDPOINT, "query_key": key, "query": query}
        try:
            r = requests.post(ENDPOINT, data={"data": query}, headers={"User-Agent": USER_AGENT}, timeout=200)
        except requests.exceptions.SSLError as e:
            rec.update(status="SSLError", error=str(e)[:300])
            led["queries"].append(rec)
            _save_ledger(led)
            raise SystemExit(f"T3: 証明書の誤り: {e}")
        except requests.RequestException as e:
            rec.update(status=type(e).__name__, error=str(e)[:300])
            led["queries"].append(rec)
            _save_ledger(led)
            raise SystemExit(f"T3: 通信の失敗: {e}")
        recv = time.time()
        rec.update(status=r.status_code, bytes=len(r.content), sec=round(recv - sent, 1),
                   received_utc=datetime.fromtimestamp(recv, timezone.utc).isoformat(timespec="seconds"))
        ok = False
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
                ok = "elements" in data and not data.get("remark")
                if data.get("remark"):
                    rec["remark"] = str(data["remark"])[:300]
            except ValueError:
                rec["error"] = "JSON でない応答"
        rec["ok"] = ok
        led["queries"].append(rec)
        _save_ledger(led)
        print(f"問い合わせ {rec['n']}: HTTP {r.status_code}, {len(r.content)} バイト, {rec['sec']} 秒, ok={ok}", flush=True)
        if ok:
            break
        if r.status_code in (429, 504) and attempt == 0:
            attempt += 1
            time.sleep(RETRY_WAIT_SEC)
            continue
        raise SystemExit(f"T3: 取得できなかった(HTTP {r.status_code}、{rec.get('remark') or rec.get('error') or ''})。")
    meta = {"query": query, "query_key": key, "received_utc": rec["received_utc"], "bytes": rec["bytes"],
            "status": rec["status"], "osm_base": (data.get("osm3s") or {}).get("timestamp_osm_base"),
            "generator": data.get("generator"), "from_cache": False}
    os.makedirs(OSM_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return data, meta


# ---------------------------------------------------------------------------
# 中心の点・標高
# ---------------------------------------------------------------------------
def centers_76():
    import stage15_common as c15
    import peak_dictionary as pdict
    from mountain_weather_core import MOUNTAINS

    materials, _ = c15.load_materials()
    marks = pdict.PeakDictionary().attach(materials)
    out = []
    for m in MOUNTAINS:
        q = [x for x in materials if m["id"] in marks.get(x["id"], {}).get("m76_ids", []) and x["src"] == "gsi1003"]
        rec = {"id": m["id"], "name": m["name"], "mt_lat": m["lat"], "mt_lon": m["lon"], "mt_ele_m": float(m["elevation_m"])}
        if q:
            p = q[0]
            d, _ = g.vincenty_inverse(m["lat"], m["lon"], p["lat"], p["lon"])
            rec.update(lat=p["lat"], lon=p["lon"], center="gsi1003", center_name=p["name"], center_ele_m=float(p["ele_m"]),
                       summit_point=True, mt_offset_m=round(float(d), 1))
        else:
            rec.update(lat=m["lat"], lon=m["lon"], center="MOUNTAINS", center_name=m["name"],
                       center_ele_m=float(m["elevation_m"]), summit_point=False, mt_offset_m=0.0)
        out.append(rec)
    return out


class LocalElev:
    """手元の標高タイルだけを引く(z14 → z11)。新しいタイルは取らない。"""

    def __init__(self):
        import stage2_common as c
        led = c.TileLedger()
        self.dem = {z: c.Dem(led, z, allow_fetch=False) for z in (14, 11)}

    def pair(self, lat0, lon0, lat1, lon1):
        """中心と展望地を同じズームで引く。返り値 (中心, 展望地, zoom) か (None, None, None)。"""
        import numpy as np
        for z in (14, 11):
            v = self.dem[z].sample(np.array([lat0, lat1]), np.array([lon0, lon1]), fetch=False)
            if not np.isnan(v).any():
                return float(v[0]), float(v[1]), z
        return None, None, None


# ---------------------------------------------------------------------------
# 集計
# ---------------------------------------------------------------------------
def vp_record(h: dict, center: dict, elev) -> dict:
    tags = h.get("tags", {})
    rng = parse_direction(tags.get("direction"))
    rec = {"osm": f"{h['type']}/{h['id']}", "name": tags.get("name") or "名前なし", "has_name": bool(tags.get("name")),
           "name_ja": tags.get("name:ja"), "dist_m": round(h["dist_m"], 1), "az_deg": round(h["az_deg"], 1),
           "az_name": az_name(h["az_deg"]), "direction_raw": tags.get("direction"), "direction": rng,
           "direction_text": direction_text(rng) if rng else ("(読めない)" if tags.get("direction") else ""),
           "ele_tag": tags.get("ele"), "same_place": is_same_place(h["dist_m"]),
           "tags": {k: tags[k] for k in OTHER_TAGS if k in tags}, "lat": h["lat"], "lon": h["lon"]}
    e0 = e1 = z = None
    if elev is not None:
        e0, e1, z = elev.pair(center["lat"], center["lon"], h["lat"], h["lon"])
    rec.update(dem_zoom=z, dem_center_m=None if e0 is None else round(e0, 1),
               dem_vp_m=None if e1 is None else round(e1, 1),
               dem_diff_m=None if e0 is None else round(e1 - e0, 1))
    return rec


def survey(centers, elements, elev):
    rows = []
    for c in centers:
        hits = within(c, elements, max(RADII_M))
        vps = [vp_record(h, c, elev) for h in hits]
        rows.append(dict(c, counts=count_by_radius(hits), viewpoints=vps))
    return rows


def totals(rows):
    t = {"n_mountains": len(rows), "by_radius": {}}
    for r in RADII_M:
        uniq = {}
        n_mt = 0
        for row in rows:
            vs = [v for v in row["viewpoints"] if v["dist_m"] <= r]
            if vs:
                n_mt += 1
            for v in vs:
                # 同じ展望地が複数の山に当たるときは、いちばん近い山の値で 1 つに数える
                if v["osm"] not in uniq or v["dist_m"] < uniq[v["osm"]]["dist_m"]:
                    uniq[v["osm"]] = v
        u = list(uniq.values())
        n = len(u)
        lower = [v for v in u if v["dem_diff_m"] is not None and v["dem_diff_m"] <= -LOWER_M]
        t["by_radius"][r] = {
            "mountains_with_vp": n_mt,
            "unique_viewpoints": n,
            "sum_over_mountains": sum(row["counts"][r] for row in rows),
            "with_direction": sum(1 for v in u if v["direction_raw"]),
            "direction_unparsed": sum(1 for v in u if v["direction_raw"] and not v["direction"]),
            "with_name": sum(1 for v in u if v["has_name"]),
            "same_place": sum(1 for v in u if v["same_place"]),
            "lower_100m": len(lower),
            "elev_unknown": sum(1 for v in u if v["dem_diff_m"] is None),
            "elev_z11": sum(1 for v in u if v["dem_zoom"] == 11),
        }
    return t


def raiiwa_check(row):
    """大菩薩嶺: 名前に「雷岩」を含む点と、山頂から 200〜400m の点(方位つき。南は 135〜225° として印を付ける)。"""
    named = [v for v in row["viewpoints"] if "雷岩" in (v["name"] or "") or "雷岩" in (v["name_ja"] or "")]
    ring = [v for v in row["viewpoints"] if 200.0 <= v["dist_m"] <= 400.0]
    south = [v for v in ring if 135.0 <= v["az_deg"] <= 225.0]
    return {"named_raiiwa": [v["osm"] for v in named], "ring_200_400": [(v["osm"], v["name"], v["dist_m"], v["az_deg"]) for v in ring],
            "ring_south_135_225": [v["osm"] for v in south],
            "registered": bool(named or south)}


# ---------------------------------------------------------------------------
# 書き出し
# ---------------------------------------------------------------------------
def fmt_diff(v):
    if v["dem_diff_m"] is None:
        return "標高は未取得"
    s = f"{v['dem_diff_m']:+.0f}m"
    return s + ("(z11・粗い)" if v["dem_zoom"] == 11 else "")


def detail_md(row, meta, extra=None) -> str:
    L = [f"# {row['id']} {row['name']}: 1000m 以内の OSM 展望地", "",
         f"- 中心: {row['center_name']}({'国土地理院 1003 山の点' if row['summit_point'] else 'MOUNTAINS の座標。山頂の点ではない'})。"
         f"MOUNTAINS の座標からのずれ {row['mt_offset_m']:.0f}m",
         f"- 数: 150m {row['counts'][150]}・300m {row['counts'][300]}・500m {row['counts'][500]}・1000m {row['counts'][1000]}",
         f"- データ: {ATTRIBUTION}。Overpass API、受け取り {meta.get('received_utc')}、OSM の基準時刻 {meta.get('osm_base')}", ""]
    if extra:
        L += extra + [""]
    if not row["viewpoints"]:
        L.append("1000m 以内に展望地の登録は無い。")
        return "\n".join(L) + "\n"
    L += ["| 名前 | 距離 | 方位 | direction | 度に直した値 | ele | 標高差(DEM) | 山頂と同じ場所 | OSM | ほかのタグ |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for v in row["viewpoints"]:
        L.append(f"| {v['name']} | {v['dist_m']:.0f}m | {v['az_deg']:.0f}°({v['az_name']}) | {v['direction_raw'] or ''} | "
                 f"{v['direction_text']} | {v['ele_tag'] or ''} | {fmt_diff(v)} | {'はい' if v['same_place'] else ''} | "
                 f"{v['osm']} | {'、'.join(f'{k}={x}' for k, x in v['tags'].items())} |")
    return "\n".join(L) + "\n"


def survey_html(rows, tot, meta) -> str:
    esc = html.escape
    trs = []
    for r in rows:
        near = r["viewpoints"][0] if r["viewpoints"] else None
        cells = "".join(f"<td class='n{' z' if r['counts'][k] == 0 else ''}{' b' if k == BASE_RADIUS_M else ''}'>{r['counts'][k]}</td>" for k in RADII_M)
        if near:
            nn = f"{esc(near['name'])}</td><td class='n'>{near['dist_m']:.0f}m</td><td>{near['az_deg']:.0f}°({near['az_name']})</td><td>{esc(near['direction_raw'] or '')}</td><td>{esc(fmt_diff(near))}"
        else:
            nn = "—</td><td></td><td></td><td></td><td>"
        mark = "" if r["summit_point"] else "<span class='flag' title='MOUNTAINS の座標を中心にした'>※</span>"
        trs.append(f"<tr><td>{r['id']}</td><td>{esc(r['name'])}{mark}</td><td class='n'>{r['mt_offset_m']:.0f}m</td>{cells}<td>{nn}</td></tr>")
    sm = "".join(f"<tr><td>{k}m</td><td class='n'>{v['mountains_with_vp']}</td><td class='n'>{v['unique_viewpoints']}</td>"
                 f"<td class='n'>{v['with_direction']}</td><td class='n'>{v['with_name']}</td><td class='n'>{v['same_place']}</td>"
                 f"<td class='n'>{v['lower_100m']}</td></tr>" for k, v in tot["by_radius"].items())
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OSM 展望地の調査</title><style>
:root{{--bg:#fff;--fg:#1a1a1a;--mute:#666;--line:#ddd;--hi:#eef5ff;--zero:#aaa}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16181c;--fg:#e8e8e8;--mute:#9a9a9a;--line:#333;--hi:#1e2a3a;--zero:#555}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,"Yu Gothic UI",sans-serif;margin:16px;max-width:1200px}}
h1{{font-size:20px}} .mute{{color:var(--mute)}} table{{border-collapse:collapse;margin:8px 0 20px}}
th,td{{border-bottom:1px solid var(--line);padding:3px 8px;text-align:left;vertical-align:top}}
.n{{text-align:right;font-variant-numeric:tabular-nums}} .z{{color:var(--zero)}} .b{{background:var(--hi);font-weight:600}}
.flag{{color:#c60;margin-left:2px}} .wrap{{overflow-x:auto}}
</style></head><body>
<h1>76 座の山頂の近くの OSM 展望地(tourism=viewpoint)</h1>
<p class="mute">展望図の実証 段階2.1。基本の半径は 300m(大菩薩嶺の山頂と雷岩の距離 約 287m から)。150m・500m・1000m は分かれ方を見るための参考。
中心は国土地理院 1003 山の点(※は 1003 山に無く、MOUNTAINS の座標を中心にした山)。
標高差は手元の標高タイル(z14、無ければ z11)で中心と展望地を同じズームで引いた差。
データ: {ATTRIBUTION}。Overpass API、受け取り {esc(str(meta.get('received_utc')))}、OSM の基準時刻 {esc(str(meta.get('osm_base')))}。</p>
<h2>全体(同じ展望地が複数の山に当たるときは 1 つに数える)</h2>
<div class="wrap"><table><tr><th>半径</th><th>展望地がある山(76 座中)</th><th>展望地の数</th><th>direction あり</th><th>名前あり</th><th>山頂と同じ場所(30m 以内)</th><th>山頂より 100m 以上低い</th></tr>{sm}</table></div>
<h2>山ごと</h2>
<div class="wrap"><table><tr><th>id</th><th>山名</th><th>MOUNTAINS とのずれ</th><th>150m</th><th>300m</th><th>500m</th><th>1000m</th>
<th>いちばん近い展望地</th><th>距離</th><th>方角</th><th>direction</th><th>標高差</th></tr>
{''.join(trs)}</table></div>
<p class="mute">{ATTRIBUTION}</p>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="保存済みの応答だけを使う")
    ap.add_argument("--print-bbox", action="store_true", help="四角と問い合わせを出して終わる(通信しない)")
    args = ap.parse_args()
    centers = centers_76()
    bb = bbox(centers)
    query = overpass_query(bb)
    print("中心:", len(centers), "座(1003 山の点", sum(c["summit_point"] for c in centers), "座)")
    print("四角(S,W,N,E):", bb)
    if args.print_bbox:
        print(query)
        return
    data, meta = fetch_cached(query, offline=args.offline)
    elements = data["elements"]
    print("要素:", len(elements), "(node", sum(e["type"] == "node" for e in elements), "/ way", sum(e["type"] == "way" for e in elements), ")",
          "保存済み" if meta.get("from_cache") else "新しく取得")
    elev = LocalElev()
    rows = survey(centers, elements, elev)
    tot = totals(rows)
    by = {r["id"]: r for r in rows}
    rc = raiiwa_check(by["m058"])
    os.makedirs(OUT, exist_ok=True)
    import stage2_common as c
    c.dump({"meta": meta, "attribution": ATTRIBUTION, "radii_m": RADII_M, "base_radius_m": BASE_RADIUS_M,
            "bbox": bb, "n_elements": len(elements), "totals": tot, "raiiwa": rc, "mountains": rows},
           os.path.join(OUT, "survey.json"))
    with open(os.path.join(OUT, "survey.html"), "w", encoding="utf-8") as fh:
        fh.write(survey_html(rows, tot, meta))
    for mid in DETAIL_IDS:
        extra = None
        if mid == "m058":
            extra = ["## 雷岩に当たる点", "",
                     f"- 名前に「雷岩」を含む点: {', '.join(rc['named_raiiwa']) or 'なし'}",
                     f"- 山頂から 200〜400m の点: " + ("、".join(f"{n}({d:.0f}m・{a:.0f}°)" for _, n, d, a in rc["ring_200_400"]) or "なし"),
                     f"- うち南(135〜225° と読んだ)の点: {', '.join(rc['ring_south_135_225']) or 'なし'}",
                     "- 判定: " + ("登録あり" if rc["registered"] else "OSM に雷岩の展望地は未登録")]
        with open(os.path.join(OUT, f"{mid}.md"), "w", encoding="utf-8") as fh:
            fh.write(detail_md(by[mid], meta, extra))
    for k, v in tot["by_radius"].items():
        print(f"{k}m: 展望地がある山 {v['mountains_with_vp']}/76、展望地 {v['unique_viewpoints']}、direction {v['with_direction']}、"
              f"名前 {v['with_name']}、同じ場所 {v['same_place']}、100m 以上低い {v['lower_100m']}、標高未取得 {v['elev_unknown']}")
    print("雷岩:", rc)
    print("出力:", OUT)


if __name__ == "__main__":
    main()
