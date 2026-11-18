"""展望図の実証 段階3.5 第A部: 検証日の予報を取って保存する(docs/panorama-stage3.5-instructions.md 3 章)。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_fetch.py --build-map        # 対応表を作る(C:/temp)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_fetch.py --test-start-date  # 1 点で start_date を試す
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_fetch.py --estimate
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage35_fetch.py --fetch P1 [--max-requests N]

個人の記録の扱い(指示書 1 章 5):
- 視点の緯度経度・日付・時刻は、実行のときに C:/temp/panorama-weather/verification_map.json からだけ読む。
  このファイルは、C:/temp/peakfinder/weather_labels.json(表)と、写真のファイル名(日付・時刻・緯度経度)と、
  C:/temp/panorama-weather/verification.json(雷岩の検証日の 2 時点)から作る。写真そのものは開かない。
- このコードと commit する文書には、日付・時刻・緯度経度を書かない(「検証日 A〜D」「写真 1〜6」「視点 P1〜」)。

取り方:
- 通信は本体の get_with_retry。1 回の通信は 1 地点・1 モデル・その 1 日(start_date = end_date)。
- モデルは本体と同じ順(気象庁 MSM を主、MSM の値が無い時間は ECMWF IFS 0.25)。MSM を先に取り、使う時刻に
  MSM の雲の値が欠けている地点だけ ECMWF を取る(合わせた結果は、両方を取って合わせるのと同じ。通信を減らすため)。
- 保存は cache/panorama/weather/om35/(本体の cache/ には書かない)と、同じものを C:/temp/panorama-weather/archive/ へ。
- 台帳 cache/panorama/weather/ledger35.json(回数・重さ・時刻・状態)。上限: 1 回の実行で 1,400 回・重さ 5,000。
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import shutil
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage3_weather as w  # noqa: E402

TEMP = "C:/temp/panorama-weather"
LABELS = "C:/temp/peakfinder/weather_labels.json"
PHOTO_DIR = "C:/temp/peakfinder"
VERIFY = os.path.join(TEMP, "verification.json")
MAP = os.path.join(TEMP, "verification_map.json")
ARCHIVE = os.path.join(TEMP, "archive")
OM35 = os.path.join(w.WEATHER_DIR, "om35")
LEDGER35 = os.path.join(w.WEATHER_DIR, "ledger35.json")

RUN_REQUEST_LIMIT = 1400
RUN_WEIGHT_LIMIT = 5000.0
SAME_PLACE_M = 100.0                       # 指示書 3.1(同じ日・100m 以内は 1 つの視点)
GRID_AZ_STEP = 10.0                        # 指示書 3.2-2(超えそうなら 20°)
GRID_DISTS_KM = (20.0, 50.0, 100.0)        # 指示書 3.2-2(超えそうなら 100km を外す)
CLOUD_VARS = ["cloudcover", "cloudcover_low", "cloudcover_mid", "cloudcover_high"]
HOURLY35 = CLOUD_VARS + ["visibility"] + core.level_stack_vars(kinds=["cloudcover"])
LEVEL_CLOUD_VARS = [core.level_var("cloudcover", h) for h in core.LEVEL_STACK_HPA]
FILE_RE = re.compile(r"^(\d{8})_(\d{6})_(-?\d+\.\d+)_(-?\d+\.\d+)")


# ---------------------------------------------------------------------------
# 対応表(C:/temp にだけ置く)
# ---------------------------------------------------------------------------
def parse_photo_name(fn: str):
    m = FILE_RE.match(os.path.basename(fn))
    if not m:
        return None
    d, t, lat, lon = m.groups()
    return {"date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "time": f"{t[:2]}:{t[2:4]}", "lat": float(lat), "lon": float(lon)}


def group_viewpoints(photos: list, same_m: float = SAME_PLACE_M) -> list:
    """photos: [{"n", "date", "lat", "lon", ...}]。同じ日・same_m 以内の写真を 1 つの視点にまとめる(写真の順)。
    返り値: [{"photos": [n...], "date", "lat", "lon"}](位置は最初の写真)。"""
    import geometry as g
    out = []
    for p in photos:
        for v in out:
            if v["date"] == p["date"] and g.vincenty_inverse(v["lat"], v["lon"], p["lat"], p["lon"])[0] <= same_m:
                v["photos"].append(p["n"])
                break
        else:
            out.append({"photos": [p["n"]], "date": p["date"], "lat": p["lat"], "lon": p["lon"]})
    return out


def build_map():
    with open(LABELS, encoding="utf-8") as fh:
        labels = json.load(fh)
    names = set(os.listdir(PHOTO_DIR))
    photos = []
    for n, ph in enumerate(labels["photos"], start=1):
        if ph["file"] not in names:
            raise SystemExit(f"写真 {n} のファイル名が一覧に無い")
        p = parse_photo_name(ph["file"])
        p.update({"n": n, "viewer_ele_m": float(ph["viewer_ele_m"]), "file": ph["file"]})
        if p["date"] != ph["date"] or p["time"] != ph["time"]:
            p["note"] = "表の日付・時刻とファイル名が違う(ファイル名を使う)"
        photos.append(p)
    vgroups = group_viewpoints(photos)
    dates = sorted({p["date"] for p in photos})
    with open(VERIFY, encoding="utf-8") as fh:
        ver = json.load(fh)
    if ver["date"] not in dates:
        dates = sorted(dates + [ver["date"]])
    date_label = {d: "検証日 " + "ABCDEFG"[i] for i, d in enumerate(dates)}
    vps = []
    for i, vg in enumerate(vgroups, start=1):
        ph = [p for p in photos if p["n"] in vg["photos"]]
        vps.append({"id": f"P{i}", "photos": vg["photos"], "date": vg["date"], "date_label": date_label[vg["date"]],
                    "lat": vg["lat"], "lon": vg["lon"], "ele_m": ph[0]["viewer_ele_m"],
                    "times": sorted({p["time"] for p in ph})})
    out = {"note": "個人の記録の対応表。commit しない。", "made_at": datetime.now().isoformat(timespec="seconds"),
           "photos": [{k: p[k] for k in ("n", "file", "date", "time", "lat", "lon", "viewer_ele_m") } for p in photos],
           "dates": date_label, "viewpoints": vps,
           "raiiwa": {"date": ver["date"], "date_label": date_label[ver["date"]],
                      "times": [t["time"] for t in ver["times"]]}}
    os.makedirs(TEMP, exist_ok=True)
    with open(MAP, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    return out


def load_map():
    with open(MAP, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# 地点
# ---------------------------------------------------------------------------
def grid_points(lat, lon, az_step=GRID_AZ_STEP, dists_km=GRID_DISTS_KM) -> list:
    """方角の格子: 方位 az_step ごと × 距離。返り値: [{"az", "dist_km", "lat", "lon"}](方位の順、同じ方位は近い順)。"""
    out = []
    n = int(round(360.0 / az_step))
    for i in range(n):
        az = i * az_step
        for dk in dists_km:
            la, lo = c2.dest_points(lat, lon, az, dk * 1000.0)
            out.append({"az": az, "dist_km": dk, "lat": float(la), "lon": float(lo)})
    return out


def find_label_mountain(name: str, label_ele_m: float, viewer: dict, gsi: list, max_m: float):
    """表の山名を、76 座(MOUNTAINS)と国土地理院 1003 山の点で照らす(点検の照らし方: 括弧を外した名前・括弧の中の名前)。
    視点から max_m(図の範囲)より遠い点は使わない。候補が 2 つ以上なら、標高が表の値にいちばん近いもの(差は返す)。
    見つからなければ None(座標を作らない)。"""
    import audit_mountain_coordinates as au
    import geometry as g
    keys = au.mountain_keys(name)
    cands = []
    for m in core.MOUNTAINS:
        if set(keys) & au.name_variants(m["name"]):
            cands.append({"src": "MOUNTAINS", "id": m["id"], "name": m["name"], "lat": m["lat"], "lon": m["lon"],
                          "ele_m": float(m["elevation_m"])})
    for q in gsi:
        if set(keys) & set(q["variants"]):
            cands.append({"src": "1003", "id": q["id"], "name": q["name"], "lat": q["lat"], "lon": q["lon"],
                          "ele_m": q["ele_m"]})
    near = []
    for cnd in cands:
        d, az = g.vincenty_inverse(viewer["lat"], viewer["lon"], cnd["lat"], cnd["lon"])
        if d <= max_m:
            near.append(dict(cnd, dist_km=d / 1000.0, az=az, ele_diff_m=cnd["ele_m"] - float(label_ele_m)))
    if not near:
        return None, len(cands)
    near.sort(key=lambda x: (abs(x["ele_diff_m"]), 0 if x["src"] == "MOUNTAINS" else 1))
    best = dict(near[0], n_candidates=len(near))
    return best, len(cands)


# ---------------------------------------------------------------------------
# 取得
# ---------------------------------------------------------------------------
class Ledger35:
    def __init__(self, path=LEDGER35):
        self.path = path
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                self.d = json.load(fh)
        else:
            self.d = {"calls": [], "runs": []}
        self.run_requests = 0
        self.run_weight = 0.0
        self.run = {"start": datetime.now().isoformat(timespec="seconds"), "requests": 0, "weight": 0.0}
        self.d["runs"].append(self.run)

    def add(self, attempts, weight, status, purpose, model, key, day):
        self.run_requests += attempts
        self.run_weight += weight * attempts
        self.run["requests"], self.run["weight"] = self.run_requests, round(self.run_weight, 1)
        self.d["calls"].append({"time": datetime.now().isoformat(timespec="seconds"), "attempts": attempts,
                                "weight": weight, "status": status, "purpose": purpose, "model": model, "key": key,
                                "day": day})
        self.save()

    def totals(self):
        return {"attempts": sum(x["attempts"] for x in self.d["calls"]),
                "weight": round(sum(x["attempts"] * x["weight"] for x in self.d["calls"]), 1)}

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.d, fh, ensure_ascii=False, indent=1)


def params_for(lat, lon, model, day):
    return {"latitude": lat, "longitude": lon, "start_date": day, "end_date": day, "timezone": "Asia/Tokyo",
            "hourly": list(HOURLY35), "models": model}


def cache_path35(model, lat, lon, day):
    return os.path.join(OM35, f"{model}_{w.point_key(lat, lon)}_d{day}.json")


def archive(path):
    os.makedirs(ARCHIVE, exist_ok=True)
    dst = os.path.join(ARCHIVE, os.path.basename(path))
    if not os.path.exists(dst):
        shutil.copy2(path, dst)


def fetch_day(lat, lon, model, day, ledger: Ledger35, purpose):
    """1 地点・1 モデル・1 日。保存済みなら読む(取り直さない)。失敗は None。上限は w.StopWeather。"""
    path = cache_path35(model, lat, lon, day)
    if os.path.exists(path):
        archive(path)
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    params = params_for(lat, lon, model, day)
    wt = core.request_weight(params)
    if (ledger.run_requests + core.MAX_RETRIES > RUN_REQUEST_LIMIT
            or ledger.run_weight + wt * core.MAX_RETRIES > RUN_WEIGHT_LIMIT):
        raise w.StopWeather(f"1 回の実行の上限に近いので取らない(今 {ledger.run_requests} 回・重さ {ledger.run_weight:.0f})")
    before = core.open_meteo_run_stats().requests
    key = w.point_key(lat, lon)
    try:
        resp = core.get_with_retry(core.OPEN_METEO_URL, params)
    except core.OpenMeteoRateLimitError as e:
        ledger.add(core.open_meteo_run_stats().requests - before, wt, f"429 {e.kind}", purpose, model, key, day)
        if e.kind in ("hourly", "daily", "unknown") or e.exhausted_minutely:
            raise w.StopWeather(f"Open-Meteo の利用上限(種類 {e.kind}、reason {e.reason})")
        return None
    except Exception as e:  # noqa: BLE001
        ledger.add(core.open_meteo_run_stats().requests - before, wt, f"失敗 {type(e).__name__}", purpose, model, key, day)
        return None
    ledger.add(core.open_meteo_run_stats().requests - before, wt, resp.status_code, purpose, model, key, day)
    if resp.status_code != 200:
        return None
    data = resp.json()
    data["_fetched_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(OM35, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    archive(path)
    return data


def needs_ecmwf(msm: dict, hours: list) -> bool:
    """使う時刻(hours: "YYYY-MM-DDTHH:00" の list)に、MSM の雲の値(総・低・中・高・気圧面ごと)が 1 つでも欠けていれば True。"""
    if not msm:
        return True
    h = msm.get("hourly") or {}
    times = h.get("time") or []
    for t in hours:
        if t not in times:
            return True
        i = times.index(t)
        for var in CLOUD_VARS + LEVEL_CLOUD_VARS:
            col = h.get(var) or []
            if i >= len(col) or col[i] is None:
                return True
    return False


def merge35(msm: dict, ecmwf: dict) -> dict:
    """w.merge_models と同じ順(MSM の値が無い時間は ECMWF)。変数は HOURLY35。応答の elevation(格子の標高)も残す。"""
    mh, eh = (msm or {}).get("hourly") or {}, (ecmwf or {}).get("hourly") or {}
    times = mh.get("time") or eh.get("time") or []
    eidx = {t: i for i, t in enumerate(eh.get("time") or [])}
    out = {"time": list(times)}
    src = []
    for i, t in enumerate(times):
        src.append("MSM")
    for var in HOURLY35:
        mv, ev = mh.get(var) or [], eh.get(var) or []
        col = []
        for i, t in enumerate(times):
            v = mv[i] if i < len(mv) else None
            if v is None:
                j = eidx.get(t)
                v = ev[j] if j is not None and j < len(ev) else None
                if v is not None and var in CLOUD_VARS:
                    src[i] = "ECMWF"
            col.append(v)
        out[var] = col
    out["_model"] = src
    out["_grid_elevation_m"] = (msm or {}).get("elevation", (ecmwf or {}).get("elevation"))
    out["_grid_latlon"] = ((msm or ecmwf or {}).get("latitude"), (msm or ecmwf or {}).get("longitude"))
    return out


def load_point(lat, lon, day, hours, ledger, purpose, allow_fetch=True):
    """MSM、足りなければ ECMWF。返り値: 合わせた hourly(取れなければ None)。"""
    if not allow_fetch and not os.path.exists(cache_path35("jma_msm", lat, lon, day)):
        return None
    msm = fetch_day(lat, lon, "jma_msm", day, ledger, purpose)
    ec = None
    if needs_ecmwf(msm, hours):
        if allow_fetch or os.path.exists(cache_path35("ecmwf_ifs025", lat, lon, day)):
            ec = fetch_day(lat, lon, "ecmwf_ifs025", day, ledger, purpose)
    if msm is None and ec is None:
        return None
    return merge35(msm, ec)


# ---------------------------------------------------------------------------
def viewpoint_points(vp: dict, gsi, label_rows, grid=True, az_step=GRID_AZ_STEP, dists=GRID_DISTS_KM):
    """視点ごとの地点の一覧: 視点・格子・表の山。label_rows: [(山名, 標高)]。"""
    import stage25_summits as s25
    pts = [{"kind": "viewer", "lat": vp["lat"], "lon": vp["lon"], "elev_m": vp["ele_m"]}]
    if grid:
        for gp in grid_points(vp["lat"], vp["lon"], az_step, dists):
            pts.append(dict(gp, kind="grid"))
    missing = []
    for name, ele in label_rows:
        best, n_all = find_label_mountain(name, ele, vp, gsi, s25.FAR_M)
        if best is None:
            missing.append({"name": name, "n_same_name_anywhere": n_all})
            continue
        pts.append({"kind": "label", "name": name, "lat": best["lat"], "lon": best["lon"], "elev_m": best["ele_m"],
                    "src": best["src"], "matched_name": best["name"], "ele_diff_m": round(best["ele_diff_m"], 1),
                    "dist_km": round(best["dist_km"], 2), "az": round(best["az"], 2),
                    "n_candidates": best["n_candidates"]})
    return pts, missing


def hours_for(day, times):
    """写真の時刻にいちばん近い予報の時刻(毎時)。30 分ちょうどは後の時刻。"""
    out = []
    for t in times:
        hh, mm = map(int, t.split(":"))
        h = hh + (1 if mm >= 30 else 0)
        out.append(f"{day}T{min(h, 23):02d}:00")
    return sorted(set(out))


def raiiwa_viewpoint():
    """雷岩(OSM の展望地。段階3 と同じ視点)。緯度経度は保存済みの OSM の応答から、実行のときに読む。"""
    import stage21_osm_viewpoints as ov
    import viewpoints as vps
    vp_all, _ = vps.build(ov.LocalElev())
    return vp_all["m058"]["viewpoint"]


def plan_viewpoints(m: dict, labels: dict):
    """取る視点の一覧: P1〜(写真)と RAI(雷岩、検証日の 2 時点+写真の時刻)。
    P4(写真 5)は雷岩の OSM の点から 100m より離れているので別の視点だが、格子は雷岩の格子を使う(格子の間隔
    3.5km 以上・予報の格子 約 5km に比べて十分近い。通信を増やさないため)。"""
    gsi = None
    out = []
    import stage1_daibosatsu as s1
    gsi, _ = s1.load_gsi()
    rv = raiiwa_viewpoint()
    for vp in m["viewpoints"]:
        rows = []
        for n in vp["photos"]:
            for mt in labels["photos"][n - 1]["mountains"]:
                if (mt["name"], mt["ele_m"]) not in rows:
                    rows.append((mt["name"], mt["ele_m"]))
        share = vp["date"] == m["raiiwa"]["date"] and __import__("geometry").vincenty_inverse(
            vp["lat"], vp["lon"], rv["lat"], rv["lon"])[0] <= 200.0
        pts, missing = viewpoint_points(vp, gsi, rows, grid=not share)
        out.append({"id": vp["id"], "date": vp["date"], "times": vp["times"], "points": pts, "missing": missing,
                    "grid_from": "RAI" if share else vp["id"]})
    rvp = {"lat": rv["lat"], "lon": rv["lon"], "ele_m": None}
    pts, _ = viewpoint_points(rvp, gsi, [])
    out.append({"id": "RAI", "date": m["raiiwa"]["date"], "times": m["raiiwa"]["times"], "points": pts, "missing": [],
                "grid_from": "RAI"})
    return out


def fetch_plan(plan, ids, ledger, allow_fetch=True):
    """plan の視点(ids)の地点を取る。返り値: {"done", "failed", "stopped"}。"""
    done, failed, stopped = 0, 0, None
    for vp in plan:
        if vp["id"] not in ids:
            continue
        hours = hours_for(vp["date"], vp["times"])
        if vp["id"] == "RAI":
            hours = sorted(set(hours) | set(hours_for(vp["date"], [p for v in plan if v["grid_from"] == "RAI"
                                                                      for p in v["times"]])))
        for p in vp["points"]:
            try:
                fc = load_point(p["lat"], p["lon"], vp["date"], hours, ledger, f"{vp['id']} {p['kind']}", allow_fetch)
            except w.StopWeather as e:
                stopped = str(e)
                print("止めた(T3):", e, flush=True)
                return {"done": done, "failed": failed, "stopped": stopped}
            if fc is None:
                failed += 1
            else:
                done += 1
        print(vp["id"], "済", done, "失敗", failed, "この実行", ledger.run_requests, "回", f"{ledger.run_weight:.0f}", flush=True)
    return {"done": done, "failed": failed, "stopped": stopped}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-map", action="store_true")
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--fetch", default=None, help="視点の id(P1・RAI など)を , で")
    args = ap.parse_args(argv)
    if args.build_map:
        m = build_map()
        print("視点", len(m["viewpoints"]), "写真", len(m["photos"]), "日", len(m["dates"]))
        for v in m["viewpoints"]:
            print(v["id"], v["date_label"], "写真", v["photos"], "標高", v["ele_m"])
        return
    m = load_map()
    with open(LABELS, encoding="utf-8") as fh:
        labels = json.load(fh)
    plan = plan_viewpoints(m, labels)
    est = {}
    wt = core.request_weight(params_for(0, 0, "jma_msm", "2000-01-01"))
    for vp in plan:
        n = len(vp["points"])
        have = sum(1 for p in vp["points"] if os.path.exists(cache_path35("jma_msm", p["lat"], p["lon"], vp["date"])))
        est[vp["id"]] = {"points": n, "msm_needed": n - have, "grid_from": vp["grid_from"],
                         "labels": sum(1 for p in vp["points"] if p["kind"] == "label"),
                         "missing": [x["name"] for x in vp["missing"]]}
    tot = sum(e["msm_needed"] for e in est.values())
    summary = {"per_viewpoint": est, "msm_requests_needed": tot, "weight_per_request": wt,
               "weight_needed_msm": round(tot * wt, 1), "ledger_totals": Ledger35().totals()}
    os.makedirs(TEMP, exist_ok=True)
    with open(os.path.join(TEMP, "plan35.json"), "w", encoding="utf-8") as fh:
        json.dump({"plan": plan, "summary": summary}, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if args.estimate or not args.fetch:
        return
    core.configure_open_meteo_pacing(True)
    led = Ledger35()
    res = fetch_plan(plan, args.fetch.split(","), led)
    print(json.dumps(res, ensure_ascii=False), "台帳の合計", led.totals())


if __name__ == "__main__":
    main()
