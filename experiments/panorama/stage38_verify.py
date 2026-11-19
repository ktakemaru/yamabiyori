"""展望図の実証 段階3.8 11 章: 検証日の答え合わせ(通信しない。保存済みの予報だけ)。

1. 第1部の直しのあとで、段階3.7 と同じやり方で数え直す(これまでの 6 枚・古い 8 枚)。第1部は描き方だけの直しなので、
   数は段階3.7 と同じになるはず(違えば、計算を変えてしまった合図)。
2. 9 章の「視線に沿った途中の雲」(視点ごとの格子 = 方位 10° × 20/50/100km と視点から、方位と距離で補間)を
   途中の雲に使ったときの数(別の数として並べる。合わせるための変更はしない)。
3. 八方尾根・入笠山・棒ノ折山(と雷岩)の図を作り直す(out/panorama/weather5/verify/)。

使い方: ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage38_verify.py
個人の記録は C:/temp からだけ読む(段階3.5〜3.7 と同じ)。
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c2  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_run as r  # noqa: E402
import stage36_report as rp6  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage37_old as o7  # noqa: E402
import stage37_report as rp7  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage38_grid as g8  # noqa: E402
import stage38_run as r8  # noqa: E402

VER_OUT = os.path.join(r8.OUT, "verify")
STAGE37 = {"six": {"mountains": {"30": 18, "50": 19, "70": 19, "of": 26}, "checks": {"30": 14, "50": 12, "70": 13, "of": 19}},
           "old": {"mountains": {"30": 14, "50": 10, "70": 10, "of": 16}, "checks": {"30": 19, "50": 17, "70": 17, "of": 24}}}


def figure_wrap(*a, **k):
    fg = r8.figure38(*a, **k)
    fg.setdefault("labels_out_of_frame", [])
    return fg


def scene_los(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct=r8.cl.START_PCT):
    """compute_scene38 に、視線に沿った途中の雲(視点ごとの格子から補間)を足し、途中の雲をそれに置き換えたもの。"""
    sc = r8.compute_scene38(viewer_lat, viewer_lon, viewer_m, day, hour, grid_center, mountains, start_pct)
    vfc = r.get_fc(viewer_lat, viewer_lon, day, [hour])
    g8.add_los(sc, grid_center[0], grid_center[1], lambda az: g8.polar_sampler(sc["grid_fc"], vfc, az))
    for row in sc["rows"]:
        row["path_old"] = row["path"]
        row["path"] = row["path_los"]
    return sc


class Patch:
    def __init__(self, scene_fn, figure_fn=figure_wrap, ver_out=VER_OUT, old_out=None, old_figs=(5, 8)):
        self.scene_fn, self.figure_fn, self.ver_out = scene_fn, figure_fn, ver_out
        self.old_out = old_out or os.path.join(ver_out, "old")
        self.old_figs = old_figs

    def __enter__(self):
        self.saved = (r7.compute_scene37, rp7.figure37, rp7.VER_OUT, o7.OUT_OLD, o7.FIGURE_PHOTOS, r.get_fc)
        r7.compute_scene37 = self.scene_fn
        rp7.figure37 = self.figure_fn
        rp7.VER_OUT = self.ver_out
        o7.OUT_OLD = self.old_out
        o7.FIGURE_PHOTOS = self.old_figs
        return self

    def __exit__(self, *exc):
        (r7.compute_scene37, rp7.figure37, rp7.VER_OUT, o7.OUT_OLD, o7.FIGURE_PHOTOS, r.get_fc) = self.saved


def counts_of(c):
    return {T: {"mountains": f"{c[T]['mountains_ok']}/{c[T]['mountains_counted']}", "checks": f"{c[T]['checks_ok']}/{c[T]['checks']}"}
            for T in ("30", "50", "70")}


def run():
    os.makedirs(VER_OUT, exist_ok=True)
    g8_no_fetch()
    m = f.load_map()
    res = {}
    # 1. 第1部の直しのあと(図も作る)
    with Patch(r8.compute_scene38):
        v = rp7.verify37(m, r8.DEFAULT_HOURS)
        res["six"] = counts_of(v["counts"])
        res["figures"] = {k: {"file": x["file"], "size": x["size"], "height": x.get("height")} for k, x in v["figures"].items()}
        res["facts_check"] = v["facts_check"]
        r6.use_archive(False)
        o = o7.report()
        res["old"] = counts_of(o["counts"])
        res["old_figures"] = {k: (x if isinstance(x, str) else {"file": x["file"], "size": x["size"]}) for k, x in o["figures"].items()}
    # 2. 視線に沿った途中の雲を使ったとき(図は作らない)
    with Patch(scene_los, figure_fn=lambda *a, **k: {"file": "", "size": 0, "overlaps": 0, "unplaced": [], "labels_out_of_frame": [],
                                                    "n_names": 0, "states": [], "default": "", "notes": {}, "stats": {}},
               ver_out=os.path.join(VER_OUT, "_los"), old_figs=()):
        rc = rp7.recount36(m)
        res["six_los"] = counts_of(rc["counts"])
        r6.use_archive(False)
        o = o7.report()
        res["old_los"] = counts_of(o["counts"])
        p8 = o["photos"].get("8") or {}
        res["photo8_los"] = [{"name": x["name"], "state": x["state"], "summit": x["summit_cloud"], "path_los": x["path"],
                              "match": {T: x["match"][T][0] for T in ("30", "50", "70")}}
                             for x in p8.get("mountains", []) if x["state"] == "雲で見えない"]
    res["stage37"] = STAGE37
    c2.dump(res, os.path.join(VER_OUT, "verify38.json"))
    print(json.dumps(res, ensure_ascii=False, indent=1)[:4000])
    return res


def g8_no_fetch():
    import mountain_weather_core as core

    def no(*a, **k):
        raise RuntimeError("11 章では通信しない")
    core.get_with_retry = no


if __name__ == "__main__":
    run()
