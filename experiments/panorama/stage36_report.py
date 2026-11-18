"""展望図の実証 段階3.6: 検証日の図・表・答え合わせ(6 章。保存済みの予報だけ)と、明日の 6 視点の図(8 章)。
stage36_run.py --verify / --tomorrow から呼ぶ。

個人の記録(対応表・確かめの決まり・写真の表)は C:/temp からだけ読む。出力は out/panorama/weather3/(commit しない。
out/ の図と表には日付と場所の名前を書いてよい)。
"""
from __future__ import annotations

import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c2  # noqa: E402
import stage2_draw as dw  # noqa: E402
import stage25_draw as d25  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_report as rp5  # noqa: E402
import stage35_run as r  # noqa: E402
import stage36_clouds as cl  # noqa: E402
import stage36_run as r6  # noqa: E402
import stage3_weather as w  # noqa: E402
import stage2_view as sv  # noqa: E402

VER_OUT = os.path.join(r6.OUT, "verify")
TOM_OUT = os.path.join(r6.OUT, "tomorrow")
STAGE35_COUNTS = {"mountains": {"30": 18, "50": 19, "70": 19, "of": 26}, "checks": {"30": 13, "50": 13, "70": 13, "of": 19}}


def strip36(scene):
    s = rp5.strip(scene)
    s["rows"] = [{k: v for k, v in x.items() if k not in ("band_cover",)} for x in s["rows"]]
    return s


def figure36(parts, scene, path, title, intro, start_pct=cl.START_PCT, note_extra="", seed_key=""):
    svg, ch, stats = r6.render36(parts, scene, title, start_pct, note_extra, seed_key)
    foot = html.escape("© OpenStreetMap contributors(ODbL)。") if parts["v"].get("osm_used") else ""
    vs = scene.get("viewer_state") or {}
    state = f"<p><b>視点の状態:</b> {html.escape(vs.get('text') or 'なし(図の上には何も出さない)')}</p>"
    rp5.write_page(path, title, intro + state + r6.legend36(start_pct) + dw.legend(), svg, foot)
    return {"file": os.path.basename(path), "overlaps": ch["overlaps"], "unplaced": ch["unplaced_big_mid"],
            "labels_out_of_frame": ch["labels_out_of_frame"], "n_names": ch["n_names"], **stats}


def state_line(sc):
    vs = sc.get("viewer_state") or {}
    return f"- 視点の状態: {vs.get('text') or 'なし'}"


def facts36(sc, heading, start_pct=cl.START_PCT):
    lines = r.fact_lines(sc, heading, start_pct)
    lines.insert(2, state_line(sc))
    hidden = [x["label"] for x in sorted(sc["rows"], key=lambda x: x["az"]) if x.get("hidden_by_band")]
    lines.insert(3, f"- 雲の帯の下に隠れる見込みの山: {'・'.join(hidden) if hidden else 'なし'}")
    return lines


def summary_counts(out):
    res = {}
    for T in ("30", "50", "70"):
        ms = [x["match"][T] for p in out["photos"].values() for x in p["mountains"]]
        ch = ([c["by_T"][T][0] for p in out["photos"].values() for c in p["checks"]]
              + [c["by_T"][T][0] for x in out["raiiwa"].values() for c in x.get("checks", [])])
        res[T] = {"mountains_ok": sum(m is True for m in ms), "mountains_counted": sum(m is not None for m in ms),
                  "checks_ok": sum(c == "合った" for c in ch), "checks": len(ch),
                  "checks_unknown": sum(c == "確かめられない" for c in ch)}
    return res


