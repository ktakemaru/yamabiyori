"""展望図の実証 段階2: 1 つの展望地から、材料の山がどう見えるかを、まとめて(numpy で)計算する部品。

段階1.5 の visibility.ray_profile / visible_height と同じ考え方を、山の数が多くても速く回せるようにしたもの。
違いは位置の出し方だけ: 視点 → 山頂の線の上の標本を、Vincenty の順問題ではなく、2 点を結ぶ大円の上の割合で出す
(端の点は山頂にちょうど一致する)。段階1.5 の雷岩の結果との差は stage2_raiiwa.py が確かめて書き出す。

決まり(利用者の決定。2026-11-17。docs/panorama-stage2-instructions.md 0 章):
- 見えている高さ = 山頂の見上げ角 − 山頂の手前「視点からの距離の 5%」より手前の地形の見上げ角の最大。
- 「見える」= 計算の条件を 3 通り(CONFIGS)変えても、どれでも 0.05° 以上。「隠れる」= どれでも 0 以下。ほかは「きわどい」。
  さらに、主の条件で「距離の 5%」と「鞍部までたどる(深さ 200m)」の見える/隠れるが割れる山も「きわどい」。
- 視点の標高は細かい標高(z14)のマスの値 + 目の高さ 1.6m。視点から 3km 以内は z14、その先は z11。
- 標高タイルが無くて標本が欠けた線は「不完全」とし、欠けた分を「さえぎるものが無い」とは数えない(区分に「判定できない」)。
"""
from __future__ import annotations

import math

import numpy as np

import stage2_common as c
import visibility as vis
import geometry as g

EYE_M = g.EYE_HEIGHT_M
NEAR_MAX_M = 3000.0
FRAC = 0.05
MARGINAL_DEG = 0.05
INF = float("inf")
CONFIGS = {   # 段階1.5 の T3(そろえた条件)の 3 つ。どれも z14・視点の標高は z14
    "A_fine_skip30": dict(steps=vis.FINE_NEAR_STEPS, near_skip_m=30.0),
    "B_fine_skip100": dict(steps=vis.FINE_NEAR_STEPS, near_skip_m=100.0),
    "C_u100_skip30": dict(steps=((NEAR_MAX_M, 10.0), (INF, 100.0)), near_skip_m=30.0),
}
PRIMARY = "A_fine_skip30"
SADDLE = (20.0, 200.0)     # 鞍部までたどる測り方: 遊び 20m・深さ 200m(段階1.5 の saddle_d200)
SADDLE_NAME = "saddle_d200"


def _steps_array(max_m, steps, start_m):
    return np.asarray(g.sample_distances(max_m, steps, start_m), dtype=float)


class Elev:
    """z14(near_max_m 以内)と z11 を、距離で切り替えて引く。"""

    def __init__(self, z11: c.Dem, z14: c.Dem, near_max_m: float = NEAR_MAX_M):
        self.z11, self.z14, self.near_max_m = z11, z14, near_max_m

    def at(self, lats, lons, d):
        out = np.full(np.shape(lats), np.nan)
        near = d <= self.near_max_m
        if near.any():
            out[near] = self.z14.sample(lats[near], lons[near])
        if (~near).any():
            out[~near] = self.z11.sample(lats[~near], lons[~near])
        return out


def _positions(viewer, tlat, tlon, frac):
    """視点 → 各山頂の大円の上の位置。tlat/tlon は標本ごとの山頂(配列)、frac は割合(配列)。"""
    a = c._xyz(viewer["lat"], viewer["lon"])
    b = c._xyz(tlat, tlon)
    cosom = np.clip(b @ a, -1.0, 1.0)
    om = np.arccos(cosom)
    s = np.sin(om)
    s = np.where(s < 1e-15, 1.0, s)
    wa = np.sin((1 - frac) * om) / s
    wb = np.sin(frac * om) / s
    v = wa[:, None] * a[None, :] + wb[:, None] * b
    return c._latlon(v)


def target_geometry(viewer, targets):
    dist = np.empty(len(targets))
    az = np.empty(len(targets))
    for i, t in enumerate(targets):
        dist[i], az[i] = g.vincenty_inverse(viewer["lat"], viewer["lon"], t["lat"], t["lon"])
    return dist, az


