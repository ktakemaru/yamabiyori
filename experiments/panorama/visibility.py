"""展望図の実証 段階1.5: 「見えるか」「どれだけ見えるか」の測り方(通信しない)。

段階1の「余裕」(geometry.target_visibility)は、山頂の手前 300m だけを除いた途中の地形と比べていたので、
その山自身の斜面が「手前の地形」に入り、大きな山ほど余裕が小さく出た(富士山 +0.06°)。

ここでは、視点から山頂までの線に沿った標高の並び(断面)を 1 回だけ取り、
「その山自身」を外すやり方を変えて、

    見えている高さ(度) = 山頂の見上げ角 − ほかの山(外した範囲より手前の地形)が作る見上げ角の最大

を出す。0 以下なら「隠れる」。m に直した値は 距離 × tan(見えている高さ)。

外し方(method):
- ("fixed", R)   : 山頂の手前 R m を外す(段階1は R=300)。
- ("frac", p)    : 山頂の手前 p × 距離 を外す。
- ("saddle", tol): 山頂から視点のほうへたどり、標高が下がり続けている間をその山の斜面として外す。
                   いちばん低いところより tol m を超えて上がったら、そこまでを「最初の鞍部」とし、
                   それより手前を「ほかの山」とする(tol は標高タイルの小さな凹凸で止まらないための遊び)。
- ("saddle", (tol, depth)): 上と同じだが、山頂より depth m 以上低い鞍部でだけ止まる
                   (火口の縁や山頂近くの小さな頂を「ほかの山」と数えないため。富士山で、tol だけだと火口で止まった)。
                   鞍部を探すために、山頂の手前 tail_m を細かい刻み(tail_step_m)で別に取る。
                   山頂は、地図の点の手前 300m 以内で標高がいちばん高い標本から始める。

標高は elev_fn(lat, lon) -> float | None。視点の近く(near_max_m 以内)だけ別の標高(near_fn。細かいタイル)を使える。
"""
from __future__ import annotations

import math

import geometry as g
from mountain_terrain import REFRACTION_K, apparent_elevation_angle_deg, vincenty_direct

INF = float("inf")
STAGE1_STEPS = g.DEFAULT_STEPS                              # 2km まで 50m、20km まで 200m、その先 500m
UNIFORM_100_STEPS = ((INF, 100.0),)                         # 段階1の 7章で比べた一律 100m
FINE_NEAR_STEPS = ((3000.0, 10.0), (20000.0, 200.0), (INF, 500.0))  # 3km まで 10m(z14 の 1 マス約 10m に合わせる)
TAIL_M = 15000.0
TAIL_STEP_M = 50.0
SUMMIT_SEARCH_M = 300.0

METHODS = {
    "stage1_300m": ("fixed", 300.0),
    "fixed_1km": ("fixed", 1000.0),
    "fixed_3km": ("fixed", 3000.0),
    "fixed_5km": ("fixed", 5000.0),
    "frac_5pct": ("frac", 0.05),
    "frac_10pct": ("frac", 0.10),
    "saddle_20m": ("saddle", 20.0),
    "saddle_50m": ("saddle", 50.0),
    "saddle_d200": ("saddle", (20.0, 200.0)),
    "saddle_d500": ("saddle", (20.0, 500.0)),
}


def ray_profile(viewer: dict, target: dict, elev_fn, *, eye_m: float = g.EYE_HEIGHT_M, k: float = REFRACTION_K,
                steps=STAGE1_STEPS, near_skip_m: float = g.NEAR_SKIP_M, near_fn=None, near_max_m: float = 0.0,
                tail_m: float = TAIL_M, tail_step_m: float = TAIL_STEP_M) -> dict:
    """視点 → 山頂の断面。main は steps の刻み(山頂の手前まで全部)、tail は鞍部探し用の細かい刻み。"""
    obs_m = viewer["ele_m"] + eye_m
    dist, az = g.vincenty_inverse(viewer["lat"], viewer["lon"], target["lat"], target["lon"])
    summit_angle = apparent_elevation_angle_deg(obs_m, target["ele_m"], dist, k)

    def h_at(d):
        lat, lon = vincenty_direct(viewer["lat"], viewer["lon"], az, d)
        fn = near_fn if (near_fn is not None and d <= near_max_m) else elev_fn
        return fn(lat, lon)

    main, missing = [], 0
    for d in g.sample_distances(dist - 1e-6, steps, near_skip_m):
        h = h_at(d)
        if h is None:
            missing += 1
            continue
        main.append((d, h, apparent_elevation_angle_deg(obs_m, h, d, k)))
    tail = []
    t0 = max(near_skip_m, dist - tail_m)
    d = t0
    while d <= dist:
        h = h_at(d)
        if h is not None:
            tail.append((d, h))
        d += tail_step_m
    return {"dist_m": dist, "azimuth_deg": az, "summit_angle_deg": summit_angle, "obs_m": obs_m,
            "target_ele_m": target["ele_m"], "main": main, "tail": tail, "tail_start_m": t0,
            "near_skip_m": near_skip_m, "missing_samples": missing}


