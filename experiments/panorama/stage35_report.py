"""展望図の実証 段階3.5 第D・E部: 写真での答え合わせの表・図、明日の図(stage35_run.py --verify / --tomorrow から呼ぶ)。

個人の記録(対応表・確かめの決まり・写真の表)は C:/temp からだけ読む。出力は out/panorama/weather2/(commit しない。
out/ の図と表には日付と場所の名前を書いてよい。指示書 1 章 5)。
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
import stage35_clouds as cl  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage3_weather as w  # noqa: E402
import stage2_view as sv  # noqa: E402

VER_OUT = os.path.join(r.OUT, "verify")
TOM_OUT = os.path.join(r.OUT, "tomorrow")
COUNTED = ("見える", "雲がかかる", "雲の下")


def load_json(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def label_mountains(plan_vp, names=None):
    out = []
    for p in plan_vp["points"]:
        if p["kind"] != "label" or (names is not None and p["name"] not in names):
            continue
        out.append({"key": "label:" + p["name"], "label": p["name"], "lat": p["lat"], "lon": p["lon"],
                    "elev_m": p["elev_m"], "az": p["az"], "dist_km": p["dist_km"]})
    return out


def strip(scene):
    """JSON に書く形(予報の生の値・格子の予報を外す)。"""
    s = dict(scene)
    s.pop("grid_fc", None)
    s["sea"] = {f"{d:g}km_{a:g}": v for (d, a), v in scene["sea"].items()}
    s["rows"] = [{k: v for k, v in x.items() if k != "_sea_point_data"} for x in scene["rows"]]
    return s


def write_page(path, title, intro, svg="", footer=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = [f'<div class="scroll">{svg}</div>'] if svg else []
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(d25.page(title, intro, body, len(dw.DEFAULT_BANDS), footer))


def figure(parts, scene, path, title, intro, start_pct=cl.START_PCT, note_extra=""):
    svg, ch, stats = r.render(parts, scene, title, start_pct, note_extra)
    foot = html.escape("© OpenStreetMap contributors(ODbL)。") if parts["v"].get("osm_used") else ""
    write_page(path, title, intro + r.legend35(start_pct) + dw.legend(), svg, foot)
    return {"file": os.path.basename(path), "overlaps": ch["overlaps"], "unplaced": ch["unplaced_big_mid"], "labels_out_of_frame": ch["labels_out_of_frame"],
            "n_names": ch["n_names"], **stats}


def sky_candidates(scene, dir_az, mountain_rows):
    g = scene["grid"]
    a = sk.nearest_grid_az(dir_az)
    i = g["azs"].index(a)
    dir_vals = [g["rows"][k][i] for k in range(4)]
    return sk.single_sky_candidates(g["rows"][0][0], [x["sky"] for x in mountain_rows], dir_vals), dir_vals


def sky_match(v, truth, T):
    if v is None:
        return None
    if truth == "白":
        return v >= T
    if truth == "青":
        return v < T
    return 0 < v < 100


# ---------------------------------------------------------------------------
def verify(m):
    labels = load_json(f.LABELS)
    rules = load_json(r.RULES)
    plan = {p["id"]: p for p in load_json(os.path.join(f.TEMP, "plan35.json"))["plan"]}
    vps = {v["id"]: v for v in m["viewpoints"]}
    rai = plan["RAI"]
    rai_ll = (rai["points"][0]["lat"], rai["points"][0]["lon"])
    out = {"photos": {}, "raiiwa": {}, "figures": {}}
    scenes_for_facts, facts = {}, ["# 案内文の材料(写真での答え合わせ)", "",
                                   "計算から言える事実だけ。雲量はそのままの値(判定の線は使っていない)。" + r.NOTE_NOT + "。", ""]
    tables_html = []
    # ---- 写真ごと(表) ----
    for n, ph in enumerate(labels["photos"], start=1):
        vp = next(v for v in m["viewpoints"] if n in v["photos"])
        pv = plan[vp["id"]]
        hour = f.hours_for(vp["date"], [m["photos"][n - 1]["time"]])[0]
        names = [x["name"] for x in ph["mountains"]]
        mts = label_mountains(pv, names)
        center = rai_ll if pv["grid_from"] == "RAI" else (vp["lat"], vp["lon"])
        sc = r.compute_scene(vp["lat"], vp["lon"], vp["ele_m"], vp["date"], hour, center, mts)
        heading = f"写真 {n}({vp['id']}・{vp['date_label']})"
        dir_az = r.circ_mean([x["az"] for x in mts])
        cands, dir_vals = sky_candidates(sc, dir_az, sc["rows"]) if dir_az is not None else ({}, [])
        # 山ごとの状態
        st = []
        for mt in ph["mountains"]:
            row = next((x for x in sc["rows"] if x["label"] == mt["name"]), None)
            res = {}
            for T in r.THRESHOLDS:
                counted = mt["confidence"] != "低" and mt["state"] in COUNTED and row is not None
                res[str(int(T))] = r.judge_state(row, mt["state"], T) if counted else None
            st.append({"name": mt["name"], "state": mt["state"], "confidence": mt["confidence"],
                       "found": row is not None, "summit_cloud": None if row is None else w.r0(row["summit_cloud"]),
                       "path": None if row is None else (None if row["path"]["max"] is None else w.r0(row["path"]["max"])),
                       "under_sea": None if row is None else row["under_sea"], "match": res})
        ctx = {"scene": sc, "sky_candidates": cands, "day": vp["date"]}
        checks = []
        for k, rule in enumerate(rules["photos"][str(n)]["checks"], start=1):
            checks.append({"k": k, "type": rule["type"],
                           "by_T": {str(int(T)): r.run_rule(rule, ctx, T) for T in r.THRESHOLDS}})
        truth = rules["photos"][str(n)]["sky_truth"]
        sky_cmp = {name: {"value": None if v is None else w.r0(v),
                          "match": {str(int(T)): sky_match(v, truth, T) for T in r.THRESHOLDS}} for name, v in cands.items()}
        out["photos"][str(n)] = {"viewpoint": vp["id"], "date_label": vp["date_label"], "hour_index": hour[-5:],
                                 "viewer": {"cloud": None if sc["viewer"]["cloud"] is None else w.r0(sc["viewer"]["cloud"]),
                                            "elev_m": vp["ele_m"]},
                                 "sea_any": sc["sea_any"], "sea_any_with_underground": sc["sea_any_with_underground"],
                                 "dir_az": None if dir_az is None else round(dir_az, 1),
                                 "dir_sky_4": [None if v is None else w.r0(v) for v in dir_vals],
                                 "mountains": st, "checks": checks, "sky_truth": truth, "sky_candidates": sky_cmp,
                                 "missing": [x["name"] for x in pv["missing"] if x["name"] in names]}
        scenes_for_facts[heading] = sc
        facts += r.fact_lines(sc, heading) + [""]
        tables_html.append(r.scene_table(sc, heading + f" {hour[-5:]}", dir_az))
        c2.dump(strip(sc), os.path.join(VER_OUT, f"scene_photo{n}.json"))
    # ---- 雷岩(図: 時刻 1・2 と写真 6 の時刻) ----
    parts = r.load_parts("RAI")
    ver = load_json(f.VERIFY)
    rai_hours = [(f"時刻 {k}", f.hours_for(ver["date"], [t["time"]])[0], str(k)) for k, t in enumerate(ver["times"], start=1)]
    p6 = m["photos"][5]
    rai_hours.append(("写真 6 の時刻", f.hours_for(p6["date"], [p6["time"]])[0], None))
    obs = parts["viewer"]["ele_m"] + sv.EYE_M
    fig_mts = r.figure_mountains(parts)
    for name, hour, rk in rai_hours:
        sc = r.compute_scene(parts["v"]["lat"], parts["v"]["lon"], obs, ver["date"], hour, rai_ll, fig_mts)
        heading = f"雷岩 {name}"
        fuji = next((x for x in sc["rows"] if x["label"] == "富士山"), None)
        cands, dir_vals = sky_candidates(sc, fuji["az"], [fuji])
        rec = {"hour": hour[-5:], "viewer_cloud": None if sc["viewer"]["cloud"] is None else w.r0(sc["viewer"]["cloud"]),
               "sea_any": sc["sea_any"], "n_rows": len(sc["rows"]), "dir_sky_4": [None if v is None else w.r0(v) for v in dir_vals],
               "summit_ge": {str(int(T)): [x["label"] for x in sc["rows"] if x["summit_cloud"] is not None and x["summit_cloud"] >= T]
                             for T in r.THRESHOLDS}}
        if rk:
            ctx = {"scene": sc, "sky_candidates": cands, "day": ver["date"]}
            rec["checks"] = [{"k": k, "type": rule["type"], "by_T": {str(int(T)): r.run_rule(rule, ctx, T) for T in r.THRESHOLDS}}
                             for k, rule in enumerate(rules["raiiwa"][rk]["checks"], start=1)]
            truth = rules["raiiwa"][rk]["sky_truth"]
            rec["sky_truth"] = truth
            rec["sky_candidates"] = {nm: {"value": None if v is None else w.r0(v),
                                          "match": {str(int(T)): sky_match(v, truth, T) for T in r.THRESHOLDS}}
                                     for nm, v in cands.items()}
        fn = f"raiiwa_{hour[-5:-3]}.html"
        rec["figure"] = figure(parts, sc, os.path.join(VER_OUT, fn), f"雷岩からの展望と雲({ver['date']} {hour[-5:]}・{name})",
                               f"<p>{html.escape(r.source_text(parts['v']))}。{ver['date']} {hour[-5:]} の予報(過去の日を start_date で取得。"
                               "当時に出ていた予報そのものではない)。<a href='index.html'>一覧へ</a></p>")
        out["raiiwa"][name] = rec
        scenes_for_facts[heading] = sc
        facts += r.fact_lines(sc, heading) + [""]
        tables_html.append(r.scene_table(sc, heading + f" {hour[-5:]}", fuji["az"]))
        c2.dump(strip(sc), os.path.join(VER_OUT, f"scene_raiiwa_{hour[-5:-3]}.json"))
    # ---- 八方尾根(図 1 時点 + 描き始め 5/10/20%) ----
    p2 = r.load_parts("P2")
    vp2 = vps["P2"]
    hour2 = f.hours_for(vp2["date"], vp2["times"])[0]
    obs2 = p2["viewer"]["ele_m"] + sv.EYE_M
    fm2 = r.figure_mountains(p2)
    figs2 = {}
    for sp in cl.START_CHOICES:
        sc2 = r.compute_scene(vp2["lat"], vp2["lon"], obs2, vp2["date"], hour2, (vp2["lat"], vp2["lon"]), fm2, sp)
        fn = f"happo_{hour2[-5:-3]}_start{int(sp):02d}.html"
        figs2[str(int(sp))] = figure(p2, sc2, os.path.join(VER_OUT, fn),
                                     f"八方尾根からの展望と雲({vp2['date']} {hour2[-5:]}・描き始め {sp:g}%)",
                                     f"<p>{html.escape(r.source_text(p2['v']))}(写真 2・3 の地点)。{vp2['date']} {hour2[-5:]} の予報"
                                     "(過去の日を start_date で取得。当時に出ていた予報そのものではない)。描き始めの雲量 5%・10%・20% の見比べ: "
                                     + "・".join(f"<a href='happo_{hour2[-5:-3]}_start{int(x):02d}.html'>{x:g}%</a>" for x in cl.START_CHOICES)
                                     + "。<a href='index.html'>一覧へ</a></p>", sp)
        if sp == cl.START_PCT:
            scenes_for_facts["八方尾根 図"] = sc2
            facts += r.fact_lines(sc2, "八方尾根 図") + [""]
            tables_html.append(r.scene_table(sc2, f"八方尾根 図の山 {hour2[-5:]}"))
            c2.dump(strip(sc2), os.path.join(VER_OUT, "scene_happo.json"))
    out["figures"]["八方尾根"] = figs2
    # 雷岩の描き始め 5/10/20%(時刻 2)
    figsr = {}
    h2 = rai_hours[1][1]
    for sp in cl.START_CHOICES:
        sc = r.compute_scene(parts["v"]["lat"], parts["v"]["lon"], obs, ver["date"], h2, rai_ll, fig_mts, sp)
        fn = f"raiiwa_{h2[-5:-3]}_start{int(sp):02d}.html"
        figsr[str(int(sp))] = figure(parts, sc, os.path.join(VER_OUT, fn), f"雷岩からの展望と雲({ver['date']} {h2[-5:]}・描き始め {sp:g}%)",
                                     "<p>描き始めの雲量の見比べ。<a href='index.html'>一覧へ</a></p>", sp)
    out["figures"]["雷岩 時刻 2"] = figsr
    # ---- facts.md と表 ----
    text = "\n".join(facts) + "\n"
    with open(os.path.join(VER_OUT, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    out["facts_check"] = r.check_facts(text, scenes_for_facts)
    out["facts_sections"] = len(scenes_for_facts)
    write_page(os.path.join(VER_OUT, "tables.html"), "写真での答え合わせ 山ごとの表", "".join(tables_html))
    c2.dump(out, os.path.join(VER_OUT, "verify.json"))
    write_index_verify(out, m)
    print(json.dumps({"facts_check": out["facts_check"], "sections": out["facts_sections"]}, ensure_ascii=False))
    return out


def yn(v):
    return "—" if v is None else ("○" if v else "×")


def write_index_verify(out, m):
    lis = []
    for k, rec in out["raiiwa"].items():
        lis.append(f"<li><a href='{rec['figure']['file']}'>雷岩 {html.escape(k)}({rec['hour']})</a>"
                   f" 雲 {rec['figure']['drawn']} 個・雲海 {rec['figure']['sea_drawn']} 面</li>")
    for sp, fg in out["figures"]["八方尾根"].items():
        lis.append(f"<li><a href='{fg['file']}'>八方尾根 描き始め {sp}%</a> 雲 {fg['drawn']} 個・雲海 {fg['sea_drawn']} 面"
                   f"(手前に隠れる {fg['sea_hidden']}・枠の外 {fg['sea_out_of_frame']}・地面の下 {fg['sea_underground_skipped']})</li>")
    for sp, fg in out["figures"]["雷岩 時刻 2"].items():
        lis.append(f"<li><a href='{fg['file']}'>雷岩 時刻 2 描き始め {sp}%</a> 雲 {fg['drawn']} 個</li>")
    rows = []
    for n, p in out["photos"].items():
        ms = "".join(f"<tr><td>写真 {n}</td><td>{html.escape(x['name'])}</td><td>{html.escape(x['state'])}</td><td>{x['confidence']}</td>"
                     f"<td>{'—' if x['summit_cloud'] is None else str(x['summit_cloud']) + '%'}</td>"
                     f"<td>{'—' if x['path'] is None else str(x['path']) + '%'}</td><td>{yn(x['under_sea'])}</td>"
                     + "".join(f"<td>{yn(x['match'][t])}</td>" for t in ("30", "50", "70")) + "</tr>" for x in p["mountains"])
        rows.append(ms)
    tbl = ("<table><thead><tr><th>写真</th><th>山</th><th>写真の状態</th><th>確かさ</th><th>山頂の高さの雲量</th><th>途中の雲</th>"
           "<th>雲の下</th><th>30%</th><th>50%</th><th>70%</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
    write_page(os.path.join(VER_OUT, "index.html"), "写真での答え合わせ(段階3.5)",
               f"<ul>{''.join(lis)}</ul><p><a href='tables.html'>山ごとの表</a>・facts.md・verify.json も同じフォルダ。</p>"
               "<p>山ごとの状態(○ 合う・× 合わない・— 数えない(確かさ低・手前に隠れる・判別できない・位置が分からない))</p>" + tbl)


# ---------------------------------------------------------------------------
def tomorrow(m, day):
    os.makedirs(TOM_OUT, exist_ok=True)
    hour = f"{day}T08:00"
    out, lis, facts, scenes = {}, [], [f"# 案内文の材料(明日 {day} 8 時)", "", "答え合わせはしていない。" + r.NOTE_NOT + "。", ""], {}
    for key, name, old in (("RAI", "雷岩", "raiiwa_08_plan3.html"), ("KOMA", "木曽駒ヶ岳", "m008_08.html")):
        parts = r.load_parts(key)
        if parts is None:
            continue
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        fm = r.figure_mountains(parts)
        sc = r.compute_scene(parts["v"]["lat"], parts["v"]["lon"], obs, day, hour, (parts["v"]["lat"], parts["v"]["lon"]), fm)
        missing = sum(1 for x in sc["rows"] if x["summit_cloud"] is None)
        fn = f"{key.lower()}_08.html"
        fg = figure(parts, sc, os.path.join(TOM_OUT, fn), f"{name}からの展望と雲(明日 {day} 8 時)",
                    f"<p>{html.escape(r.source_text(parts['v']))}。明日 {day} 8 時の予報。<b>答え合わせはしていない。</b>"
                    "<a href='index.html'>一覧へ</a></p>", note_extra="答え合わせはしていない")
        out[key] = dict(fg, viewer_cloud=None if sc["viewer"]["cloud"] is None else w.r0(sc["viewer"]["cloud"]),
                        sea_any=sc["sea_any"], n_rows=len(sc["rows"]), no_forecast=missing)
        scenes[f"{name} 8時"] = sc
        facts += r.fact_lines(sc, f"{name} 8時") + [""]
        c2.dump(strip(sc), os.path.join(TOM_OUT, f"scene_{key.lower()}.json"))
        old_path = f"../../weather/tomorrow/{old}"
        lis.append(f"<li>{name}: <a href='{fn}'>新しい描き方(雲・空の 4 段)</a> ・ <a href='{old_path}'>段階3 の同じ視点の図"
                   f"({'案 3' if key == 'RAI' else '案 1(段階3 で案 3 は雷岩だけ)'})</a>"
                   f" — 雲 {fg['drawn']} 個・雲海 {fg['sea_drawn']} 面・予報の無い山 {missing}</li>")
    text = "\n".join(facts) + "\n"
    with open(os.path.join(TOM_OUT, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    out["facts_check"] = r.check_facts(text, scenes)
    c2.dump(out, os.path.join(TOM_OUT, "tomorrow.json"))
    write_page(os.path.join(TOM_OUT, "index.html"), f"明日の雲を重ねた展望図(段階3.5・{day} 8 時)",
               "<p>答え合わせはしていない。段階3 の図は、段階3 を実行した日の翌日 8 時の予報(同じ日・同じ時刻)。"
               "段階3 の図の明日の予報と、ここで取り直した予報は、取った時刻が違う(予報の回が違うことがある)。</p>"
               f"<ul>{''.join(lis)}</ul>")
    print(json.dumps(out, ensure_ascii=False, default=str)[:1500])
    return out
