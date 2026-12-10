"""地図の全面の雲: 下層の雲(cloud_cover_low)の格子(探索モード --cloud-grid を付けたときだけ。2026-12-08)。

ねらい(利用者の決定 2026-12-08): レポートの地図(scripts/render_report.py --map)の全面を、山を隠す低い雲で塗る。
山のあるマスだけに雲を塗ると「そこにしか雲がない」と読めてしまい、総雲量で塗ると高い薄雲まで数えて、行ける山も雲の中に見えるため。
スコア・危険信号・順位には使わない(地図の絵のためだけの値)。保護領域(fetch_open_meteo など)は呼ぶだけで、変えていない。

- マス: 0.25 度(ECMWF IFS の格子と同じ切り方)。地図の枠(対象の山の全部と出発地が入る枠)にかかるマスの全部。
- 取り方: マスの中心で core.fetch_open_meteo(hourly=["cloud_cover_low"], model="ecmwf_ifs025") を 1 マスずつ(保存・間隔の調整・429 の扱いは今あるもの)。
- 日の値: その日の 6〜15 時の平均(%)。値の欠けた時刻がある日は、そのマスは値なし。
- 出力: --json-out の cloud_grid({"days": {日: {マスの id: 雲量 %}}}。ホシビヨリの cloud_all と同じ形)。
"""
import argparse
import json
import sys

import requests

import mountain_weather_core as core
from biyori_map import base as B

SCHEMA = "biyori-cloud-grid/1"
VARIABLE = "cloud_cover_low"
MODEL = "ecmwf_ifs025"            # 全部の日に 1 つのモデルだけを使う(日の途中で絵が変わらないように。仮置き)
CLOUD_GRID_DEG = 0.25             # マスの大きさ(度。仮置き)
CLOUD_GRID_HOURS = (6, 15)        # 日の値にする時間帯(6〜15 時。両端を含む。仮置き)
MAX_CONSECUTIVE_FAILURES = 3      # 通信の失敗がこの数だけ続いたら、残りのマスは取りに行かない

# 地図の枠(格子と地図で同じ枠を使うので、ここで決める)。出発地は利用者の決定(2026-12-08: 東京駅。ホシビヨリの TOKYO_LAT・TOKYO_LON と同じ値)
MAP_ORIGIN = {"name": "東京駅", "lat": 35.681, "lon": 139.767}
MAP_MARGIN_PX = 8.0               # 枠の内側のゆとり(いちばん大きいマークの半径 7 + 1)


def map_frame(mountains, origin=MAP_ORIGIN):
    """地図の枠: 対象の山の全部と出発地が入る枠。mountains は lat・lon を持つ dict の並び。"""
    return B.Frame([(m["lat"], m["lon"]) for m in mountains] + [(origin["lat"], origin["lon"])], margin=MAP_MARGIN_PX)


def grid_cells(mountains):
    """地図の枠にかかるマスの全部 → [{"id", "lat", "lon"}](lat・lon はマスの中心)。"""
    return B.frame_cells(map_frame(mountains), CLOUD_GRID_DEG)


def day_means(hourly, dates, hours=CLOUD_GRID_HOURS, variable=VARIABLE):
    """1 マスの 1 時間ごとの値 → {日: その日の hours の平均}。値の欠けた時刻がある日・その時間帯の値が無い日は入れない。"""
    times = (hourly or {}).get("time") or []
    values = (hourly or {}).get(variable) or []
    acc = {}
    for t, v in zip(times, values):
        day, hour = t[:10], int(t[11:13])
        if day in dates and hours[0] <= hour <= hours[1]:
            acc.setdefault(day, []).append(v)
    want = hours[1] - hours[0] + 1
    return {day: round(sum(vs) / len(vs), 1) for day, vs in acc.items()
            if len(vs) == want and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vs)}


