"""展望図の実証 段階1.5 の共通部品: 視点・材料・標高タイル(上限つき)・書き出し先。

撮影地点の座標・時刻・写真のファイル名はこのファイルに書かない(実行時に --data-dir の labels JSON から読む)。
写真の呼び名(写真A〜E)は、labels JSON の並び順から実行時に付ける(段階1の報告書と同じ呼び方)。
"""
from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np  # noqa: E402

import geometry as g  # noqa: E402
import mountain_terrain as mt  # noqa: E402
import stage1_daibosatsu as s1  # noqa: E402

OUT_DIR = os.path.join(ROOT, "out", "panorama", "daibosatsu", "stage15")
STAGE1_OUT = os.path.join(ROOT, "out", "panorama", "daibosatsu")
LEDGER = os.path.join(ROOT, "cache", "panorama", "stage15_tile_ledger.json")
DEFAULT_DATA_DIR = "C:/temp/daibosatsu"
TILE_LIMIT = 200
NEAR_MAX_M = 3000.0
FAR_MAX_M = 200000.0


# ---------------------------------------------------------------------------
# 視点
# ---------------------------------------------------------------------------
def load_labels(data_dir):
    with open(os.path.join(data_dir, "peakfinder_labels.json"), encoding="utf-8") as fh:
        return json.load(fh)


def load_viewpoints(data_dir) -> dict:
    """{"raiiwa": {...}, "A": {...}, ...}。写真の呼び名は labels JSON の並び順(primary の順に A〜D、next_stage が E)。"""
    lab = load_labels(data_dir)
    gps = s1.load_gps_track(os.path.join(data_dir, lab["gpx"]["use"]))
    from datetime import datetime

    def gps_ele(time_jst):
        t = datetime.fromisoformat(time_jst)
        best = min(gps, key=lambda q: abs((q[0] - t).total_seconds()))
        return best[3]
    out = {}
    prim = [p for p in lab["photos"] if p["role"] == "primary"]
    nxt = [p for p in lab["photos"] if p["role"] == "next_stage"]
    letters = [chr(ord("A") + i) for i in range(len(prim))] + [chr(ord("A") + len(prim) + i) for i in range(len(nxt))]
    for letter, p in zip(letters, prim + nxt):
        out[letter] = {"name": f"写真{letter}", "lat": p["viewpoint"]["lat"], "lon": p["viewpoint"]["lon"],
                       "ele_photo": float(p["viewpoint"]["ele_m"]), "ele_gps": gps_ele(p["time_jst"]),
                       "note": p["viewpoint"].get("note", ""), "photo": p,
                       "stage1_key": p["file"].rsplit(".", 1)[0]}
    rp = next(p for p in lab["gpx"]["named_points"] if p["name"] == "雷岩")
    rphoto = next((v for v in out.values() if v["photo"]["role"] == "primary"
                   and g.vincenty_inverse(v["lat"], v["lon"], rp["lat"], rp["lon"])[0] < 30), None)
    out["raiiwa"] = {"name": "雷岩", "lat": rp["lat"], "lon": rp["lon"],
                     "ele_photo": rphoto["ele_photo"] if rphoto else float(rp["ele_gps_m"]),
                     "ele_gps": float(rp["ele_gps_m"]), "note": "雷岩(GPX の地点名)", "photo": None,
                     "stage1_key": "raiiwa"}
    return out


def vp(v: dict, which: str = "photo") -> dict:
    return {"lat": v["lat"], "lon": v["lon"], "ele_m": v[f"ele_{which}"]}


def describe_offset(v: dict, base: dict) -> str:
    """撮影地点を「雷岩の西 約110m」のように言う(細かい座標を出さない)。"""
    d, az = g.vincenty_inverse(base["lat"], base["lon"], v["lat"], v["lon"])
    if d < 30:
        return "雷岩"
    names = ["北", "北東", "東", "南東", "南", "南西", "西", "北西"]
    dist = f"{int(round(d / 5.0) * 5)}m" if d < 1000 else f"{round(d / 1000, 1)}km"   # 段階1の呼び方(約35m など)に合わせて 5m 単位
    return f"雷岩の{names[int(((az + 22.5) % 360) // 45)]} 約{dist}"


