"""実験: 今週末(12/5 夜に取り直し → 12/6 朝に現地・ライブカメラと見比べ)の答え合わせの記入用の表を作る(2026-12-02、夜間の作業 第 4 部)。

通信しない。材料は、一時的な地点の図の報告(out/panorama/adhoc_*_<日付>.json)と、展望図の予報の保存(cache/panorama/weather/)。
予報の保存は期限切れでも読むだけ(取り直さない)。

  ./venv/Scripts/python.exe -X utf8 experiments/panorama_adhoc/weekend_check.py            # 無ければ作る
  ./venv/Scripts/python.exe -X utf8 experiments/panorama_adhoc/weekend_check.py --refresh  # 取り直した後: 予報の欄だけ入れ替える
  ./venv/Scripts/python.exe -X utf8 experiments/panorama_adhoc/weekend_check.py --refresh --point bukou --suffix _r1205
      # 片方の地点だけ取り直したとき: その地点の行だけ入れ替え、もう片方の地点の予報の欄はそのまま残す(2026-12-02 の直し)

--refresh は、利用者が書く欄(actual・memo と現地で確かめる 3 点の答え)を残したまま、forecast の欄だけを今の保存の値で上書きする。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from panorama import terrain, weather  # noqa: E402

OUT = os.path.join(ROOT, "experiments", "panorama_adhoc", "weekend_check_template.json")
HOURS = ("06:00", "08:00", "10:00", "12:00")
DATES = ("2026-12-05", "2026-12-06")
POINTS = {
    "fumoto": {"name": "ふもとっぱらキャンプ場", "lat": 35.3996763373004, "lon": 138.56153148322406,
               "mountains": ["富士山", "毛無山", "天城山"],
               "look": "富士山(東 106°、15.7km)・毛無山(北西 318°)・天城山(南東)。ライブカメラは富士山の方角"},
    "bukou": {"name": "武甲キャンプ場", "lat": 35.99091289293749, "lon": 139.10337369578113,
              "mountains": ["武甲山", "両神山", "甲武信ヶ岳"],
              "look": "武甲山(南 187°、4.4km)・両神山(西 279°、23.9km)・甲武信ヶ岳(西南西 255°、35.0km)"},
}
STATE_CHOICES = ["見える", "雲がかかる", "雲で見えない", "雲の下", "かすみで見えない", "手前に隠れる", "判別できない"]


SUFFIX = ""   # 図の報告の名前の後ろ(取り直した図を別名で作ったとき。--suffix)


def _report(key, day):
    p = os.path.join(ROOT, "out", "panorama", f"adhoc_{key}_{day}{SUFFIX}.json")
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh), os.path.relpath(p, ROOT).replace("\\", "/")
    except OSError:
        return None, None


def _viewer_cloud(lat, lon, day):
    """視点の雲量(保存だけを読む。期限切れでも読む。無ければ None)。"""
    weather.CTX = weather.FetchContext(allow_fetch=False, ttl_sec=0)
    try:
        fc = weather.get_fc(lat, lon, day, [f"{day}T{h}" for h in HOURS])
    except weather.WeatherUnavailable:
        return {}, None
    out = {}
    for h in HOURS:
        s = weather.point_summary(fc, weather.idx_of(fc, f"{day}T{h}"))
        if s is not None:
            out[h] = {k: s[k] for k in ("total", "low", "mid", "high", "model")}
    path = weather.pano_cache_path("jma_msm", lat, lon, day)
    fetched = None
    try:
        with open(path, encoding="utf-8") as fh:
            t = json.load(fh).get("_fetched_epoch")
        fetched = None if t is None else time.strftime("%Y-%m-%d %H:%M", time.localtime(float(t)))
    except (OSError, ValueError):
        pass
    return out, fetched


def forecast_block(key, day, hour):
    pt = POINTS[key]
    rep, src = _report(key, day)
    vc, fetched = _viewer_cloud(pt["lat"], pt["lon"], day)
    los = ((rep or {}).get("weather") or {}).get("los") or {}
    summit = ((rep or {}).get("weather") or {}).get("summit") or {}
    mtns = {}
    for name in pt["mountains"]:
        h = (los.get(name) or {}).get("hours", {}).get(hour)
        sc = (summit.get(name) or {}).get(hour)
        if h is None:
            mtns[name] = {"judgement": None, "why_none": "この日の図では視線の雲の判定をしていない(--los を付けていない)",
                          "summit_cloud_pct": sc}
            continue
        mtns[name] = {"judgement": h["summit"]["class"], "judgement_mid": None if h["mid"] is None else h["mid"]["class"],
                      "value": h["summit"]["value"], "by": h["summit"]["by"], "los_combined": h["summit"]["combined"],
                      "mid_los_combined": None if h["mid"] is None else h["mid"]["combined"], "viewer_low_pct": h["low"],
                      "summit_cloud_pct": sc}
    return {"source": src, "fetched_at_jst": fetched, "viewer_cloud_pct": vc.get(hour), "mountains": mtns}


def build():
    rows = []
    for key, pt in POINTS.items():
        for day in DATES:
            for h in HOURS:
                rows.append({"point": pt["name"], "key": key, "date": day, "time": h,
                             "forecast": forecast_block(key, day, h),
                             "actual": {"sky": None, "sea_of_clouds": None, "viewer_in_cloud": None,
                                        "mountains": [{"name": n, "state": None, "confidence": None, "memo": None}
                                                      for n in pt["mountains"]],
                                        "source": None},
                             "memo": None})
    return {
        "note": ("今週末の答え合わせの記入用の表(実験。一時的な地点の展望図)。forecast は 2026-12-02 の夜間の作業の時点の保存"
                 "(12/1 22時台〜12/2 0時台に取った予報)を参考に入れたもの。12/5 の夜に取り直したら --refresh で forecast だけ"
                 "上書きする。actual・memo は利用者が書く欄(上書きされない)"),
        "how_to_read": ("forecast.mountains.*.judgement: 見える / かすむ / 隠れる(視線の途中の雲と視点の低層雲%の大きいほう。"
                        "30%・70% は仮の値)。actual.mountains.*.state: " + " / ".join(STATE_CHOICES)
                        + "(これまでの答え合わせの表 weather_labels.json と同じ言葉)。confidence: 高 / 中 / 低(低は判定に使わない)"),
        "look_at": {pt["name"]: pt["look"] for pt in POINTS.values()},
        "rows": rows,
        "bukou_site_checks": [
            {"item": "武甲山の大きさ", "figure": "見上げる角度 13.8°(4.4km 先)。輪郭のいちばん高い所(13.6°、南 187°)。図は強調なし(1.0 倍)",
             "actual": None, "memo": "写真があれば、武甲山の頂と手前の輪郭の高さの比べ方を書く"},
            {"item": "いちばん開けている方角", "figure": "北(方位 344°。45° の幅で輪郭の平均 2.5°)", "actual": None,
             "memo": "実際にいちばん開けている方角(木・建物も含めて)"},
            {"item": "両神山と甲武信ヶ岳が見えるか", "figure": "両神山(西 279°・23.9km)・甲武信ヶ岳(西南西 255°・35.0km)とも"
             " 地形の上では見える(図に名前が出る)", "actual": {"両神山": None, "甲武信ヶ岳": None},
             "memo": "木・建物で隠れるかも書く"},
        ],
        "fumoto_sun_check": {"item": "12/6 の朝、日が当たり始める時刻と場所(第 1 部の計算)",
                             "figure": "07:02 ごろ、方位 120.5°(富士山の山頂より 14.6° 右)の斜面から出る。輪郭の高さ 3.5°",
                             "actual": None, "memo": None},
        "terrain_note": f"地形だけの計算(木・建物は入っていない)。目の高さ {terrain.EYE_M}m",
    }


def merge_forecast(old, new, points=None):
    """old の利用者の欄を残し、forecast だけ new に入れ替える。
    points(地点の key の集まり)を渡したときは、その地点の行だけ forecast を入れ替え、ほかの地点の行は old の forecast を残す
    (片方の地点だけ取り直したときに、もう片方の判定が空にならないように。2026-12-02 利用者の指摘)。"""
    by = {(r["key"], r["date"], r["time"]): r for r in old.get("rows", [])}
    for r in new["rows"]:
        o = by.get((r["key"], r["date"], r["time"]))
        if o:
            r["actual"], r["memo"] = o.get("actual", r["actual"]), o.get("memo")
            if points is not None and r["key"] not in points and "forecast" in o:
                r["forecast"] = o["forecast"]
    for k in ("bukou_site_checks", "fumoto_sun_check"):
        if k in old:
            new[k] = old[k]
    return new


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--refresh", action="store_true", help="既にある表の forecast だけを入れ替える")
    ap.add_argument("--suffix", default="", help="図の報告 out/panorama/adhoc_<地点>_<日付><suffix>.json の後ろ(例: _r1205)")
    ap.add_argument("--point", nargs="+", choices=sorted(POINTS), help="--refresh で入れ替える地点(省くと全地点)。"
                    "ほかの地点の予報の欄はそのまま残す")
    a = ap.parse_args(argv)
    global SUFFIX
    SUFFIX = a.suffix
    new = build()
    if os.path.exists(a.out):
        if not a.refresh:
            print(f"もうある: {a.out}(forecast だけ入れ替えるときは --refresh)")
            return 1
        points = set(a.point) if a.point else set(POINTS)
        missing = sorted({f"{r['key']} {r['date']}" for r in new["rows"]
                          if r["key"] in points and r["forecast"]["source"] is None})
        if missing:
            print("図の報告が見つからない地点・日付があるので、入れ替えない(予報の欄が空になるのを防ぐ): "
                  + "、".join(missing) + f"(--suffix {a.suffix!r}。片方の地点だけなら --point で選ぶ)")
            return 1
        with open(a.out, encoding="utf-8") as fh:
            new = merge_forecast(json.load(fh), new, points=points)
        new["refreshed_at"] = time.strftime("%Y-%m-%d %H:%M")
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(new, fh, ensure_ascii=False, indent=1)
    print(f"書いた: {a.out}(行 {len(new['rows'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
