"""展望図の実証 段階3.8 第3部: 予報を地域を覆う共通の格子で 1 回だけ取り、76 座すべての図を作る(指示書 6〜10 章)。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --parts m001        # 1 座の図の地形(重い)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --parts-all --skip-done --max-seats 15
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --estimate DAY       # 共通の格子の点の数と通信の見積もり
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --fetch DAY          # 格子・山の点・比べる 2 視点を取る
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --compare DAY        # 8 章 これまでの取り方との差・9 章
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --build m001 --day DAY   # 1 座の図
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --build-all --skip-done --day DAY
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_grid.py --index DAY

座の KEY: m001〜(山頂の視点)と m013v など(OSM の展望地がある 6 座の展望地の視点)。
保存: 格子 cache/panorama/weather/grid/、山の点と比べる点 cache/panorama/weather/om38/、台帳 ledger38.json(commit しない)。
出力: out/panorama/weather5/(commit しない)。
"""
from __future__ import annotations

import argparse
import glob
import html
import json
import math
import os
import pickle
import subprocess
import sys
import time
from datetime import datetime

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
import stage37_run as r7  # noqa: E402
import stage38_run as r8  # noqa: E402
import stage3_weather as w  # noqa: E402

OUT = r8.OUT
PARTS_DIR = os.path.join(OUT, "_parts")
GRID_DIR = os.path.join(w.WEATHER_DIR, "grid")
PT_DIR = os.path.join(w.WEATHER_DIR, "om38")
LEDGER38 = os.path.join(w.WEATHER_DIR, "ledger38.json")
GRID_STEP = 0.25               # 7 章(仮)
GRID_MARGIN_KM = 100.0         # 7 章(仮)
REDUCE = ((0.30, 100.0), (0.30, 50.0))     # 超えそうなら、間隔 0.3° → 余白 50km の順
CALL_LIMIT = 1100              # 第3部の全体
WEIGHT_LIMIT = 2200.0
HOURLY38 = f.CLOUD_VARS + core.level_stack_vars(kinds=["cloudcover"])     # 雲に要るものだけ(視程は取らない)
COMPARE_VIEWS = (("m058v", "雷岩"), ("m008", "木曽駒ヶ岳"))
SIX_VIEWS = (("m058v", "雷岩"), ("m008", "木曽駒ヶ岳"), ("m003", "横岳"), ("m002", "赤岳"), ("m012", "富士山"), ("m039", "唐松岳"))
VIEWPOINT_SEATS = ("m013", "m015", "m016", "m029", "m052", "m058")
OLD_PARTS = {"m008": os.path.join(r6.PARTS35, "KOMA.pkl"), "m058v": os.path.join(r6.PARTS35, "RAI.pkl"),
             "m002": os.path.join(r6.PARTS_DIR, "m002.pkl"), "m003": os.path.join(r6.PARTS_DIR, "m003.pkl"),
             "m012": os.path.join(r6.PARTS_DIR, "m012.pkl"), "m039": os.path.join(r6.PARTS_DIR, "m039.pkl")}
LOS_STEP_KM = 10.0             # 9 章
SUMMIT_CLEAR_PCT = 50.0        # 10 章 一覧の「山頂の雲量が 50% 未満」(仮)
TIME_LIMIT_S = 3 * 3600        # 10 章 76 座の図は全体で 3 時間まで
DISK_LIMIT = 600e6


# ---------------------------------------------------------------------------
# 座と図の地形
# ---------------------------------------------------------------------------
def seat_keys():
    keys = [m["id"] for m in core.MOUNTAINS]
    return keys + [k + "v" for k in VIEWPOINT_SEATS]


def seat_viewer(key):
    import stage21_osm_viewpoints as ov
    import viewpoints as vps
    vp_all, _ = vps.build(ov.LocalElev())
    if key.endswith("v"):
        return vp_all[key[:-1]]["viewpoint"]
    return vp_all[key]["summit"]


def seat_name(key):
    m = next(x for x in core.MOUNTAINS if x["id"] == key.rstrip("v"))
    return m["name"] + ("(展望地)" if key.endswith("v") else "")


def parts_path(key):
    return os.path.join(PARTS_DIR, f"{key}.pkl")


def load_parts(key):
    for p in (parts_path(key), OLD_PARTS.get(key, "")):
        if p and os.path.exists(p):
            with open(p, "rb") as fh:
                return pickle.load(fh)
    return None


