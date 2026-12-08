"""頭の上の雲: 山頂は雲の中ではないが、頭の上は曇りの日を、点数とは別に見せる(2026-12-09)。

ねらい(利用者の決定 2026-12-09): 点数の雲は「山頂の高さの雲」で、山頂より上にある雲は数えない。
そのため「山頂は雲の外だが、空は曇り」の日が晴れに近い扱いになる(12/10 の陣馬山 95.3 点など)。
**点数・危険信号・順位・並び・画面の表の文字は変えずに**、頭の上の雲を別に見せる。点数に足すかは、バックテストで確かめてから決める。
説明は docs/report-map.md の「頭の上の雲」。調べは C:/temp/cloud-check-20261209/result.md(A3-2)。

- 予報: 点数と同じ、MSM 優先で時刻ごとにつないだ予報(fetch_forecast の hourly)。探索がすでに取っている変数だけを使う(通信を増やさない)。
- 時刻ごとの区分(調べの classify_hour と同じ):
  山頂の高さの雲(校正前)が CLOUD_ON 以上 → 雲の中。そうでなければ、気圧面ごとの雲(CLOUD_ON 以上)の高さ(ジオポテンシャル高度)を
  山頂の標高と比べて、上・下を決める。600 hPa より上は気圧面の値が無いので、中層・上層の雲(CLOUD_ON 以上)を「上」に数える。
- 日の値: その日の HOURS(6〜15 時。両端を含む 10 時間。地図の雲と同じ時間帯)の区分ごとの時間の数。
- 段階: 「上」(上だけ + 上と下の両方)の時間が OVERCAST_HOURS 以上 → overcast(曇りがち)、SOME_HOURS 以上 → some(雲が出る時間あり)、
  それより少なければ none。値のある時間が 10 に足りない日は、段階を出さない(None)。
スコア・危険信号・順位には使わない(見せるためだけの値)。保護領域(fetch_forecast・window_scores_by_day など)は変えていない。
"""
import mountain_weather_core as core

SCHEMA = "yamabiyori-sky-above/1"
CLOUD_ON = 50.0              # 雲がある・ないの境(%。仮置き)
HOURS = (6, 15)              # 日の値の時間帯(両端を含む。地図の雲 cloud_grid.CLOUD_GRID_HOURS と同じ。仮置き)
OVERCAST_HOURS = 6           # 「上」の時間がこれ以上 → 曇りがち(仮置き)
SOME_HOURS = 3               # 「上」の時間がこれ以上 → 雲が出る時間あり(仮置き)
SEA_HOURS = 3                # 雲海(山頂より下だけ + 両方)の時間がこれ以上 → 雲海の見込みの 1 行(仮置き)
REPORT_STAGES = ("overcast",)  # レポートのランキングの行に 1 行を出す段階(仮置き。2026-12-09 昼。「雲が出る時間あり」は地図の吹き出しだけ)

# 区分(数値データのキー。利用者に見える文には出さない)
ABOVE_ONLY, IN_CLOUD, BELOW_ONLY, BOTH, CLEAR = "above_only", "in_cloud", "below_only", "both", "clear"
CLASSES = (ABOVE_ONLY, IN_CLOUD, BELOW_ONLY, BOTH, CLEAR)
SUMMIT_RAW_VAR = core.SUMMIT_VARS["cloudcover"]      # 山頂の高さの雲(校正前。"cloudcover_at_summit")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def classify_hour(values, summit_m):
    """1 時刻の値(変数名 → 値)と山頂の標高 → (区分, 上の雲の出どころの set)。山頂の雲の値が無ければ (None, set())。
    出どころ: "level"(気圧面の雲で山頂より上)・"mid"(中層の雲)・"high"(上層の雲)。区分が上だけ・両方のときだけ中身がある。"""
    in_cloud = values.get(SUMMIT_RAW_VAR)
    if not _num(in_cloud):
        return None, set()
    if in_cloud >= CLOUD_ON:
        return IN_CLOUD, set()
    above, below, src = False, False, set()
    for p in core.LEVEL_STACK_HPA:
        c, z = values.get(f"cloudcover_{p}hPa"), values.get(f"geopotential_height_{p}hPa")
        if not _num(c) or not _num(z) or c < CLOUD_ON:
            continue
        if z > summit_m:
            above = True
            src.add("level")
        else:
            below = True
    # 600 hPa(4 km ほど)より上は気圧面の値が無いので、中層・上層の雲で補う
    for key, name in (("cloudcover_mid", "mid"), ("cloudcover_high", "high")):
        v = values.get(key)
        if _num(v) and v >= CLOUD_ON:
            above = True
            src.add(name)
    if above and below:
        return BOTH, src
    if above:
        return ABOVE_ONLY, src
    if below:
        return BELOW_ONLY, set()
    return CLEAR, set()


def stage(above_hours, valid_hours, want_hours=None):
    """「上」の時間 → 段階("overcast"・"some"・"none")。値のある時間が足りなければ None。"""
    want = want_hours if want_hours is not None else HOURS[1] - HOURS[0] + 1
    if valid_hours < want:
        return None
    return "overcast" if above_hours >= OVERCAST_HOURS else "some" if above_hours >= SOME_HOURS else "none"