def profiles(viewer, targets, elev: Elev, cfg: dict, dist=None):
    """各山の断面(main の標本)。返り値: dict(idx, d, h, ang, dist, summit_angle)。標本は山ごとに続けて並ぶ。"""
    if dist is None:
        dist, _ = target_geometry(viewer, targets)
    obs_m = viewer["ele_m"] + EYE_M
    ds, idx = [], []
    for i, D in enumerate(dist):
        arr = _steps_array(D - 1e-6, cfg["steps"], cfg["near_skip_m"])
        ds.append(arr)
        idx.append(np.full(len(arr), i, dtype=np.int64))
    d = np.concatenate(ds) if ds else np.zeros(0)
    idx = np.concatenate(idx) if idx else np.zeros(0, dtype=np.int64)
    tlat = np.array([t["lat"] for t in targets])[idx]
    tlon = np.array([t["lon"] for t in targets])[idx]
    la, lo = _positions(viewer, tlat, tlon, d / dist[idx])
    h = elev.at(la, lo, d)
    ang = c.angle_deg(obs_m, h, d)
    t_ele = np.array([t["ele_m"] for t in targets], dtype=float)
    summit = c.angle_deg(obs_m, t_ele, dist)
    return {"idx": idx, "d": d, "h": h, "ang": ang, "dist": dist, "summit_angle": summit, "n": len(targets)}


def visible_frac(p, frac=FRAC):
    """距離の割合で外す見えている高さ(度)と、それを決めた地形の距離。欠けた標本の数も返す。"""
    n = p["n"]
    limit = p["dist"][p["idx"]] * (1 - frac)
    use = p["d"] < limit
    ang = np.where(use & ~np.isnan(p["ang"]), p["ang"], -np.inf)
    best = np.full(n, -np.inf)
    np.maximum.at(best, p["idx"], ang)
    miss = np.zeros(n, dtype=np.int64)
    np.add.at(miss, p["idx"], (use & np.isnan(p["ang"])).astype(np.int64))
    vh = p["summit_angle"] - best
    vh = np.where(np.isfinite(best), vh, np.nan)
    # 決めた地形の距離
    at = np.full(n, np.nan)
    hit = use & (ang == best[p["idx"]]) & np.isfinite(ang)
    order = np.where(hit)[0]
    at[p["idx"][order[::-1]]] = p["d"][order[::-1]]
    return vh, miss, at


def saddle_visible(viewer, targets, elev: Elev, p_primary, tol_m=SADDLE[0], depth_m=SADDLE[1], dist=None):
    """鞍部までたどる測り方(visibility.saddle_distance と同じたどり方)の見えている高さ(度)。"""
    if dist is None:
        dist = p_primary["dist"]
    n = len(targets)
    # 山頂の手前 TAIL_M を 50m 刻みで別に取る
    ts, tidx = [], []
    for i, D in enumerate(dist):
        t0 = max(CONFIGS[PRIMARY]["near_skip_m"], D - vis.TAIL_M)
        arr = np.arange(t0, D + 1e-9, vis.TAIL_STEP_M)
        ts.append(arr)
        tidx.append(np.full(len(arr), i, dtype=np.int64))
    td = np.concatenate(ts)
    ti = np.concatenate(tidx)
    tlat = np.array([t["lat"] for t in targets])[ti]
    tlon = np.array([t["lon"] for t in targets])[ti]
    la, lo = _positions(viewer, tlat, tlon, td / dist[ti])
    th = elev.at(la, lo, td)
    out = np.full(n, np.nan)
    pidx, pd_, ph, pang = p_primary["idx"], p_primary["d"], p_primary["h"], p_primary["ang"]
    starts = np.searchsorted(pidx, np.arange(n), side="left")
    ends = np.searchsorted(pidx, np.arange(n), side="right")
    tstarts = np.searchsorted(ti, np.arange(n), side="left")
    tends = np.searchsorted(ti, np.arange(n), side="right")
    for i in range(n):
        D = dist[i]
        t0 = max(CONFIGS[PRIMARY]["near_skip_m"], D - vis.TAIL_M)
        md, mh, ma = pd_[starts[i]:ends[i]], ph[starts[i]:ends[i]], pang[starts[i]:ends[i]]
        sel = md < t0
        seq_d = np.concatenate([md[sel], td[tstarts[i]:tends[i]]])
        seq_h = np.concatenate([mh[sel], th[tstarts[i]:tends[i]]])
        ok = ~np.isnan(seq_h)
        seq_d, seq_h = seq_d[ok], seq_h[ok]
        if len(seq_d) == 0:
            continue
        near_summit = np.where(seq_d >= D - vis.SUMMIT_SEARCH_M)[0]
        start = int(near_summit[np.argmax(seq_h[near_summit])]) if len(near_summit) else len(seq_d) - 1
        top_h = seq_h[start]
        min_h, min_d = seq_h[start], seq_d[start]
        sd = CONFIGS[PRIMARY]["near_skip_m"]
        for j in range(start - 1, -1, -1):
            h = seq_h[j]
            if h < min_h:
                min_h, min_d = h, seq_d[j]
            elif h > min_h + tol_m:
                if min_h <= top_h - depth_m:
                    sd = min_d
                    break
                min_h, min_d = h, seq_d[j]
        # 鞍部より手前の main の標本の見上げ角の最大
        use = (md < sd) & ~np.isnan(ma)
        if use.any():
            out[i] = p_primary["summit_angle"][i] - ma[use].max()
    return out