# ---------------------------------------------------------------------------
# 標高タイル(段階1.5 で新しく取る枚数の合計に上限)
# ---------------------------------------------------------------------------
class TileBudget:
    """各ズームのタイルの枚数 − 作業前の枚数(ledger)の合計を、上限以下に保つ。"""

    def __init__(self, limit: int = TILE_LIMIT, ledger: str = LEDGER):
        self.limit = limit
        if not os.path.exists(ledger):
            raise SystemExit(
                f"タイルの台帳 {ledger} がありません。段階1.5 を始める前の枚数を書いて置いてください。例: "
                '  {"baseline_files": {"11": <terrain_cache/dem_z11 の .npy の数>, "14": <dem_z14 の数>}}')
        with open(ledger, encoding="utf-8") as fh:
            self.baseline = {int(k): v for k, v in json.load(fh)["baseline_files"].items()}
        self.stores = {}
        self.stopped_reason = None

    def files(self, zoom: int) -> int:
        d = os.path.join(mt.TERRAIN_CACHE_DIR, f"dem_z{zoom}")
        if not os.path.isdir(d):
            return 0
        return sum(1 for n in os.listdir(d) if n.startswith(f"{zoom}_") and n.endswith(".npy"))

    def used(self) -> int:
        return sum(max(0, self.files(z) - b) for z, b in self.baseline.items())

    def report(self) -> dict:
        return {"limit": self.limit, "used_total": self.used(),
                "by_zoom": {z: self.files(z) - b for z, b in self.baseline.items()},
                "stopped": self.stopped_reason}


class CappedDem(s1.BudgetedDem):
    """段階1の BudgetedDem と同じ取り方(DemTileStore 経由・小休止と User-Agent はそのまま)で、ズームを選べ、
    上限は TileBudget の合計で数える。"""

    def __init__(self, budget: TileBudget, zoom: int, allow_fetch: bool = True):
        self.session = s1.StatusSession()
        self.store = mt.DemTileStore(session=self.session, zoom=zoom)
        self.allow_fetch = allow_fetch
        self.stopped_reason = None
        self.refused = 0
        self.fail_streak = {}
        self.budget = budget
        budget.stores[zoom] = self

    def _tile(self, x: int, y: int):
        if (x, y) in self.store._mem or self.store._disk_path(x, y).exists():
            return self.store.get_tile(x, y)
        if not self.allow_fetch or self.stopped_reason or self.budget.stopped_reason:
            self.refused += 1
            return None
        if self.budget.used() >= self.budget.limit:
            self.budget.stopped_reason = f"上限 {self.budget.limit} 枚に達した"
            self.refused += 1
            return None
        before = len(self.session.statuses)
        t = self.store.get_tile(x, y)
        st = self.session.statuses[before:] or ["?"]
        last = st[-1]
        if t is None:
            self.fail_streak[last] = self.fail_streak.get(last, 0) + 1
            if last == 429:
                self.stopped_reason = "HTTP 429"
            elif self.fail_streak[last] >= 5:
                self.stopped_reason = f"同じ種類の失敗が5回 ({last})"
        else:
            self.fail_streak = {}
        return t

    def cell_stats(self, lat: float, lon: float, radius_cells: int = 2):
        """その地点のセルの値と、周り ±radius_cells セルの最小・最大(タイルの境目はまたがない)。"""
        xf, yf = mt.deg2tile_frac(lat, lon, self.store.zoom)
        x, y = int(math.floor(xf)), int(math.floor(yf))
        t = self._tile(x, y)
        if t is None:
            return None
        px, py = min(int((xf - x) * 256), 255), min(int((yf - y) * 256), 255)
        sub = t[max(0, py - radius_cells):py + radius_cells + 1, max(0, px - radius_cells):px + radius_cells + 1]
        return {"cell": float(t[py, px]), "min": float(np.nanmin(sub)), "max": float(np.nanmax(sub)),
                "radius_cells": radius_cells}

    def max_near(self, lat: float, lon: float, radius_m: float):
        """半径 radius_m 以内でいちばん高いセルの (標高, 緯度, 経度)。タイルの境目をまたいで探す。"""
        z = self.store.zoom
        xf, yf = mt.deg2tile_frac(lat, lon, z)
        n = 2 ** z
        # セルの大きさ(m)
        cell_m = 40075016.686 * math.cos(math.radians(lat)) / n / 256
        r_cells = int(math.ceil(radius_m / cell_m)) + 1
        gx, gy = int(math.floor(xf * 256)), int(math.floor(yf * 256))
        best = None
        for cy in range(gy - r_cells, gy + r_cells + 1):
            for cx in range(gx - r_cells, gx + r_cells + 1):
                tx, ty = cx // 256, cy // 256
                t = self._tile(tx, ty)
                if t is None:
                    continue
                h = t[cy % 256, cx % 256]
                if np.isnan(h):
                    continue
                clon = (cx + 0.5) / 256 / n * 360.0 - 180.0
                clat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (cy + 0.5) / 256 / n))))
                d, _ = g.vincenty_inverse(lat, lon, clat, clon)
                if d > radius_m:
                    continue
                if best is None or h > best[0]:
                    best = (float(h), clat, clon, d)
        return best


