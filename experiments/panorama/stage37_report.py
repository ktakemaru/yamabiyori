"""展望図の実証 段階3.7: 検証日の図(5.1。保存済みの予報だけ)・明日の図(5.3)・画像(4.3)・答え合わせの数え直し(6 章の前半)。
stage37_run.py --verify / --tomorrow / --shots から呼ぶ。

個人の記録(対応表・確かめの決まり・写真の表)は C:/temp からだけ読む。写真の時刻・日付は実行のときに読み、コードに書かない。
出力は out/panorama/weather4/(commit しない。out/ の図と表には日付と場所の名前を書いてよい)。
"""
from __future__ import annotations

import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c2  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_report as rp5  # noqa: E402
import stage35_run as r  # noqa: E402
import stage36_clouds as c6  # noqa: E402
import stage36_report as rp6  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage37_clouds as cl  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage3_weather as w  # noqa: E402

VER_OUT = os.path.join(r7.OUT, "verify")
TOM_OUT = os.path.join(r7.OUT, "tomorrow")
STAGE36_COUNTS = {"mountains": {"30": 18, "50": 19, "70": 19, "of": 26}, "checks": {"30": 13, "50": 12, "70": 13, "of": 19}}
TOMORROW_REQUEST_LIMIT = 900      # 指示書 5.3
TOMORROW_WEIGHT_LIMIT = 1800.0


def hour_label(h):
    return f"{int(h[-5:-3])} 時"


def make_states(day, hours, extra_hours=()):
    """[(状態, ボタンの文字, 時刻)]。先頭は「地形だけ」。時刻は 6・8・10・12 に extra_hours(写真の時刻)を足して並べる。"""
    hs = sorted({f"{day}T{h:02d}:00" for h in hours} | set(extra_hours))
    return [(r7.TERRAIN, "地形だけ", None)] + [(r7.state_of(h), hour_label(h), h) for h in hs]


def has_forecast(sc):
    return sc is not None and sc["viewer"]["summary"] is not None


def strip37(sc):
    s = rp6.strip36(sc)
    s["rows"] = [{k: v for k, v in x.items() if k not in ("upper_cover", "sea_cover")} for x in s["rows"]]
    s.pop("sea_bands", None)
    s.pop("upper_bands_all", None)
    s["sea_bands_summary"] = [{"D_km": sb["D_m"] / 1000.0, "runs": len(sb["runs"]),
                               "cols": sum(len(rn["cols"]) for rn in sb["runs"])} for sb in sc["sea_bands"]]
    return s


def facts37(sc, heading, start_pct=cl.START_PCT):
    lines = r.fact_lines(sc, heading, start_pct)
    vs = sc.get("viewer_state") or {}
    lines.insert(2, f"- 視点の状態: {vs.get('text') or 'なし'}")
    faded = [f"{x['label']} {w.r0(x['hide_amount'])}%" for x in sorted(sc["rows"], key=lambda x: x["az"])
             if x.get("hide_amount") is not None and x["name_opacity"] < 1.0]
    lines.insert(3, f"- 山頂を隠す雲の量(名前がうすくなる山): {'・'.join(faded) if faded else 'なし'}")
    sea = [f"{sb['D_m'] / 1000:g}km {sum(len(rn['cols']) for rn in sb['runs'])} 区画" for sb in sc["sea_bands"] if sb["runs"]]
    lines.insert(4, f"- 雲海の帯(層の区切りごと): {'・'.join(sea) if sea else 'なし'}")
    return lines


