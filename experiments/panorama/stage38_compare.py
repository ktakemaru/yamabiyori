"""展望図の実証 段階3.8 8 章(共通の格子が、これまでの取り方と合うか)と 9 章(視線に沿った途中の雲)。

- 8 章: 雷岩と木曽駒ヶ岳で、同じ実行の中で取った「視点ごとの 108 点と視点」(これまでの取り方)と、共通の格子からの補間を
  4 時刻で比べる。比べるのは、方位 × 距離の各点の高さ(気圧面)ごとの雲量・空の 4 段・雲海の上面の高さ・山ごとの途中の雲。
  図も 2 通り作る。山の点は両方とも同じ(山ごとに取った点)。視点の点は、比べのときは両方の取り方のまま
  (これまで = 取った点、格子 = 補間)。**合わせるための変更はしない。**
- 9 章: 6 つの視点(共通の格子)で、山ごとの「途中の雲」を、これまでのやり方(いちばん近い方位の 20/50/100km の点)と、
  視線に沿って 10km ごと(地球の丸みを入れた高さ)で比べる。図の描き方は変えない。
"""
from __future__ import annotations

import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c2  # noqa: E402
import stage35_report as rp5  # noqa: E402
import stage35_run as r  # noqa: E402
import stage37_report as rp7  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage38_grid as g8  # noqa: E402
import stage38_run as r8  # noqa: E402
import stage3_weather as w  # noqa: E402

OUT = os.path.join(r8.OUT, "compare")
BIG_DIFF = 20.0          # 8 章(仮): 雲量で 20 ポイントを超える点


def _levels_by_hpa(fc, i):
    return {h: (a, c) for a, c, h, _ in sk_levels(fc, i)}


def sk_levels(fc, i):
    import stage35_sky as sk
    return sk.levels_at(fc, i) if fc is not None and i is not None else []


def _above(fc, alt):
    g = None if fc is None else fc.get("_grid_elevation_m")
    return g is None or alt >= float(g)


def point_diffs(sc_old, sc_grid, flips=None):
    """方位 × 距離の点ごとの、気圧面ごとの雲量の差。図と同じく、その点のモデルの地面より下の面は比べない
    (両方で地面より上の面だけ)。片方だけ地面より上の面は flips(list)に数える。返り値: (差の一覧, 大きい差の点の一覧)。"""
    diffs, big = [], []
    for key, (fo, io) in sc_old["grid_fc"].items():
        fg, ig = sc_grid["grid_fc"].get(key, (None, None))
        lo, lg = _levels_by_hpa(fo, io), _levels_by_hpa(fg, ig)
        for h in lo:
            if h not in lg:
                continue
            ao, ag = _above(fo, lo[h][0]), _above(fg, lg[h][0])
            if ao != ag:
                if flips is not None:
                    flips.append((key, h))
                continue
            if not ao:
                continue
            d = lg[h][1] - lo[h][1]
            diffs.append(abs(d))
            if abs(d) > BIG_DIFF:
                big.append({"dist_km": key[0], "az": key[1], "hpa": h, "old": round(lo[h][1]), "grid": round(lg[h][1]),
                            "ground_m": None if fo is None else fo.get("_grid_elevation_m"),
                            "edge": _is_edge(sc_old, key, h)})
    return diffs, big


def _is_edge(sc_old, key, h, jump=30.0):
    """雲の縁: 同じ距離・同じ面で、隣の方位(±10°)の雲量が 30 ポイント以上違う。"""
    d, a = key
    fo, io = sc_old["grid_fc"][key]
    c0 = _levels_by_hpa(fo, io).get(h)
    if c0 is None:
        return False
    for da in (-10.0, 10.0):
        f2, i2 = sc_old["grid_fc"].get((d, (a + da) % 360.0), (None, None))
        c2_ = _levels_by_hpa(f2, i2).get(h)
        if c2_ is not None and abs(c2_[1] - c0[1]) >= jump:
            return True
    return False


def place_kind(p):
    if p["edge"]:
        return "雲の縁"
    if p["ground_m"] is not None and float(p["ground_m"]) < 5.0:
        return "海の上・海と陸の境"
    if p["ground_m"] is not None and float(p["ground_m"]) >= 1000.0:
        return "山の近く(モデルの地面 1000m 以上)"
    return "そのほか"


