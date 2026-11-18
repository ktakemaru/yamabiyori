"""展望図の実証 段階3 第2部-C: 展望図に天気(Open-Meteo の雲量)を重ねる試作。

重ねるもの(docs/panorama-stage3-instructions.md 8 章。決まりはまだ承認前なので、判定の線は 3 通りを並べ、図は真ん中の 50% を「仮」として描く):
- 山が見えるか: その山の、山頂の高さの雲量(生の値)。30% / 50% / 70% 以上なら「雲がかかる見込み」。取れなければ「分からない」。
- 空の背景: その方角にある山の上の、中層雲と高層雲の大きいほう。30% / 50% / 70% 以上なら「白い」。山の無い方角は「予報なし」。
- 雲海: 視点より下の低い雲(本体の雲海判定と同じ候補の段: 低層雲と 1000/2000/3000m 帯のうち視点より下のもの)が、
  本体の雲海判定の「雲の段」の値(mountain_weather_detail.CLOUD_SEA_DECK_MIN_PCT)以上。本体は夜明けの時間だけを見るが、
  ここでは時刻を限らない(仮)。
- 視点が雲の中: 視点の高さの雲量が同じ 3 通り。山ごとの判定より先に出す。
扱わないこと(図と報告書に書く): 視点と山の間にある雲、かすみ(視程)による遠くの山の見えにくさ、木。

予報の取り方(本体を変えずに呼ぶ):
- 通信は本体の get_with_retry(通信の間隔の調整・429 の種類分け)。本体の cache/ には書かない(本体の fetch_open_meteo は
  cache/ に書くので使わない)。保存先は cache/panorama/weather/(commit しない)。同じ地点・同じ取り方の予報は取り直さない。
- 1 回の通信は 1 地点・1 モデル。モデルは本体と同じ(気象庁 MSM を主、MSM の無い時間は ECMWF IFS 0.25)。
- 高さへの内挿は本体の add_altitude_columns(ジオポテンシャル高度で補間)、較正した雲量は本体の calibrated_summit_cloud_series。
- 低層・中層・高層の雲量は本体と同じ変数(cloudcover_low・cloudcover_mid・cloudcover_high)。
- 通信の上限: 第 2 部の全体で 900 回(台帳 cache/panorama/weather/ledger.json)。1 時間・1 日の上限の 429 は止める(T2-3)。
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import sys
import time
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402

WEATHER_DIR = os.path.join(ROOT, "cache", "panorama", "weather")
LEDGER = os.path.join(WEATHER_DIR, "ledger.json")
REQUEST_LIMIT = 900
MODELS = ("jma_msm", "ecmwf_ifs025")
THRESHOLDS = (30.0, 50.0, 70.0)
DRAW_THRESHOLD = 50.0           # 図に描く「仮」の線(3 通りの真ん中)
SKY_HALF_WIDTHS = (2.0, 5.0, 10.0)   # 空の背景を山の方位の左右何度まで塗るか(候補。決めていない)
DRAW_SKY_HALF_WIDTH = 5.0        # 図に描く「仮」の幅(3 通りの真ん中)
HOURLY = (["cloudcover", "cloudcover_low", "cloudcover_mid", "cloudcover_high", "precipitation"]
          + core.level_stack_vars(kinds=["cloudcover"]))
VIEWER_LABEL = "viewer"

VISIBLE, CLOUDED, UNKNOWN = "見える見込み", "雲がかかる見込み", "分からない"
SKY_BLUE, SKY_WHITE, SKY_UNKNOWN = "青い", "白い", "分からない"
NOTE_NOT_INCLUDED = "途中の雲・かすみ・木は入っていません"
WEATHER_CREDIT = "気象データ出典: Open-Meteo(気象庁MSM+ECMWF IFS 0.25、山頂の高さへジオポテンシャル高度で補間)"


# ---------------------------------------------------------------------------
# 判定(純粋な関数。テストする)
# ---------------------------------------------------------------------------
def judge_peak(cloud_pct, threshold):
    """山頂の高さの雲量 → 見える見込み / 雲がかかる見込み / 分からない。threshold 以上で雲がかかる。"""
    if cloud_pct is None or (isinstance(cloud_pct, float) and math.isnan(cloud_pct)):
        return UNKNOWN
    return CLOUDED if cloud_pct >= threshold else VISIBLE


def sky_cover(mid_pct, high_pct):
    """空の背景の雲量 = 中層雲と高層雲の大きいほう。どちらも無ければ None。"""
    vals = [v for v in (mid_pct, high_pct) if v is not None]
    return max(vals) if vals else None


def judge_sky(cover_pct, threshold):
    if cover_pct is None:
        return SKY_UNKNOWN
    return SKY_WHITE if cover_pct >= threshold else SKY_BLUE


def viewer_in_cloud(cloud_pct, threshold):
    """視点が雲の中の見込みか(True/False)。分からなければ None。"""
    if cloud_pct is None:
        return None
    return cloud_pct >= threshold


def cloud_sea_decks(viewer_m, low_pct, band_pcts: dict, deck_min_pct):
    """視点より下の雲の段(本体の雲海判定と同じ候補): 1000/2000/3000m 帯のうち視点より 100m 以上低いもの(近い順)と、
    低層雲(cloudcover_low。最後)。低層雲は約 3km までを含むので、視点と 3000m の間の帯が雲の段のときは使わない
    (本体と同じ守り)。返り値: 雲の段になっている候補 [(名前, 雲量)](無ければ空)。"""
    out = []
    cands = sorted(((alt, v) for alt, v in band_pcts.items() if alt < viewer_m - 100), key=lambda x: -x[0])
    for alt, v in cands:
        if v is not None and v >= deck_min_pct:
            out.append((f"{int(alt)}m帯", v))
    above = [v for alt, v in band_pcts.items() if alt > viewer_m]
    guard = any(v is not None and v >= deck_min_pct for v in above)
    if low_pct is not None and low_pct >= deck_min_pct and not guard:
        out.append(("低層雲", low_pct))
    return out


def sky_by_azimuth(peaks, half_width, step=0.5):
    """方位(step 度刻み)ごとの空の背景の雲量。山の方位の ±half_width 度に、その山の上の雲量を置く(重なれば大きいほう)。
    山の無い方位は None(両隣から補間しない)。peaks: [{"az", "sky_cover"}]。返り値: (方位の list, 雲量の list)。"""
    n = int(round(360.0 / step))
    azs = [i * step for i in range(n)]
    vals = [None] * n
    for p in peaks:
        cov = p.get("sky_cover")
        if cov is None:
            continue
        for i, a in enumerate(azs):
            d = abs(((a - p["az"]) + 180.0) % 360.0 - 180.0)
            if d <= half_width + 1e-9:
                vals[i] = cov if vals[i] is None else max(vals[i], cov)
    return azs, vals


def merge_models(msm: dict, ecmwf: dict) -> dict:
    """本体の fetch_forecast と同じ順: MSM の時刻の軸で、MSM の値が無い時間は ECMWF の同じ時刻の値。
    MSM の生の降水量は core.MSM_PRECIP_VAR(較正の「どちらのモデルか」の判定に本体が使う)。"""
    mh, eh = msm.get("hourly") or {}, ecmwf.get("hourly") or {}
    times = mh.get("time") or eh.get("time") or []
    eidx = {t: i for i, t in enumerate(eh.get("time") or [])}
    out = {"time": list(times)}
    for var in HOURLY:
        mv, ev = mh.get(var) or [], eh.get(var) or []
        col = []
        for i, t in enumerate(times):
            v = mv[i] if i < len(mv) else None
            if v is None:
                j = eidx.get(t)
                v = ev[j] if j is not None and j < len(ev) else None
            col.append(v)
        out[var] = col
    out[core.MSM_PRECIP_VAR] = list(mh.get("precipitation") or [None] * len(times))
    return out


def point_values(hourly: dict, elev_m: float, time_str: str, today: date) -> dict:
    """1 地点・1 時刻の値: 山頂(または視点)の高さの雲量(生・較正)、総雲量・低層・中層・高層、1000/2000/3000m 帯。"""
    h = dict(hourly)
    targets = {core.SUMMIT_LABEL: elev_m}
    targets.update({core.band_label(a): a for a in core.FIXED_ALTITUDE_BANDS_M})
    core.add_altitude_columns(h, targets, kinds=["cloudcover"])
    cal = core.calibrated_summit_cloud_series(h, elev_m, today=today)
    try:
        i = h["time"].index(time_str)
    except ValueError:
        return {"time_found": False}
    raw = h[core.SUMMIT_VARS["cloudcover"]][i]
    msm = h.get(core.MSM_PRECIP_VAR) or []
    return {"time_found": True,
            "model": "MSM" if (i < len(msm) and msm[i] is not None) else "ECMWF",
            "summit_cloud_raw": raw, "summit_cloud_cal": None if cal is None else cal[i],
            "total": h["cloudcover"][i], "low": h["cloudcover_low"][i], "mid": h["cloudcover_mid"][i],
            "high": h["cloudcover_high"][i],
            "bands": {a: h[core.altitude_col("cloudcover", core.band_label(a))][i] for a in core.FIXED_ALTITUDE_BANDS_M}}


def r0(v):
    """表と facts.md で同じ丸め(整数の %)。"""
    return None if v is None else int(round(float(v)))


# ---------------------------------------------------------------------------
# 取得(本体の get_with_retry。保存は cache/panorama/weather/)
# ---------------------------------------------------------------------------
class Ledger:
    def __init__(self, path=LEDGER, limit=REQUEST_LIMIT):
        self.path, self.limit = path, limit
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                self.d = json.load(fh)
        else:
            self.d = {"limit": limit, "calls": []}
        self.d.setdefault("calls", [])
        self.d["limit"] = limit

    @property
    def used(self):
        return int(self.d.get("total_attempts", len(self.d["calls"])))

    def add(self, n_attempts, status, purpose, model=None, key=None):
        self.d["calls"].append({"time": datetime.now().isoformat(timespec="seconds"), "attempts": n_attempts,
                                "status": status, "purpose": purpose, "model": model, "key": key})
        self.d["total_attempts"] = self.used + n_attempts
        self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.d, fh, ensure_ascii=False, indent=1)


class StopWeather(Exception):
    """1 時間・1 日の上限(T2-3)か、通信の上限 900 回に当たった。"""


def point_key(lat, lon):
    return f"{lat:.4f}_{lon:.4f}"


def cache_path(model, lat, lon, past_days, forecast_days, fetched_on):
    return os.path.join(WEATHER_DIR, "om", f"{model}_{point_key(lat, lon)}_p{past_days}_f{forecast_days}_{fetched_on}.json")


def fetch_point(lat, lon, model, past_days, forecast_days, ledger: Ledger, fetched_on: str, purpose="forecast"):
    """1 地点・1 モデル。保存済みならそれを返す(取り直さない)。"""
    path = cache_path(model, lat, lon, past_days, forecast_days, fetched_on)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    if ledger.used + core.MAX_RETRIES > ledger.limit:
        raise StopWeather(f"通信の上限 {ledger.limit} 回に近いので取らない(今 {ledger.used} 回)")
    params = {"latitude": lat, "longitude": lon, "forecast_days": forecast_days, "past_days": past_days,
              "timezone": "Asia/Tokyo", "hourly": list(HOURLY), "models": model}
    before = core.open_meteo_run_stats().requests
    try:
        resp = core.get_with_retry(core.OPEN_METEO_URL, params)
    except core.OpenMeteoRateLimitError as e:
        ledger.add(core.open_meteo_run_stats().requests - before, f"429 {e.kind}", purpose, model, point_key(lat, lon))
        if e.kind in ("hourly", "daily", "unknown") or e.exhausted_minutely:
            raise StopWeather(f"Open-Meteo の利用上限(種類 {e.kind}、reason {e.reason})")
        raise
    except Exception as e:  # noqa: BLE001
        ledger.add(core.open_meteo_run_stats().requests - before, f"失敗 {type(e).__name__}", purpose, model, point_key(lat, lon))
        return None
    ledger.add(core.open_meteo_run_stats().requests - before, resp.status_code, purpose, model, point_key(lat, lon))
    data = resp.json()
    data["_fetched_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    return data


# ---------------------------------------------------------------------------
# facts.md(案内文の材料。計算から言える事実だけ)と、表との一致の検査
# ---------------------------------------------------------------------------
def fact_line(row: dict) -> str:
    """例: 「富士山: 見える見込み(山頂の高さの雲量 0%)。背景は白い見込み(中層雲 0%・高層雲 65%)」。"""
    j = row["judge"][str(int(DRAW_THRESHOLD))]
    if row["summit_cloud_raw"] is None:
        s = f"{row['label']}: {UNKNOWN}(山頂の高さの雲量が取れない)"
    else:
        s = f"{row['label']}: {j}(山頂の高さの雲量 {row['summit_cloud_raw']}%)"
    sj = row["sky_judge"][str(int(DRAW_THRESHOLD))]
    if row["mid"] is None and row["high"] is None:
        s += f"。背景は{SKY_UNKNOWN}(中層雲・高層雲が取れない)"
    else:
        s += f"。背景は{sj}見込み(中層雲 {row['mid']}%・高層雲 {row['high']}%)"
    return s


FACT_RE = re.compile(r"^- (?P<label>.+?): (?P<judge>見える見込み|雲がかかる見込み|分からない)"
                     r"(?:\(山頂の高さの雲量 (?P<cloud>\d+)%\)|\(山頂の高さの雲量が取れない\))"
                     r"。背景は(?:(?P<sky>青い|白い)見込み\(中層雲 (?P<mid>\d+)%・高層雲 (?P<high>\d+)%\)"
                     r"|分からない\(中層雲・高層雲が取れない\))$")


def check_facts(text: str, tables: dict) -> list:
    """facts.md の山の行の数字と判定が、表(tables: {節の見出し: [行]})と一致するか。食い違いの一覧を返す(空なら一致)。"""
    problems = []
    section = None
    seen = {}
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            seen[section] = 0
            continue
        m = FACT_RE.match(line)
        if not m or section is None:
            continue
        rows = {r["label"]: r for r in tables.get(section, [])}
        r = rows.get(m["label"])
        if r is None:
            problems.append(f"{section}: 表に無い山 {m['label']}")
            continue
        seen[section] += 1
        k = str(int(DRAW_THRESHOLD))
        if m["judge"] != r["judge"][k]:
            problems.append(f"{section} {m['label']}: 判定 {m['judge']} ≠ 表 {r['judge'][k]}")
        if (m["cloud"] is None) != (r["summit_cloud_raw"] is None) or (m["cloud"] is not None and int(m["cloud"]) != r["summit_cloud_raw"]):
            problems.append(f"{section} {m['label']}: 雲量 {m['cloud']} ≠ 表 {r['summit_cloud_raw']}")
        if m["sky"] is not None:
            if m["sky"] != r["sky_judge"][k]:
                problems.append(f"{section} {m['label']}: 背景 {m['sky']} ≠ 表 {r['sky_judge'][k]}")
            if int(m["mid"]) != r["mid"] or int(m["high"]) != r["high"]:
                problems.append(f"{section} {m['label']}: 中層・高層 {m['mid']}・{m['high']} ≠ 表 {r['mid']}・{r['high']}")
    for sec, rows in tables.items():
        if seen.get(sec, 0) != len(rows):
            problems.append(f"{sec}: facts の山の行 {seen.get(sec, 0)} ≠ 表の行 {len(rows)}")
    return problems


def short_hash(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:8]