def figure37(parts, scenes, states, default, path, title_base, intro, sunrise, note_extra="", seed_key=""):
    """scenes: {状態: scene or None}。予報の無い時刻は、ボタンを押せない見た目にする。"""
    ok = {st: sc for st, sc in scenes.items() if has_forecast(sc)}
    svg, ch, stats = r7.render37(parts, ok, states, default, title_base, note_extra=note_extra, seed_key=seed_key)
    notes = r7.state_notes(states, ok, sunrise)
    foot = html.escape("© OpenStreetMap contributors(ODbL)。") if parts["v"].get("osm_used") else ""
    suffix = {st: (f"・{hour_label(h)}" if h else "・地形だけ") for st, _, h in states}
    states_html = "".join(
        f'<p class="wxt" data-st="{st}"{"" if st == default else " style=" + chr(34) + "display:none" + chr(34)}>'
        f'<b>視点の状態({hour_label(h)}):</b> {html.escape((ok[st].get("viewer_state") or {}).get("text") or "なし(図の上には何も出さない)")}</p>'
        for st, _, h in states if h and st in ok)
    size = r7.write_page37(path, title_base, states, default, suffix, intro + states_html + r7.legend37(cl.START_PCT)
                           + dw.legend(), svg, foot, notes)
    return {"file": os.path.basename(path), "size": size, "overlaps": ch["overlaps"], "unplaced": ch["unplaced_big_mid"],
            "labels_out_of_frame": ch["labels_out_of_frame"], "n_names": ch["n_names"], "states": [s for s, _, _ in states],
            "default": default, "notes": notes, "stats": stats}


def scene_set(parts_or_vp, day, states, viewer_m, center, mountains):
    lat, lon = parts_or_vp
    out = {}
    for st, _, h in states:
        if h is None:
            continue
        sc = r7.compute_scene37(lat, lon, viewer_m, day, h, center, mountains)
        out[st] = sc if has_forecast(sc) else None
    return out


def table_block(scenes, states, name, dir_az=None):
    blocks, facts = [], []
    for st, _, h in states:
        sc = scenes.get(st)
        if not h or sc is None:
            continue
        heading = f"{name} {hour_label(h)}"
        blocks.append(r.scene_table(sc, heading + f" {h[-5:]}", dir_az))
        facts += facts37(sc, heading) + [""]
    return blocks, facts


# ---------------------------------------------------------------------------
def recount36(m):
    """6 章: これまでの 6 枚を、段階3.6 と同じやり方で数え直す(計算だけ 3.7。図は作らない)。"""
    saved = (r6.compute_scene36, rp6.figure36, rp6.VER_OUT)
    r6.compute_scene36 = r7.compute_scene37
    rp6.figure36 = lambda *a, **k: {"file": "", "bands": 0, "band_cols": 0, "thin_cols": 0, "clumps": 0, "faded_names": 0}
    rp6.VER_OUT = os.path.join(VER_OUT, "_recount")
    try:
        out = rp6.verify36(m)
    finally:
        r6.compute_scene36, rp6.figure36, rp6.VER_OUT = saved
    return out


