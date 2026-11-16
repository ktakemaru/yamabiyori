"""展望図の実証 段階2: 標高タイルを前もって取る(雷岩 → 指定の山 → 残りの 76 座の順)。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_fetch_tiles.py [--data-dir C:/temp/daibosatsu]
        [--first m012,m046,m002,m057,m058] [--far-km 200] [--near-km 3] [--dry-run]

取り方は stage2_common.Dem(DemTileStore 経由。1 枚ごとに 1 秒以上あける。ズームごとに 1500 枚まで。
429・403・同じ失敗 5 回で、そのズームはやめる)。山ごとに z11(far-km 以内)→ z14(near-km 以内)の順に取り、
1 座ずつそろえる。進み具合は cache/panorama/stage2_fetch_log.json に書く。
"""
from __future__ import annotations

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c  # noqa: E402
import stage15_common as c15  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

LOG = os.path.join(c.ROOT, "cache", "panorama", "stage2_fetch_log.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c15.DEFAULT_DATA_DIR)
    ap.add_argument("--first", default="m012,m046,m002,m057,m058")
    ap.add_argument("--far-km", type=float, default=200.0)
    ap.add_argument("--near-km", type=float, default=3.0)
    ap.add_argument("--only-first", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    led = c.TileLedger()
    z11 = c.Dem(led, 11, allow_fetch=not args.dry_run)
    z14 = c.Dem(led, 14, allow_fetch=not args.dry_run)
    vps = c15.load_viewpoints(args.data_dir)
    order = [("raiiwa", vps["raiiwa"]["lat"], vps["raiiwa"]["lon"])]
    by_id = {m["id"]: m for m in MOUNTAINS}
    first = [i for i in args.first.split(",") if i in by_id]
    rest = [] if args.only_first else [m["id"] for m in MOUNTAINS if m["id"] not in first]
    order += [(i, by_id[i]["lat"], by_id[i]["lon"]) for i in first + rest]
    log = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "far_km": args.far_km, "near_km": args.near_km, "places": []}
    t0 = time.time()
    for key, lat, lon in order:
        if c.free_gb() < c.MIN_FREE_GB:
            log["stopped"] = "ディスクの空き不足"
            break
        t1 = time.time()
        e11 = z11.ensure(c.disc_tiles(z11, lat, lon, args.far_km * 1000, n_az=360, n_r=80))
        e14 = z14.ensure(c.disc_tiles(z14, lat, lon, args.near_km * 1000 + 100, n_az=72, n_r=10))
        row = {"place": key, "z11": e11, "z14": e14, "sec": round(time.time() - t1, 1),
               "ledger": led.report()}
        log["places"].append(row)
        print(f"{key}: z11 {e11} z14 {e14} {row['sec']}s 累計 {led.report()}", flush=True)
        c.dump(log, LOG)
        if led.stopped.get(11) and led.stopped.get(14):
            break
    log["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    log["total_sec"] = round(time.time() - t0, 1)
    log["ledger"] = led.report()
    log["failed"] = {"z11": z11.failed, "z14": z14.failed}
    c.dump(log, LOG)
    print("done", led.report(), log["failed"])


if __name__ == "__main__":
    main()