def classify(vals: list, missing: list, split: bool = False) -> str:
    """vals: 3 条件の見えている高さ(度)。missing: 3 条件の欠けた標本の数。split: 2 つの測り方で割れたか。"""
    if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in vals) or any(m > 0 for m in missing):
        return "判定できない"
    if all(v <= 0 for v in vals):
        return "きわどい" if split else "隠れる"
    if all(v >= MARGINAL_DEG for v in vals) and not split:
        return "見える"
    return "きわどい"


def evaluate_point(viewer, targets, elev: Elev, *, with_saddle=True, configs=None):
    """1 つの視点(標高は呼ぶ側が z14 のマスの値で与える)から、全部の山の区分。"""
    configs = configs or CONFIGS
    dist, az = target_geometry(viewer, targets)
    res = {"dist": dist, "az": az, "vh": {}, "miss": {}, "at": {}}
    prim = None
    for name, cfg in configs.items():
        p = profiles(viewer, targets, elev, cfg, dist=dist)
        vh, miss, at = visible_frac(p)
        res["vh"][name], res["miss"][name], res["at"][name] = vh, miss, at
        if name == PRIMARY:
            prim = p
            res["summit_angle"] = p["summit_angle"]
    if with_saddle and prim is not None:
        res["saddle"] = saddle_visible(viewer, targets, elev, prim, dist=dist)
    cls = []
    for i in range(len(targets)):
        vals = [float(res["vh"][k][i]) for k in configs]
        miss = [int(res["miss"][k][i]) for k in configs]
        split = False
        if with_saddle:
            sv, fv = res["saddle"][i], res["vh"][PRIMARY][i]
            split = (not math.isnan(sv)) and ((sv > 0) != (fv > 0))
        cls.append(classify(vals, miss, split))
    res["class"] = cls
    return res


def ring_points(viewer, radius_m=25.0, n=8):
    la, lo = c.dest_points(viewer["lat"], viewer["lon"], np.arange(n) * (360.0 / n), np.full(n, radius_m))
    return [{"lat": float(a), "lon": float(b), "az_from_center": i * (360.0 / n)} for i, (a, b) in enumerate(zip(la, lo))]


def evaluate_place(center: dict, targets, elev: Elev, z14: c.Dem, *, radius_m=25.0, n_ring=8):
    """展望地を「場所」として扱う: 代表点 + 半径 radius_m の円の上の n_ring 点。どれか 1 点で「見える」なら見える。
    代表点は全部の山を計算し、周りの点は代表点で「見える」にならなかった山だけを計算する(結果は同じで速い)。"""
    v0 = dict(center)
    v0["ele_m"] = z14.point(center["lat"], center["lon"])
    r0 = evaluate_point(v0, targets, elev)
    final = list(r0["class"])
    how = ["代表点で見える" if k == "見える" else None for k in r0["class"]]
    ring = []
    rest = [i for i, k in enumerate(r0["class"]) if k != "見える"]
    for pt in ring_points(center, radius_m, n_ring):
        pt = dict(pt)
        pt["ele_m"] = z14.point(pt["lat"], pt["lon"])
        sub = [targets[i] for i in rest]
        if not sub:
            ring.append({"az_from_center": pt["az_from_center"], "ele_m": pt["ele_m"], "n_visible_extra": 0})
            continue
        rr = evaluate_point(pt, sub, elev, with_saddle=True)
        extra = 0
        for j, i in enumerate(rest):
            k = rr["class"][j]
            if k == "見える" and final[i] != "見える":
                final[i] = "見える"
                how[i] = "動けば見える"
                extra += 1
            elif k == "きわどい" and final[i] == "隠れる":
                final[i] = "きわどい"
                how[i] = "動けばきわどい"
        ring.append({"az_from_center": pt["az_from_center"], "ele_m": pt["ele_m"], "n_visible_extra": extra})
    for i, k in enumerate(final):
        if how[i] is None:
            how[i] = {"隠れる": "どの点でも隠れる", "きわどい": "代表点できわどい",
                      "判定できない": "判定できない"}.get(k, k)
    return {"center": r0, "class": final, "how": how, "ring": ring, "viewer_ele_m": v0["ele_m"]}
