"""実験: 富士山の方向の雲(2026-12-12。本体の探索・点数・レポートは変えない。通信しない)。

使い方:
  ./venv/Scripts/python.exe -X utf8 experiments/fuji_direction_cloud/fuji_direction_cloud.py \
      --json <探索の --json-out(--fuji-view --cloud-grid)> --cache-dir <その実行の cache/ の写し> \
      --dates 2026-12-12 2026-12-13 --out-dir <出力のフォルダ>

ねらい: 地形の上で富士山の頂が見える山(fuji_view.json の「見える」59 座)から、その日に富士山の方向が雲でふさがれていそうかを、
雲の格子(--cloud-grid。ECMWF IFS 0.25 度のマス)の気圧面の雲量で見る。**「見える」とは言わない**(雲以外のかすみ・樹林・細かい雲は見ていない)。

- 線: 山頂(MOUNTAINS の座標と fuji_view.json の viewer_ele_m + 目の高さ 1.6 m)から富士山(m012・3776 m)までを 1 km ごとに区切る。
- 線の高さ: 山の高さから富士山の高さへまっすぐ上がる高さから、地球の丸みと大気の屈折(k = 0.13。experiments/fuji_visible と同じ)で下がる分を引く。
- その高さの雲: 区切りの点が入るマスの 1 時間ごとの気圧面の雲量を、高さで直線補間する(cloud_grid.level_stack・at_above_below を呼ぶだけ)。
  マスの地面より低い気圧面は使わない。気圧面は 1000・925・850・700・600・500 hPa(およそ 0.1・0.8・1.5・3.0・4.2・5.6 km)なので粗い。
- 1 時刻の線の雲: 線の上の点の雲量の最大。
- 指示書の読み方(帯): マスごとに山頂の高さ〜富士山の頂の高さの帯の雲量の最大も、別の列で出す(線が高い所を通るマスでも低い雲を数えるので、きびしめ)。最大が CLEAR_PCT 未満なら、その時刻は「線の上に雲が少ない」。
- 日の見込み(6〜15 時の 10 時刻): 線の上に雲が少ない時刻の数で 3 つに分ける(境はどれも仮置き)。
  値の欠けた時刻・マスがあれば「分からない」。
- 視程(かすみ): 予報の visibility は山の点の地上付近の値だけで、100 km 先までのかすみは分からない。表には参考として山の点の値を出すだけ。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import cloud_grid  # noqa: E402  (呼ぶだけ。変えない)
from biyori_map import base as B  # noqa: E402

FUJI_ID = "m012"
EYE_M = 1.6                  # 目の高さ(experiments/fuji_visible と同じ)
REFRACTION_K = 0.13          # 大気の屈折(同上)
EARTH_R_M = 6371000.0
STEP_KM = 1.0                # 線を区切る間隔(仮置き)
HOURS = (6, 15)              # 見る時間帯(cloud_grid と同じ 6〜15 時)
CLEAR_PCT = B.CLOUD_LOW_PCT  # 線の上の雲が「少ない」とする境(30 %。地図の雲の段階と同じ。仮置き)
LIKELY_MIN_HOURS = 5         # 「見えそう」: 線の上に雲が少ない時刻が 10 のうち 5 以上(仮置き)
UNLIKELY_MAX_HOURS = 0       # 「見えなさそう」: 線の上に雲が少ない時刻が 0(仮置き)
LIKELY, MAYBE, UNLIKELY, UNKNOWN = "見えそう", "あやしい", "見えなさそう", "分からない"
VIS_MODEL_PREFIX = "best_match"


def distance_km(lat1, lon1, lat2, lon2):
    """2 点の大円距離(km)。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R_M / 1000.0 * math.asin(math.sqrt(h))


