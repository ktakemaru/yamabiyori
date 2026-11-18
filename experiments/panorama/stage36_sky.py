"""展望図の実証 段階3.6 5 章: 空の色の元の値と、視点の状態の言い分け。純粋な関数だけ。

- 空の色の元の値(5.1): 空の 4 段の各点で、視点の高さより上にある雲すべての、いちばん大きい値
  = 視点より上の気圧面の雲量(その点の地面より低い面は入れない)と、中層雲・高層雲の値の最大。
  段階3.5 は「中層雲と高層雲の大きいほう」。色の式・補間は段階3.5 のまま(stage35_sky)。
- 視点の状態(5.3): 視点の点の気圧面(地面より低い面は入れない)のうち、視点の高さのすぐ下の面とすぐ上の面で言い分ける。
  「雲」は雲量が描き始めの値以上(帯と同じ決まり)。
"""
from __future__ import annotations

SEA_BELOW_GAP_M = 300.0     # 「眼下に雲海」: 雲のいちばん上の面が視点よりこれ以上低い(仮)
TEXT_IN = "視点が雲の中の見込み"
TEXT_NEAR = "視点は雲海の上面の近く(雲の上に出ているか、雲の中かは、予報の高さの刻みでは分かりません)"
TEXT_BELOW = "眼下に雲海の見込み"


def above_ground(levels: list, ground_m) -> list:
    return [lv for lv in levels or [] if ground_m is None or lv[0] >= float(ground_m)]


def sky_value_above(levels: list, mid, high, viewer_m: float, ground_m=None):
    """視点より上の雲すべての最大。levels: [(高さ, 雲量, hPa, ...)]。値が 1 つも無ければ None。"""
    vals = [float(c) for alt, c, *_ in above_ground(levels, ground_m) if c is not None and alt > viewer_m]
    vals += [float(v) for v in (mid, high) if v is not None]
    return max(vals) if vals else None


def viewer_state(levels: list, viewer_m: float, ground_m, start_pct: float) -> dict:
    """返り値: {"code": "in" / "near_top" / "below" / None, "text", "lower", "upper"(面の (高さ, 雲量, hPa))}。"""
    lv = sorted((float(a), None if c is None else float(c), h) for a, c, h, *_ in above_ground(levels, ground_m))
    lower = [x for x in lv if x[0] <= viewer_m]
    upper = [x for x in lv if x[0] > viewer_m]
    lo = lower[-1] if lower else None
    up = upper[0] if upper else None

    def cl(x):
        return x is not None and x[1] is not None and x[1] >= start_pct
    out = {"lower": lo, "upper": up, "code": None, "text": ""}
    if cl(lo) and cl(up):
        out.update(code="in", text=TEXT_IN)
    elif cl(lo) and up is not None and up[1] is not None and not cl(up):
        out.update(code="near_top", text=TEXT_NEAR)
    else:
        below_cloud = [x for x in lower if cl(x)]
        above_cloud = [x for x in upper if cl(x)]
        if below_cloud and not above_cloud and viewer_m - below_cloud[-1][0] >= SEA_BELOW_GAP_M:
            out.update(code="below", text=TEXT_BELOW)
    return out


def compare_grids(old: dict, new: dict) -> dict:
    """段階3.5 の空の値(old)と新しい値(new)の比べ。区画(段 × 方位。真上は 1 つ)ごと。"""
    changed, same, none, diffs = 0, 0, 0, []
    rows = []
    for r in range(len(new["rows"])):
        n_az = 1 if r == 0 else len(new["azs"])
        ch = 0
        for i in range(n_az):
            a, b = old["rows"][r][i], new["rows"][r][i]
            if a is None or b is None:
                none += 1
                continue
            d = b - a
            if abs(d) > 1e-9:
                changed += 1
                ch += 1
                diffs.append(d)
            else:
                same += 1
        rows.append(ch)
    return {"cells": changed + same + none, "changed": changed, "same": same, "no_value": none,
            "changed_by_row": rows, "mean_increase": round(sum(diffs) / len(diffs), 1) if diffs else 0.0,
            "max_increase": round(max(diffs), 1) if diffs else 0.0,
            "changed_ge_30": sum(1 for d in diffs if d >= 30.0)}
