"""展望図の実証 段階3.7 5.2・6 章の後半: 92 日より古い写真(weather_labels_2.json の 8 枚)の予報を、過去の予報の API から取り、
答え合わせの表を作る。図は 2 つの視点(写真 5・写真 8)だけ。

使い方(リポジトリのルートで。重い処理は 1 つずつ前面で):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_old.py --estimate
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_old.py --parts O5      # 図の地形(重い。1 つずつ)
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_old.py --fetch
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage37_old.py --report

個人の記録(写真のファイル名の日付・時刻・緯度経度、表、確かめの決まり)は C:/temp からだけ、実行のときに読む。
このコードには日付・時刻・緯度経度を書かない(「写真 1〜8」「視点 O1〜」)。
予報: historical-forecast-api.open-meteo.com、MSM だけ・段階3.5 と同じ変数(雲と視程)・その 1 日だけ(start_date = end_date)。
保存は cache/panorama/weather/hist37/ と、同じものを C:/temp/panorama-weather/archive-old/ へ。
通信の上限: 1,100 回・重さの合計 2,300(台帳 ledger37.json の「5.2」の行で数える)。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import pickle
import shutil
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import mountain_weather_core as core  # noqa: E402
import stage2_common as c2  # noqa: E402
import stage2_view as sv  # noqa: E402
import stage35_fetch as f  # noqa: E402
import stage35_report as rp5  # noqa: E402
import stage35_run as r  # noqa: E402
import stage35_sky as sk  # noqa: E402
import stage36_old as o6  # noqa: E402
import stage37_report as rp7  # noqa: E402
import stage37_run as r7  # noqa: E402
import stage3_weather as w  # noqa: E402

LABELS2 = "C:/temp/peakfinder/weather_labels_2.json"
RULES2 = os.path.join(f.TEMP, "check_rules_2.json")
HIST_DIR = os.path.join(w.WEATHER_DIR, "hist37")
ARCHIVE_OLD = o6.ARCHIVE_OLD
PARTS_DIR = os.path.join(r7.OUT, "_parts")
OUT_OLD = os.path.join(rp7.VER_OUT, "old")
CALL_LIMIT = 1100
WEIGHT_LIMIT = 2300.0
SAME_PLACE_M = 500.0           # 同じ日・500m 以内は 1 つの視点(指示書 5.2「同じ日・同じ場所の 2 枚は 1 つの視点」)
FIGURE_PHOTOS = (5, 8)         # 図を作る写真(入笠山・棒ノ折山)
COUNTED = ("見える", "雲がかかる", "雲で見えない", "雲の下")
PURPOSE = "5.2"


# ---------------------------------------------------------------------------
def load_old():
    with open(LABELS2, encoding="utf-8") as fh:
        labels = json.load(fh)
    photos = []
    for n, ph in enumerate(labels["photos"], start=1):
        p = f.parse_photo_name(ph["file"])
        p.update({"n": n, "viewer_ele_m": float(ph["viewer_ele_m"])})
        photos.append(p)
    groups = f.group_viewpoints(photos, SAME_PLACE_M)
    vps = []
    for i, g in enumerate(groups, start=1):
        ph = [p for p in photos if p["n"] in g["photos"]]
        vps.append({"id": f"O{g['photos'][0]}", "photos": g["photos"], "date": g["date"], "lat": g["lat"], "lon": g["lon"],
                    "ele_m": ph[0]["viewer_ele_m"], "times": sorted({p["time"] for p in ph})})
    return labels, photos, vps


def plan_old(labels, vps):
    import stage1_daibosatsu as s1
    gsi, _ = s1.load_gsi()
    plan = []
    for vp in vps:
        rows = []
        for n in vp["photos"]:
            for mt in labels["photos"][n - 1]["mountains"]:
                if (mt["name"], mt["ele_m"]) not in rows:
                    rows.append((mt["name"], mt["ele_m"]))
        pts, missing = f.viewpoint_points(vp, gsi, rows)
        fig = []
        if any(n in FIGURE_PHOTOS for n in vp["photos"]):
            parts = load_parts(vp["id"])
            if parts is not None:
                fig = [{"kind": "figure", "lat": q["lat"], "lon": q["lon"], "elev_m": q["elev_m"]}
                       for q in parts["points"].values()]
        plan.append({"id": vp["id"], "date": vp["date"], "points": pts + fig, "missing": missing,
                     "n_figure_points": len(fig)})
    return plan


def hist_path(lat, lon, day):
    return os.path.join(HIST_DIR, f"hist_jma_msm_{w.point_key(lat, lon)}_d{day}.json")


def have(lat, lon, day):
    return os.path.exists(hist_path(lat, lon, day)) or os.path.exists(o6.hist_path(lat, lon, day))


def estimate(plan):
    seen, n = set(), 0
    for vp in plan:
        for p in vp["points"]:
            k = (w.point_key(p["lat"], p["lon"]), vp["date"])
            if k in seen:
                continue
            seen.add(k)
            n += not have(p["lat"], p["lon"], vp["date"])
    wt = core.request_weight(f.params_for(0.0, 0.0, "jma_msm", "2000-01-01"))
    return {"points": len(seen), "calls": n, "weight": round(n * wt, 1), "weight_per_call": wt}


def used(led):
    calls = [c for c in led.d["calls"] if str(c.get("purpose", "")).startswith(PURPOSE)]
    return sum(c["attempts"] for c in calls), sum(c["attempts"] * c["weight"] for c in calls)


def fetch_point(lat, lon, day, led):
    p = hist_path(lat, lon, day)
    if os.path.exists(p):
        return "保存済み"
    po = o6.hist_path(lat, lon, day)
    if os.path.exists(po):
        os.makedirs(HIST_DIR, exist_ok=True)
        shutil.copy2(po, p)
        return "保存済み(archive-old)"
    params = f.params_for(lat, lon, "jma_msm", day)
    wt = core.request_weight(params)
    n0, w0 = used(led)
    if n0 + core.MAX_RETRIES > CALL_LIMIT or w0 + wt * core.MAX_RETRIES > WEIGHT_LIMIT:
        raise w.StopWeather(f"5.2 の上限に近い(今 {n0} 回・重さ {w0:.0f})")
    before = core.open_meteo_run_stats().requests
    key = w.point_key(lat, lon)
    try:
        resp = core.get_with_retry(o6.HIST_URL, params)
    except core.OpenMeteoRateLimitError as e:
        led.add(core.open_meteo_run_stats().requests - before, wt, f"429 {e.kind}", PURPOSE, "jma_msm", key, day)
        if e.kind in ("hourly", "daily", "unknown") or e.exhausted_minutely:
            raise w.StopWeather(f"Open-Meteo の利用上限(種類 {e.kind})")
        return "429"
    except Exception as e:  # noqa: BLE001
        led.add(max(1, core.open_meteo_run_stats().requests - before), wt, f"失敗 {type(e).__name__}", PURPOSE,
                "jma_msm", key, day)
        return "失敗"
    led.add(core.open_meteo_run_stats().requests - before, wt, resp.status_code, PURPOSE, "jma_msm", key, day)
    if resp.status_code != 200:
        return str(resp.status_code)
    data = resp.json()
    data["_fetched_at"] = datetime.now().isoformat(timespec="seconds")
    data["_api"] = "historical-forecast-api"
    os.makedirs(HIST_DIR, exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.makedirs(ARCHIVE_OLD, exist_ok=True)
    if not os.path.exists(po):
        shutil.copy2(p, po)
    return "200"


def fetch_all(plan):
    core.configure_open_meteo_pacing(True)
    led = f.Ledger35(r7.LEDGER37)
    res = {}
    fails = 0
    try:
        for vp in plan:
            st = {}
            for p in vp["points"]:
                s = fetch_point(p["lat"], p["lon"], vp["date"], led)
                st[s] = st.get(s, 0) + 1
                fails = fails + 1 if s in ("失敗", "429") else 0
                if fails >= 5:
                    raise w.StopWeather("続けて 5 回失敗")
            res[vp["id"]] = st
            print(vp["id"], st, "5.2 の合計", used(led), flush=True)
    except w.StopWeather as e:
        res["_stopped"] = str(e)
        print("止めた(T3):", e)
    n, wt = used(led)
    res["_used"] = {"calls": n, "weight": round(wt, 1)}
    return res


def get_fc_hist(lat, lon, day, hours, ledger=None, purpose="", use_stage3=True):
    for p in (hist_path(lat, lon, day), o6.hist_path(lat, lon, day)):
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            if not (d.get("hourly") or {}).get("time"):
                return None
            out = f.merge35(d, None)
            out["_source"] = "過去の予報の API"
            return out
    return None


# ---------------------------------------------------------------------------
# 図の地形(写真 5・写真 8 の視点だけ)
# ---------------------------------------------------------------------------
def viewer_def_old(key, m=None):
    _, _, vps = load_old()
    vp = next(v for v in vps if v["id"] == key)
    return {"id": key, "kind": "photo", "lat": vp["lat"], "lon": vp["lon"], "name": key, "label": key, "source": "photo"}


def compute_parts_old(key):
    r.viewer_def = viewer_def_old
    r.PARTS_DIR = PARTS_DIR
    r.compute_parts(key, None)


def load_parts(key):
    p = os.path.join(PARTS_DIR, f"{key}.pkl")
    if not os.path.exists(p):
        return None
    with open(p, "rb") as fh:
        return pickle.load(fh)


# ---------------------------------------------------------------------------
# 答え合わせ(6 章の後半)
# ---------------------------------------------------------------------------
def judge2(row, state, T):
    """返り値: (True / False / None, どちらで当たったか)。"""
    sc = row.get("summit_cloud")
    pc = (row.get("path") or {}).get("max")
    if state == "見える":
        if sc is None:
            return None, ""
        return (sc < T and (pc is None or pc < T)), ""
    if state == "雲がかかる":
        return (None, "") if sc is None else (sc >= T, "")
    if state == "雲で見えない":
        if sc is None and pc is None:
            return None, ""
        by_s = sc is not None and sc >= T
        by_p = pc is not None and pc >= T
        return (by_s or by_p), ("山頂" if by_s else "") + ("・" if by_s and by_p else "") + ("途中" if by_p else "")
    if state == "雲の下":
        return r.under_sea_T(row, T), ""
    return None, ""


def visibility_at(fc_list):
    out = []
    for name, fc, hour in fc_list:
        i = r.idx_of(fc, hour)
        v = None if i is None else (fc.get("visibility") or [None] * (i + 1))[i]
        out.append((name, v))
    return out


def run_rule2(rule, ctx, T):
    sc = ctx["scene"]
    rows = {x["label"]: x for x in sc["rows"]}
    t = rule["type"]

    def res(ok, why):
        return ("確かめられない" if ok is None else ("合った" if ok else "合わなかった")), why
    if t == "visible":
        got = [(n, judge2(rows[n], "見える", T)[0]) for n in rule["names"] if n in rows]
        got = [(n, v) for n, v in got if v is not None]
        if not got:
            return res(None, "山の予報が無い")
        why = "・".join(f"{n} 山頂 {r.fmt(rows[n]['summit_cloud'])}・途中 {r.fmt(rows[n]['path']['max'])}" for n, _ in got)
        return res(all(v for _, v in got), why)
    if t == "hidden_by_cloud":
        got = [(n, *judge2(rows[n], "雲で見えない", T)) for n in rule["names"] if n in rows]
        got = [g for g in got if g[1] is not None]
        if not got:
            return res(None, "山の予報が無い")
        return res(all(g[1] for g in got), "・".join(f"{n} {'当たり(' + by + ')' if ok else '外れ'}" for n, ok, by in got))
    if t == "sky_all_rows":
        g = sc["grid"]
        a = sk.nearest_grid_az(ctx["dir_az"])
        i = g["azs"].index(a)
        vals = [g["rows"][k][i] for k in range(4)]
        if any(v is None for v in vals):
            return res(None, "空の値が無い")
        ok = all((v < T) if rule["expect"] == "青" else (v >= T) for v in vals)
        return res(ok, "その方角の 4 段 " + "・".join(r.fmt(v) for v in vals))
    if t == "sea":
        out = r.run_rule({"type": "sea", "expect": rule["expect"]}, ctx, T)
        return out
    if t == "viewer_cloud_base":
        fc = r.get_fc(ctx["viewer_ll"][0], ctx["viewer_ll"][1], ctx["day"], [sc["hour"]])
        b = r.cloud_base(fc, r.idx_of(fc, sc["hour"]), T)
        if b is None:
            return res(None, f"視点の点で雲量 ≥ {T:g}% の高さが 5000m までに無い")
        return res(b >= rule["lo"], f"視点の点の雲の底の目安 {b:.0f}m")
    if t == "haze":
        vis = ctx.get("visibility") or []
        vals = [v for _, v in vis if v is not None]
        return ("確かめられない", "かすみ(雲の当たり外れには数えない)。視程の予報: "
                + ("値なし(MSM の応答に視程が無い)" if not vals else "・".join(f"{n} {v:.0f}m" for n, v in vis if v is not None)))
    return r.run_rule(rule, ctx, T)


def report(m_unused=None):
    labels, photos, vps = load_old()
    rules = json.load(open(RULES2, encoding="utf-8"))
    plan = {p["id"]: p for p in plan_old(labels, vps)}
    r.get_fc = get_fc_hist
    os.makedirs(OUT_OLD, exist_ok=True)
    out = {"photos": {}, "figures": {}}
    tables, facts = [], ["# 古い写真の答え合わせ(段階3.7)", "", "過去の予報の API(MSM)。" + r.NOTE_NOT + "。", ""]
    for ph in photos:
        n = ph["n"]
        vp = next(v for v in vps if n in v["photos"])
        lab = labels["photos"][n - 1]
        hour = f.hours_for(vp["date"], [ph["time"]])[0]
        mts = rp5.label_mountains(plan[vp["id"]], [x["name"] for x in lab["mountains"]])
        sc = r7.compute_scene37(vp["lat"], vp["lon"], vp["ele_m"], vp["date"], hour, (vp["lat"], vp["lon"]), mts)
        vsum = sc["viewer"]["summary"]
        has_levels = bool(vsum and vsum["levels"])
        dir_az = r.circ_mean([x["az"] for x in mts]) if mts else 0.0
        cands, dir_vals = rp5.sky_candidates(sc, dir_az, sc["rows"])
        gaz = sk.nearest_grid_az(dir_az)
        gll = {(g["dist_km"], g["az"]): (g["lat"], g["lon"]) for g in f.grid_points(vp["lat"], vp["lon"])}
        fcs = [(f"{d:g}km", r.get_fc(*gll[(d, gaz)], vp["date"], [hour]), hour) for d in f.GRID_DISTS_KM]
        haze_names = [x["name"] for x in lab["mountains"] if x["state"] == "かすみで見えない"]
        fcs += [(x["label"], r.get_fc(x["lat"], x["lon"], vp["date"], [hour]), hour) for x in sc["rows"] if x["label"] in haze_names]
        ctx = {"scene": sc, "sky_candidates": cands, "day": vp["date"], "dir_az": dir_az,
               "viewer_ll": (vp["lat"], vp["lon"]), "visibility": visibility_at(fcs)}
        mrows = []
        for mt in lab["mountains"]:
            row = next((x for x in sc["rows"] if x["label"] == mt["name"]), None)
            counted = mt["confidence"] != "低" and mt["state"] in COUNTED and row is not None and has_levels
            res = {}
            for T in r.THRESHOLDS:
                ok, by = judge2(row, mt["state"], T) if counted else (None, "")
                res[str(int(T))] = [ok, by]
            mrows.append({"name": mt["name"], "state": mt["state"], "confidence": mt["confidence"], "found": row is not None,
                          "summit_cloud": None if row is None or row["summit_cloud"] is None else w.r0(row["summit_cloud"]),
                          "path": None if row is None or row["path"]["max"] is None else w.r0(row["path"]["max"]),
                          "sea_top": None if row is None or row["sea_top"] is None else round(row["sea_top"]),
                          "elev_m": None if row is None else row["elev_m"], "match": res})
        checks = []
        for k, rule in enumerate(rules["photos"][str(n)]["checks"], start=1):
            checks.append({"k": k, "text": lab["expected_checks"][k - 1], "type": rule["type"],
                           "by_T": {str(int(T)): (run_rule2(rule, ctx, T) if has_levels or rule["type"] in ("sky", "haze")
                                                  else ("確かめられない", "高さごとの雲量なし"))
                                    for T in r.THRESHOLDS}})
        sea_cols = [(sb["D_m"] / 1000.0, [c["top"] for rn in sb["runs"] for c in rn["cols"]]) for sb in sc["sea_bands"]]
        out["photos"][str(n)] = {"viewpoint": vp["id"], "hour": hour[-5:], "has_levels": has_levels,
                                 "viewer_state": sc["viewer_state"]["text"],
                                 "viewer_cloud": None if sc["viewer"]["cloud"] is None else w.r0(sc["viewer"]["cloud"]),
                                 "sky_overhead": sc["grid"]["rows"][0][0], "dir_az": round(dir_az), "dir_sky_4": dir_vals,
                                 "sky_candidates": cands, "mountains": mrows, "checks": checks,
                                 "visibility": ctx["visibility"], "missing": plan[vp["id"]]["missing"],
                                 "sea_by_boundary": [(d, round(min(t)), round(max(t)), len(t)) for d, t in sea_cols if t],
                                 "viewer_levels": None if not vsum else [(round(a), w.r0(c), h) for a, c, h, _ in vsum["levels"]],
                                 "low_mid_high": None if not vsum else [vsum["total"], vsum["low"], vsum["mid"], vsum["high"]]}
        heading = f"写真 {n}({vp['id']})"
        tables.append(f"<p>{'高さごとの雲量なし(低層・中層・高層の雲量だけ)' if not has_levels else ''}</p>"
                      + r.scene_table(sc, heading + f" {hour[-5:]}", dir_az))
        facts += rp7.facts37(sc, heading) + [""]
    out["counts"] = counts(out)
    rp5.write_page(os.path.join(OUT_OLD, "tables.html"), "古い写真の答え合わせ 山ごとの表(段階3.7)", "".join(tables))
    with open(os.path.join(OUT_OLD, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(facts) + "\n")
    # ---- 図(写真 5・写真 8 の視点) ----
    for n in FIGURE_PHOTOS:
        vp = next(v for v in vps if n in v["photos"])
        parts = load_parts(vp["id"])
        if parts is None:
            out["figures"][vp["id"]] = "地形が無い(作っていない)"
            continue
        hour = f.hours_for(vp["date"], [photos[n - 1]["time"]])[0]
        states = rp7.make_states(vp["date"], r7.DEFAULT_HOURS, [hour])
        obs = parts["viewer"]["ele_m"] + sv.EYE_M
        scenes = rp7.scene_set((vp["lat"], vp["lon"]), vp["date"], states, obs, (vp["lat"], vp["lon"]), r.figure_mountains(parts))
        fg = rp7.figure37(parts, scenes, states, r7.state_of(hour), os.path.join(OUT_OLD, f"photo{n}.html"),
                          f"写真 {n} の視点からの展望と雲({vp['date']})",
                          f"<p>{html.escape(r.source_text(parts['v']))}。{vp['date']} の予報(過去の予報の API・MSM。"
                          "当時に出ていた予報の写し)。最初に押されているのは写真の時刻。<a href='index.html'>一覧へ</a></p>",
                          r7.sunrise_from_main_cache(vp["lat"], vp["lon"], vp["date"]), seed_key=vp["id"])
        out["figures"][vp["id"]] = {k: fg[k] for k in ("file", "size", "default", "notes")}
        out["figures"][vp["id"]]["stats_default"] = fg["stats"].get(fg["default"])
        sc0 = scenes.get(fg["default"])
        if sc0:
            out["figures"][vp["id"]]["rows"] = [{"label": x["label"], "elev_m": x["elev_m"], "dist_km": round(x["dist_km"], 1),
                                                 "az": round(x["az"]), "summit_cloud": None if x["summit_cloud"] is None
                                                 else w.r0(x["summit_cloud"]), "hide": w.r0(x["hide_amount"]),
                                                 "path": None if x["path"]["max"] is None else w.r0(x["path"]["max"])}
                                                for x in sorted(sc0["rows"], key=lambda x: x["az"])]
            out["figures"][vp["id"]]["viewer_state"] = sc0["viewer_state"]["text"]
            out["figures"][vp["id"]]["sea"] = [(sb["D_m"] / 1000.0, len([c for rn in sb["runs"] for c in rn["cols"]]),
                                                sorted({round(c["top"]) for rn in sb["runs"] for c in rn["cols"]})[:6])
                                               for sb in sc0["sea_bands"]]
    c2.dump(out, os.path.join(OUT_OLD, "old37.json"))
    write_index(out)
    print(json.dumps(out["counts"], ensure_ascii=False))
    return out


def counts(out):
    res = {}
    for T in ("30", "50", "70"):
        ms = [x["match"][T][0] for p in out["photos"].values() for x in p["mountains"]]
        ch = [c["by_T"][T][0] for p in out["photos"].values() for c in p["checks"]]
        res[T] = {"mountains_ok": sum(m is True for m in ms), "mountains_counted": sum(m is not None for m in ms),
                  "checks_ok": sum(c == "合った" for c in ch), "checks_ng": sum(c == "合わなかった" for c in ch),
                  "checks_unknown": sum(c == "確かめられない" for c in ch), "checks": len(ch)}
    return res


def write_index(out):
    rows = []
    for n, p in out["photos"].items():
        for c in p["checks"]:
            rows.append(f"<tr><td>写真 {n}</td><td>{html.escape(c['text'])}</td>"
                        + "".join(f"<td>{html.escape(c['by_T'][T][0])}<br><small>{html.escape(c['by_T'][T][1])}</small></td>"
                                  for T in ("30", "50", "70")) + "</tr>")
    mrows = []
    for n, p in out["photos"].items():
        for x in p["mountains"]:
            mrows.append(f"<tr><td>写真 {n}</td><td>{html.escape(x['name'])}</td><td>{x['state']}</td><td>{x['confidence']}</td>"
                         f"<td>{r.fmt(x['summit_cloud'])}</td><td>{r.fmt(x['path'])}</td>"
                         + "".join(f"<td>{'—' if x['match'][T][0] is None else ('合った' if x['match'][T][0] else '合わなかった')}"
                                   f"{('(' + x['match'][T][1] + ')') if x['match'][T][1] else ''}</td>" for T in ("30", "50", "70"))
                         + "</tr>")
    figs = "".join(f"<li><a href='{v['file']}'>{k}</a></li>" for k, v in out["figures"].items() if isinstance(v, dict))
    rp5.write_page(os.path.join(OUT_OLD, "index.html"), "古い写真の答え合わせ(段階3.7)",
                   f"<ul>{figs}</ul><p><a href='tables.html'>山ごとの表</a>・facts.md・old37.json。</p>"
                   "<h2>確かめの項目</h2><table><thead><tr><th>写真</th><th>項目</th><th>30%</th><th>50%</th><th>70%</th></tr></thead>"
                   f"<tbody>{''.join(rows)}</tbody></table><h2>山ごと</h2><table><thead><tr><th>写真</th><th>山</th><th>写真の状態</th>"
                   "<th>確かさ</th><th>山頂の雲量</th><th>途中の雲</th><th>30%</th><th>50%</th><th>70%</th></tr></thead>"
                   f"<tbody>{''.join(mrows)}</tbody></table>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--parts", default=None)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.parts:
        compute_parts_old(args.parts)
        return
    labels, photos, vps = load_old()
    plan = plan_old(labels, vps)
    if args.estimate or args.fetch:
        est = estimate(plan)
        print("視点", [(v["id"], v["photos"]) for v in vps], "見つからない山", {p["id"]: [x["name"] for x in p["missing"]] for p in plan})
        print("見積もり", est, "図の山の点", {p["id"]: p["n_figure_points"] for p in plan})
        led = f.Ledger35(r7.LEDGER37)
        n0, w0 = used(led)
        if args.fetch:
            if n0 + est["calls"] > CALL_LIMIT or w0 + est["weight"] > WEIGHT_LIMIT:
                print("上限を超える見込みなので取らない(格子を減らす手順へ)")
                return
            res = fetch_all(plan)
            c2.dump(res, os.path.join(f.TEMP, "stage37_old_fetch.json"))
            print(json.dumps(res, ensure_ascii=False))
    if args.report:
        report()


if __name__ == "__main__":
    main()