def saddle_distance(profile: dict, tol_m: float, min_depth_m: float = 0.0) -> tuple:
    """山頂から視点へたどった「最初の鞍部」までの視点からの距離 (m) と、止まり方。

    min_depth_m: 山頂(たどり始めの標本)より、これ以上低い鞍部でだけ止まる。
    止まり方: "saddle"(鞍部で止まった)/ "viewer"(視点まで下り続けた=線の全部がその山の斜面)。
    """
    dist = profile["dist_m"]
    seq = list(profile["tail"])
    # tail より手前は main の標本でたどり続ける
    seq_before = [(d, h) for d, h, _ in profile["main"] if d < profile["tail_start_m"]]
    pts = seq_before + seq
    if not pts:
        return profile["near_skip_m"], "viewer"
    near_summit = [i for i, (d, _) in enumerate(pts) if d >= dist - SUMMIT_SEARCH_M]
    if near_summit:
        start = max(near_summit, key=lambda i: pts[i][1])
    else:
        start = len(pts) - 1
    top_h = pts[start][1]
    min_h, min_d = pts[start][1], pts[start][0]
    for i in range(start - 1, -1, -1):
        d, h = pts[i]
        if h < min_h:
            min_h, min_d = h, d
        elif h > min_h + tol_m:
            if min_h <= top_h - min_depth_m:
                return min_d, "saddle"
            # 浅い鞍部(火口など): その山の一部として、たどり続ける。いちばん低いところを置き直す
            min_h, min_d = h, d
    return profile["near_skip_m"], "viewer"


def exclusion_m(profile: dict, method) -> tuple:
    """(山頂の手前で外す長さ m, 補足)。"""
    kind, p = method
    if kind == "fixed":
        return float(p), None
    if kind == "frac":
        return p * profile["dist_m"], None
    if kind == "saddle":
        tol, depth = (p, 0.0) if not isinstance(p, tuple) else p
        sd, how = saddle_distance(profile, tol, depth)
        return profile["dist_m"] - sd, how
    raise ValueError(method)


def visible_height(profile: dict, method) -> dict:
    """見えている高さ(度・m)と、それを決めたほかの山の位置。外した残りに地形が無ければ None(判定できない)。"""
    excl, how = exclusion_m(profile, method)
    limit = profile["dist_m"] - excl
    best = None
    for d, h, ang in profile["main"]:
        if d >= limit:
            break
        if best is None or ang > best[2]:
            best = (d, h, ang)
    out = {"excluded_m": excl, "stop": how, "other_max_angle_deg": None, "other_at_km": None,
           "other_ele_m": None, "visible_deg": None, "visible_m": None, "visible": None}
    if best is None:
        return out
    vh = profile["summit_angle_deg"] - best[2]
    out.update({"other_max_angle_deg": best[2], "other_at_km": best[0] / 1000.0, "other_ele_m": best[1],
                "visible_deg": vh, "visible_m": profile["dist_m"] * math.tan(math.radians(vh)),
                "visible": vh > 0})
    return out


def all_methods(profile: dict, methods=None) -> dict:
    methods = methods or METHODS
    return {name: visible_height(profile, m) for name, m in methods.items()}


def classify(vh_deg, marginal_deg: float) -> str:
    """3 段階の候補の当てはめ(境目は呼ぶ側が与える。決めない)。"""
    if vh_deg is None:
        return "判定できない"
    if vh_deg <= 0:
        return "隠れる"
    if vh_deg < marginal_deg:
        return "きわどい"
    return "見える"


def near_block_by_azimuth(viewer: dict, elev_fn, *, az_step: float = 1.0, max_m: float = 300.0,
                          step_m: float = 5.0, start_m: float = 10.0, eye_m: float = g.EYE_HEIGHT_M,
                          k: float = REFRACTION_K) -> list:
    """方位ごとに、足もと(max_m 以内)の地形が作る見上げ角の最大と、その距離・標高。"""
    obs_m = viewer["ele_m"] + eye_m
    out = []
    n = int(round(360.0 / az_step))
    for i in range(n):
        az = i * az_step
        best = None
        d = start_m
        while d <= max_m + 1e-9:
            lat, lon = vincenty_direct(viewer["lat"], viewer["lon"], az, d)
            h = elev_fn(lat, lon)
            if h is not None:
                ang = apparent_elevation_angle_deg(obs_m, h, d, k)
                if best is None or ang > best[2]:
                    best = (d, h, ang)
            d += step_m
        out.append({"azimuth_deg": az, "angle_deg": None if best is None else best[2],
                    "at_m": None if best is None else best[0], "ele_m": None if best is None else best[1]})
    return out
