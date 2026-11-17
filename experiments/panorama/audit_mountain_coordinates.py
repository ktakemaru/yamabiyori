"""ヤマビヨリの 76 座の座標の点検(調べて表にするだけ。MOUNTAINS は変えない)。

指示書: docs/mountains-coordinate-audit-instructions.md

入力(手元にあるものだけ。読むだけ):
- mountain_weather_core.MOUNTAINS(import して読む)
- cache/panorama/gsi_1003/*.geojson(国土地理院「日本の主な山岳標高」1003 山)
- experiments/panorama/dictionary/(段階2 の辞書の呼び名)
- cache/panorama/osm/viewpoints_*.json(段階2.1 の OSM の保存済み応答。natural=peak の付いた点だけを使う)
- terrain_cache/ の標高タイル(z14、無ければ z11。新しく取らない)

通信: --offline でなければ、Open-Meteo の予報 API にだけ問い合わせる(本体の get_with_retry を呼ぶ。
  通信の間隔の調整・429 の種類分けは本体のまま)。合計 60 回まで。記録は cache/panorama/audit/ledger.json。
  本体の cache/(予報のキャッシュ)には書かない(fetch_open_meteo を通さない)。

出力(commit しない): out/panorama/audit/mountains_coordinates.html と .json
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
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import geometry as g  # noqa: E402

AUDIT_CACHE = os.path.join(ROOT, "cache", "panorama", "audit")
LEDGER_PATH = os.path.join(AUDIT_CACHE, "ledger.json")
RESULTS_PATH = os.path.join(AUDIT_CACHE, "forecast_results.json")
OUT_DIR = os.path.join(ROOT, "out", "panorama", "audit")
OSM_GLOB = os.path.join(ROOT, "cache", "panorama", "osm", "viewpoints_*.json")
DICT_DIR = os.path.join(HERE, "dictionary")

# 指示書の値(新しく決めた値ではない)
SAME_NAME_MAX_M = 50_000          # これより遠い同名の点は「同名の別の山」
OSM_PEAK_RADIUS_M = 300           # 1003 山に同名の点が無い山で OSM の natural=peak を探す範囲
NETWORK_TARGET_MIN_M = 300        # 通信で確かめる山(これ以上ずれている山と「別の山の近く」の山)
REQUEST_LIMIT = 60                # 通信の合計の上限
CATEGORY_EDGES = [(100, "100m未満"), (300, "100〜300m"), (1000, "300m〜1km"), (3000, "1〜3km")]
CATEGORY_FAR = "3km以上"
CATEGORY_NONE = "照らす相手なし"
CATEGORY_ORDER = [lab for _, lab in CATEGORY_EDGES] + [CATEGORY_FAR, CATEGORY_NONE]
# 本体と同じモデルの指定(mountain_weather_mvp/detail の fetch_forecast: jma_msm を優先し、ecmwf_ifs025 で補う)
MODELS = ["jma_msm", "ecmwf_ifs025"]
OM_VAR = "temperature_2m"

DIRS16 = ["北", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東",
          "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西"]


# ---------------------------------------------------------------------------
# 名前の照らし方(段階1 の norm / name_variants と同じ正規化)
def norm(s: str) -> str:
    s = s.strip()
    for a, b in (("ケ", "ヶ"), ("ッ", "ツ"), ("峯", "峰"), ("の", "ノ"), ("　", ""), (" ", "")):
        s = s.replace(a, b)
    return s


def name_variants(name: str) -> set:
    """「大雪山（ヌタプカウシペ）＜黒岳＞」「八ヶ岳(赤岳)」などから、括弧を外した名前・括弧の中の名前を作る。"""
    out = set()
    base = re.sub(r"[（(].*?[）)]", "", name)
    base = re.sub(r"＜.*?＞", "", base)
    out.add(base)
    out.update(re.findall(r"[（(](.*?)[）)]", name))
    out.update(re.findall(r"＜(.*?)＞", name))
    return {norm(v) for v in out if v.strip()}


def mountain_keys(name: str, dict_names=()) -> dict:
    """MOUNTAINS の山の照らす名前 → どこから来た名前か。
    name から括弧の補足を外したもの・括弧の中の名前・段階2 の辞書の呼び名(76 座の display・百名山の呼び名)、
    辞書が対応させた 1003 山の山名(dict_names に (名前, "辞書の対応先") で渡す)。"""
    keys = {}
    base = norm(re.sub(r"[（(].*?[）)]", "", name))
    if base:
        keys[base] = "name"
    for inner in re.findall(r"[（(](.*?)[）)]", name):
        k = norm(inner)
        if k and k not in keys:
            keys[k] = "括弧の中"
    for dn in dict_names:
        label = "辞書の呼び名"
        if isinstance(dn, tuple):
            dn, label = dn
        if not dn:
            continue
        for k in name_variants(dn):
            if k and k not in keys:
                keys[k] = label
    return keys


def bearing_text(az: float) -> str:
    return DIRS16[int(((az % 360) + 11.25) // 22.5) % 16]


def match_by_name(keys: dict, points: list, lat: float, lon: float, max_m: float = SAME_NAME_MAX_M) -> dict:
    """名前が同じ点を距離の上限なしで探し、max_m 以内でいちばん近い点を返す。
    points: [{"name","lat","lon","ele_m","variants"}]。返り値の best は None のことがある。"""
    found = []
    for q in points:
        hit = sorted(set(keys) & set(q["variants"]))
        if not hit:
            continue
        d, az = g.vincenty_inverse(lat, lon, q["lat"], q["lon"])
        found.append({"point": q, "dist_m": d, "az": az, "matched": hit, "via": sorted({keys[h] for h in hit})})
    found.sort(key=lambda x: x["dist_m"])
    near = [f for f in found if f["dist_m"] <= max_m]
    far = [f for f in found if f["dist_m"] > max_m]
    return {"best": near[0] if near else None, "n_same_name": len(near), "far": far}


def nearest_point(points: list, lat: float, lon: float) -> dict:
    best = None
    for q in points:
        d, az = g.vincenty_inverse(lat, lon, q["lat"], q["lon"])
        if best is None or d < best["dist_m"]:
            best = {"point": q, "dist_m": d, "az": az}
    return best


def near_other_mountain(name_best: dict | None, nearest: dict | None, keys: dict) -> bool:
    """「別の山の近く」: 座標にいちばん近い 1003 山の点が、同じ名前の点と違う名前で、それより近い(唐松岳の形)。
    同じ名前の点が無い山は判定しない(False)。"""
    if not name_best or not nearest:
        return False
    if set(keys) & set(nearest["point"]["variants"]):
        return False
    return nearest["dist_m"] < name_best["dist_m"]


def specific_key(name: str) -> str:
    """MOUNTAINS の name のうち、いちばん細かい名前(括弧があれば括弧の中、無ければ括弧を外した名前)。"""
    inner = re.findall(r"[（(](.*?)[）)]", name)
    return norm(inner[-1]) if inner else norm(re.sub(r"[（(].*?[）)]", "", name))


def other_peak(name: str, matched: list, ele_diff) -> bool:
    """「1003 山の点は別の峰」の印: いちばん細かい名前では 1003 山に当たらず(頭の山名・辞書の名前だけで当たった)、
    MOUNTAINS の標高と 1003 山の標高が違う(浅間山(前掛山)・東天狗岳・立山(雄山) の形)。新しい閾値は使わない。"""
    if ele_diff is None or ele_diff == 0:
        return False
    return specific_key(name) not in matched


def category(dist_m: float | None) -> str:
    if dist_m is None:
        return CATEGORY_NONE
    for edge, lab in CATEGORY_EDGES:
        if dist_m < edge:
            return lab
    return CATEGORY_FAR


# ---------------------------------------------------------------------------
def load_gsi():
    import stage1_daibosatsu as s1
    pts, fname = s1.load_gsi()
    return pts, fname


def load_dict_names() -> dict:
    """id → 段階2 の辞書の呼び名(76 座の display、百名山の呼び名)と、辞書が対応させた 1003 山の山名。
    (木曽駒ヶ岳 → 駒ヶ岳 のように、1003 山では頭の語の無い山名で載っている山を名前で拾うため)"""
    with open(os.path.join(DICT_DIR, "mountains76.json"), encoding="utf-8") as fh:
        m76 = json.load(fh)["mountains"]
    with open(os.path.join(DICT_DIR, "hyakumeizan.json"), encoding="utf-8") as fh:
        hy = {h["no"]: h["name"] for h in json.load(fh)["mountains"]}
    out = {}
    for e in m76:
        names = [e.get("display")]
        if e.get("hyakumeizan_no"):
            names.append(hy.get(e["hyakumeizan_no"]))
        names = [n for n in names if n]
        if e.get("material"):
            names.append((e["material"]["name"], "辞書の対応先"))
        out[e["id"]] = names
    return out


def load_osm_peaks() -> list:
    """段階2.1 の保存済み応答から natural=peak の付いた点(展望地にも付いているものだけ)。"""
    out = []
    for path in sorted(glob.glob(OSM_GLOB)):
        if path.endswith(".meta.json"):
            continue
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        for e in data.get("elements", []):
            t = e.get("tags", {})
            if t.get("natural") != "peak":
                continue
            if "lat" in e:
                la, lo = e["lat"], e["lon"]
            elif "center" in e:
                la, lo = e["center"]["lat"], e["center"]["lon"]
            else:
                continue
            nm = t.get("name") or t.get("name:ja") or ""
            out.append({"name": nm, "lat": la, "lon": lo, "ele": t.get("ele")})
    return out


class LocalElevation:
    """手元の標高タイルだけで引く(z14 があれば z14、無ければ z11)。新しく取らない。"""

    def __init__(self):
        import stage2_common as c2
        ledger = c2.TileLedger()
        self.dems = {z: c2.Dem(ledger, z, allow_fetch=False) for z in (14, 11)}

    def at(self, lat, lon):
        import numpy as np
        for z in (14, 11):
            v = self.dems[z].sample(np.array([lat]), np.array([lon]), fetch=False)[0]
            if not np.isnan(v):
                return float(v), z
        return None, None


def audit(mountains, gsi, dict_names, osm_peaks, elev) -> list:
    rows = []
    for m in mountains:
        keys = mountain_keys(m["name"], dict_names.get(m["id"], []))
        nb = match_by_name(keys, gsi, m["lat"], m["lon"])
        near = nearest_point(gsi, m["lat"], m["lon"])
        flag = near_other_mountain(nb["best"], near, keys)
        coord_ele, zoom = elev.at(m["lat"], m["lon"]) if elev else (None, None)
        r = {"id": m["id"], "name": m["name"], "lat": m["lat"], "lon": m["lon"], "elevation_m": m.get("elevation_m"),
             "keys": keys, "coord_dem_m": None if coord_ele is None else round(coord_ele, 1), "dem_zoom": zoom,
             "near_other": flag, "far_same_name": [{"name": f["point"]["name"], "dist_km": round(f["dist_m"] / 1000, 1),
                                                    "pref": f["point"].get("pref")} for f in nb["far"]],
             "n_same_name_within": nb["n_same_name"]}
        b = nb["best"]
        if b:
            q = b["point"]
            r["gsi"] = {"name": q["name"], "lat": q["lat"], "lon": q["lon"], "ele_m": q["ele_m"], "pref": q.get("pref"),
                        "dist_m": round(b["dist_m"], 1), "az": round(b["az"], 1), "dir": bearing_text(b["az"]),
                        "matched": b["matched"], "via": b["via"]}
            r["ele_diff_mountains_minus_gsi"] = (None if m.get("elevation_m") is None
                                                 else round(m["elevation_m"] - q["ele_m"], 1))
            r["other_peak"] = other_peak(m["name"], b["matched"], r["ele_diff_mountains_minus_gsi"])
        else:
            r["gsi"] = None
            r["other_peak"] = False
        if near:
            r["nearest_gsi"] = {"name": near["point"]["name"], "dist_m": round(near["dist_m"], 1),
                                "dir": bearing_text(near["az"]), "ele_m": near["point"]["ele_m"]}
        if coord_ele is not None:
            r["dem_minus_mountains"] = None if m.get("elevation_m") is None else round(coord_ele - m["elevation_m"], 1)
            r["dem_minus_gsi"] = round(coord_ele - b["point"]["ele_m"], 1) if b else None
        r["osm_peak"] = None
        if not b:
            cand = []
            for p in osm_peaks:
                d, az = g.vincenty_inverse(m["lat"], m["lon"], p["lat"], p["lon"])
                if d <= OSM_PEAK_RADIUS_M:
                    cand.append({"name": p["name"], "dist_m": round(d, 1), "az": round(az, 1), "dir": bearing_text(az),
                                 "ele": p["ele"]})
            cand.sort(key=lambda x: x["dist_m"])
            r["osm_peak"] = cand[0] if cand else None
            r["osm_peak_count"] = len(cand)
        ref = b["dist_m"] if b else (r["osm_peak"]["dist_m"] if r["osm_peak"] else None)
        r["ref_source"] = "1003山" if b else ("OSM natural=peak" if r["osm_peak"] else None)
        r["ref_dist_m"] = None if ref is None else round(ref, 1)
        r["category"] = category(ref)
        rows.append(r)
    return rows


# ---------------------------------------------------------------------------
# 天気の計算への影響(Open-Meteo)
def network_targets(rows) -> list:
    t = [r for r in rows if r["gsi"] and (r["gsi"]["dist_m"] >= NETWORK_TARGET_MIN_M or r["near_other"])]
    return sorted(t, key=lambda r: -r["gsi"]["dist_m"])


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return default


def _save_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def fetch_point(core, lat, lon, model, ledger):
    """本体の get_with_retry で 1 回問い合わせる(本体と同じ URL・同じ models の指定・標高は渡さない)。"""
    params = {"latitude": lat, "longitude": lon, "forecast_days": 1, "timezone": "Asia/Tokyo",
              "hourly": [OM_VAR], "models": model}
    before = core._RUN_STATS.requests
    t0 = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entry = {"time_utc": t0, "model": model, "lat": lat, "lon": lon}
    try:
        resp = core.get_with_retry(core.OPEN_METEO_URL, params)
        entry["status"] = resp.status_code
        data = resp.json()
        out = {"latitude": data.get("latitude"), "longitude": data.get("longitude"),
               "elevation": data.get("elevation"), "temps": data.get("hourly", {}).get(OM_VAR, []),
               "times": data.get("hourly", {}).get("time", [])}
    except core.OpenMeteoRateLimitError as e:
        entry["status"] = 429
        entry["rate_limit_kind"] = e.kind
        entry["reason"] = e.reason
        raise
    except Exception as e:  # noqa: BLE001
        entry["status"] = getattr(getattr(e, "response", None), "status_code", None) or type(e).__name__
        out = None
    finally:
        entry["http_attempts"] = core._RUN_STATS.requests - before
        ledger["requests"].append(entry)
        _save_json(ledger, LEDGER_PATH)
    return out


def run_network(rows, limit=REQUEST_LIMIT):
    import mountain_weather_core as core
    ledger = _load_json(LEDGER_PATH, {"requests": []})
    results = _load_json(RESULTS_PATH, {})
    used = sum(e.get("http_attempts", 1) for e in ledger["requests"])
    stop = None
    fails = 0
    for r in network_targets(rows):
        if r["id"] in results and all(results[r["id"]].get(m) for m in MODELS):
            continue
        res = results.get(r["id"], {})
        for model in MODELS:
            if res.get(model):
                continue
            if used + 2 > limit:
                stop = f"通信の上限 {limit} 回に届くため、ここでやめた"
                break
            pair = {}
            for label, (la, lo) in (("now", (r["lat"], r["lon"])), ("gsi", (r["gsi"]["lat"], r["gsi"]["lon"]))):
                try:
                    pair[label] = fetch_point(core, la, lo, model, ledger)
                except core.OpenMeteoRateLimitError as e:
                    stop = f"HTTP 429(種類 {e.kind})"
                    break
                finally:
                    used = sum(e.get("http_attempts", 1) for e in ledger["requests"])
                if pair[label] is None:
                    fails += 1
                else:
                    fails = 0
                if fails >= 3:
                    stop = "続けて 3 回失敗した"
                    break
                time.sleep(2.0)   # 本体の間隔の調整に加えて、1 回ごとに 2 秒あける
            if stop:
                break
            if pair.get("now") and pair.get("gsi"):
                res[model] = pair
        results[r["id"]] = res
        _save_json(results, RESULTS_PATH)
        if stop:
            break
    ledger["last_run"] = {"time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stop": stop,
                          "http_attempts_total": used}
    _save_json(ledger, LEDGER_PATH)
    return stop


def compare_grid(pair) -> dict:
    a, b = pair["now"], pair["gsi"]
    same = (round(a["latitude"], 4) == round(b["latitude"], 4) and round(a["longitude"], 4) == round(b["longitude"], 4))
    d, _ = g.vincenty_inverse(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) if not same else (0.0, 0.0)
    diffs = [abs(x - y) for x, y in zip(a["temps"], b["temps"]) if x is not None and y is not None]
    return {"same_grid": same, "grid_dist_m": round(d, 0), "elev_now": a["elevation"], "elev_gsi": b["elevation"],
            "elev_diff": None if a["elevation"] is None or b["elevation"] is None else round(b["elevation"] - a["elevation"], 1),
            "temp_max_abs_diff": round(max(diffs), 1) if diffs else None, "n_hours": len(diffs)}


def attach_forecast(rows):
    results = _load_json(RESULTS_PATH, {})
    tids = {r["id"] for r in network_targets(rows)}
    for r in rows:
        if r["id"] not in tids:
            r["forecast"] = None
            continue
        res = results.get(r["id"], {})
        r["forecast"] = {m: (compare_grid(res[m]) if res.get(m) else "未確認") for m in MODELS}


# ---------------------------------------------------------------------------
def fmt(v, nd=0, suffix=""):
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return f"{v:,.{nd}f}{suffix}"
    return str(v)


def grid_text(fc):
    if fc is None:
        return "", ""
    parts, key = [], 0
    for m in MODELS:
        c = fc.get(m)
        if c == "未確認" or c is None:
            parts.append(f"{m}: 未確認")
            continue
        if c["same_grid"]:
            parts.append(f"{m}: 同じ格子")
        else:
            key = 1
            parts.append(f"{m}: 変わる({c['grid_dist_m']:.0f}m)")
        parts.append(f"  参考: 地点の標高 {fmt(c['elev_now'])}→{fmt(c['elev_gsi'])}m、地上気温の差 最大 {fmt(c['temp_max_abs_diff'], 1)}℃")
    return "<br>".join(html.escape(p) for p in parts), key


def write_html(rows, path, meta):
    head = ["id", "MOUNTAINS の name", "MOUNTAINS 緯度", "経度", "標高 m", "同じ名前の 1003 山の点", "ずれ m", "方位",
            "1003 の標高 m", "標高の差 m<br>(MOUNTAINS−1003)", "座標の地点の標高 m", "座標の地点−MOUNTAINS m",
            "座標にいちばん近い 1003 山", "別の山の近く", "OSM natural=peak(300m 以内)", "区分",
            "予報の格子(今の座標 → 1003 山の点)"]
    numeric = {2, 3, 4, 6, 8, 9, 10, 11}
    trs = []
    for r in rows:
        q = r["gsi"]
        ng = r.get("nearest_gsi")
        osm = r.get("osm_peak")
        gt, gkey = grid_text(r.get("forecast"))
        far = "".join(f"<br><small>同名の別の山: {html.escape(f['name'])} {f['dist_km']}km</small>" for f in r["far_same_name"][:3])
        cells = [
            (r["id"], r["id"]), (html.escape(r["name"]), r["name"]),
            (f"{r['lat']:.4f}", r["lat"]), (f"{r['lon']:.4f}", r["lon"]), (fmt(r["elevation_m"]), r["elevation_m"]),
            ((html.escape(q["name"]) + f"<br><small>{q['lat']:.5f}, {q['lon']:.5f}</small>"
              + ("<br><b>別の峰の可能性・候補にしない</b>(細かい名前では当たらず、標高が違う)" if r.get("other_peak") else "")
              if q else "—") + far,
             q["name"] if q else ""),
            (fmt(q["dist_m"]) if q else "—", q["dist_m"] if q else -1),
            (q["dir"] if q else "—", q["az"] if q else -1),
            (fmt(q["ele_m"], 1) if q else "—", q["ele_m"] if q else -1),
            (fmt(r.get("ele_diff_mountains_minus_gsi"), 1), r.get("ele_diff_mountains_minus_gsi") if q else -99999),
            (fmt(r["coord_dem_m"], 1) + (f"<br><small>z{r['dem_zoom']}</small>" if r["dem_zoom"] else ""),
             r["coord_dem_m"] if r["coord_dem_m"] is not None else -1),
            (fmt(r.get("dem_minus_mountains"), 1), r.get("dem_minus_mountains") if r.get("dem_minus_mountains") is not None else -99999),
            (f"{html.escape(ng['name'])} {fmt(ng['dist_m'])}m" if ng else "—", ng["dist_m"] if ng else -1),
            ("● 別の山の近く" if r["near_other"] else "", 1 if r["near_other"] else 0),
            (f"{html.escape(osm['name'] or '(名前なし)')} {fmt(osm['dist_m'])}m {osm['dir']}" if osm else
             ("無し" if q is None else ""), osm["dist_m"] if osm else -1),
            (r["category"], CATEGORY_ORDER.index(r["category"])),
            (gt, gkey),
        ]
        tds = "".join(f'<td data-v="{html.escape(str(v))}"{" class=num" if i in numeric else ""}>{c}</td>'
                      for i, (c, v) in enumerate(cells))
        cls = ' class="flag"' if r["near_other"] else (' class="far"' if (r["ref_dist_m"] or 0) >= 300 else "")
        trs.append(f"<tr{cls}>{tds}</tr>")
    ths = "".join(f'<th data-i="{i}"{" data-num=1" if i in numeric or i in (13, 15, 16) else ""}>{h}</th>'
                  for i, h in enumerate(head))
    counts = " / ".join(f"{k} {meta['category_counts'].get(k, 0)}" for k in CATEGORY_ORDER)
    doc = f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>76座の座標の点検</title>
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --mute:#666; --line:#ddd; --flag:#fde2e2; --far:#fff4d6; --head:#f3f3f3; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#16181b; --fg:#e8e8e8; --mute:#a0a0a0; --line:#333;
  --flag:#4a2224; --far:#3d3418; --head:#23262a; }} }}
body {{ background:var(--bg); color:var(--fg); font:14px/1.5 system-ui, sans-serif; margin:16px; }}
h1 {{ font-size:20px; margin:0 0 8px; }} p {{ margin:4px 0; color:var(--mute); }}
.wrap {{ overflow-x:auto; }}
table {{ border-collapse:collapse; margin-top:12px; font-size:13px; }}
th, td {{ border:1px solid var(--line); padding:4px 6px; vertical-align:top; }}
th {{ background:var(--head); cursor:pointer; position:sticky; top:0; white-space:nowrap; }}
td.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
tr.flag td {{ background:var(--flag); }} tr.far td {{ background:var(--far); }}
small {{ color:var(--mute); }}
</style></head><body>
<h1>ヤマビヨリの 76 座の座標の点検</h1>
<p>見出しを押すと並べ替えます(もう一度押すと逆順)。最初は「ずれ m」の大きい順です。赤 = 別の山の近く、黄 = 山頂の点から 300m 以上。</p>
<p>区分: {html.escape(counts)}</p>
<p>出典: 国土地理院「日本の主な山岳標高」({html.escape(meta['gsi_file'])})。MOUNTAINS は {html.escape(meta['mountains_source'])}。
OSM の点は距離と方位だけを出しています(© OpenStreetMap contributors, ODbL)。座標の地点の標高は手元の国土地理院の標高タイル。
予報の格子は Open-Meteo の応答の latitude・longitude で判定(今の座標 → 1003 山の点)。
「参考」の標高は応答の elevation で、格子の標高ではなく問い合わせた地点の高さとみられる(格子が同じでも値が違うため)。
地上気温の差は temperature_2m の 1 日ぶんの最大の差で、地点の高さの違いが主(本体の山頂の値は気圧面から内挿)。作成 {html.escape(meta['generated'])}</p>
<div class="wrap"><table id="t"><thead><tr>{ths}</tr></thead><tbody>
{chr(10).join(trs)}
</tbody></table></div>
<script>
(function () {{
  var t = document.getElementById('t'), tb = t.tBodies[0], last = null, dir = 1;
  function sortBy(i, num) {{
    dir = (last === i) ? -dir : (num ? -1 : 1); last = i;
    var rows = Array.prototype.slice.call(tb.rows);
    rows.sort(function (a, b) {{
      var x = a.cells[i].getAttribute('data-v'), y = b.cells[i].getAttribute('data-v');
      if (num) {{ x = parseFloat(x); y = parseFloat(y); if (isNaN(x)) x = -1e12; if (isNaN(y)) y = -1e12; }}
      return x < y ? -dir : x > y ? dir : 0;
    }});
    rows.forEach(function (r) {{ tb.appendChild(r); }});
  }}
  Array.prototype.forEach.call(t.tHead.rows[0].cells, function (th) {{
    th.addEventListener('click', function () {{ sortBy(+th.getAttribute('data-i'), th.hasAttribute('data-num')); }});
  }});
  sortBy(6, true);
}})();
</script>
</body></html>
"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", action="store_true", help="通信しない(保存済みの予報の応答があれば使う)")
    ap.add_argument("--limit", type=int, default=REQUEST_LIMIT, help="通信の合計の上限(既定 60)")
    args = ap.parse_args(argv)

    import mountain_weather_core as core
    gsi, gsi_file = load_gsi()
    rows = audit(core.MOUNTAINS, gsi, load_dict_names(), load_osm_peaks(), LocalElevation())
    stop = None
    if not args.offline:
        stop = run_network(rows, limit=args.limit)
    attach_forecast(rows)
    counts = {}
    for r in rows:
        counts[r["category"]] = counts.get(r["category"], 0) + 1
    ledger = _load_json(LEDGER_PATH, {"requests": []})
    meta = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "gsi_file": gsi_file,
            "mountains_source": "mountain_weather_core.MOUNTAINS(今の値)", "category_counts": counts,
            "network_targets": [r["id"] for r in network_targets(rows)],
            "network_stop": stop, "http_attempts_total": sum(e.get("http_attempts", 1) for e in ledger["requests"])}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "mountains_coordinates.json"), "w", encoding="utf-8") as fh:
        json.dump({"meta": meta, "rows": rows}, fh, ensure_ascii=False, indent=1)
    write_html(rows, os.path.join(OUT_DIR, "mountains_coordinates.html"), meta)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