def sky_diff(sc_old, sc_grid):
    out = []
    for k in range(4):
        for a, b in zip(sc_old["grid"]["rows"][k], sc_grid["grid"]["rows"][k]):
            if a is not None and b is not None:
                out.append(abs(a - b))
    return out


def sea_diff(sc_old, sc_grid):
    tops, only = [], 0
    for so, sg in zip(sc_old["sea_bands"], sc_grid["sea_bands"]):
        to = {c["j"]: c["top"] for rn in so["runs"] for c in rn["cols"]}
        tg = {c["j"]: c["top"] for rn in sg["runs"] for c in rn["cols"]}
        for j in set(to) | set(tg):
            if j in to and j in tg:
                tops.append(abs(to[j] - tg[j]))
            else:
                only += 1
    return tops, only


def path_diff(sc_old, sc_grid):
    g = {x["key"]: x for x in sc_grid["rows"]}
    out = []
    for x in sc_old["rows"]:
        y = g.get(x["key"])
        if y is None or x["path"]["max"] is None or y["path"]["max"] is None:
            continue
        out.append(abs(x["path"]["max"] - y["path"]["max"]))
    return out


def stat(v):
    return {"n": len(v), "mean": None if not v else round(sum(v) / len(v), 1), "max": None if not v else round(max(v), 1)}


def compare(day, hours=r8.DEFAULT_HOURS):
    os.makedirs(OUT, exist_ok=True)
    grid = g8.Grid(day)
    states = rp7.make_states(day, hours)
    default = r7.state_of(f"{day}T{r8.DEFAULT_HOUR:02d}:00")
    res = {"views": {}, "grid_step": grid.step}
    for key, name in g8.COMPARE_VIEWS:
        parts = g8.load_parts(key)
        sc_old = g8.scenes_for(parts, day, states, None, "old")
        sc_grid = g8.scenes_for(parts, day, states, grid, "grid")
        per = {}
        for st, _, h in states:
            if not h or sc_old.get(st) is None or sc_grid.get(st) is None:
                continue
            flips = []
            d, big = point_diffs(sc_old[st], sc_grid[st], flips)
            tops, only = sea_diff(sc_old[st], sc_grid[st])
            kinds = {}
            for p in big:
                kinds[place_kind(p)] = kinds.get(place_kind(p), 0) + 1
            per[st] = {"levels": stat(d), "big": len(big), "ground_flips": len(flips), "big_kinds": kinds, "big_examples": big[:8],
                       "sky": stat(sky_diff(sc_old[st], sc_grid[st])), "sea_top_m": stat(tops), "sea_cols_only_one": only,
                       "path": stat(path_diff(sc_old[st], sc_grid[st])),
                       "viewer_state": [sc_old[st]["viewer_state"]["text"], sc_grid[st]["viewer_state"]["text"]]}
        figs = {}
        for mode, scs in (("old", sc_old), ("grid", sc_grid)):
            fg = r8.figure38(parts, scs, states, default, os.path.join(OUT, f"{key}_{mode}.html"),
                             f"{name}({'これまでの取り方' if mode == 'old' else '共通の格子'}・明日 {day})",
                             f"<p>8 章の比べ: {'視点ごとの 108 点' if mode == 'old' else '共通の格子から補間'}。答え合わせはしていない。</p>",
                             None, seed_key=key)
            figs[mode] = {"file": fg["file"], "size": fg["size"]}
        res["views"][key] = {"name": name, "per_state": per, "figures": figs}
        print(key, json.dumps({st: {k: v for k, v in x.items() if k in ("levels", "big", "big_kinds", "sky", "sea_top_m", "path")}
                                for st, x in per.items()}, ensure_ascii=False), flush=True)
    res["los"] = los_table(day, grid, states)
    c2.dump(res, os.path.join(OUT, "compare38.json"))
    write_page(res, day)
    return {k: v for k, v in res.items() if k != "los"} | {"los_summary": res["los"]["summary"]}


