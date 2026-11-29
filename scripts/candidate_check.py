#!/usr/bin/env python3
"""おすすめの候補の山を、診断モードの --json-out から1日分まとめて読む。通信しない。標準ライブラリのみ。

おすすめを答える前に、候補ごとの確信度・降水確率・雨と判定された時間・降水量を確かめるための道具。
手で `python -c` を書いて JSON を読まない(2026-11-29 に `cd out` のあとで ./venv が見つからず止まった。
確信度の場所 `confidence[]`・降水確率の場所 `hourly.rows[].precip`(文字列。欠けると "-")を探すのにも手間取った)。

使い方(リポジトリの直下で実行する。`cd out` しない):
    python -X utf8 scripts/candidate_check.py --date 2026-11-30 "out/detail_御岳山.json" "out/detail_天上山(カチカチ山).json"

数値は --json-out に書かれたものを写すだけで、計算し直さない(降水確率の最大と、その時間帯をまとめるだけ)。
"""
import argparse
import glob
import json
import os
import sys

# 「降水確率だけが高い日」の境の値。ここが正本の1か所(recommend_guide.md 5・report_style.md は値を書かずにここを指す。本人の決定 2026-11-29)
PROB_HIGH = 30          # その日の降水確率の最大がこれ以上(%)
WET_MM_LIMIT = 0.5      # かつ活動時間の降水量がこれ未満(mm)


def _num(text):
    """時間ごとの表の値(文字列。欠けると "-")を数にする。読めなければ None。"""
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _hour_span(times):
    """["10:00", "11:00", "12:00"] → "10〜12時"(とびとびなら「、」でつなぐ)。"""
    hours = sorted(int(t.split(":")[0]) for t in times)
    spans, start, prev = [], None, None
    for h in hours:
        if start is None:
            start = prev = h
        elif h == prev + 1:
            prev = h
        else:
            spans.append((start, prev))
            start = prev = h
    if start is not None:
        spans.append((start, prev))
    return "、".join(f"{a}時" if a == b else f"{a}〜{b}時" for a, b in spans)


def summarize(data: dict, date: str) -> list:
    """1 座・1 日分の行(文字列のリスト)を返す。"""
    m = data.get("mountain") or {}
    lines = [f"■ {m.get('name', '?')}({m.get('elevation_m', '?')}m)"]
    day = next((d for d in data.get("days") or [] if d.get("date") == date), None)
    if day is None:
        lines.append(f"  {date} の予報がありません(この JSON の日付: "
                     f"{', '.join(d.get('date', '?') for d in data.get('days') or []) or 'なし'})")
        return lines
    hazard = (day.get("cells") or {}).get("hazard") or "-"
    lines.append(f"  {day.get('label', date)} スコア {day.get('score')} / 危険信号 {hazard} / 予報 {day.get('model')}")
    wet_h, total_h, mm = day.get("precip_wet_hours"), day.get("precip_total_hours"), day.get("precip_total_mm")
    wet_label = "雨と判定された時間" if day.get("model") == "MSM" else "雨の見込み(降水確率の期待値)"
    lines.append(f"  {wet_label} {wet_h}/{total_h}h / 降水量(活動時間) {mm}mm")

    hours = [r for r in (data.get("hourly") or {}).get("rows") or [] if r.get("date") == date]
    probs = [(r.get("time", "?"), _num(r.get("precip"))) for r in hours]
    known = [(t, p) for t, p in probs if p is not None]
    if not known:
        lines.append("  降水確率: 値がありません")
        pmax = None
    else:
        pmax = max(p for _, p in known)
        span = f"{known[0][0][:2]}〜{known[-1][0][:2]}時"
        high = [t for t, p in known if p >= PROB_HIGH]
        high_txt = f"{_hour_span(high)}" if high else "なし"
        lines.append(f"  降水確率({span}) 最大 {pmax:g}% / {PROB_HIGH}%以上の時間: {high_txt}")

    conf = next((c for c in data.get("confidence") or [] if c.get("date") == date), None)
    if conf is not None:
        lines.append(f"  確信度 {conf.get('confidence')}(雲量 {conf.get('cloud')} / 降水 {conf.get('precip')} / "
                     f"気温 {conf.get('temp')}、予報 {conf.get('forecast')})")
    elif data.get("confidence_error"):
        lines.append(f"  確信度: 取れませんでした({data['confidence_error']})")
    else:
        first = (data.get("confidence") or [{}])[0].get("date", "?")
        lines.append(f"  確信度: この日の分はありません(確信度は 2 日先から。最初の日は {first})")

    if (day.get("model") == "MSM" and pmax is not None and pmax >= PROB_HIGH
            and wet_h == 0 and mm is not None and mm < WET_MM_LIMIT):
        lines.append("  → 降水確率だけが高い日(降水確率は ECMWF、雨の判定と降水量は MSM)。決まった言い方で書く")
    return lines


def expand(paths):
    out = []
    for p in paths:
        hits = sorted(glob.glob(p)) if any(c in p for c in "*?") else [p]
        out.extend(h for h in (hits or [p]) if h not in out)   # 同じファイルは1回だけ
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="候補の山の確信度・降水確率を、診断の --json-out から読む(通信しない)")
    ap.add_argument("--date", required=True, help="対象日 YYYY-MM-DD")
    ap.add_argument("files", nargs="+", help="診断モードの --json-out のファイル(* も使える)")
    args = ap.parse_args(argv)
    code = 0
    for path in expand(args.files):
        if not os.path.isfile(path):
            print(f"[NG] ファイルがありません: {path}(リポジトリの直下で実行し、out/ から書く)")
            code = 2
            continue
        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            print(f"[NG] 読めませんでした: {path} ({e})")
            code = 2
            continue
        if data.get("mode") != "diagnosis":
            print(f"[NG] 診断モードの --json-out ではありません: {path}(mode={data.get('mode')})")
            code = 2
            continue
        print("\n".join(summarize(data, args.date)))
    return code


if __name__ == "__main__":
    sys.exit(main())