def verify37(m, hours):
    os.makedirs(VER_OUT, exist_ok=True)
    r6.use_archive(True)
    res = {"figures": {}}
    facts = ["# 案内文の材料(検証日の図・段階3.7)", "", "計算から言える事実だけ。雲量はそのままの値。" + r.NOTE_NOT + "。", ""]
    tables, all_scenes = [], {}
    # ---- 雷岩: 6・8・10・12 時 + 検証日の 2 時点 + 写真 6 の時刻。最初は写真 6 の時刻 ----
    parts = r6.load_parts36("RAI")
    ver = rp5.load_json(f.VERIFY)
    p6 = m["photos"][5]
    photo_hours = [f.hours_for(ver["date"], [t["time"]])[0] for t in ver["times"]] + [f.hours_for(p6["date"], [p6["time"]])[0]]
    states = make_states(ver["date"], hours, photo_hours)
    default = r7.state_of(photo_hours[-1])
    obs = parts["viewer"]["ele_m"] + sv.EYE_M
    plan = {p["id"]: p for p in rp5.load_json(os.path.join(f.TEMP, "plan35.json"))["plan"]}
    rai = plan["RAI"]
    rai_ll = (rai["points"][0]["lat"], rai["points"][0]["lon"])
    scenes = scene_set((parts["v"]["lat"], parts["v"]["lon"]), ver["date"], states, obs, rai_ll, r.figure_mountains(parts))
    sunrise = r7.sunrise_from_main_cache(parts["v"]["lat"], parts["v"]["lon"], ver["date"])
    res["figures"]["雷岩"] = figure37(
        parts, scenes, states, default, os.path.join(VER_OUT, "raiiwa.html"), f"雷岩からの展望と雲({ver['date']})",
        f"<p>{html.escape(r.source_text(parts['v']))}。{ver['date']} の予報(過去の日を start_date で取得し保存した写し。"
        "当時に出ていた予報そのものではない)。最初に押されているのは写真 6 の時刻。時刻のボタンには、検証日の 2 時点・写真 6 の時刻を足した。"
        "<a href='index.html'>一覧へ</a></p>", sunrise, seed_key="RAI")
    res["figures"]["雷岩"]["sunrise"] = sunrise
    tb, fc = table_block(scenes, states, "雷岩")
    tables += tb
    facts += fc
    all_scenes.update({f"雷岩 {hour_label(h)}": scenes[st] for st, _, h in states if h and scenes.get(st)})
    # ---- 八方尾根(写真 2・3 の時刻) ----
    p2 = r6.load_parts36("P2")
    vp2 = next(v for v in m["viewpoints"] if v["id"] == "P2")
    ph2 = f.hours_for(vp2["date"], vp2["times"])
    states2 = make_states(vp2["date"], hours, ph2)
    default2 = r7.state_of(ph2[0])
    obs2 = p2["viewer"]["ele_m"] + sv.EYE_M
    scenes2 = scene_set((vp2["lat"], vp2["lon"]), vp2["date"], states2, obs2, (vp2["lat"], vp2["lon"]), r.figure_mountains(p2))
    sunrise2 = r7.sunrise_from_main_cache(vp2["lat"], vp2["lon"], vp2["date"])
    res["figures"]["八方尾根"] = figure37(
        p2, scenes2, states2, default2, os.path.join(VER_OUT, "happo.html"), f"八方尾根からの展望と雲({vp2['date']})",
        f"<p>{html.escape(r.source_text(p2['v']))}(写真 2・3 の地点)。{vp2['date']} の予報(保存した写し)。"
        "最初に押されているのは写真の時刻。<a href='index.html'>一覧へ</a></p>", sunrise2, seed_key="P2")
    res["figures"]["八方尾根"]["sunrise"] = sunrise2
    tb, fc = table_block(scenes2, states2, "八方尾根")
    tables += tb
    facts += fc
    all_scenes.update({f"八方尾根 {hour_label(h)}": scenes2[st] for st, _, h in states2 if h and scenes2.get(st)})
    sc_h = scenes2[default2]
    res["happo"] = happo_summary(sc_h, obs2)
    text = "\n".join(facts) + "\n"
    with open(os.path.join(VER_OUT, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    res["facts_check"] = r.check_facts(text, all_scenes)
    rp5.write_page(os.path.join(VER_OUT, "tables.html"), "検証日の山ごとの表(段階3.7・時刻ごと)", "".join(tables))
    # ---- 6 章: これまでの 6 枚の数え直し ----
    rc = recount36(m)
    res["counts"] = rc["counts"]
    res["counts_stage36"] = STAGE36_COUNTS
    res["recount_photos"] = {k: {"checks": v["checks"], "mountains": v["mountains"], "sky_candidates": v["sky_candidates"]}
                             for k, v in rc["photos"].items()}
    res["recount_raiiwa"] = {k: v.get("checks") for k, v in rc["raiiwa"].items()}
    res["sources"] = dict(r6.SOURCES)
    c2.dump(res, os.path.join(VER_OUT, "verify37.json"))
    for st, sc in scenes2.items():
        if sc:
            c2.dump(strip37(sc), os.path.join(VER_OUT, f"scene_happo_{st}.json"))
    write_index_verify(res)
    print(json.dumps({"facts_check": res["facts_check"], "counts": res["counts"], "sources": res["sources"],
                      "sizes": {k: v["size"] for k, v in res["figures"].items()}}, ensure_ascii=False))
    return res


def happo_summary(sc, obs):
    rows = []
    for x in sorted(sc["rows"], key=lambda x: x["az"]):
        rows.append({"label": x["label"], "elev_m": x["elev_m"], "az": round(x["az"]), "dist_km": round(x["dist_km"], 1),
                     "summit_cloud": None if x["summit_cloud"] is None else w.r0(x["summit_cloud"]),
                     "sea_hits": x["sea_hits"], "hide_amount": w.r0(x["hide_amount"]), "name_opacity": x["name_opacity"]})
    return {"viewer_state": (sc.get("viewer_state") or {}).get("text"), "sky_overhead": sc["grid"]["rows"][0][0],
            "sky_overhead_36": sc["grid36"]["rows"][0][0], "sky_unknown_cells": sc["sky_unknown_cells"],
            "sea": [{"D_km": sb["D_m"] / 1000.0, "cols": sum(len(rn["cols"]) for rn in sb["runs"]),
                     "top_m": [round(min(c["top"] for rn in sb["runs"] for c in rn["cols"])),
                               round(max(c["top"] for rn in sb["runs"] for c in rn["cols"]))] if sb["runs"] else None}
                    for sb in sc["sea_bands"]], "rows": rows, "obs_m": round(obs)}


def write_index_verify(res):
    lis = []
    for k, fg in res["figures"].items():
        lis.append(f"<li><a href='{fg['file']}'>{html.escape(k)}</a>(ボタン {len(fg['states'])} 個・最初は "
                   f"{html.escape(fg['default'])}・{fg['size'] / 1e6:.1f}MB)</li>")
    cnt, s36 = res["counts"], res["counts_stage36"]
    crow = "".join(f"<tr><td>{T}%</td><td>{cnt[T]['mountains_ok']}/{cnt[T]['mountains_counted']}</td>"
                   f"<td>{s36['mountains'][T]}/{s36['mountains']['of']}</td><td>{cnt[T]['checks_ok']}/{cnt[T]['checks']}</td>"
                   f"<td>{s36['checks'][T]}/{s36['checks']['of']}</td></tr>" for T in ("30", "50", "70"))
    extra = ""
    if os.path.exists(os.path.join(VER_OUT, "old", "index.html")):
        extra = "<p><a href='old/index.html'>古い写真の答え合わせ(入笠山・棒ノ折山の図と表)</a></p>"
    rp5.write_page(os.path.join(VER_OUT, "index.html"), "検証日の図(段階3.7)",
                   f"<ul>{''.join(lis)}</ul><p><a href='tables.html'>山ごとの表(時刻ごと)</a>・facts.md・verify37.json も同じフォルダ。</p>"
                   + extra + "<h2>答え合わせの数(これまでの 6 枚。段階3.6 と並べて)</h2><table><thead><tr><th>線</th>"
                   "<th>山ごと 3.7</th><th>山ごと 3.6</th><th>確かめ 3.7</th><th>確かめ 3.6</th></tr></thead>"
                   f"<tbody>{crow}</tbody></table>")


# ---------------------------------------------------------------------------
def tomorrow_used(led):
    calls = [c for c in led.d["calls"] if str(c.get("purpose", "")).startswith("5.3")]
    return sum(c["attempts"] for c in calls), sum(c["attempts"] * c["weight"] for c in calls)


def fetch_tomorrow(day, key, hours_s):
    import mountain_weather_core as core
    parts = r6.load_parts36(key)
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35(r7.LEDGER37)
    n0, w0 = tomorrow_used(led)
    f.RUN_REQUEST_LIMIT = TOMORROW_REQUEST_LIMIT - n0
    f.RUN_WEIGHT_LIMIT = TOMORROW_WEIGHT_LIMIT - w0
    ok = fail = 0
    stopped = None
    try:
        for p in r6.view_points(parts):
            fc = f.load_point(p["lat"], p["lon"], day, hours_s, led, f"5.3 {key}", allow_fetch=True)
            ok += fc is not None
            fail += fc is None
    except w.StopWeather as e:
        stopped = str(e)
    n1, w1 = tomorrow_used(led)
    return {"ok": ok, "fail": fail, "stopped": stopped, "calls_5_3": n1, "weight_5_3": round(w1, 1)}


def tomorrow37(m, day, hours, keys=None):
    os.makedirs(TOM_OUT, exist_ok=True)
    r6.use_archive(False)
    hours_s = [f"{day}T{h:02d}:00" for h in hours]
    states = make_states(day, hours)
    default = r7.state_of(f"{day}T{r7.DEFAULT_HOUR:02d}:00")
    out, lis, tables = {}, [], []
    facts = [f"# 案内文の材料(明日 {day}・段階3.7)", "", "答え合わせはしていない。" + r.NOTE_NOT + "。", ""]
    all_scenes = {}
    for key, name in r6.TOMORROW_VIEWS:
        if keys and key not in keys:
            continue
        parts = r6.load_parts36(key)
        if parts is None:
            continue
        fx = fetch_tomorrow(day, key, hours_s)
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        fm = r.figure_mountains(parts)
        scenes = scene_set((parts["v"]["lat"], parts["v"]["lon"]), day, states, obs, (parts["v"]["lat"], parts["v"]["lon"]), fm)
        sunrise = r7.sunrise_from_main_cache(parts["v"]["lat"], parts["v"]["lon"], day)
        fn = f"{key.lower()}.html"
        fg = figure37(parts, scenes, states, default, os.path.join(TOM_OUT, fn), f"{name}からの展望と雲(明日 {day})",
                      f"<p>{html.escape(r.source_text(parts['v']))}。明日 {day} の予報。<b>答え合わせはしていない。</b>"
                      "<a href='index.html'>一覧へ</a></p>", sunrise, note_extra="答え合わせはしていない", seed_key=key)
        missing = {st: sum(1 for x in sc["rows"] if x["summit_cloud"] is None) for st, sc in scenes.items() if sc}
        fetched_at = _fetched_at(parts["v"]["lat"], parts["v"]["lon"], day)
        out[key] = dict(fg, name=name, fetch=fx, sunrise=sunrise, no_forecast=missing, fetched_at=fetched_at)
        tb, fc = table_block(scenes, states, name)
        tables += tb
        facts += fc
        all_scenes.update({f"{name} {hour_label(h)}": scenes[st] for st, _, h in states if h and scenes.get(st)})
        st8 = fg["stats"].get(default, {})
        lis.append(f"<li><a href='{fn}'>{html.escape(name)}</a> — {fg['size'] / 1e6:.1f}MB・8 時: 雲海の帯 {st8.get('sea_bands', 0)} 本・"
                   f"雲の帯 {st8.get('upper_bands', 0)} 本・山にかかる雲 {st8.get('clumps', 0)} 個・名前がうすい山 "
                   f"{st8.get('names_faded', 0)}(0.8 未満 {st8.get('names_faded_below_0_8', 0)})"
                   f"{'・日の出 ' + html.escape(sunrise[-5:]) if sunrise else ''}</li>")
        print(key, json.dumps({"size": fg["size"], "fetch": fx, "notes": fg["notes"]}, ensure_ascii=False), flush=True)
    text = "\n".join(facts) + "\n"
    with open(os.path.join(TOM_OUT, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    out["facts_check"] = r.check_facts(text, all_scenes)
    rp5.write_page(os.path.join(TOM_OUT, "tables.html"), f"明日の山ごとの表(段階3.7・{day}・時刻ごと)", "".join(tables))
    c2.dump(out, os.path.join(TOM_OUT, "tomorrow37.json"))
    rp5.write_page(os.path.join(TOM_OUT, "index.html"), f"明日の雲を重ねた展望図(段階3.7・{day})",
                   "<p><b>答え合わせはしていない。</b>1 枚の図で「地形だけ」と 6・8・10・12 時を切り替える(最初は 8 時)。"
                   f"予報は、取った時刻の値(下の各図の表を参照)。<a href='tables.html'>山ごとの表</a>・facts.md。</p><ul>{''.join(lis)}</ul>")
    print("facts_check", out["facts_check"])
    return out


def _fetched_at(lat, lon, day):
    p = f.cache_path35("jma_msm", lat, lon, day)
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh).get("_fetched_at")
    except OSError:
        return None


# ---------------------------------------------------------------------------
BTN_RE = re.compile(r'<button type="button" data-st="([a-z0-9]+)" aria-pressed="(?:true|false)"( disabled)?>')


def shots37(folder):
    sd = os.path.join(folder, "_shots")
    res = {}
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".html") or fn in ("index.html", "tables.html"):
            continue
        p = os.path.join(folder, fn)
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        sts = [m.group(1) for m in BTN_RE.finditer(s) if not m.group(2)]
        res[fn] = r7.shoot_states(p, sd, sts)
        print(fn, res[fn], flush=True)
    c2.dump(res, os.path.join(sd, "shots.json"))
    return res