def compute_parts(key):
    """段階3.5 の compute_parts(図の地形と、名前の出る山の点)を、この座の視点で。タイルは取らない(手元だけ)。"""
    r.viewer_def = lambda k, m: seat_viewer(k)
    r.PARTS_DIR = PARTS_DIR
    r.compute_parts(key, None)


def parts_all(skip_done=True, max_seats=None):
    done, n = [], 0
    for key in seat_keys():
        if skip_done and load_parts(key) is not None:
            continue
        if max_seats and n >= max_seats:
            break
        t0 = time.time()
        p = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--parts", key], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        done.append({"key": key, "rc": p.returncode, "s": round(time.time() - t0), "tail": (p.stdout + p.stderr)[-300:]})
        print(key, p.returncode, f"{time.time() - t0:.0f}s", (p.stdout + p.stderr).strip().splitlines()[-1:] if p.returncode else "",
              flush=True)
        n += 1
    return done


# ---------------------------------------------------------------------------
# 7 章 共通の格子
# ---------------------------------------------------------------------------
_MP = None
MP_FILE = os.path.join(GRID_DIR, "mountain_points.json")


def mountain_points():
    """mountain_points_build の結果(1 回作ったら保存して読む。図の地形は変わらないため)。"""
    global _MP
    if _MP is None:
        if os.path.exists(MP_FILE):
            _MP = {k: dict(v, names=set(v["names"])) for k, v in json.load(open(MP_FILE, encoding="utf-8")).items()}
        else:
            _MP = mountain_points_build()
            if all(load_parts(k) is not None for k in seat_keys()):
                c2.dump({k: dict(v, names=sorted(v["names"])) for k, v in _MP.items()}, MP_FILE)
    return _MP


def mountain_points_build():
    """山の位置の予報を取る点: 76 座(MOUNTAINS)と、図に名前の出る山(百名山・76 座)の点(各座の図の地形から)。
    同じ点(緯度経度 4 桁)は 1 つ。返り値: {point_key: {"lat","lon","names"}}。"""
    out = {}
    for m in core.MOUNTAINS:
        out.setdefault(w.point_key(m["lat"], m["lon"]), {"lat": m["lat"], "lon": m["lon"], "names": set()})["names"].add(m["name"])
    for key in seat_keys():
        parts = load_parts(key)
        if parts is None:
            continue
        lab = {p["row_id"]: p["label"] for p in parts["peaks"]}
        for rid, pt in parts["points"].items():
            if pt is None:
                continue
            out.setdefault(w.point_key(pt["lat"], pt["lon"]), {"lat": pt["lat"], "lon": pt["lon"], "names": set()})["names"].add(
                lab.get(rid, rid))
    return out


def grid_box(points, margin_km=GRID_MARGIN_KM):
    """点をすべて含む四角に、外側 margin_km の余白。返り値: (緯度の南, 北, 経度の西, 東)。"""
    la = [p["lat"] for p in points]
    lo = [p["lon"] for p in points]
    mid = (min(la) + max(la)) / 2.0
    dla = margin_km / 111.0
    dlo = margin_km / (111.32 * math.cos(math.radians(mid)))
    return min(la) - dla, max(la) + dla, min(lo) - dlo, max(lo) + dlo


def grid_nodes(box, step=GRID_STEP):
    """四角を覆う step 度の格子の点(step の倍数に合わせる)。返り値: (緯度の並び, 経度の並び)。"""
    s, n, wst, e = box
    la0, la1 = math.floor(s / step) * step, math.ceil(n / step) * step
    lo0, lo1 = math.floor(wst / step) * step, math.ceil(e / step) * step
    lats = [round(la0 + k * step, 4) for k in range(int(round((la1 - la0) / step)) + 1)]
    lons = [round(lo0 + k * step, 4) for k in range(int(round((lo1 - lo0) / step)) + 1)]
    return lats, lons


def all_points_for_box():
    pts = list(mountain_points().values())
    for key in seat_keys():
        parts = load_parts(key)
        if parts is not None:
            pts.append({"lat": parts["v"]["lat"], "lon": parts["v"]["lon"]})
    return pts


def compare_points(key):
    """8 章 これまでの取り方(視点ごとの 108 点と視点)。"""
    parts = load_parts(key)
    pts = [dict(g) for g in f.grid_points(parts["v"]["lat"], parts["v"]["lon"])]
    pts.append({"lat": parts["v"]["lat"], "lon": parts["v"]["lon"], "viewer": True})
    return pts