# ---------------------------------------------------------------------------
def verify36(m):
    r6.use_archive(True)
    labels = rp5.load_json(f.LABELS)
    rules = rp5.load_json(r.RULES)
    plan = {p["id"]: p for p in rp5.load_json(os.path.join(f.TEMP, "plan35.json"))["plan"]}
    vps = {v["id"]: v for v in m["viewpoints"]}
    rai = plan["RAI"]
    rai_ll = (rai["points"][0]["lat"], rai["points"][0]["lon"])
    out = {"photos": {}, "raiiwa": {}, "figures": {}, "sky_compare": {}}
    scenes, facts = {}, ["# 案内文の材料(写真での答え合わせ・段階3.6)", "",
                         "計算から言える事実だけ。雲量はそのままの値(判定の線は使っていない)。" + r.NOTE_NOT + "。", ""]
    tables = []
    for n, ph in enumerate(labels["photos"], start=1):
        vp = next(v for v in m["viewpoints"] if n in v["photos"])
        pv = plan[vp["id"]]
        hour = f.hours_for(vp["date"], [m["photos"][n - 1]["time"]])[0]
        names = [x["name"] for x in ph["mountains"]]
        mts = rp5.label_mountains(pv, names)
        center = rai_ll if pv["grid_from"] == "RAI" else (vp["lat"], vp["lon"])
        sc = r6.compute_scene36(vp["lat"], vp["lon"], vp["ele_m"], vp["date"], hour, center, mts)
        heading = f"写真 {n}({vp['id']}・{vp['date_label']})"
        dir_az = r.circ_mean([x["az"] for x in mts])
        cands, dir_vals = rp5.sky_candidates(sc, dir_az, sc["rows"]) if dir_az is not None else ({}, [])
        st = []
        for mt in ph["mountains"]:
            row = next((x for x in sc["rows"] if x["label"] == mt["name"]), None)
            res = {}
            for T in r.THRESHOLDS:
                counted = mt["confidence"] != "低" and mt["state"] in rp5.COUNTED and row is not None
                res[str(int(T))] = r.judge_state(row, mt["state"], T) if counted else None
            st.append({"name": mt["name"], "state": mt["state"], "confidence": mt["confidence"], "found": row is not None,
                       "summit_cloud": None if row is None else w.r0(row["summit_cloud"]),
                       "path": None if row is None else (None if row["path"]["max"] is None else w.r0(row["path"]["max"])),
                       "under_sea": None if row is None else row["under_sea"],
                       "hidden_by_band": None if row is None else row.get("hidden_by_band"), "match": res})
        ctx = {"scene": sc, "sky_candidates": cands, "day": vp["date"]}
        checks = [{"k": k, "type": rule["type"], "by_T": {str(int(T)): r.run_rule(rule, ctx, T) for T in r.THRESHOLDS}}
                  for k, rule in enumerate(rules["photos"][str(n)]["checks"], start=1)]
        truth = rules["photos"][str(n)]["sky_truth"]
        sky_cmp = {name: {"value": None if v is None else w.r0(v),
                          "match": {str(int(T)): rp5.sky_match(v, truth, T) for T in r.THRESHOLDS}} for name, v in cands.items()}
        out["photos"][str(n)] = {"viewpoint": vp["id"], "date_label": vp["date_label"],
                                 "viewer": {"cloud": None if sc["viewer"]["cloud"] is None else w.r0(sc["viewer"]["cloud"]),
                                            "state": sc["viewer_state"]["text"]},
                                 "sea_any": sc["sea_any"], "dir_az": None if dir_az is None else round(dir_az, 1),
                                 "dir_sky_4": [None if v is None else w.r0(v) for v in dir_vals],
                                 "mountains": st, "checks": checks, "sky_truth": truth, "sky_candidates": sky_cmp,
                                 "bands": len(sc["bands_all"])}
        out["sky_compare"][heading] = sc["sky_compare"]
        scenes[heading] = sc
        facts += facts36(sc, heading) + [""]
        tables.append(r.scene_table(sc, heading + f" {hour[-5:]}", dir_az))
        c2.dump(strip36(sc), os.path.join(VER_OUT, f"scene_photo{n}.json"))
    # ---- 雷岩(図: 時刻 1・2 と写真 6 の時刻) ----
    parts = r6.load_parts36("RAI")
    ver = rp5.load_json(f.VERIFY)
    rai_hours = [(f"時刻 {k}", f.hours_for(ver["date"], [t["time"]])[0], str(k)) for k, t in enumerate(ver["times"], start=1)]
    p6 = m["photos"][5]
    rai_hours.append(("写真 6 の時刻", f.hours_for(p6["date"], [p6["time"]])[0], None))
    obs = parts["viewer"]["ele_m"] + sv.EYE_M
    fig_mts = r.figure_mountains(parts)
    for name, hour, rk in rai_hours:
        sc = r6.compute_scene36(parts["v"]["lat"], parts["v"]["lon"], obs, ver["date"], hour, rai_ll, fig_mts)
        heading = f"雷岩 {name}"
        fuji = next((x for x in sc["rows"] if x["label"] == "富士山"), None)
        cands, dir_vals = rp5.sky_candidates(sc, fuji["az"], [fuji])
        rec = {"hour": hour[-5:], "viewer_cloud": None if sc["viewer"]["cloud"] is None else w.r0(sc["viewer"]["cloud"]),
               "viewer_state": sc["viewer_state"]["text"], "sea_any": sc["sea_any"], "n_rows": len(sc["rows"]),
               "dir_sky_4": [None if v is None else w.r0(v) for v in dir_vals],
               "dir_sky_4_stage35": [None if v is None else w.r0(v) for v in
                                     [sc["grid_old"]["rows"][k][sc["grid_old"]["azs"].index(r.sk.nearest_grid_az(fuji["az"]))]
                                      for k in range(4)]]}
        if rk:
            ctx = {"scene": sc, "sky_candidates": cands, "day": ver["date"]}
            rec["checks"] = [{"k": k, "type": rule["type"], "by_T": {str(int(T)): r.run_rule(rule, ctx, T) for T in r.THRESHOLDS}}
                             for k, rule in enumerate(rules["raiiwa"][rk]["checks"], start=1)]
            truth = rules["raiiwa"][rk]["sky_truth"]
            rec["sky_truth"] = truth
            rec["sky_candidates"] = {nm: {"value": None if v is None else w.r0(v),
                                          "match": {str(int(T)): rp5.sky_match(v, truth, T) for T in r.THRESHOLDS}}
                                     for nm, v in cands.items()}
        fn = f"raiiwa_{hour[-5:-3]}.html"
        rec["figure"] = figure36(parts, sc, os.path.join(VER_OUT, fn), f"雷岩からの展望と雲({ver['date']} {hour[-5:]}・{name})",
                                 f"<p>{html.escape(r.source_text(parts['v']))}。{ver['date']} {hour[-5:]} の予報(過去の日を start_date"
                                 "で取得し保存した写し。当時に出ていた予報そのものではない)。<a href='index.html'>一覧へ</a></p>",
                                 seed_key="RAI")
        out["raiiwa"][name] = rec
        out["sky_compare"][heading] = sc["sky_compare"]
        scenes[heading] = sc
        facts += facts36(sc, heading) + [""]
        tables.append(r.scene_table(sc, heading + f" {hour[-5:]}", fuji["az"]))
        c2.dump(strip36(sc), os.path.join(VER_OUT, f"scene_raiiwa_{hour[-5:-3]}.json"))
    # ---- 八方尾根(図 + 描き始め 5/10/20%) ----
    p2 = r6.load_parts36("P2")
    vp2 = vps["P2"]
    hour2 = f.hours_for(vp2["date"], vp2["times"])[0]
    obs2 = p2["viewer"]["ele_m"] + sv.EYE_M
    fm2 = r.figure_mountains(p2)
    figs2 = {}
    for sp in cl.START_CHOICES:
        sc2 = r6.compute_scene36(vp2["lat"], vp2["lon"], obs2, vp2["date"], hour2, (vp2["lat"], vp2["lon"]), fm2, sp)
        fn = f"happo_{hour2[-5:-3]}_start{int(sp):02d}.html"
        figs2[str(int(sp))] = figure36(
            p2, sc2, os.path.join(VER_OUT, fn), f"八方尾根からの展望と雲({vp2['date']} {hour2[-5:]}・描き始め {sp:g}%)",
            f"<p>{html.escape(r.source_text(p2['v']))}(写真 2・3 の地点)。{vp2['date']} {hour2[-5:]} の予報"
            "(保存した写し。当時に出ていた予報そのものではない)。描き始めの雲量 5%・10%・20% の見比べ: "
            + "・".join(f"<a href='happo_{hour2[-5:-3]}_start{int(x):02d}.html'>{x:g}%</a>" for x in cl.START_CHOICES)
            + "。<a href='index.html'>一覧へ</a></p>", sp, seed_key="P2")
        if sp == cl.START_PCT:
            out["happo"] = {"viewer_state": sc2["viewer_state"]["text"], "viewer_cloud": sc2["viewer"]["cloud"],
                            "sky_overhead_new": sc2["grid"]["rows"][0][0], "sky_overhead_stage35": sc2["grid_old"]["rows"][0][0],
                            "bands": [{"hpas": b["hpas"], "az_from": b["cols"][0]["az"] - 5, "az_to": b["cols"][-1]["az"] + 5,
                                       "full": b["full"], "bottom_m": round(min(c["bottom"] for c in b["cols"])),
                                       "top_m": round(max(c["top"] for c in b["cols"])),
                                       "thin_top_m": [round(c["thin_top"]) for c in b["cols"] if c["thin_top"] is not None][:3]}
                                      for b in sc2["bands_all"]],
                            "rows": [{"label": x["label"], "elev_m": x["elev_m"], "az": round(x["az"]), "dist_km": round(x["dist_km"], 1),
                                      "summit_cloud": None if x["summit_cloud"] is None else w.r0(x["summit_cloud"]),
                                      "hidden_by_band": x["hidden_by_band"],
                                      "in_thin": any(t > b2 and x["elev_m"] is not None and b2 < x["elev_m"] <= t
                                                     for _, b2, t in x["band_cover"])}
                                     for x in sorted(sc2["rows"], key=lambda x: x["az"])]}
            out["sky_compare"]["八方尾根 図"] = sc2["sky_compare"]
            scenes["八方尾根 図"] = sc2
            facts += facts36(sc2, "八方尾根 図") + [""]
            tables.append(r.scene_table(sc2, f"八方尾根 図の山 {hour2[-5:]}"))
            c2.dump(strip36(sc2), os.path.join(VER_OUT, "scene_happo.json"))
    out["figures"]["八方尾根"] = figs2
    text = "\n".join(facts) + "\n"
    with open(os.path.join(VER_OUT, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    out["facts_check"] = r.check_facts(text, scenes)
    out["counts"] = summary_counts(out)
    out["counts_stage35"] = STAGE35_COUNTS
    out["sources"] = dict(r6.SOURCES)
    rp5.write_page(os.path.join(VER_OUT, "tables.html"), "写真での答え合わせ 山ごとの表(段階3.6)", "".join(tables))
    c2.dump(out, os.path.join(VER_OUT, "verify.json"))
    write_index_verify(out)
    print(json.dumps({"facts_check": out["facts_check"], "counts": out["counts"], "sources": out["sources"]},
                     ensure_ascii=False))
    return out


def write_index_verify(out):
    lis = []
    for k, rec in out["raiiwa"].items():
        fg = rec["figure"]
        lis.append(f"<li><a href='{fg['file']}'>雷岩 {html.escape(k)}({rec['hour']})</a> 帯 {fg['bands']} 本・"
                   f"山にかかる雲 {fg['clumps']} 個・視点の状態: {html.escape(rec['viewer_state'] or 'なし')}</li>")
    for sp, fg in out["figures"]["八方尾根"].items():
        lis.append(f"<li><a href='{fg['file']}'>八方尾根 描き始め {sp}%</a> 帯 {fg['bands']} 本(方位の区画 {fg['band_cols']}・"
                   f"うすい雲 {fg['thin_cols']})・山にかかる雲 {fg['clumps']} 個・うすい色の名前 {fg['faded_names']}</li>")
    cnt = out["counts"]
    s35 = out["counts_stage35"]
    crow = "".join(f"<tr><td>{T}%</td><td>{cnt[T]['mountains_ok']}/{cnt[T]['mountains_counted']}</td>"
                   f"<td>{s35['mountains'][T]}/{s35['mountains']['of']}</td><td>{cnt[T]['checks_ok']}/{cnt[T]['checks']}</td>"
                   f"<td>{s35['checks'][T]}/{s35['checks']['of']}</td></tr>" for T in ("30", "50", "70"))
    sky = "".join(f"<tr><td>{html.escape(k)}</td><td>{v['changed']}/{v['cells']}</td><td>{v['changed_ge_30']}</td>"
                  f"<td>{v['mean_increase']}</td><td>{v['max_increase']}</td></tr>" for k, v in out["sky_compare"].items())
    rp5.write_page(os.path.join(VER_OUT, "index.html"), "写真での答え合わせ(段階3.6)",
                   f"<ul>{''.join(lis)}</ul><p><a href='tables.html'>山ごとの表</a>・facts.md・verify.json も同じフォルダ。"
                   "<a href='../../weather2/verify/index.html'>段階3.5 の一覧</a></p>"
                   "<h2>答え合わせの数(段階3.5 と並べて)</h2><table><thead><tr><th>線</th><th>山ごと 3.6</th><th>山ごと 3.5</th>"
                   f"<th>確かめ 3.6</th><th>確かめ 3.5</th></tr></thead><tbody>{crow}</tbody></table>"
                   "<h2>空の色の元の値の変わり方(区画 = 真上 1 + 20/50/100km × 36 方位)</h2><table><thead><tr><th>図・写真</th>"
                   "<th>変わった区画</th><th>30 以上増えた</th><th>平均の増え</th><th>最大の増え</th></tr></thead>"
                   f"<tbody>{sky}</tbody></table>")


# ---------------------------------------------------------------------------
def tomorrow36(m, day, keys=None):
    os.makedirs(TOM_OUT, exist_ok=True)
    r6.use_archive(False)
    hour = f"{day}T08:00"
    out, lis, facts, scenes = {}, [], [f"# 案内文の材料(明日 {day} 8 時・段階3.6)", "", "答え合わせはしていない。" + r.NOTE_NOT + "。", ""], {}
    old35 = {"RAI": "rai_08.html", "KOMA": "koma_08.html"}
    for key, name in r6.TOMORROW_VIEWS:
        parts = r6.load_parts36(key) if (keys is None or key in keys) else None
        if parts is None:
            continue
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        fm = r.figure_mountains(parts)
        sc = r6.compute_scene36(parts["v"]["lat"], parts["v"]["lon"], obs, day, hour, (parts["v"]["lat"], parts["v"]["lon"]), fm)
        missing = sum(1 for x in sc["rows"] if x["summit_cloud"] is None)
        fn = f"{key.lower()}_08.html"
        fg = figure36(parts, sc, os.path.join(TOM_OUT, fn), f"{name}からの展望と雲(明日 {day} 8 時)",
                      f"<p>{html.escape(r.source_text(parts['v']))}。明日 {day} 8 時の予報。<b>答え合わせはしていない。</b>"
                      "<a href='index.html'>一覧へ</a></p>", note_extra="答え合わせはしていない", seed_key=key)
        cloud_sum = sum(c["c"] for b in sc["bands_all"] for c in b["cols"])
        out[key] = dict(fg, name=name, viewer_state=sc["viewer_state"]["text"], n_rows=len(sc["rows"]), no_forecast=missing,
                        band_cloud_sum=round(cloud_sum), sky_compare=sc["sky_compare"])
        scenes[f"{name} 8時"] = sc
        facts += facts36(sc, f"{name} 8時") + [""]
        c2.dump(strip36(sc), os.path.join(TOM_OUT, f"scene_{key.lower()}.json"))
        old = (f" ・ <a href='../../weather2/tomorrow/{old35[key]}'>段階3.5 の同じ視点の図(前の日の明日 8 時)</a>"
               if key in old35 else "")
        lis.append(f"<li>{name}: <a href='{fn}'>段階3.6 の描き方</a>{old} — 帯 {fg['bands']} 本・山にかかる雲 {fg['clumps']} 個・"
                   f"うすい色の名前 {fg['faded_names']}・予報の無い山 {missing}・視点の状態: {html.escape(sc['viewer_state']['text'] or 'なし')}</li>")
    text = "\n".join(facts) + "\n"
    with open(os.path.join(TOM_OUT, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    out["facts_check"] = r.check_facts(text, scenes)
    c2.dump(out, os.path.join(TOM_OUT, "tomorrow.json"))
    rp5.write_page(os.path.join(TOM_OUT, "index.html"), f"明日の雲を重ねた展望図(段階3.6・{day} 8 時)",
                   "<p><b>答え合わせはしていない。</b>段階3.5 の図は、段階3.5 を実行した日の明日(この図の前の日)の 8 時の予報で、"
                   "日も予報の回も違う(描き方の見比べ用)。</p>"
                   f"<ul>{''.join(lis)}</ul>")
    print(json.dumps({k: {kk: v[kk] for kk in ("bands", "clumps", "faded_names", "viewer_state", "no_forecast")}
                      for k, v in out.items() if isinstance(v, dict) and "bands" in v}, ensure_ascii=False, indent=0))
    print("facts_check", out["facts_check"])
    return out
