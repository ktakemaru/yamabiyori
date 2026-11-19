"""展望図の実証 段階3.9 6 章: 山の雲が薄く出ていないかの調べ(図は変えない。合わせるための変更もしない)。

1. 表: 翌日(DAY)の 6・8・10・12 時、6 視点から名前の出る百名山について、
   山頂の高さの雲量(今の図の値 = 保存済みの予報 om35 で図と同じ計算)/その山の位置の降水量/低層雲・中層雲・総雲量/
   途中の雲(今の図のやり方と、段階3.8 9 章の視線に沿ったやり方)。
   降水量は om35 に無いので、同じ点を雲の変数 + 降水量で取り直す(om39p。1 回の重さ 1.9)。取り直した予報の回は、
   図の予報(om35)より新しい。比べがずれないよう、数える表は取り直した予報の中だけで作る(山頂の雲量も同じ計算で)。
2. 数: 降水 ≥ PRECIP_MM(0.1mm/時。仮)なのに山頂の雲量 < 50% の山と時刻の数。山頂の高さをはさむ 2 つの気圧面の
   「高いほうの面の値」「大きいほうの値」を使ったときの数。
3. 候補ごとの答え合わせの数(これまでの 6 枚・古い 8 枚。保存済みの予報で通信なし)。
   候補 A「降水があるときは雲量を下げない」は、検証日の保存済みの予報に降水量が無いので数えられない(報告に書く)。

使い方: ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage39_cloudcheck.py --fetch | --table | --recount
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage38_run as r8  # noqa: E402
import stage39_run as r9  # noqa: E402
import stage3_weather as w  # noqa: E402

PRECIP_MM = 0.1
LOW_PCT = 50.0
HOURS = (6, 8, 10, 12)
OM39P = os.path.join(w.WEATHER_DIR, "om39p")
HOURLY39P = ["cloudcover", "cloudcover_low", "cloudcover_mid", "cloudcover_high", "precipitation"] + \
    core.level_stack_vars(kinds=["cloudcover"])
ARCHIVE_DIR = os.path.join(os.path.dirname(ROOT), "yamabiyori-archive", "stage39-cloudcheck-2026-11-20")
OUT = os.path.join(r9.OUT, "cloudcheck")


# ---------------------------------------------------------------------------
# 山頂の高さの雲量の 3 通り
# ---------------------------------------------------------------------------
def bracket(hourly, idx, alt):
    """山頂の高さをはさむ 2 つの面 [(高さ, 雲量)]。範囲の外は端の 1 つ。"""
    pts = core.level_profile(hourly, "cloudcover", idx)
    if not pts:
        return []
    if alt <= pts[0][0]:
        return [pts[0]]
    if alt >= pts[-1][0]:
        return [pts[-1]]
    for a, b in zip(pts, pts[1:]):
        if a[0] <= alt <= b[0]:
            return [a, b]
    return []


def summit_variants(hourly, idx, alt):
    br = bracket(hourly, idx, alt)
    if not br:
        return {"now": None, "upper": None, "max": None}
    return {"now": core.interp_at_altitude(hourly, "cloudcover", idx, alt), "upper": br[-1][1],
            "max": max(v for _, v in br)}


# ---------------------------------------------------------------------------
# 取得
# ---------------------------------------------------------------------------
def points_for_views():
    """6 視点の図に名前の出る百名山(tier 大)の点。{row_id: {lat, lon, elev_m, label, views}}。"""
    out = {}
    for key, name in r9.VIEWS:
        parts = r6.load_parts36(key)
        for p in parts["peaks"]:
            if p["tier"] != "大":
                continue
            pt = parts["points"].get(p["row_id"])
            if not pt:
                continue
            q = out.setdefault(p["row_id"], {"lat": pt["lat"], "lon": pt["lon"], "elev_m": pt["elev_m"],
                                              "label": p["label"], "views": []})
            q["views"].append(key)
    return out


def path39p(lat, lon, day):
    return os.path.join(OM39P, f"jma_msm_{w.point_key(lat, lon)}_d{day}.json")


def fetch(day=r9.DAY):
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35(r9.LEDGER39)
    pts = points_for_views()
    n0, w0 = r9.used39(led)
    wt = core.request_weight({"hourly": HOURLY39P, "forecast_days": 1})
    need = [p for p in pts.values() if not os.path.exists(path39p(p["lat"], p["lon"], day))]
    print("点", len(pts), "取る", len(need), "重さ", round(len(need) * wt, 1), "台帳の今", n0, round(w0, 1), flush=True)
    if n0 + 1 + len(need) > r9.FRONT_REQUEST_LIMIT or w0 + 1.8 + len(need) * wt > r9.FRONT_WEIGHT_LIMIT:
        raise SystemExit("前半の上限を超えるので取らない")
    os.makedirs(OM39P, exist_ok=True)
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    seen = set()
    for p in need:
        k = w.point_key(p["lat"], p["lon"])
        if k in seen:
            continue
        seen.add(k)
        params = {"latitude": p["lat"], "longitude": p["lon"], "start_date": day, "end_date": day,
                  "timezone": "Asia/Tokyo", "hourly": ",".join(HOURLY39P), "models": "jma_msm"}
        resp = core.get_with_retry("https://api.open-meteo.com/v1/forecast", params)
        led.add(1, wt, resp.status_code, "3.9 6章 降水", "jma_msm", k, day)
        if resp.status_code == 200:
            path = path39p(p["lat"], p["lon"], day)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(resp.text)
            shutil.copy(path, ARCHIVE_DIR)
    led.save()
    n1, w1 = r9.used39(led)
    print("台帳の合計", n1, round(w1, 1), flush=True)


# ---------------------------------------------------------------------------
# 表
# ---------------------------------------------------------------------------
def table(day=r9.DAY):
    import stage37_report as rp7
    import stage38_verify as v8
    r6.use_archive(False)
    r8._no_fetch()
    states = rp7.make_states(day, HOURS)
    pts = points_for_views()
    rows = []
    for key, name in r9.VIEWS:
        parts = r6.load_parts36(key)
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        ll = (parts["v"]["lat"], parts["v"]["lon"])
        mts = r.figure_mountains(parts)
        for st, _, h in states:
            if h is None:
                continue
            sc = r8.compute_scene38(ll[0], ll[1], obs, day, h, ll, mts)
            sl = v8.scene_los(ll[0], ll[1], obs, day, h, ll, mts)
            los = {x["key"]: x for x in sl["rows"]}
            for x in sc["rows"]:
                q = pts.get(x["key"])
                if q is None:
                    continue
                path = os.path.join(OM39P, f"jma_msm_{w.point_key(q['lat'], q['lon'])}_d{day}.json")
                fresh = None
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as fh:
                        fresh = json.load(fh).get("hourly")
                i = fresh["time"].index(h) if fresh and h in fresh["time"] else None
                v = summit_variants(fresh, i, q["elev_m"]) if i is not None else {}
                rows.append({"view": key, "hour": int(h[-5:-3]), "key": x["key"], "label": q["label"], "elev_m": q["elev_m"],
                             "dist_km": round(x["dist_km"], 1),
                             "fig_summit": x.get("summit_cloud"), "fig_path": (x.get("path") or {}).get("max"),
                             "fig_path_los": ((los.get(x["key"]) or {}).get("path") or {}).get("max"),
                             "precip": fresh["precipitation"][i] if i is not None else None,
                             "low": fresh["cloudcover_low"][i] if i is not None else None,
                             "mid": fresh["cloudcover_mid"][i] if i is not None else None,
                             "total": fresh["cloudcover"][i] if i is not None else None,
                             "s_now": v.get("now"), "s_upper": v.get("upper"), "s_max": v.get("max")})
    counts = {}
    for vk in ("s_now", "s_upper", "s_max"):
        hits = [x for x in rows if x["precip"] is not None and x["precip"] >= PRECIP_MM and x[vk] is not None
                and x[vk] < LOW_PCT]
        counts[vk] = {"n": len(hits), "uniq_mountain_hour": len({(x["key"], x["hour"]) for x in hits})}
    wet = [x for x in rows if x["precip"] is not None and x["precip"] >= PRECIP_MM]
    counts["wet_rows"] = len(wet)
    counts["wet_uniq_mountain_hour"] = len({(x["key"], x["hour"]) for x in wet})
    counts["rows"] = len(rows)
    counts["fig_vs_fresh_mean_abs"] = round(sum(abs(x["fig_summit"] - x["s_now"]) for x in rows
                                                if x["fig_summit"] is not None and x["s_now"] is not None) /
                                            max(1, sum(1 for x in rows if x["fig_summit"] is not None and x["s_now"] is not None)), 1)
    os.makedirs(OUT, exist_ok=True)
    c2.dump({"rows": rows, "counts": counts}, os.path.join(OUT, "table.json"))
    print(json.dumps(counts, ensure_ascii=False), flush=True)
    return rows, counts


# ---------------------------------------------------------------------------
# 候補ごとの答え合わせの数(通信しない)
# ---------------------------------------------------------------------------
def recount():
    import stage37_old as o7
    import stage37_report as rp7
    import stage38_verify as v8
    v8.g8_no_fetch()
    m = f.load_map()
    orig = sk.cloud_at_altitude
    res = {}
    for nm in ("now", "upper", "max"):
        def fn(hourly, idx, alt_m, nm=nm):
            if nm == "now":
                return orig(hourly, idx, alt_m)
            return summit_variants(hourly, idx, alt_m)[nm]
        sk.cloud_at_altitude = fn
        try:
            with v8.Patch(r8.compute_scene38, figure_fn=lambda *a, **k: {"file": "", "size": 0, "overlaps": 0, "unplaced": [],
                                                                          "labels_out_of_frame": [], "n_names": 0, "states": [],
                                                                          "default": "", "notes": {}, "stats": {}},
                          ver_out=os.path.join(OUT, "_recount_" + nm), old_figs=()):
                rc = rp7.recount36(m)
                res[nm] = {"six": v8.counts_of(rc["counts"])}
                r6.use_archive(False)
                o = o7.report()
                res[nm]["old"] = v8.counts_of(o["counts"])
        finally:
            sk.cloud_at_altitude = orig
        print(nm, json.dumps(res[nm], ensure_ascii=False), flush=True)
    os.makedirs(OUT, exist_ok=True)
    c2.dump(res, os.path.join(OUT, "recount.json"))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--recount", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        fetch()
    if a.table:
        table()
    if a.recount:
        recount()


if __name__ == "__main__":
    main()