def tiles_in_disc(lat: float, lon: float, radius_m: float, zoom: int) -> set:
    out = set()
    for az in range(0, 360, 5):
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            la, lo = mt.vincenty_direct(lat, lon, float(az), radius_m * frac + 1e-3)
            xf, yf = mt.deg2tile_frac(la, lo, zoom)
            out.add((int(xf), int(yf)))
    return out


# ---------------------------------------------------------------------------
# 材料
# ---------------------------------------------------------------------------
def load_materials():
    materials, pairs, gsi_file, n_gsi = s1.load_materials()
    return materials, {"gsi_file": gsi_file, "n_gsi": n_gsi, "pairs": pairs}


def find_material(materials, name: str, ele=None, base=None, tol_m: float = 10.0):
    """材料から、名前(正規化した表記)と標高で探す。複数なら base に近い順。返り値 (山 or None, 候補のリスト)。"""
    q = s1.norm(name)
    hits = [m for m in materials if q in m["variants"] or s1.norm(m["name"]) == q]
    if ele is not None:
        hits = [m for m in hits if abs(m["ele_m"] - ele) <= tol_m]
    if base is not None:
        hits.sort(key=lambda m: g.vincenty_inverse(base["lat"], base["lon"], m["lat"], m["lon"])[0])
    hits = list({m["id"]: m for m in hits}.values())
    return (hits[0] if hits else None), hits


def candidates_within(materials, base, max_m=FAR_MAX_M, min_m=500.0):
    out = []
    for m in materials:
        d, az = g.vincenty_inverse(base["lat"], base["lon"], m["lat"], m["lon"])
        if min_m <= d <= max_m:
            out.append(m)
    return out


def rnd(v, n=3):
    return None if v is None else round(float(v), n)


def dump(obj, name):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, default=str)
    return path


# ---------------------------------------------------------------------------
# 計算の条件(第1部で比べたもの。第2部・第3部は PRIMARY を使う)
# ---------------------------------------------------------------------------
def make_configs(z11, z14) -> dict:
    import visibility as vis
    return {   # (遠くの標高, 近くの標高, 刻み, 視点の近くを取らない m)
        "z11_stage1steps_skip100": dict(elev_fn=z11, near_fn=None, steps=vis.STAGE1_STEPS, near_skip_m=100.0),
        "z11_uniform100_skip100": dict(elev_fn=z11, near_fn=None, steps=vis.UNIFORM_100_STEPS, near_skip_m=100.0),
        "z14near_fine_skip100": dict(elev_fn=z11, near_fn=z14, near_max_m=NEAR_MAX_M,
                                     steps=vis.FINE_NEAR_STEPS, near_skip_m=100.0),
        "z14near_fine_skip30": dict(elev_fn=z11, near_fn=z14, near_max_m=NEAR_MAX_M,
                                    steps=vis.FINE_NEAR_STEPS, near_skip_m=30.0),
        "z14near_u100_skip30": dict(elev_fn=z11, near_fn=z14, near_max_m=NEAR_MAX_M,
                                    steps=((NEAR_MAX_M, 10.0), (float("inf"), 100.0)), near_skip_m=30.0),
    }
