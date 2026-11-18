"""展望図の実証 段階3.6 7 章: 92 日より古い日の予報が、Open-Meteo の過去の予報の API で取れるかの調べ。

予報 API(api.open-meteo.com)の past_days・start_date は、92 日より古い日を返さない。
過去の予報の API(historical-forecast-api.open-meteo.com)で、同じモデル(MSM)・同じ変数(段階3.5 の HOURLY35:
総・低・中・高の雲量、視程、気圧面ごとの雲量とジオポテンシャル高度)が取れるかを確かめる。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_old.py --compare DAY    # 保存済みの日と比べる(雷岩の視点 1 地点)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage36_old.py --old DAY [DAY ...]   # 古い日で値が返るか

日付は引数で渡す(コードに検証日の日付を書かない)。応答は C:/temp/panorama-weather/archive-old/ に保存(commit しない)。
通信は 7 章の合計で HIST_CALL_LIMIT 回まで(台帳 cache/panorama/weather/ledger36.json の「7章」の行で数える)。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage3_weather as w  # noqa: E402

HIST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
ARCHIVE_OLD = os.path.join(f.TEMP, "archive-old")
LEDGER36 = os.path.join(f.ROOT, "cache", "panorama", "weather", "ledger36.json")
HIST_CALL_LIMIT = 8
PURPOSE = "7章 過去の予報の API"


def hist_calls_used(ledger) -> int:
    return sum(c["attempts"] for c in ledger.d["calls"] if str(c.get("purpose", "")).startswith("7章"))


def hist_path(lat, lon, day):
    return os.path.join(ARCHIVE_OLD, f"hist_jma_msm_{w.point_key(lat, lon)}_d{day}.json")


def fetch_hist(lat, lon, day, ledger):
    """1 地点・MSM・1 日。保存済みなら読む。上限(HIST_CALL_LIMIT)に達していれば None。返り値: (応答 or None, 状態)。"""
    path = hist_path(lat, lon, day)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), "保存済み"
    if hist_calls_used(ledger) + 1 > HIST_CALL_LIMIT:
        return None, "7 章の通信の上限"
    params = f.params_for(lat, lon, "jma_msm", day)
    wt = core.request_weight(params)
    before = core.open_meteo_run_stats().requests
    try:
        resp = core.get_with_retry(HIST_URL, params)
    except core.OpenMeteoRateLimitError as e:
        ledger.add(core.open_meteo_run_stats().requests - before, wt, f"429 {e.kind}", PURPOSE, "jma_msm",
                   w.point_key(lat, lon), day)
        return None, f"429 {e.kind}"
    except Exception as e:  # noqa: BLE001
        ledger.add(max(1, core.open_meteo_run_stats().requests - before), wt, f"失敗 {type(e).__name__}", PURPOSE,
                   "jma_msm", w.point_key(lat, lon), day)
        return None, f"失敗 {type(e).__name__}"
    ledger.add(core.open_meteo_run_stats().requests - before, wt, resp.status_code, PURPOSE, "jma_msm",
               w.point_key(lat, lon), day)
    try:
        data = resp.json()
    except ValueError:
        data = {"_text": resp.text[:500]}
    data["_status"] = resp.status_code
    data["_fetched_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(ARCHIVE_OLD, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    return data, str(resp.status_code)


def var_summary(data) -> dict:
    """変数ごとに、値のある時刻の数 / 時刻の数。応答に無い変数は None。"""
    h = (data or {}).get("hourly") or {}
    n = len(h.get("time") or [])
    out = {}
    for v in f.HOURLY35:
        col = h.get(v)
        out[v] = None if col is None else [sum(x is not None for x in col), n]
    return out


def compare(saved: dict, hist: dict, tol: float = 1e-6) -> dict:
    """保存済み(予報 API)と過去の予報の API の値を、変数・時刻ごとに比べる。"""
    sh, hh = (saved or {}).get("hourly") or {}, (hist or {}).get("hourly") or {}
    st, ht = sh.get("time") or [], hh.get("time") or []
    common = [t for t in st if t in ht]
    si, hi = {t: i for i, t in enumerate(st)}, {t: i for i, t in enumerate(ht)}
    res = {"times_saved": len(st), "times_hist": len(ht), "times_common": len(common), "vars": {}}
    tot = {"same": 0, "diff": 0, "missing_saved": 0, "missing_hist": 0}
    for v in f.HOURLY35:
        a, b = sh.get(v) or [], hh.get(v) or []
        r = {"same": 0, "diff": 0, "missing_saved": 0, "missing_hist": 0, "max_abs_diff": 0.0}
        for t in common:
            x = a[si[t]] if si[t] < len(a) else None
            y = b[hi[t]] if hi[t] < len(b) else None
            if x is None and y is None:
                continue
            if x is None:
                r["missing_saved"] += 1
            elif y is None:
                r["missing_hist"] += 1
            elif abs(float(x) - float(y)) <= tol:
                r["same"] += 1
            else:
                r["diff"] += 1
                r["max_abs_diff"] = max(r["max_abs_diff"], abs(float(x) - float(y)))
        for k in tot:
            tot[k] += r[k]
        res["vars"][v] = r
    res["total"] = tot
    res["elevation"] = {"saved": (saved or {}).get("elevation"), "hist": (hist or {}).get("elevation")}
    return res


def raiiwa_point():
    v = f.raiiwa_viewpoint()
    return v["lat"], v["lon"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--compare", default=None)
    ap.add_argument("--old", nargs="*", default=None)
    args = ap.parse_args(argv)
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35(LEDGER36)
    lat, lon = raiiwa_point()
    out_path = os.path.join(f.TEMP, "stage36_old_check.json")
    rep = {}
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as fh:
            rep = json.load(fh)
    if args.compare:
        day = args.compare
        sp = f.cache_path35("jma_msm", lat, lon, day)
        if not os.path.exists(sp):
            sp = os.path.join(f.ARCHIVE, os.path.basename(sp))
        with open(sp, encoding="utf-8") as fh:
            saved = json.load(fh)
        hist, st = fetch_hist(lat, lon, day, led)
        rep["compare"] = {"day_label": "雷岩の検証日", "status": st,
                          "result": None if hist is None else compare(saved, hist),
                          "hist_vars": var_summary(hist)}
        print(json.dumps(rep["compare"]["result"]["total"] if hist else st, ensure_ascii=False))
    for day in args.old or []:
        hist, st = fetch_hist(lat, lon, day, led)
        rep.setdefault("old", {})[day] = {"status": st, "vars": var_summary(hist),
                                          "error": None if hist is None else hist.get("reason")}
        vs = rep["old"][day]["vars"]
        print(day, st, "欠ける変数", [k for k, v in vs.items() if v is None or v[0] == 0],
              "reason", rep["old"][day]["error"])
    rep["calls_7"] = hist_calls_used(led)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    print("7 章の通信", rep["calls_7"], "回(上限", HIST_CALL_LIMIT, ")", "この実行", led.run_requests, "回",
          f"{led.run_weight:.1f}")


if __name__ == "__main__":
    main()