def fetch(mountains, dates, forecast_days=15, fetcher=None):
    """格子の全部のマスを取って、cloud_grid の dict を返す。失敗しても例外は出さない(探索の結果・終了コードを変えないため)。
    429(1 分の上限の待ちは core が自動で行う。それ以外)を受けたら、そこでやめる(残りのマスは取りに行かない)。"""
    fetcher = fetcher or core.fetch_open_meteo
    cells = grid_cells(mountains)
    wanted = set(dates)
    days = {d: {} for d in dates}
    got, failures, consecutive, stopped = 0, 0, 0, None
    for c in cells:
        try:
            doc = fetcher(c["lat"], c["lon"], hourly=[VARIABLE], days=forecast_days, model=MODEL)
            means = day_means(doc.get("hourly"), wanted)
        except core.OpenMeteoRateLimitError as e:
            stopped = f"利用上限(429、種類={e.kind})で、残りのマスは取りに行きませんでした"
            break
        except (requests.exceptions.RequestException, ValueError, KeyError, TypeError, AttributeError) as e:
            failures += 1
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                stopped = f"通信の失敗が {consecutive} 回続いたため、残りのマスは取りに行きませんでした({type(e).__name__})"
                break
            continue
        consecutive = 0
        if means:
            got += 1
        for d, v in means.items():
            days[d][c["id"]] = v
    status = "ok" if got == len(cells) else "partial" if got else "failed"
    return {"schema": SCHEMA, "variable": VARIABLE, "model": MODEL, "cell_deg": CLOUD_GRID_DEG, "hours": list(CLOUD_GRID_HOURS),
            "low_pct": B.CLOUD_LOW_PCT, "many_pct": B.CLOUD_MANY_PCT, "status": status, "stopped": stopped,
            "requested": len(cells), "fetched": got, "failed": failures, "fetched_at": None, "cells": cells, "days": days}


def summary_line(grid, requests_made=None, seconds=None):
    """探索モードの最後に出す 1 行。"""
    text = f"雲の格子(下層の雲・{grid['cell_deg']} 度): {grid['requested']} マスのうち {grid['fetched']} マスを取得(状態 {grid['status']})"
    if requests_made is not None:
        text += f" / 通信 {requests_made} 回"
    if seconds is not None:
        text += f" / {seconds:.1f} 秒"
    if grid.get("stopped"):
        text += f" / {grid['stopped']}"
    return text


def level(value, low=B.CLOUD_LOW_PCT, many=B.CLOUD_MANY_PCT):
    """雲量 % → 段階の名前(地図の 3 段階と同じ境)。"""
    return "値なし" if value is None else "少ない" if value < low else "半分ほど" if value < many else "多い"


def go_mountain_levels(data):
    """数値データ(--json-out)→ 日ごとに、行ける山(基準点以上で、危険信号が警戒より軽い山)のマスの雲の段階を数える。
    「雲がないところを選んでいる」ように見えるかの確かめ用(直さない。数えるだけ)。→ [{"date", "go", "少ない", "半分ほど", "多い", "値なし"}]"""
    grid = data.get("cloud_grid") or {}
    where = {m["id"]: B.cell_id(m["lat"], m["lon"], grid.get("cell_deg", CLOUD_GRID_DEG)) for m in data.get("mountains") or []}
    out = []
    for d in data["days"]:
        vals = (grid.get("days") or {}).get(d["date"]) or {}
        row = {"date": d["date"], "go": 0, "少ない": 0, "半分ほど": 0, "多い": 0, "値なし": 0}
        for a in d["all"]:
            if a["score"] < data["min_score"] or a["hazard_class"] == "warning" or a.get("id") not in where:
                continue
            row["go"] += 1
            row[level(vals.get(where[a["id"]]), grid.get("low_pct", B.CLOUD_LOW_PCT), grid.get("many_pct", B.CLOUD_MANY_PCT))] += 1
        out.append(row)
    return out


def main(argv=None):
    """確かめ用: 数値データを読んで、行ける山のマスの雲の段階を日ごとに出す(通信しない)。"""
    ap = argparse.ArgumentParser(description="--json-out の数値データ(--cloud-grid つき)から、行ける山のマスの雲の段階を数える(通信しない)。")
    ap.add_argument("--check", required=True, metavar="JSON", help="探索モードの --json-out で保存した数値データ")
    args = ap.parse_args(argv)
    with open(args.check, encoding="utf-8-sig") as f:
        data = json.load(f)
    grid = data.get("cloud_grid")
    if not grid:
        print("この数値データには cloud_grid がありません(--cloud-grid を付けて実行した数値データを指定してください)。")
        return 2
    print(summary_line(grid))
    print("日付        行ける山  少ない  半分ほど  多い  値なし")
    for r in go_mountain_levels(data):
        print(f"{r['date']}  {r['go']:>8}  {r['少ない']:>6}  {r['半分ほど']:>8}  {r['多い']:>4}  {r['値なし']:>6}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