def bearing_deg(lat1, lon1, lat2, lon2):
    """1 から 2 を見た方位(度。北 0・東 90)。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def ray_height_m(h_view, h_target, x_m, d_m, k=REFRACTION_K, r=EARTH_R_M):
    """見る点から x_m 先の、線の高さ(海面から m)。まっすぐ上がる高さから、丸みと屈折で下がる分 (1-k)·x(D-x)/2R を引く。"""
    if d_m <= 0:
        return float(h_view)
    straight = h_view + (h_target - h_view) * x_m / d_m
    return straight - (1 - k) * x_m * (d_m - x_m) / (2 * r)


def line_samples(view, target, h_view, h_target, step_km=STEP_KM, cell=cloud_grid.CLOUD_GRID_DEG):
    """見る点 → 的の線を step_km ごとに区切る → [(マスの id, 線の高さ m, 見る点からの km)](両端を含む)。
    0.25 度のマスより十分短い距離なので、緯度・経度は直線で補間する。"""
    d_km = distance_km(view[0], view[1], target[0], target[1])
    n = max(1, int(math.ceil(d_km / step_km)))
    out = []
    for i in range(n + 1):
        t = i / n
        la = view[0] + (target[0] - view[0]) * t
        lo = view[1] + (target[1] - view[1]) * t
        out.append((B.cell_id(la, lo, cell), ray_height_m(h_view, h_target, t * d_km * 1000, d_km * 1000), t * d_km))
    return out


def cloud_at_height(hourly, i, height_m, ground=None):
    """1 マスの応答の i 番目の時刻の、その高さの雲量(%)。気圧面の値が無ければ None。"""
    v = cloud_grid.at_above_below(cloud_grid.level_stack(hourly, i, ground), height_m)
    return None if v is None else v[0]


def band_cloud(hourly, i, low_m, high_m, ground=None):
    """1 マスの i 番目の時刻の、low_m〜high_m の高さの帯の雲量の最大(%)。気圧面の値が無ければ None。
    高さの補間は直線なので、帯の中の最大は「帯の両端の値」と「帯の中にある気圧面の値」のどれか。"""
    stack = cloud_grid.level_stack(hourly, i, ground)
    if not stack:
        return None
    vals = [cloud_grid.at_above_below(stack, low_m)[0], cloud_grid.at_above_below(stack, high_m)[0]]
    vals += [c for h, c in stack if low_m <= h <= high_m]
    return max(vals)


def below_lowest_level(hourly, i, height_m, ground=None):
    """その高さが、使える気圧面のいちばん下より低いか(低いときの雲量は、いちばん下の面の値をそのまま使っていて、測った値ではない)。"""
    stack = cloud_grid.level_stack(hourly, i, ground)
    return bool(stack) and height_m < stack[0][0]


def hour_indexes(hourly, date, hours=HOURS):
    """その日の hours の時刻の位置の並び。そろわなければ None。"""
    idx = [i for i, t in enumerate((hourly or {}).get("time") or []) if t[:10] == date and hours[0] <= int(t[11:13]) <= hours[1]]
    return idx if len(idx) == hours[1] - hours[0] + 1 else None


def line_hours(samples, docs, date, hours=HOURS):
    """線の上の点の雲量の最大を、時刻ごとに → [最大 % または None(その時刻に値の無い点がある)]。
    docs: {マスの id: 応答の dict(hourly・elevation)}。線のマスが 1 つでも無ければ None を返す。"""
    if any(c not in docs for c, _, _ in samples):
        return None
    per_cell_idx = {}
    for c in {c for c, _, _ in samples}:
        idx = hour_indexes(docs[c].get("hourly"), date, hours)
        if idx is None:
            return None
        per_cell_idx[c] = idx
    out = []
    for k in range(hours[1] - hours[0] + 1):
        worst = 0.0
        for c, h, _ in samples:
            v = cloud_at_height(docs[c]["hourly"], per_cell_idx[c][k], h, docs[c].get("elevation"))
            if v is None:
                worst = None
                break
            worst = max(worst, v)
        out.append(None if worst is None else round(worst, 1))
    return out


def band_hours(samples, docs, date, low_m, high_m=None, hours=HOURS):
    """指示書の読み方: 線の上のマスごとに、山頂の高さ〜富士山の頂の高さの帯の雲量の最大 → 時刻ごとにマスの最大。
    high_m を省くと線のいちばん高い点(富士山の頂)。線のマスが 1 つでも無ければ None。"""
    if any(c not in docs for c, _, _ in samples):
        return None
    high_m = max(h for _, h, _ in samples) if high_m is None else high_m
    cells = list(dict.fromkeys(c for c, _, _ in samples))
    idx = {}
    for c in cells:
        idx[c] = hour_indexes(docs[c].get("hourly"), date, hours)
        if idx[c] is None:
            return None
    out = []
    for k in range(hours[1] - hours[0] + 1):
        vals = [band_cloud(docs[c]["hourly"], idx[c][k], low_m, high_m, docs[c].get("elevation")) for c in cells]
        out.append(None if any(v is None for v in vals) else round(max(vals), 1))
    return out


def clamped_points(samples, docs, date, hours=HOURS):
    """線の上の点のうち、ある時刻に線の高さが使える気圧面のいちばん下より低かった点の数(その点の雲量は測った値ではない)。"""
    n = 0
    for c, h, _ in samples:
        doc = docs.get(c)
        idx = hour_indexes((doc or {}).get("hourly"), date, hours) if doc else None
        if idx and any(below_lowest_level(doc["hourly"], i, h, doc.get("elevation")) for i in idx):
            n += 1
    return n


def classify(per_hour, clear_pct=CLEAR_PCT, likely_min=LIKELY_MIN_HOURS, unlikely_max=UNLIKELY_MAX_HOURS):
    """時刻ごとの線の雲の最大 → (見込み, 雲が少ない時刻の数)。値の欠けがあれば (分からない, None)。"""
    if per_hour is None or any(v is None for v in per_hour):
        return UNKNOWN, None
    clear = sum(1 for v in per_hour if v < clear_pct)
    if clear >= likely_min:
        return LIKELY, clear
    if clear <= unlikely_max:
        return UNLIKELY, clear
    return MAYBE, clear


def clear_hours_text(per_hour, hours=HOURS, clear_pct=CLEAR_PCT):
    """雲が少ない時刻を「6・7・8 時」の形で。"""
    if not per_hour or any(v is None for v in per_hour):
        return ""
    hs = [str(hours[0] + k) for k, v in enumerate(per_hour) if v < clear_pct]
    return "・".join(hs) + " 時" if hs else ""


def cache_path(cache_dir, prefix, lat, lon, days=15):
    return os.path.join(cache_dir, f"{prefix}_{lat:.4f}_{lon:.4f}_{days}d.json")


def load_cell_docs(cache_dir, cells, need):
    """必要なマスだけ、保存の写しから読む(通信しない)。見つからないマスは入れない。"""
    out = {}
    for c in cells:
        if c["id"] not in need:
            continue
        p = cache_path(cache_dir, cloud_grid.MODEL, c["lat"], c["lon"])
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                out[c["id"]] = json.load(f)
    return out


def min_visibility_km(cache_dir, lat, lon, date, hours=HOURS):
    """参考: 山の点の地上付近の視程(best_match の visibility)の、その日の hours の最小(km)。無ければ None。"""
    p = cache_path(cache_dir, VIS_MODEL_PREFIX, lat, lon)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        h = json.load(f).get("hourly") or {}
    vs = [v for t, v in zip(h.get("time") or [], h.get("visibility") or [])
          if t[:10] == date and hours[0] <= int(t[11:13]) <= hours[1] and isinstance(v, (int, float))]
    return round(min(vs) / 1000.0, 1) if vs else None


def run(data, fuji_doc, mountains, cache_dir, dates):
    """→ {日: [行の dict]}(行は山の並びのまま)。"""
    m_by_id = {m["id"]: m for m in mountains}
    fuji = m_by_id[FUJI_ID]
    target = (fuji["lat"], fuji["lon"])
    h_target = float(fuji["elevation_m"])
    grid = data["cloud_grid"]
    pool = [m for m in data["mountains"] if fuji_doc["mountains"].get(m["id"], {}).get("result") == "見える"]
    lines = {}
    for m in pool:
        base = m_by_id[m["id"]]
        h_view = float(fuji_doc["mountains"][m["id"]].get("viewer_ele_m") or base["elevation_m"]) + EYE_M
        lines[m["id"]] = line_samples((base["lat"], base["lon"]), target, h_view, h_target)
    need = {c for s in lines.values() for c, _, _ in s}
    docs = load_cell_docs(cache_dir, grid["cells"], need)
    out = {}
    for date in dates:
        rows = []
        for m in pool:
            base = m_by_id[m["id"]]
            f = fuji_doc["mountains"][m["id"]]
            s = lines[m["id"]]
            per_hour = line_hours(s, docs, date)
            label, clear = classify(per_hour)
            band = band_hours(s, docs, date, s[0][1])
            band_label, band_clear = classify(band)
            rows.append({
                "id": m["id"], "name": base["name"], "dist_km": round(distance_km(base["lat"], base["lon"], *target), 1),
                "az_deg": round(bearing_deg(base["lat"], base["lon"], *target), 1), "az_name": f.get("az_name"),
                "view_m": round(s[0][1]), "ray_min_m": round(min(h for _, h, _ in s)), "cells": len({c for c, _, _ in s}),
                "clear_hours": clear, "clear_text": clear_hours_text(per_hour),
                "best_pct": None if not per_hour or None in per_hour else min(per_hour),
                "per_hour": per_hour, "label": label, "band_hours": band, "band_label": band_label, "band_clear": band_clear,
                "clamped": clamped_points(s, docs, date),
                "vis_min_km": min_visibility_km(cache_dir, base["lat"], base["lon"], date),
            })
        out[date] = rows
    return out


ORDER = {LIKELY: 0, MAYBE: 1, UNLIKELY: 2, UNKNOWN: 3}


def table_md(date, rows):
    rows = sorted(rows, key=lambda r: (ORDER[r["label"]], -(r["clear_hours"] or 0), r["dist_km"]))
    counts = {k: sum(1 for r in rows if r["label"] == k) for k in ORDER}
    band_counts = {k: sum(1 for r in rows if r["band_label"] == k) for k in ORDER}
    clamped = sum(1 for r in rows if r["label"] == LIKELY and r["clamped"])
    md = [f"## {date}(6〜15 時)", "",
          "見込みの数(線の高さ): " + "・".join(f"{k} {v}" for k, v in counts.items()), "",
          "見込みの数(帯で数えた。指示書の読み方): " + "・".join(f"{k} {v}" for k, v in band_counts.items()), "",
          f"「見えそう」のうち、線の上に低すぎて測れない点がある山: {clamped}", "",
          "| 見込み | 山 | 富士山まで | 方位 | 見る高さ | 線の上に雲が少ない時刻(/10) | 線の雲の最大がいちばん小さい時刻の値 | 帯で数えた見込み(雲が少ない時刻) | 低すぎて測れない点 | 山の点の視程の最小(参考) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        ch = "—" if r["clear_hours"] is None else f"{r['clear_hours']}({r['clear_text']})" if r["clear_text"] else "0"
        best = "—" if r["best_pct"] is None else f"{r['best_pct']:.0f} %"
        vis = "—" if r["vis_min_km"] is None else f"{r['vis_min_km']} km"
        band = r["band_label"] + ("" if r["band_clear"] is None else f"({r['band_clear']})")
        md.append(f"| {r['label']} | {r['name']} | {r['dist_km']} km | {r['az_name']}({r['az_deg']:.0f}°) | {r['view_m']} m | {ch} | {best} | {band} | {r['clamped']} | {vis} |")
    return md + [""]


def main(argv=None):
    ap = argparse.ArgumentParser(description="富士山の方向の雲(実験。通信しない)")
    ap.add_argument("--json", required=True, help="探索の --json-out(--fuji-view --cloud-grid)")
    ap.add_argument("--cache-dir", required=True, help="その実行の cache/ の写し")
    ap.add_argument("--dates", nargs="+", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    import fuji_view
    import mountain_weather_core as core
    with open(a.json, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not data.get("cloud_grid"):
        print("この数値データには cloud_grid がありません(--cloud-grid を付けた実行の --json-out を指定してください)。")
        return 2
    result = run(data, fuji_view.load(), core.MOUNTAINS, a.cache_dir, a.dates)
    os.makedirs(a.out_dir, exist_ok=True)
    md = ["# 富士山の方向の雲(実験。「見える」とは言っていません)", "",
          f"- 探索の数値データ: 雲の格子の取得 {data['cloud_grid'].get('fetched_at')}、山の予報のいちばん古い取得 {data.get('oldest_fetched_at')}",
          f"- 線の上に雲が少ない = 線の上の点の雲量(気圧面を高さで補間)の最大が {CLEAR_PCT} % 未満。"
          f"見えそう = 10 時刻のうち {LIKELY_MIN_HOURS} 以上、見えなさそう = {UNLIKELY_MAX_HOURS}、あやしい = その間(どれも仮置き)。",
          "- 帯で数えた見込み: 指示書の読み方。線の上のマスごとに、山頂の高さ〜富士山の頂の高さの帯の雲量の最大を見る(同じ 30 %・同じ時刻の数の境)。",
          "- 低すぎて測れない点: 線の高さが、そのマスで使える気圧面のいちばん下より低かった点の数(その点はいちばん下の面の値で代わりにしている)。",
          "- 視程は山の点の地上付近の予報(best_match の visibility)の 6〜15 時の最小で、参考だけ(判定には使っていない。遠くのかすみは分からない)。", ""]
    for date, rows in result.items():
        md += table_md(date, rows)
        with open(os.path.join(a.out_dir, f"fuji-direction-{date}.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "name", "label", "clear_hours", "band_label", "band_clear_hours", "clamped_points", "dist_km", "az_deg",
                        "view_m", "ray_min_m", "cells", "vis_min_km"]
                       + [f"h{HOURS[0] + k:02d}" for k in range(HOURS[1] - HOURS[0] + 1)])
            for r in rows:
                w.writerow([r["id"], r["name"], r["label"], r["clear_hours"], r["band_label"], r["band_clear"], r["clamped"],
                            r["dist_km"], r["az_deg"], r["view_m"], r["ray_min_m"],
                            r["cells"], r["vis_min_km"]] + (r["per_hour"] or [""] * (HOURS[1] - HOURS[0] + 1)))
    with open(os.path.join(a.out_dir, "fuji-direction.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    for date, rows in result.items():
        print(date, " ".join(f"{k} {sum(1 for r in rows if r['label'] == k)}" for k in ORDER),
              "/ 帯:", " ".join(f"{k} {sum(1 for r in rows if r['band_label'] == k)}" for k in ORDER),
              "/ 見えそうで測れない点あり:", sum(1 for r in rows if r["label"] == LIKELY and r["clamped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
