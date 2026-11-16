"""展望図の実証 段階2 の共通部品: 標高タイル(ズームごとの上限・1 枚ごとに 1 秒以上)・地名検索の上限・
まとめて計算する標高の引き方(numpy)・ディスクの空き。

既存のコード(mountain_terrain.DemTileStore・gsi_search.GsiSearch)は変えずに使う。
- 標高タイルは DemTileStore で取る(取り方・保存先 terrain_cache/・User-Agent はそのまま)。
  段階2 では、新しく 1 枚取るたびに、DemTileStore の小休止(0.1 秒)に加えて STAGE2_EXTRA_DELAY_SEC 待つ。
- 上限は、ズームごとに「今の枚数 − 段階2 を始める前の枚数(台帳)」で数える。
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np  # noqa: E402

import mountain_terrain as mt  # noqa: E402
import stage1_daibosatsu as s1  # noqa: E402

LEDGER = os.path.join(ROOT, "cache", "panorama", "stage2_tile_ledger.json")
TILE_LIMITS = {11: 1500, 14: 1500}
STAGE2_EXTRA_DELAY_SEC = 1.0
SEARCH_LIMIT_STAGE2 = 60
MIN_FREE_GB = 10.0
OUT_ROOT = os.path.join(ROOT, "out", "panorama")


def free_gb(path: str = ROOT) -> float:
    return shutil.disk_usage(path).free / 1e9


class TileLedger:
    def __init__(self, path: str = LEDGER, limits: dict = None):
        self.path = path
        self.limits = dict(limits or TILE_LIMITS)
        if not os.path.exists(path):
            raise SystemExit(f"タイルの台帳 {path} がありません(段階2 を始める前の枚数を書いておく)。")
        with open(path, encoding="utf-8") as fh:
            self.baseline = {int(k): v for k, v in json.load(fh)["baseline_files"].items()}
        self.stopped = {}

    @staticmethod
    def files(zoom: int) -> int:
        d = os.path.join(mt.TERRAIN_CACHE_DIR, f"dem_z{zoom}")
        if not os.path.isdir(d):
            return 0
        return sum(1 for n in os.listdir(d) if n.startswith(f"{zoom}_") and n.endswith(".npy"))

    def used(self, zoom: int) -> int:
        return max(0, self.files(zoom) - self.baseline.get(zoom, 0))

    def report(self) -> dict:
        return {z: {"new": self.used(z), "limit": self.limits[z], "stopped": self.stopped.get(z)} for z in self.limits}


class Dem:
    """1 つのズームの標高。tiles を先に ensure() で手元にそろえ、sample() でまとめて引く。"""

    def __init__(self, ledger: TileLedger, zoom: int, allow_fetch: bool = True):
        self.ledger = ledger
        self.zoom = zoom
        self.session = s1.StatusSession()
        self.store = mt.DemTileStore(session=self.session, zoom=zoom)
        self.allow_fetch = allow_fetch
        self.fail_streak = {}
        self.fetched = 0
        self.failed = 0
        self.refused = set()

    @property
    def stopped(self):
        return self.ledger.stopped.get(self.zoom)

    def have(self, x: int, y: int) -> bool:
        return (x, y) in self.store._mem or self.store._disk_path(x, y).exists()

    def tile(self, x: int, y: int):
        if self.have(x, y):
            return self.store.get_tile(x, y)
        if not self.allow_fetch or self.stopped:
            self.refused.add((x, y))
            return None
        if self.ledger.used(self.zoom) >= self.ledger.limits[self.zoom]:
            self.ledger.stopped[self.zoom] = f"上限 {self.ledger.limits[self.zoom]} 枚に達した"
            self.refused.add((x, y))
            return None
        if free_gb() < MIN_FREE_GB:
            self.ledger.stopped[self.zoom] = f"ディスクの空きが {MIN_FREE_GB:g}GB を切った"
            self.refused.add((x, y))
            return None
        before = len(self.session.statuses)
        t = self.store.get_tile(x, y)
        time.sleep(STAGE2_EXTRA_DELAY_SEC)
        st = self.session.statuses[before:] or ["?"]
        last = st[-1]
        if t is None:
            self.failed += 1
            self.fail_streak[last] = self.fail_streak.get(last, 0) + 1
            if last in (429, 403):
                self.ledger.stopped[self.zoom] = f"HTTP {last}"
            elif self.fail_streak[last] >= 5:
                self.ledger.stopped[self.zoom] = f"同じ種類の失敗が5回 ({last})"
        else:
            self.fetched += 1
            self.fail_streak = {}
        return t

    def ensure(self, tiles) -> dict:
        tiles = sorted(set(tiles))
        miss = [t for t in tiles if not self.have(*t)]
        for t in miss:
            self.tile(*t)
        have = sum(1 for t in tiles if self.have(*t))
        return {"needed": len(tiles), "missing_before": len(miss), "have": have}

    def tile_ids(self, lats, lons):
        lats = np.asarray(lats, dtype=float)
        lons = np.asarray(lons, dtype=float)
        n = 2.0 ** self.zoom
        xf = (lons + 180.0) / 360.0 * n
        lr = np.radians(lats)
        yf = (1.0 - np.log(np.tan(lr) + 1.0 / np.cos(lr)) / math.pi) / 2.0 * n
        return xf, yf

    def tiles_for(self, lats, lons) -> set:
        xf, yf = self.tile_ids(lats, lons)
        return set(zip(np.floor(xf).astype(int).ravel().tolist(), np.floor(yf).astype(int).ravel().tolist()))

    def sample(self, lats, lons, fetch: bool = False):
        """まとめて引く。海・無効値は 0m(既存と同じ)。タイルが無いところは nan。"""
        xf, yf = self.tile_ids(lats, lons)
        shape = xf.shape
        xf, yf = xf.ravel(), yf.ravel()
        tx, ty = np.floor(xf).astype(np.int64), np.floor(yf).astype(np.int64)
        px = np.minimum(((xf - tx) * 256).astype(np.int64), 255)
        py = np.minimum(((yf - ty) * 256).astype(np.int64), 255)
        out = np.full(xf.shape, np.nan)
        key = tx * 1_000_000 + ty
        order = np.argsort(key, kind="stable")
        ks = key[order]
        cuts = np.flatnonzero(np.diff(ks)) + 1
        starts = np.concatenate([[0], cuts])
        ends = np.concatenate([cuts, [len(ks)]])
        for s, e in zip(starts, ends):
            if s == e:
                continue
            k = int(ks[s])
            x, y = k // 1_000_000, k % 1_000_000
            t = self.tile(x, y) if fetch else (self.store.get_tile(x, y) if self.have(x, y) else None)
            if t is None:
                continue
            sel = order[s:e]
            v = t[py[sel], px[sel]]
            out[sel] = np.where(np.isnan(v), 0.0, v)
        return out.reshape(shape)

    def point(self, lat: float, lon: float):
        v = self.sample(np.array([lat]), np.array([lon]), fetch=True)[0]
        return None if np.isnan(v) else float(v)


def disc_tiles(dem: Dem, lat: float, lon: float, radius_m: float, *, n_az: int = 180, n_r: int = 60) -> set:
    """半径 radius_m の円の中にかかるタイル(方位 n_az × 距離 n_r の標本で拾う)。"""
    az = np.linspace(0, 360, n_az, endpoint=False)
    rr = np.linspace(0, radius_m, n_r + 1)[1:]
    A, R = np.meshgrid(az, rr)
    la, lo = dest_points(lat, lon, A.ravel(), R.ravel())
    s = dem.tiles_for(la, lo)
    s |= dem.tiles_for(np.array([lat]), np.array([lon]))
    return s


# ---------------------------------------------------------------------------
# まとめて計算する位置(球面。端の点は Vincenty で決めた山頂に合わせる)
# ---------------------------------------------------------------------------
R_EARTH = 6371008.8


def _xyz(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def _latlon(v):
    x, y, z = v[..., 0], v[..., 1], v[..., 2]
    return np.degrees(np.arctan2(z, np.hypot(x, y))), np.degrees(np.arctan2(y, x))


def slerp_points(lat0, lon0, lat1, lon1, frac):
    """2 点を結ぶ大円の上の、割合 frac(配列)の位置。frac=1 で (lat1, lon1) にちょうど一致する。"""
    a, b = _xyz(lat0, lon0), _xyz(lat1, lon1)
    om = math.acos(max(-1.0, min(1.0, float(np.dot(a, b)))))
    frac = np.asarray(frac, dtype=float)
    if om < 1e-12:
        v = np.broadcast_to(a, frac.shape + (3,))
    else:
        s = math.sin(om)
        v = (np.sin((1 - frac) * om) / s)[..., None] * a + (np.sin(frac * om) / s)[..., None] * b
    return _latlon(v)


def dest_points(lat, lon, az_deg, dist_m):
    """球面の順問題(配列)。方位ごとの輪郭用。"""
    az = np.radians(np.asarray(az_deg, dtype=float))
    dr = np.asarray(dist_m, dtype=float) / R_EARTH
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = np.arcsin(math.sin(la1) * np.cos(dr) + math.cos(la1) * np.sin(dr) * np.cos(az))
    lo2 = lo1 + np.arctan2(np.sin(az) * np.sin(dr) * math.cos(la1), np.cos(dr) - math.sin(la1) * np.sin(la2))
    return np.degrees(la2), (np.degrees(lo2) + 540.0) % 360.0 - 180.0


def angle_deg(obs_m, h, d, k: float = mt.REFRACTION_K):
    """mountain_terrain.apparent_elevation_angle_deg を配列で。"""
    drop = (1 - k) * d * d / (2 * mt.EARTH_RADIUS_M)
    return np.degrees(np.arctan2(h - obs_m - drop, d))


def dump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, default=_default)
    return path


def _default(o):
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, set):
        return sorted(o)
    return str(o)


def search_client():
    """段階2 の地名検索: 段階1.5 の台帳(_ledger.json)の件数に、段階2 の上限 60 回を足した合計まで。"""
    import gsi_search as gs
    led = os.path.join(gs.SEARCH_DIR, "_ledger.json")
    base = 0
    if os.path.exists(led):
        with open(led, encoding="utf-8") as fh:
            base = len(json.load(fh))
    base_path = os.path.join(ROOT, "cache", "panorama", "stage2_search_baseline.json")
    if os.path.exists(base_path):
        with open(base_path, encoding="utf-8") as fh:
            base = json.load(fh)["baseline_calls"]
    else:
        dump({"baseline_calls": base, "note": "段階2 を始める前の地名検索の回数(台帳の件数)"}, base_path)
    cl = gs.GsiSearch(max_calls=base + SEARCH_LIMIT_STAGE2)
    cl.stage2_baseline = base
    return cl
