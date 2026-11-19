"""展望図の実証 段階3.9: スマートフォンでもパソコンでも見られる図(第1部)・雲の直し(第2部)・山の雲の調べ(第3部 6 章)。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage39_run.py --saved 2026-11-20 [--keys RAI,KOMA] [--out DIR] [--clouds 38|39]
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage39_run.py --check DIR              # 3.5 の確かめ(画像と機械の数)

出力は out/panorama/weather6/(commit しない)。6 視点の翌日の予報は、段階3.7・3.8 と同じ保存済みの値(cache/panorama/weather/om35/)を読む。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import stage2_common as c2  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage35_run as r  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage38_clouds as cl  # noqa: E402
import stage38_run as r8  # noqa: E402
import stage39_layout as lay  # noqa: E402
import stage39_page as pg  # noqa: E402

OUT = os.path.join(c2.OUT_ROOT, "weather6")
DAY = "2026-11-20"           # 実行した日(2026-11-19)の翌日。夜をまたいでも変えない
FUJI_KEY = "m012"
VIEWS = r6.TOMORROW_VIEWS     # 雷岩・木曽駒ヶ岳・横岳・赤岳・富士山・唐松岳


def render_fn(clouds="39"):
    if clouds == "38":
        return r8.render38
    import stage39_clouds as c9
    return c9.render39


def figure39(parts, scenes, states, default, path, title_base, intro, sunrise, note_extra="", seed_key="",
             clouds="39", viewer_is_fuji=False, gsi_partial=False):
    ok = {st: sc for st, sc in scenes.items() if sc is not None and sc["viewer"]["summary"] is not None}
    svg, ch, stats, banners = render_fn(clouds)(parts, ok, states, default, title_base, note_extra=note_extra,
                                                seed_key=seed_key)
    notes = r7.state_notes(states, ok, sunrise)
    suffix = {st: (f"・{int(h[-5:-3])} 時" if h else "・地形だけ") for st, _, h in states}
    legend_html = r8.legend38(cl.START_PCT)
    info = pg.write_page39(path, svg=svg, ch=ch, peaks=parts["peaks"], states=states, default=default, notes=notes,
                           banners=banners, title_base=title_base, title_suffix=suffix, intro=intro,
                           legend_html=legend_html, osm_used=bool(parts["v"].get("osm_used")),
                           viewer_is_fuji=viewer_is_fuji, gsi_partial=gsi_partial)
    info.update({"height": ch["height"], "stats": stats, "notes": notes, "banners": banners,
                 "fuji_visible": lay.fuji_visible(parts["peaks"])})
    return info


def saved39(day=DAY, keys=None, out_dir=None, clouds="39"):
    """6 視点を、保存済みの予報(om35。通信しない)で作る。"""
    import stage37_report as rp7
    out_dir = out_dir or OUT
    os.makedirs(out_dir, exist_ok=True)
    r6.use_archive(False)
    r8._no_fetch()
    states = rp7.make_states(day, r8.DEFAULT_HOURS)
    default = r7.state_of(f"{day}T{r8.DEFAULT_HOUR:02d}:00")
    res = {}
    for key, name in VIEWS:
        if keys and key not in keys:
            continue
        parts = r6.load_parts36(key)
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        ll = (parts["v"]["lat"], parts["v"]["lon"])
        scenes = r8.scene_set38(ll[0], ll[1], day, states, obs, ll, r.figure_mountains(parts))
        sunrise = r7.sunrise_from_main_cache(ll[0], ll[1], day)
        fn = f"{key.lower()}.html"
        fg = figure39(parts, scenes, states, default, os.path.join(out_dir, fn), f"{name}からの展望と雲(明日 {day})",
                      f"<p>{html.escape(r.source_text(parts['v']))}。明日 {day} の予報(段階3.7・3.8 と同じ保存済みの値)。</p>",
                      sunrise, note_extra="答え合わせはしていない", seed_key=key, clouds=clouds,
                      viewer_is_fuji=(key == FUJI_KEY))
        res[key] = dict(fg, name=name)
        print(key, json.dumps({k: fg[k] for k in ("size", "height", "open", "fuji_visible")}, ensure_ascii=False),
              flush=True)
    c2.dump(res, os.path.join(out_dir, f"saved_{clouds}.json"))
    return res


SEATS = (("m022", "塔ノ岳"), ("m029", "高尾山"), ("m065", "立山"), ("m057", "筑波山"), ("m024", "蛭ヶ岳"))
LEDGER39 = os.path.join(c2.ROOT, "cache", "panorama", "weather", "ledger39.json")
FRONT_REQUEST_LIMIT = 900       # 前半の全体の上限(準備の 1 回を含む)
FRONT_WEIGHT_LIMIT = 1700.0


def used39(led):
    return sum(c["attempts"] for c in led.d["calls"]), sum(c["attempts"] * c["weight"] for c in led.d["calls"])


def fetch_seats(day=DAY, keys=None):
    """7 章: 76 座の 5 座の、視点ごとの方位 × 距離の 108 点・視点・名前の出る山の点(段階3.7 までの取り方)。
    保存は om35(段階3.7 と同じ)。台帳 ledger39.json で前半の上限を守る(準備の 1 回を足して数える)。"""
    import mountain_weather_core as core
    import stage35_fetch as f
    import stage38_grid as g
    import stage3_weather as w
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35(LEDGER39)
    n0, w0 = used39(led)
    f.RUN_REQUEST_LIMIT = FRONT_REQUEST_LIMIT - 1 - n0
    f.RUN_WEIGHT_LIMIT = FRONT_WEIGHT_LIMIT - 1.8 - w0
    out = {}
    try:
        for key, name in SEATS:
            if keys and key not in keys:
                continue
            parts = g.load_parts(key)
            ok = fail = 0
            for p in r6.view_points(parts):
                fc = f.load_point(p["lat"], p["lon"], day, [f"{day}T08:00"], led, f"3.9 7章 {key}", allow_fetch=True)
                ok += fc is not None
                fail += fc is None
            out[key] = {"ok": ok, "fail": fail}
            print(key, name, out[key], "この実行", led.run_requests, "回", f"{led.run_weight:.1f}", flush=True)
    except w.StopWeather as e:
        out["stopped"] = str(e)
        print("止めた(T3):", e)
    n1, w1 = used39(led)
    out["ledger_total"] = {"calls": n1, "weight": round(w1, 1)}
    print("台帳の合計", n1, "回", round(w1, 1), flush=True)
    return out


def seats39(day=DAY, keys=None, out_dir=None, clouds="39"):
    """7 章: 76 座の 5 座の図(保存済みの予報。通信しない)。"""
    import stage37_report as rp7
    import stage38_grid as g
    out_dir = out_dir or OUT
    r6.use_archive(False)
    r8._no_fetch()
    states = rp7.make_states(day, r8.DEFAULT_HOURS)
    default = r7.state_of(f"{day}T{r8.DEFAULT_HOUR:02d}:00")
    res = {}
    for key, name in SEATS:
        if keys and key not in keys:
            continue
        parts = g.load_parts(key)
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        ll = (parts["v"]["lat"], parts["v"]["lon"])
        scenes = r8.scene_set38(ll[0], ll[1], day, states, obs, ll, r.figure_mountains(parts))
        sunrise = r7.sunrise_from_main_cache(ll[0], ll[1], day)
        fg = figure39(parts, scenes, states, default, os.path.join(out_dir, f"{key}.html"), f"{name}からの展望と雲(明日 {day})",
                      f"<p>視点: {html.escape(name)}の山頂。明日 {day} の予報。</p>", sunrise,
                      note_extra="答え合わせはしていない", seed_key=key, clouds=clouds, viewer_is_fuji=(key == FUJI_KEY))
        res[key] = dict(fg, name=name)
        print(key, json.dumps({k: fg[k] for k in ("size", "height", "fuji_visible")}, ensure_ascii=False),
              json.dumps({k: v["az"] for k, v in fg["open"].items()}), flush=True)
    c2.dump(res, os.path.join(out_dir, f"seats_{clouds}.json"))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saved", default=None)
    ap.add_argument("--keys", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--clouds", default="39", choices=("38", "39"))
    ap.add_argument("--check", default=None)
    ap.add_argument("--fetch-seats", default=None)
    ap.add_argument("--seats", default=None)
    args = ap.parse_args()
    if args.saved:
        saved39(args.saved, keys=args.keys.split(",") if args.keys else None, out_dir=args.out, clouds=args.clouds)
    if args.fetch_seats:
        print(json.dumps(fetch_seats(args.fetch_seats, keys=args.keys.split(",") if args.keys else None), ensure_ascii=False))
    if args.seats:
        seats39(args.seats, keys=args.keys.split(",") if args.keys else None, out_dir=args.out, clouds=args.clouds)
    if args.check:
        import stage39_check as ck
        print(json.dumps(ck.check_folder(args.check, names=args.keys.split(",") if args.keys else None),
                         ensure_ascii=False)[:3000])


if __name__ == "__main__":
    main()