def params38(lat, lon, model, day):
    return {"latitude": lat, "longitude": lon, "start_date": day, "end_date": day, "timezone": "Asia/Tokyo",
            "hourly": list(HOURLY38), "models": model}


def estimate(day, step=GRID_STEP, margin=GRID_MARGIN_KM):
    pts = all_points_for_box()
    box = grid_box(pts, margin)
    lats, lons = grid_nodes(box, step)
    mp = mountain_points()
    cmp_ = sum(len(compare_points(k)) for k, _ in COMPARE_VIEWS)
    wt = core.request_weight(params38(0, 0, "jma_msm", day))
    n = len(lats) * len(lons) + len(mp) + cmp_
    return {"step": step, "margin_km": margin, "box": [round(x, 2) for x in box], "n_lat": len(lats), "n_lon": len(lons),
            "grid_points": len(lats) * len(lons), "mountain_points": len(mp), "compare_points": cmp_, "calls": n,
            "weight_per_call": wt, "weight": round(n * wt, 1),
            "seats_with_parts": sum(1 for k in seat_keys() if load_parts(k) is not None)}


def choose_plan(day):
    for step, margin in ((GRID_STEP, GRID_MARGIN_KM),) + REDUCE:
        est = estimate(day, step, margin)
        # ECMWF の取り直しの余裕に 5%
        if est["calls"] * 1.05 <= CALL_LIMIT and est["weight"] * 1.05 <= WEIGHT_LIMIT:
            return est
        print("上限を超えそう:", {k: est[k] for k in ("step", "margin_km", "calls", "weight")}, flush=True)
    return None


# ---------------------------------------------------------------------------
# 取得(1 地点・1 モデル・1 日。MSM を先に、雲の値が欠ける地点だけ ECMWF)
# ---------------------------------------------------------------------------
def cpath(dir_, model, lat, lon, day):
    return os.path.join(dir_, f"{model}_{w.point_key(lat, lon)}_d{day}.json")


class Budget:
    def __init__(self):
        self.led = f.Ledger35(LEDGER38)

    def used(self):
        calls = [c for c in self.led.d["calls"] if str(c.get("purpose", "")).startswith("3.8 第3部")]
        return sum(c["attempts"] for c in calls), sum(c["attempts"] * c["weight"] for c in calls)


