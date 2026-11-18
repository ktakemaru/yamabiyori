"""展望図の実証 段階3.5 第C部: 空の背景・雲海・途中の雲(docs/panorama-stage3.5-instructions.md 5 章)。純粋な関数だけ。

- 空の背景: 方位 10° ごと × 縦 4 段。いちばん下 = 100km 先、次 = 50km 先、次 = 20km 先、いちばん上 = 視点の真上。
  各区画は、その点の「中層雲と高層雲の大きいほう」で青(0%)〜白(100%)。境目は隣どうしを線形に補間。
  点そのものの予報が無い区画だけ「予報なし」(灰)。
- 雲海: 格子の 20km・50km の点の、視点より低い気圧面の雲量。描き始めの値以上なら、その高さを視点から見た位置に雲。
  格子の点の地面(応答の elevation)より低い気圧面は「地面の下」として分けて数える(図に描くのは地面より上だけ)。
- 途中の雲: 山ごとに、いちばん近い方位の格子の点のうち山より手前の点で、視線の高さ(視点と山頂を距離で按分)の雲量の最大。
高さへの内挿は本体の interp_at_altitude(ジオポテンシャル高度で補間)を呼ぶ。
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402

SKY_ROWS = ("viewer", 20.0, 50.0, 100.0)    # 上から下へ(下ほど遠い)
SEA_DISTS_KM = (20.0, 50.0)
PATH_MARK_PCT = 50.0                         # 途中の雲の印(仮)
PATH_CHOICES = (30.0, 50.0, 70.0)
NO_FORECAST = None


def sky_cover(mid, high):
    vals = [v for v in (mid, high) if v is not None]
    return max(vals) if vals else None


def levels_at(hourly: dict, idx: int) -> list:
    """その時刻の気圧面ごとの (高さ m, 雲量 %, hPa, 高さは標準大気か)。高さの低い順。雲量の無い面は入れない。
    気圧面の高さ(geopotential_height)が無い面は標準大気の高さで置く(std=True)。"""
    out = []
    for hpa in core.LEVEL_STACK_HPA:
        cv = (hourly.get(core.level_var("cloudcover", hpa)) or [None] * (idx + 1))
        zv = (hourly.get(core.level_var(core.GPH_KIND, hpa)) or [None] * (idx + 1))
        c = cv[idx] if idx < len(cv) else None
        if c is None:
            continue
        z = zv[idx] if idx < len(zv) else None
        std = z is None
        if std:
            z = core.pressure_level_altitude_m(hpa)
        out.append((float(z), float(c), hpa, std))
    out.sort()
    return out


def cloud_at_altitude(hourly: dict, idx: int, alt_m: float):
    """本体の interp_at_altitude(線形、範囲の外は端の値)。"""
    return core.interp_at_altitude(hourly, "cloudcover", idx, alt_m)


# ---------------------------------------------------------------------------
# 空の背景
# ---------------------------------------------------------------------------
def sky_grid(values: dict, az_step: float = 10.0) -> dict:
    """values: {(段, 方位): 雲量 or None}。段は SKY_ROWS の要素(視点は方位に関わらず同じ値)。
    返り値: {"rows": [[雲量 or None]*方位の数]*4, "azs": [...]}(上の段から)。"""
    n = int(round(360.0 / az_step))
    azs = [i * az_step for i in range(n)]
    rows = []
    for r in SKY_ROWS:
        if r == "viewer":
            v = values.get(("viewer", None))
            rows.append([v] * n)
        else:
            rows.append([values.get((r, a)) for a in azs])
    return {"rows": rows, "azs": azs, "az_step": az_step}


def sky_value_at(grid: dict, az: float, row_f: float):
    """方位 az(度)・段 row_f(0 = いちばん上の段の中心、3 = いちばん下の段の中心。外は端に寄せる)の雲量。
    いちばん近い点(区画の持ち主)が予報なしなら None。そうでなければ、予報のある近くの点だけで線形に補間。"""
    step = grid["az_step"]
    n = len(grid["azs"])
    rows = grid["rows"]
    rf = max(0.0, min(len(rows) - 1.0, row_f))
    r0 = int(math.floor(rf))
    r1 = min(len(rows) - 1, r0 + 1)
    tr = rf - r0
    a = (az % 360.0) / step
    i0 = int(math.floor(a)) % n
    i1 = (i0 + 1) % n
    ta = a - math.floor(a)
    own_r = r0 if tr < 0.5 else r1
    own_i = i0 if ta < 0.5 else i1
    if rows[own_r][own_i] is None:
        return None
    acc, wsum = 0.0, 0.0
    for rr, wr in ((r0, 1 - tr), (r1, tr)):
        for ii, wi in ((i0, 1 - ta), (i1, ta)):
            v = rows[rr][ii]
            wgt = wr * wi
            if v is None or wgt <= 0:
                continue
            acc += v * wgt
            wsum += wgt
    return acc / wsum if wsum > 0 else rows[own_r][own_i]


def sky_color(cov):
    """雲量 0% = 青、100% = 白(段階3 と同じ色の式)。"""
    t = max(0.0, min(1.0, cov / 100.0))
    h, s, l = 207.0, 72.0 * (1 - t), 74.0 + (96.0 - 74.0) * t
    return f"hsl({h:.0f} {s:.0f}% {l:.0f}%)"


def single_sky_candidates(viewer_v, mountain_vs: list, dir_vals: list) -> dict:
    """空の色を 1 つの値で決める候補(比べ用)。viewer_v: 視点の真上。mountain_vs: 写真の山の真上の値の list。
    dir_vals: その方角の 4 点(視点・20・50・100km)。返り値: {候補: 値 or None}。"""
    mv = [v for v in mountain_vs if v is not None]
    dv = [v for v in dir_vals if v is not None]
    return {"視点の真上": viewer_v,
            "山の真上(写真の山の平均)": (sum(mv) / len(mv)) if mv else None,
            "その方角の 4 点の平均": (sum(dv) / len(dv)) if dv else None,
            "その方角の 4 点の最大": max(dv) if dv else None}


# ---------------------------------------------------------------------------
# 雲海
# ---------------------------------------------------------------------------
def sea_levels(levels: list, viewer_m: float, ground_m, start_pct: float) -> list:
    """視点より低い気圧面のうち、雲量が描き始めの値以上のもの。地面より低い面は below_ground=True。
    levels: levels_at の返り値。返り値: [{"alt_m", "c", "hpa", "std", "below_ground"}](低い順)。"""
    out = []
    for alt, c, hpa, std in levels:
        if alt >= viewer_m or c < start_pct:
            continue
        out.append({"alt_m": alt, "c": c, "hpa": hpa, "std": std,
                    "below_ground": ground_m is not None and alt < float(ground_m)})
    return out


def sea_top(decks: list, include_below_ground: bool = False):
    """雲海の上面の目安 = 雲のある面のうちいちばん高い面の高さ(気圧面の刻みが粗いので目安)。無ければ None。"""
    v = [d["alt_m"] for d in decks if include_below_ground or not d["below_ground"]]
    return max(v) if v else None


def under_sea(summit_m: float, top_m) -> bool:
    return top_m is not None and summit_m < top_m


# ---------------------------------------------------------------------------
# 途中の雲
# ---------------------------------------------------------------------------
def los_altitude(viewer_m: float, summit_m: float, d_km: float, dist_km: float) -> float:
    """視線の高さ: 視点の高さと山頂の高さを、距離で按分(地球の丸みは入れない。指示書 5.3 のとおり)。"""
    f = max(0.0, min(1.0, d_km / dist_km))
    return viewer_m + (summit_m - viewer_m) * f


def nearest_grid_az(az: float, step: float = 10.0) -> float:
    return (round((az % 360.0) / step) * step) % 360.0


def path_cloud(viewer_m: float, summit_m: float, dist_km: float, points: list):
    """points: [(格子の距離 km, その点の hourly, 時刻の index)](いちばん近い方位の点)。山より手前の点だけ使う。
    返り値: {"max": 最大 or None, "used": [(距離, 視線の高さ, 雲量)]}。手前の点が無ければ max=None(途中の点なし)。"""
    used = []
    for d_km, hourly, idx in points:
        if d_km >= dist_km or hourly is None:
            continue
        alt = los_altitude(viewer_m, summit_m, d_km, dist_km)
        c = cloud_at_altitude(hourly, idx, alt)
        used.append((d_km, round(alt, 1), c))
    vals = [c for _, _, c in used if c is not None]
    return {"max": max(vals) if vals else None, "used": used}