def los_table(day, grid, states):
    """9 章: 6 視点 × 時刻 × 山。これまで(いちばん近い方位の 20/50/100km)と視線に沿った 10km ごと。"""
    rows, diffs, flips = [], [], 0
    for key, name in g8.SIX_VIEWS:
        parts = g8.load_parts(key)
        scs = g8.scenes_for(parts, day, states, grid, "grid", g8.viewer_point(parts)[:2])
        for st, _, h in states:
            sc = scs.get(st)
            if not h or sc is None:
                continue
            for x in sorted(sc["rows"], key=lambda x: x["az"]):
                a, b = x["path"]["max"], (x.get("path_los") or {}).get("max")
                rows.append({"view": name, "hour": h[-5:], "label": x["label"], "dist_km": round(x["dist_km"], 1),
                             "old": None if a is None else w.r0(a), "los": None if b is None else w.r0(b),
                             "n_los": len((x.get("path_los") or {}).get("used", []))})
                if a is not None and b is not None:
                    diffs.append(b - a)
                    flips += (a >= 50.0) != (b >= 50.0)
    s = {"n": len(diffs), "mean_diff": None if not diffs else round(sum(diffs) / len(diffs), 1),
         "mean_abs": None if not diffs else round(sum(abs(d) for d in diffs) / len(diffs), 1),
         "max_abs": None if not diffs else round(max(abs(d) for d in diffs), 1), "flip_50": flips,
         "los_higher": sum(1 for d in diffs if d > 0.5), "los_lower": sum(1 for d in diffs if d < -0.5)}
    by_view = {}
    for rw in rows:
        if rw["old"] is None or rw["los"] is None:
            continue
        b = by_view.setdefault(rw["view"], [])
        b.append(rw["los"] - rw["old"])
    s["by_view"] = {k: {"n": len(v), "mean_diff": round(sum(v) / len(v), 1), "max_abs": round(max(abs(x) for x in v), 1)}
                    for k, v in by_view.items()}
    return {"summary": s, "rows": rows}


def write_page(res, day):
    parts = [f"<p>明日 {day}。共通の格子の間隔 {res['grid_step']:g}°。同じ実行の中で取った、これまでの取り方(視点ごとの 108 点と視点)"
             f"と比べた。<b>合わせるための変更はしていない。</b></p>"]
    for key, v in res["views"].items():
        rows = "".join(f"<tr><td>{st}</td><td>{x['levels']['mean']}/{x['levels']['max']}</td><td>{x['big']}</td>"
                       f"<td>{html.escape(json.dumps(x['big_kinds'], ensure_ascii=False))}</td><td>{x['sky']['mean']}/{x['sky']['max']}</td>"
                       f"<td>{x['sea_top_m']['mean']}/{x['sea_top_m']['max']}({x['sea_cols_only_one']})</td>"
                       f"<td>{x['path']['mean']}/{x['path']['max']}</td><td>{html.escape(' → '.join(x['viewer_state']))}</td></tr>"
                       for st, x in v["per_state"].items())
        parts.append(f"<h2>{html.escape(v['name'])}</h2><p><a href='{v['figures']['old']['file']}'>これまでの取り方の図</a>・"
                     f"<a href='{v['figures']['grid']['file']}'>共通の格子の図</a></p><table><thead><tr><th>時刻</th>"
                     "<th>面ごとの雲量の差 平均/最大</th><th>20 ポイント超の数</th><th>場所</th><th>空の 4 段の差</th>"
                     "<th>雲海の上面の差 m(片方だけの区画)</th><th>途中の雲の差</th><th>視点の状態</th></tr></thead>"
                     f"<tbody>{rows}</tbody></table>")
    lr = "".join(f"<tr><td>{html.escape(x['view'])}</td><td>{x['hour']}</td><td>{html.escape(x['label'])}</td><td>{x['dist_km']}</td>"
                 f"<td>{r.fmt(x['old'])}</td><td>{r.fmt(x['los'])}</td></tr>" for x in res["los"]["rows"])
    parts.append(f"<h2>9 章 視線に沿った途中の雲</h2><p>{html.escape(json.dumps(res['los']['summary'], ensure_ascii=False))}</p>"
                 "<table><thead><tr><th>視点</th><th>時刻</th><th>山</th><th>距離 km</th><th>これまで</th><th>視線に沿って</th></tr></thead>"
                 f"<tbody>{lr}</tbody></table>")
    rp5.write_page(os.path.join(OUT, "index.html"), f"共通の格子とこれまでの取り方の比べ(段階3.8・{day})", "".join(parts))
