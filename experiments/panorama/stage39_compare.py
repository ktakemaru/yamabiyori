"""段階3.9 第2部の確かめ: 前(段階3.8 の雲)と後(段階3.9 の雲)を同じ保存済みの予報で描き、数を並べる。通信しない。"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_view as sv  # noqa: E402
import stage35_run as r  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage38_run as r8  # noqa: E402
import stage39_clouds as c9  # noqa: E402


def scenes_for(key, day):
    import stage37_report as rp7
    r6.use_archive(False)
    r8._no_fetch()
    states = rp7.make_states(day, r8.DEFAULT_HOURS)
    default = r7.state_of(f"{day}T{r8.DEFAULT_HOUR:02d}:00")
    parts = r6.load_parts36(key)
    obs = parts["viewer"]["ele_m"] + sv.EYE_M
    ll = (parts["v"]["lat"], parts["v"]["lon"])
    scenes = r8.scene_set38(ll[0], ll[1], day, states, obs, ll, r.figure_mountains(parts))
    ok = {st: sc for st, sc in scenes.items() if sc is not None and sc["viewer"]["summary"] is not None}
    return parts, ok, states, default


def identical_when_off(key, day):
    parts, ok, states, default = scenes_for(key, day)
    a = r8.render38(parts, ok, states, default, "題", note_extra="x", seed_key=key)[0]
    b = c9.render39(parts, ok, states, default, "題", note_extra="x", seed_key=key,
                    opts={"clumps": False, "bands": False})[0]
    return a == b, len(a), len(b)


def stats_both(key, day):
    parts, ok, states, default = scenes_for(key, day)
    out = {}
    for nm, opts in (("before", {"clumps": False, "bands": False}), ("after", {"clumps": True, "bands": True}),
                     ("clumps_only", {"clumps": True, "bands": False})):
        st = c9.render39(parts, ok, states, default, "題", seed_key=key, opts=opts)[2]
        out[nm] = {s: {k: v for k, v in d.items() if k in ("clumps", "thin_clumps", "clump_objects", "same_shape_runs",
                                                           "clumps_merged_groups", "clumps_in_merged", "band_merge_cols",
                                                           "band_cap_cols", "sea_bands")}
                   for s, d in st.items() if isinstance(d, dict) and "clumps" in d}
    return out


if __name__ == "__main__":
    day = sys.argv[1]
    keys = sys.argv[2].split(",")
    mode = sys.argv[3] if len(sys.argv) > 3 else "stats"
    for k in keys:
        if mode == "same":
            print(k, identical_when_off(k, day), flush=True)
        else:
            print(k, json.dumps(stats_both(k, day), ensure_ascii=False), flush=True)