def fetch_one(dir_, lat, lon, model, day, bud: Budget, purpose):
    path = cpath(dir_, model, lat, lon, day)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    params = params38(lat, lon, model, day)
    wt = core.request_weight(params)
    n, wsum = bud.used()
    if n + core.MAX_RETRIES > CALL_LIMIT or wsum + wt * core.MAX_RETRIES > WEIGHT_LIMIT:
        raise w.StopWeather(f"第3部の上限に近いので取らない(今 {n} 回・重さ {wsum:.0f})")
    before = core.open_meteo_run_stats().requests
    key = w.point_key(lat, lon)
    try:
        resp = core.get_with_retry(core.OPEN_METEO_URL, params)
    except core.OpenMeteoRateLimitError as e:
        bud.led.add(core.open_meteo_run_stats().requests - before, wt, f"429 {e.kind}", purpose, model, key, day)
        if e.kind in ("hourly", "daily", "unknown") or e.exhausted_minutely:
            raise w.StopWeather(f"Open-Meteo の利用上限(種類 {e.kind}、reason {e.reason})")
        return None
    except Exception as e:  # noqa: BLE001
        bud.led.add(core.open_meteo_run_stats().requests - before, wt, f"失敗 {type(e).__name__}", purpose, model, key, day)
        return None
    bud.led.add(core.open_meteo_run_stats().requests - before, wt, resp.status_code, purpose, model, key, day)
    if resp.status_code != 200:
        return None
    data = resp.json()
    data["_fetched_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(dir_, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    return data


def needs_ecmwf38(msm, hours):
    return f.needs_ecmwf(msm, hours)


def fetch_point(dir_, lat, lon, day, hours, bud, purpose):
    msm = fetch_one(dir_, lat, lon, "jma_msm", day, bud, purpose)
    ec = None
    if needs_ecmwf38(msm, hours):
        ec = fetch_one(dir_, lat, lon, "ecmwf_ifs025", day, bud, purpose)
    return None if msm is None and ec is None else (msm, ec)


def load_point(dir_, lat, lon, day):
    """保存済みの点を合わせた hourly(merge35)。無ければ None。"""
    pm, pe = cpath(dir_, "jma_msm", lat, lon, day), cpath(dir_, "ecmwf_ifs025", lat, lon, day)
    msm = json.load(open(pm, encoding="utf-8")) if os.path.exists(pm) else None
    ec = json.load(open(pe, encoding="utf-8")) if os.path.exists(pe) else None
    if msm is None and ec is None:
        return None
    out = f.merge35(msm, ec)
    out["_fetched_at"] = (msm or ec).get("_fetched_at")
    return out


def plan_path(day):
    return os.path.join(GRID_DIR, f"plan_d{day}.json")


def fetch_all(day, hours=r8.DEFAULT_HOURS):
    hs = [f"{day}T{h:02d}:00" for h in hours]
    plan = choose_plan(day)
    if plan is None:
        print("上限内に収まる格子が無い。取らない(T3 と同じ扱い)")
        return {"stopped": "上限内に収まらない"}
    lats, lons = grid_nodes(tuple(plan["box"]), plan["step"])
    plan.update({"lats": lats, "lons": lons, "day": day, "made_at": datetime.now().isoformat(timespec="seconds")})
    os.makedirs(GRID_DIR, exist_ok=True)
    c2.dump(plan, plan_path(day))
    core.configure_open_meteo_pacing(True)
    bud = Budget()
    res = {"grid_ok": 0, "grid_fail": 0, "mt_ok": 0, "mt_fail": 0, "cmp_ok": 0, "cmp_fail": 0, "stopped": None,
           "start": datetime.now().isoformat(timespec="seconds")}
    try:
        for la in lats:
            for lo in lons:
                ok = fetch_point(GRID_DIR, la, lo, day, hs, bud, "3.8 第3部 格子") is not None
                res["grid_ok" if ok else "grid_fail"] += 1
            print("格子 緯度", la, res, bud.used(), flush=True)
        res["grid_end"] = datetime.now().isoformat(timespec="seconds")
        for p in mountain_points().values():
            ok = fetch_point(PT_DIR, p["lat"], p["lon"], day, hs, bud, "3.8 第3部 山") is not None
            res["mt_ok" if ok else "mt_fail"] += 1
        print("山", res, bud.used(), flush=True)
        for key, _ in COMPARE_VIEWS:
            for p in compare_points(key):
                ok = fetch_point(PT_DIR, p["lat"], p["lon"], day, hs, bud, f"3.8 第3部 比べ {key}") is not None
                res["cmp_ok" if ok else "cmp_fail"] += 1
        print("比べ", res, bud.used(), flush=True)
    except w.StopWeather as e:
        res["stopped"] = str(e)
        print("止めた(T3):", e, flush=True)
    res["end"] = datetime.now().isoformat(timespec="seconds")
    n, wt = bud.used()
    res["used"] = {"calls": n, "weight": round(wt, 1)}
    c2.dump(res, os.path.join(GRID_DIR, f"fetch_d{day}.json"))
    return res


# ---------------------------------------------------------------------------
# 7.6 共通の格子から補間(周りの 4 点。予報の無い点は外して重みを付け直す)
# ---------------------------------------------------------------------------
INTERP_VARS = HOURLY38


class Grid:
    def __init__(self, day, lats=None, lons=None, loader=None):
        if lats is None:
            plan = json.load(open(plan_path(day), encoding="utf-8"))
            lats, lons = plan["lats"], plan["lons"]
        self.day = day
        self.lats, self.lons = list(lats), list(lons)
        self.step = self.lats[1] - self.lats[0]
        self.cache = {}
        self.loader = loader or (lambda la, lo: load_point(GRID_DIR, la, lo, day))

    def node(self, i, j):
        k = (i, j)
        if k not in self.cache:
            if 0 <= i < len(self.lats) and 0 <= j < len(self.lons):
                self.cache[k] = self.loader(self.lats[i], self.lons[j])
            else:
                self.cache[k] = None
        return self.cache[k]

    def corners(self, lat, lon):
        fi = (lat - self.lats[0]) / self.step
        fj = (lon - self.lons[0]) / self.step
        i0, j0 = int(math.floor(fi)), int(math.floor(fj))
        ti, tj = fi - i0, fj - j0
        return [(i0, j0, (1 - ti) * (1 - tj)), (i0 + 1, j0, ti * (1 - tj)), (i0, j0 + 1, (1 - ti) * tj), (i0 + 1, j0 + 1, ti * tj)]

    def interp(self, lat, lon):
        """(lat, lon) の hourly(merge35 と同じ形)。4 点の重みつき平均(変数・時刻ごとに、値のある点だけで重みを付け直す)。
        4 点とも予報が無ければ None。"""
        cs = [(self.node(i, j), wt) for i, j, wt in self.corners(lat, lon)]
        return interp_hourly(cs)


def interp_hourly(cs):
    """cs: [(hourly or None, 重み)]。返り値: hourly(時刻は最初の点の並び)or None。"""
    have = [(fc, wt) for fc, wt in cs if fc is not None and wt > 1e-12]
    if not have:
        have = [(fc, wt) for fc, wt in cs if fc is not None]
        if not have:
            return None
        have = [(fc, 1.0) for fc, _ in have]
    times = have[0][0]["time"]
    out = {"time": list(times)}
    for var in INTERP_VARS:
        col = []
        for t in range(len(times)):
            num = den = 0.0
            for fc, wt in have:
                v = (fc.get(var) or [None] * len(times))[t] if t < len(fc.get(var) or []) else None
                if v is None:
                    continue
                num += wt * float(v)
                den += wt
            col.append(None if den <= 0 else num / den)
        out[var] = col
    for var in ("visibility",):
        out[var] = [None] * len(times)
    models = []
    for t in range(len(times)):
        ms = {(fc.get("_model") or ["MSM"] * len(times))[t] for fc, _ in have}
        models.append("MSM" if ms == {"MSM"} else "MSM+ECMWF" if "MSM" in ms else "ECMWF")
    out["_model"] = models
    els = [(fc.get("_grid_elevation_m"), wt) for fc, wt in have if fc.get("_grid_elevation_m") is not None]
    den = sum(wt for _, wt in els)
    out["_grid_elevation_m"] = None if not els or den <= 0 else sum(float(e) * wt for e, wt in els) / den
    out["_source"] = "共通の格子から補間"
    return out


# ---------------------------------------------------------------------------
# 9 章 視線に沿った途中の雲
# ---------------------------------------------------------------------------
def los_altitude_curved(viewer_m, summit_m, x_km, dist_km):
    """視点と山頂を結ぶ線の、距離 x の所の高さ(海面から)。按分から、地球の丸み(屈折を含む c2.angle_deg と同じ係数)の分を引く。"""
    import mountain_terrain as mt
    x, D = x_km * 1000.0, dist_km * 1000.0
    t = max(0.0, min(1.0, x / D)) if D > 0 else 0.0
    drop = (1.0 - mt.REFRACTION_K) * x * (D - x) / (2.0 * mt.EARTH_RADIUS_M)
    return viewer_m + (summit_m - viewer_m) * t - drop


def path_cloud_los(viewer_m, summit_m, dist_km, sampler, idx_of, step_km=LOS_STEP_KM):
    """sampler(x_km) → その点の hourly(無ければ None)。idx_of(hourly) → 時刻の index。
    返り値: {"max", "used": [(x, 高さ, 雲量)]}。山より手前の点(x < dist)だけ。"""
    used = []
    x = step_km
    while x < dist_km - 1e-9:
        alt = los_altitude_curved(viewer_m, summit_m, x, dist_km)
        fc = sampler(x)
        i = None if fc is None else idx_of(fc)
        c = None if i is None else sk.cloud_at_altitude(fc, i, alt)
        used.append((x, round(alt, 1), c))
        x += step_km
    vals = [c for _, _, c in used if c is not None]
    return {"max": max(vals) if vals else None, "used": used}


def grid_sampler(grid, vlat, vlon, az):
    def s(x_km):
        la, lo = c2.dest_points(vlat, vlon, az, x_km * 1000.0)
        return grid.interp(float(la), float(lo))
    return s


def polar_sampler(grid_fc, viewer_fc, az, dists=f.GRID_DISTS_KM, az_step=f.GRID_AZ_STEP):
    """検証日(11 章): 視点ごとの格子(方位 10° × 20/50/100km と視点)から、方位と距離の線形で補間。
    grid_fc: {(距離, 方位): (hourly, idx)}。100km より遠い所は 100km の値。"""
    a0 = math.floor((az % 360.0) / az_step) * az_step
    a1 = (a0 + az_step) % 360.0
    ta = ((az % 360.0) - a0) / az_step
    ds = [0.0] + list(dists)

    def at(d, a):
        if d == 0.0:
            return viewer_fc
        v = grid_fc.get((d, a))
        return None if v is None else v[0]

    def s(x_km):
        x = min(x_km, ds[-1])
        k = max(i for i, d in enumerate(ds) if d <= x)
        k1 = min(k + 1, len(ds) - 1)
        td = 0.0 if k1 == k else (x - ds[k]) / (ds[k1] - ds[k])
        cs = [(at(ds[k], a0), (1 - td) * (1 - ta)), (at(ds[k], a1), (1 - td) * ta),
              (at(ds[k1], a0), td * (1 - ta)), (at(ds[k1], a1), td * ta)]
        return interp_hourly(cs)
    return s


def add_los(sc, vlat, vlon, sampler_of_az):
    """scene の各山に path_los(視線に沿った途中の雲)を足す。"""
    hour = sc["hour"]
    for row in sc["rows"]:
        if row.get("elev_m") is None:
            row["path_los"] = {"max": None, "used": []}
            continue
        row["path_los"] = path_cloud_los(sc["viewer"]["elev_m"], row["elev_m"], row["dist_km"], sampler_of_az(row["az"]),
                                         lambda fc: r.idx_of(fc, hour))
    return sc


# ---------------------------------------------------------------------------
# 予報の読み方(図を作るとき): 山の点は山ごとの予報、それ以外(視点のまわりの格子の点)は共通の格子から補間
# ---------------------------------------------------------------------------
VIEWER_NEAR_M = 1000.0


def make_get_fc(grid, day, mode="grid"):
    """mode: "grid"(共通の格子)/ "old"(これまでの取り方: 保存した点そのもの)。"""
    memo = {}
    mkeys = set(mountain_points()) if mode == "grid" else None

    def get_fc(lat, lon, day_, hours, ledger=None, purpose="", use_stage3=True):
        k = w.point_key(lat, lon)
        if k in memo:
            return memo[k]
        if mode == "grid":
            # 山の点だけ山ごとの予報。ほか(視点のまわりの格子の点・視点)は共通の格子から補間
            fc = load_point(PT_DIR, lat, lon, day) if k in mkeys else None
            if fc is None:
                fc = grid.interp(lat, lon)
        else:
            fc = load_point(PT_DIR, lat, lon, day)
        memo[k] = fc
        return fc
    return get_fc


def viewer_point(parts):
    """視点の予報の点: 1km 以内に山の点(山ごとに取った点)があればそれ、無ければ共通の格子から補間。"""
    import geometry as g
    v = parts["v"]
    best = None
    for p in mountain_points().values():
        d = g.vincenty_inverse(v["lat"], v["lon"], p["lat"], p["lon"])[0]
        if d <= VIEWER_NEAR_M and (best is None or d < best[0]):
            best = (d, p)
    return (best[1]["lat"], best[1]["lon"], round(best[0])) if best else (v["lat"], v["lon"], None)


# ---------------------------------------------------------------------------
# 10 章 1 座の図
# ---------------------------------------------------------------------------
def scenes_for(parts, day, states, grid, mode="grid", viewer_ll=None):
    r.get_fc = make_get_fc(grid, day, mode)
    obs = parts["viewer"]["ele_m"] + sv.EYE_M
    vll = viewer_ll or (parts["v"]["lat"], parts["v"]["lon"])
    center = (parts["v"]["lat"], parts["v"]["lon"])
    out = {}
    for st, _, h in states:
        if h is None:
            continue
        sc = r8.compute_scene38(vll[0], vll[1], obs, day, h, center, r.figure_mountains(parts))
        if sc["viewer"]["summary"] is None:
            out[st] = None
            continue
        if grid is not None:
            add_los(sc, center[0], center[1], lambda az: grid_sampler(grid, center[0], center[1], az))
        out[st] = sc
    return out


def build_seat(key, day, hours=r8.DEFAULT_HOURS):
    import stage37_report as rp7
    t0 = time.time()
    parts = load_parts(key)
    if parts is None:
        return {"key": key, "error": "図の地形が無い"}
    grid = Grid(day)
    states = rp7.make_states(day, hours)
    default = r7.state_of(f"{day}T{r8.DEFAULT_HOUR:02d}:00")
    vll = viewer_point(parts)
    scenes = scenes_for(parts, day, states, grid, "grid", vll[:2])
    sunrise = r7.sunrise_from_main_cache(parts["v"]["lat"], parts["v"]["lon"], day)
    name = seat_name(key)
    vtxt = ("視点の予報は、山ごとに取った点(" + f"{vll[2]}m 先)" if vll[2] is not None else "視点の予報は共通の格子から補間")
    fg = r8.figure38(parts, scenes, states, default, os.path.join(OUT, f"{key}.html"), f"{name}からの展望と雲(明日 {day})",
                     f"<p>{html.escape(r.source_text(parts['v']))}。明日 {day} の予報。予報は共通の格子(緯度・経度 "
                     f"{grid.step:g}°)から補間し、山の位置は山ごとに取った点。{html.escape(vtxt)}。<b>答え合わせはしていない。</b>"
                     "<a href='index.html'>一覧へ</a></p>", sunrise, note_extra="答え合わせはしていない", seed_key=key)
    named = [p for p in parts["peaks"] if p["tier"] in ("大", "中")]
    per = {}
    facts = [f"# 案内文の材料({name}・明日 {day}・段階3.8)", "", "答え合わせはしていない。" + r.NOTE_NOT + "。", ""]
    all_sc = {}
    for st, _, h in states:
        sc = scenes.get(st)
        if not h or sc is None:
            continue
        rows = {x["key"]: x for x in sc["rows"]}
        clear = sum(1 for p in named if rows.get(p["row_id"]) and rows[p["row_id"]]["summit_cloud"] is not None
                    and rows[p["row_id"]]["summit_cloud"] < SUMMIT_CLEAR_PCT)
        per[st] = {"clear": clear, "state": (sc.get("viewer_state") or {}).get("text") or ""}
        heading = f"{name} {int(h[-5:-3])} 時"
        lines = rp7.facts37(sc, heading)
        los = [f"{x['label']} {w.r0(x['path_los']['max'])}%" for x in sorted(sc["rows"], key=lambda x: x["az"])
               if x.get("path_los") and x["path_los"]["max"] is not None]
        lines.insert(5, f"- 視線に沿った途中の雲(10km ごと・共通の格子から): {'・'.join(los) if los else 'なし'}")
        facts += lines + [""]
        all_sc[heading] = sc
    text = "\n".join(facts) + "\n"
    os.makedirs(os.path.join(OUT, "facts"), exist_ok=True)
    with open(os.path.join(OUT, "facts", f"{key}.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    fuji = {}
    for st, sc in scenes.items():
        if sc:
            x = next((x for x in sc["rows"] if x["label"] == "富士山"), None)
            if x and x["summit_cloud"] is not None:
                fuji[st] = round(x["summit_cloud"], 3)
    out = {"key": key, "name": name, "file": fg["file"], "size": fg["size"], "height": fg["height"], "n_named": len(named),
           "n_big": sum(1 for p in named if p["tier"] == "大"), "per_state": per, "open_dir": fg["open_dir"],
           "open_az": fg["open_az"], "viewer_point_m": vll[2], "facts_check": r.check_facts(text, all_sc),
           "fuji": fuji, "seconds": round(time.time() - t0, 1), "sunrise": sunrise,
           "stats8": fg["stats"].get(default, {}), "near_peaks_clamped": fg["near_peaks_clamped"]}
    os.makedirs(os.path.join(OUT, "_seats"), exist_ok=True)
    c2.dump(out, os.path.join(OUT, "_seats", f"{key}.json"))
    return out


def build_all(day, skip_done=True, max_seats=None):
    t_start = time.time()
    done = []
    for key in seat_keys():
        if skip_done and os.path.exists(os.path.join(OUT, "_seats", f"{key}.json")):
            continue
        if max_seats and len(done) >= max_seats:
            break
        if time.time() - t_start > TIME_LIMIT_S:
            print("3 時間を超えそうなので止める", flush=True)
            break
        size = sum(os.path.getsize(p) for p in glob.glob(os.path.join(OUT, "*.html")))
        if size > DISK_LIMIT:
            print("600MB を超えそうなので止める", flush=True)
            break
        t0 = time.time()
        p = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--build", key, "--day", day],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        tail = (p.stdout + p.stderr).strip().splitlines()[-1:] if (p.stdout + p.stderr).strip() else []
        print(key, p.returncode, f"{time.time() - t0:.0f}s", tail if p.returncode else "", flush=True)
        done.append(key)
    return done


# ---------------------------------------------------------------------------
# 10 章 一覧
# ---------------------------------------------------------------------------
INDEX_JS = ("<script>(function(){var t=document.getElementById('seats');if(!t)return;"
            "document.querySelectorAll('button[data-sort]').forEach(function(b){b.addEventListener('click',function(){"
            "var k=b.getAttribute('data-sort');var rows=[].slice.call(t.tBodies[0].rows);"
            "rows.sort(function(a,c){return k==='order'?(+a.dataset.order)-(+c.dataset.order):(+c.dataset[k])-(+a.dataset[k])});"
            "rows.forEach(function(r){t.tBodies[0].appendChild(r)})})})})();</script>")


def write_index(day):
    seats = []
    for k, key in enumerate(seat_keys()):
        p = os.path.join(OUT, "_seats", f"{key}.json")
        if os.path.exists(p):
            seats.append((k, json.load(open(p, encoding="utf-8"))))
    hours = [f"h{h:02d}" for h in r8.DEFAULT_HOURS]
    rows = []
    for k, s in seats:
        cells = "".join(f"<td>{s['per_state'].get(h, {}).get('clear', '—')}</td>" for h in hours)
        st8 = s["per_state"].get("h08", {})
        rows.append(f"<tr data-order='{k}' data-c8='{st8.get('clear', -1)}'><td><a href='{s['file']}'>{html.escape(s['name'])}</a></td>"
                    f"<td>{s['n_named']}(百名山 {s['n_big']})</td>{cells}<td>{html.escape(st8.get('state') or '—')}</td>"
                    f"<td>{s['open_dir']}</td><td>{s['size'] / 1e6:.1f}MB</td></tr>")
    missing = [seat_name(k) for k in seat_keys() if not os.path.exists(os.path.join(OUT, "_seats", f"{k}.json"))]
    body = (f"<p><b>答え合わせはしていない。</b>明日 {day} の予報。予報は共通の格子から補間し、山の位置は山ごとに取った点。"
            f"「見える山」は図に名前の出る百名山と 76 座。「雲が少ない」は、そのうち山頂の高さの雲量が {SUMMIT_CLEAR_PCT:g}%(仮)"
            f"未満の山の数。<b>並べ替えは目安で、順位の意味は持たせていない。</b></p>"
            "<p><button type='button' data-sort='order'>山の番号順</button> "
            "<button type='button' data-sort='c8'>8 時の「雲が少ない」が多い順(目安)</button></p>"
            "<div style='overflow-x:auto'><table id='seats'><thead><tr><th>座(視点)</th><th>見える山</th>"
            + "".join(f"<th>雲が少ない {int(h[1:])} 時</th>" for h in hours)
            + f"<th>視点の状態(8 時)</th><th>開いたときの方角</th><th>大きさ</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            + (f"<p>まだ作っていない座: {html.escape('・'.join(missing))}</p>" if missing else "") + INDEX_JS)
    import stage35_report as rp5
    rp5.write_page(os.path.join(OUT, "index.html"), f"76 座の展望と雲(段階3.8・明日 {day})", body)
    return {"seats": len(seats), "missing": missing}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", default=None)
    ap.add_argument("--parts-all", action="store_true")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--max-seats", type=int, default=None)
    ap.add_argument("--estimate", default=None)
    ap.add_argument("--fetch", default=None)
    ap.add_argument("--compare", default=None)
    ap.add_argument("--build", default=None)
    ap.add_argument("--build-all", action="store_true")
    ap.add_argument("--day", default=None)
    ap.add_argument("--index", default=None)
    args = ap.parse_args()
    if args.parts:
        t0 = time.time()
        compute_parts(args.parts)
        print(args.parts, f"{time.time() - t0:.0f}s")
    if args.parts_all:
        parts_all(args.skip_done, args.max_seats)
    if args.estimate:
        for step, margin in ((GRID_STEP, GRID_MARGIN_KM),) + REDUCE:
            print(json.dumps(estimate(args.estimate, step, margin), ensure_ascii=False))
    if args.fetch:
        print(json.dumps(fetch_all(args.fetch), ensure_ascii=False))
    if args.compare:
        import stage38_compare as cm
        print(json.dumps(cm.compare(args.compare), ensure_ascii=False)[:3000])
    if args.build:
        print(json.dumps(build_seat(args.build, args.day), ensure_ascii=False)[:500])
    if args.build_all:
        build_all(args.day, args.skip_done, args.max_seats)
    if args.index:
        print(write_index(args.index))


if __name__ == "__main__":
    main()