def day_values(hourly, summit_m, dates, hours=HOURS):
    """1 山の予報(fetch_forecast の hourly)→ {日: 日の値}。dates に無い日・時間帯の時刻が 1 つも無い日は入れない。"""
    times = hourly.get("time") or []
    keys = [k for k, v in hourly.items() if k != "time" and isinstance(v, list)]
    want = hours[1] - hours[0] + 1
    acc = {}
    for i, t in enumerate(times):
        day, hour = t[:10], int(t[11:13])
        if day not in dates or not hours[0] <= hour <= hours[1]:
            continue
        values = {k: hourly[k][i] for k in keys if i < len(hourly[k])}
        cls, src = classify_hour(values, summit_m)
        a = acc.setdefault(day, {"hours": {c: 0 for c in CLASSES}, "valid_hours": 0,
                                 "above_by": {"level": 0, "mid": 0, "high": 0}, "high_only": 0})
        if cls is None:
            continue
        a["valid_hours"] += 1
        a["hours"][cls] += 1
        for s in src:
            a["above_by"][s] += 1
        if src == {"high"}:
            a["high_only"] += 1
    out = {}
    for day, a in acc.items():
        above = a["hours"][ABOVE_ONLY] + a["hours"][BOTH]
        sea = a["hours"][BELOW_ONLY] + a["hours"][BOTH]
        st = stage(above, a["valid_hours"], want)
        out[day] = {
            "hours": a["hours"], "valid_hours": a["valid_hours"], "above_hours": above, "sea_hours": sea,
            "above_by": a["above_by"],
            # 「上」の時間の半分より多くが上層の雲だけ(気圧面・中層に雲が無い)→ 言い方を「高い雲」にする
            "high_cloud": bool(above) and a["high_only"] * 2 > above,
            "stage": st,
            "sea": st is not None and sea >= SEA_HOURS,
        }
    return out


def empty_block():
    """数値データ(--json-out)の sky_above の入れ物(days は {日: {山の id: 日の値}})。"""
    return {"schema": SCHEMA, "hours": list(HOURS), "cloud_on_pct": CLOUD_ON,
            "overcast_hours": OVERCAST_HOURS, "some_hours": SOME_HOURS, "sea_hours": SEA_HOURS,
            "source": "点数と同じ予報(MSM 優先・時刻ごとに ECMWF で埋める)。山頂の高さの雲(校正前)・気圧面 1000〜600 hPa の雲と高さ・中層と上層の雲",
            "use": "見せるためだけの値。点数・危険信号・順位には使わない", "days": {}}


def add_mountain(block, mountain_id, forecast, summit_m, dates):
    """1 山の日の値を block に足す(forecast は fetch_forecast の返り値)。計算で例外が出ても外に出さない(探索の結果・終了コードを変えないため)。"""
    if not mountain_id:
        return
    try:
        values = day_values(forecast["hourly"], summit_m, set(dates))
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return
    for day, v in values.items():
        block["days"].setdefault(day, {})[mountain_id] = v


# ---- 利用者に見える文(レポート・地図。内部の言葉は出さない。言い回しは利用者が直す) ----
def _hours_text(v, hours):
    return f"{hours[0]}〜{hours[1]} 時のうち {v['above_hours']} 時間"


def report_line(v, hours=HOURS):
    """ランキングの行に添える 1 行。段階が REPORT_STAGES に無い日は、雲海の 1 行だけ(それも無ければ "")。"""
    if not v or v.get("stage") not in REPORT_STAGES:
        sea = sea_line(v, hours)
        return sea
    what = "高い雲がかかりがち" if v.get("high_cloud") else "曇りがち"
    if v["stage"] == "some":
        what = "高い雲が出る時間あり" if v.get("high_cloud") else "雲が出る時間あり"
    text = f"頭の上: {what}({_hours_text(v, hours)}。雲は山頂より上)"
    sea = sea_line(v, hours)
    return text + (" / " + sea if sea else "")


def sea_line(v, hours=HOURS):
    if not v or not v.get("sea"):
        return ""
    return f"雲海の見込み(山頂より下に雲 {v['sea_hours']} 時間)"


def popup_sentence(v, hours=HOURS):
    """地図の吹き出しに足す 1 文。段階が出ない日・none の日は ""。"""
    if not v or v.get("stage") not in ("overcast", "some"):
        return ""
    if v["stage"] == "overcast":
        what = "頭の上は高い雲がかかりがちです" if v.get("high_cloud") else "頭の上は曇りがちです"
    else:
        what = "頭の上に高い雲が出る時間があります" if v.get("high_cloud") else "頭の上に雲が出る時間があります"
    return f"山頂は雲の外の見込みですが、{what}({_hours_text(v, hours)})。"


MAP_DAY_NOTE = ("雲の色の中にある行ける山は、雲が山頂より上にある見込みです"
                "(山頂は雲の中ではありませんが、空は曇りがちです)。マークを押すと出ます。")
