"""展望図の実証 段階1.5 第2部: 材料に無い山の座標を国土地理院の地名検索で補い、登山地図の展望図と答え合わせする。

使い方(リポジトリのルートで):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_part2.py [--data-dir C:/temp/daibosatsu] [--no-fetch]

入力(読むだけ・リポジトリに入れない):
  --data-dir の labels JSON・GPX・登山地図の展望図の表(map_labels_raiiwa_west.json。山名の一覧はこのファイルからだけ読む)、
  cache/panorama/gsi_1003/、段階1の out/panorama/daibosatsu/check_*.json
通信: 地名検索(gsi_search.py。台帳つき、合計 80 回まで)と、標高タイル(段階1.5 の合計 200 枚まで)。
出力: out/panorama/daibosatsu/stage15/supplement.json・map_check.json・combined_sources.json/.md・photo_recheck.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage15_common as c  # noqa: E402
import visibility as vis  # noqa: E402
import geometry as g  # noqa: E402
import gsi_search as gs  # noqa: E402
import stage1_daibosatsu as s1  # noqa: E402

PRIMARY_CFG = "z14near_fine_skip30"
PRIMARY_HEIGHT = "z14"
PRIMARY_METHOD = "frac_5pct"     # 第1部の候補のうち、判定できない山が出ず、富士山が大きく出るもの(決定ではない。仮)
REPORT_METHODS = ("stage1_300m", "fixed_3km", "frac_5pct", "saddle_20m", "saddle_d200", "saddle_d500")
SECTOR = (180.0, 300.0)
ELE_TOL_SEARCH = 30.0
PEAK_RADIUS_M = 500.0
BEARING_TOL_DEG = 1.0
# 指示書 8 の 1 で挙がった呼び名の違い(地図の呼び名 → 材料の名前の候補)。ほかは表記の正規化(ケ/ヶ・ツ/ッ など)だけで照合する
ALIASES = {
    "荒川岳": ["東岳（悪沢岳）", "荒川岳＜中岳＞", "荒川岳＜前岳＞"],
    "観音岳": ["観音ヶ岳"],
    "甲斐駒ヶ岳": ["駒ヶ岳"],
}
# 同じ名前で標高を指定するもの(指示書 9 の「駒ヶ岳(標高 2967m のほう)→ 甲斐駒ヶ岳」)
ALIAS_ELE = {"甲斐駒ヶ岳": 2967}
USER_FAMOUS = s1.FAMOUS          # 利用者が挙げた 12 座(段階1と同じ一覧)
KOGANEZAWA = ["黒岳", "大蔵高丸", "白谷ノ丸", "ハマイバ丸"]   # 小金沢連嶺(材料にある小金沢山と合わせて 5 座)
KOGANEZAWA_MAX_M = 15000.0


def az_from_x(fit, x):
    return (fit["az0_deg"] + math.degrees(math.atan((x - fit["cx"]) / fit["f"]))) % 360.0


def alt_spelling(name):
    if "ヶ" in name:
        return name.replace("ヶ", "ケ")
    if "ケ" in name:
        return name.replace("ケ", "ヶ")
    if "ノ" in name:
        return name.replace("ノ", "の")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=c.DEFAULT_DATA_DIR)
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    log = []

    def say(m):
        print(m, flush=True)
        log.append(m)

    vps = c.load_viewpoints(args.data_dir)
    base = vps["raiiwa"]
    materials, mat_info = c.load_materials()
    with open(os.path.join(args.data_dir, "map_labels_raiiwa_west.json"), encoding="utf-8") as fh:
        mapl = json.load(fh)
    budget = c.TileBudget()
    z11 = c.CappedDem(budget, 11, allow_fetch=not args.no_fetch)
    z14 = c.CappedDem(budget, 14, allow_fetch=not args.no_fetch)
    for k, v in vps.items():
        v["ele_z14"] = z14(v["lat"], v["lon"])
        v["ele_z11"] = z11(v["lat"], v["lon"])
    CFG = c.make_configs(z11, z14)
    searcher = gs.GsiSearch(max_calls=80, max_per_name=2)
    say(f"地名検索の台帳: これまで {searcher.calls} 回")

    def evaluate(v, target, which=PRIMARY_HEIGHT, cfg=PRIMARY_CFG):
        prof = vis.ray_profile(c.vp(v, which), target, **CFG[cfg])
        res = vis.all_methods(prof)
        return {"azimuth_deg": c.rnd(prof["azimuth_deg"], 3), "distance_km": c.rnd(prof["dist_m"] / 1000, 2),
                "summit_angle_deg": c.rnd(prof["summit_angle_deg"], 4),
                "methods": {m: {"visible_deg": c.rnd(res[m]["visible_deg"], 4), "visible_m": c.rnd(res[m]["visible_m"], 1),
                                "visible": res[m]["visible"], "other_at_km": c.rnd(res[m]["other_at_km"], 2)}
                            for m in REPORT_METHODS}}

    # ---- 段階1の答え合わせ(写真ごと) ----
    checks = {}
    for k, v in vps.items():
        if k == "raiiwa":
            continue
        with open(os.path.join(c.STAGE1_OUT, f"check_{v['stage1_key']}.json"), encoding="utf-8") as fh:
            checks[k] = json.load(fh)

    # ---- 引く名前の一覧 ----
    wants = {}   # 名前 -> {"why": [...], "label_ele": ..., "photo_az": [(写真, 方位)], "filter": ...}

    def want(name, why, **kw):
        w = wants.setdefault(name, {"why": [], "label_ele": None, "photo_az": [], "filter": None})
        if why not in w["why"]:
            w["why"].append(why)
        for kk, vv in kw.items():
            if kk == "photo_az":
                w["photo_az"].append(vv)
            elif vv is not None:
                w[kk] = vv
    skipped_labels = []
    for k, chk in checks.items():
        fit = chk.get("fits", {}).get("tan")
        for x in chk["rows"]:
            if x.get("match"):
                continue
            toks = s1.label_tokens(x["label"])
            if not toks:
                skipped_labels.append({"photo": vps[k]["name"], "label": x["label"], "why": "漢字の名前が無い"})
                continue
            want(toks[0], f"(a) 写真{k} のラベル", label_ele=x["label_ele_m"],
                 photo_az=(k, az_from_x(fit, x["x_px"]) if fit else None, x["x_px"]))
    map_rows = []
    for L in mapl["labels_left_to_right"]:
        map_rows.append({"order": L["order"], "map_name": L["name"], "source": L["source"]})
    # 地図の名前を材料と照合(方位 180〜300°・200km 以内に絞る)
    sector_cands = []
    for m in materials:
        d, az = g.vincenty_inverse(base["lat"], base["lon"], m["lat"], m["lon"])
        if d <= c.FAR_MAX_M and SECTOR[0] <= az <= SECTOR[1]:
            sector_cands.append((m, d, az))

    def match_map_name(nm):
        names = ALIASES.get(nm, [nm])
        hits = []
        for alias in names:
            q = s1.norm(alias)
            for m, d, az in sector_cands:
                if q in m["variants"] or s1.norm(m["name"]) == q or \
                        any(q.replace("ヶ", "") == vv.replace("ヶ", "") for vv in m["variants"]):
                    if nm in ALIAS_ELE and abs(m["ele_m"] - ALIAS_ELE[nm]) > 10:
                        continue
                    hits.append((m, d, az))
        return list({h[0]["id"]: h for h in hits}.values())
    for r in map_rows:
        r["hits"] = match_map_name(r["map_name"])
        if not r["hits"]:
            want(r["map_name"], "(b) 登山地図の展望図", filter="sector")
    want("牛奥ノ雁ヶ腹摺山", "(c) 利用者が知りたい山")
    want("笹子雁ヶ腹摺山", "(c) 利用者が知りたい山")
    for nm in KOGANEZAWA:
        want(nm, "(d) 小金沢連嶺", filter="koganezawa")

    # ---- 引く(保存があれば読むだけ) ----
    found = {}
    for nm, w in wants.items():
        res = searcher.search(nm, allow_fetch=not args.no_fetch)
        tried = [nm]
        exact = [r_ for r_ in (res or []) if s1.norm(r_["name"]) == s1.norm(nm)]
        if not exact:
            alt = alt_spelling(nm)
            if alt:
                res2 = searcher.search(alt, allow_fetch=not args.no_fetch)
                tried.append(alt)
                exact = [r_ for r_ in (res2 or []) if s1.norm(r_["name"]) == s1.norm(nm)]
                res = (res or []) + (res2 or [])
        found[nm] = {"tried": tried, "n_results": len(res or []) if res is not None else None, "exact": exact,
                     "fetched": res is not None}
        if searcher.stopped_reason:
            say(f"地名検索をやめた: {searcher.stopped_reason}")
    say(f"地名検索: この実行で {len(searcher.log)} 回、台帳の合計 {searcher.calls} 回")

    # ---- 候補の選び方 ----
    supplements = []
    for nm, w in wants.items():
        f = found[nm]
        cands = []
        for r_ in f["exact"]:
            d, az = g.vincenty_inverse(base["lat"], base["lon"], r_["lat"], r_["lon"])
            if d > c.FAR_MAX_M:
                continue
            cand = {"title": r_["name"], "dataSource": r_["raw"].get("dataSource"), "anno_lat": r_["lat"],
                    "anno_lon": r_["lon"], "dist_km": c.rnd(d / 1000, 2), "az_deg": c.rnd(az, 3)}
            pk = z11.max_near(r_["lat"], r_["lon"], PEAK_RADIUS_M)
            cand["anno_ele_z11"] = z11(r_["lat"], r_["lon"])
            if pk:
                cand.update({"peak_ele_z11": pk[0], "peak_lat": pk[1], "peak_lon": pk[2],
                             "peak_offset_m": c.rnd(pk[3], 0), "peak_inside": pk[3] < PEAK_RADIUS_M - 60})
            checks_ = []
            ok = True
            if w["filter"] == "sector" and not (SECTOR[0] <= az <= SECTOR[1]):
                ok = False
                checks_.append("方位 180〜300° の外")
            if w["filter"] == "koganezawa" and d > KOGANEZAWA_MAX_M:
                ok = False
                checks_.append(f"雷岩から {KOGANEZAWA_MAX_M/1000:.0f}km より遠い")
            if not pk:
                ok = False
                checks_.append("標高タイルが取れない")
            elif w["label_ele"] is not None:
                de = abs(pk[0] - w["label_ele"])
                cand["ele_diff_m"] = c.rnd(de, 0)
                if de > ELE_TOL_SEARCH:
                    ok = False
                    checks_.append(f"500m 以内の最高点 {pk[0]:.0f}m がラベル {w['label_ele']}m と {de:.0f}m 違う")
            elif not cand["peak_inside"]:
                ok = False
                checks_.append("500m 以内の最高点が円の縁(頂が 500m 以内に無い)")
            if ok and w["photo_az"]:
                diffs = []
                for k, az_lab, xpx in w["photo_az"]:
                    if az_lab is None:
                        continue
                    v = vps[k]
                    _, az_pk = g.vincenty_inverse(v["lat"], v["lon"], pk[1], pk[2])
                    _, az_an = g.vincenty_inverse(v["lat"], v["lon"], r_["lat"], r_["lon"])
                    diffs.append({"photo": v["name"], "label_az": c.rnd(az_lab, 3),
                                  "diff_peak_deg": c.rnd(g.angle_diff_deg(az_pk, az_lab), 3),
                                  "diff_anno_deg": c.rnd(g.angle_diff_deg(az_an, az_lab), 3)})
                cand["bearing_check"] = diffs
                if diffs and min(abs(x_["diff_peak_deg"]) for x_ in diffs) > BEARING_TOL_DEG \
                        and min(abs(x_["diff_anno_deg"]) for x_ in diffs) > BEARING_TOL_DEG:
                    ok = False
                    checks_.append("写真のラベルの方位と 1° より大きく違う")
            cand["ok"] = ok
            cand["rejected_because"] = checks_
            cands.append(cand)
        good = [x_ for x_ in cands if x_["ok"]]
        status = "補えた" if len(good) == 1 else ("不確か" if len(good) > 1 else "補えなかった")
        if not f["fetched"]:
            status = "引けなかった"
        entry = {"query": nm, "why": w["why"], "tried": f["tried"], "n_results": f["n_results"],
                 "n_exact_within_200km": len(cands), "status": status, "candidates": cands,
                 "label_ele": w["label_ele"]}
        if status == "補えた":
            x_ = good[0]
            entry["material"] = {
                "src": "gsi_search", "id": f"srch:{nm}", "name": nm, "ele_m": x_["peak_ele_z11"],
                "lat": x_["peak_lat"], "lon": x_["peak_lon"],
                "variants": s1.name_variants(nm),
                "provenance": {"coords": "国土地理院 地名検索(注記の点)の 500m 以内で、標高タイル z11 がいちばん高いセル",
                               "query": nm, "anno_lat": x_["anno_lat"], "anno_lon": x_["anno_lon"],
                               "anno_to_peak_m": x_["peak_offset_m"],
                               "ele": "標高タイル z11 の最高セル(参考値)",
                               "reason": ("名前が一致・" + ("ラベルの標高と ±30m 以内" if w["label_ele"] is not None
                                                          else "500m 以内に頂がある")
                                          + ("・写真のラベルの方位と 1° 以内" if w["photo_az"] else "")
                                          + ("・方位 180〜300°" if w["filter"] == "sector" else "")
                                          + ("・雷岩から 15km 以内" if w["filter"] == "koganezawa" else ""))}}
        supplements.append(entry)
    sup_mats = [e["material"] for e in supplements if "material" in e]
    say("補えた: " + "、".join(e["query"] for e in supplements if e["status"] == "補えた"))
    say("不確か: " + "、".join(e["query"] for e in supplements if e["status"] == "不確か"))
    say("補えなかった: " + "、".join(e["query"] for e in supplements if e["status"] in ("補えなかった", "引けなかった")))

    # ---- 雷岩からの計算(材料 + 補った山) ----
    all_mats = materials + sup_mats
    sup_ids = {m["id"] for m in sup_mats}
    rai_eval = {}

    def eval_rai(m):
        if m["id"] not in rai_eval:
            rai_eval[m["id"]] = evaluate(base, m)
        return rai_eval[m["id"]]

    # 地図の 26 座
    for r in map_rows:
        if not r["hits"]:
            r["hits"] = []
            for m in sup_mats:
                if s1.norm(m["name"]) == s1.norm(r["map_name"]):
                    d, az = g.vincenty_inverse(base["lat"], base["lon"], m["lat"], m["lon"])
                    r["hits"].append((m, d, az))
        r["candidates"] = []
        for m, d, az in r["hits"]:
            e = eval_rai(m)
            r["candidates"].append({"id": m["id"], "name": m["name"], "src": m["src"], "ele_m": m["ele_m"], **e})
        # 対応の決め方: 1 つならそれ。荒川岳は 3 つとも並べる(決めない)。
        # 複数なら「＜山頂名＞の付かない候補」が 1 つだけならそれを採り、根拠に書く。なお複数なら不確か
        if len(r["candidates"]) == 1:
            r["status"], r["chosen"] = "対応", r["candidates"][0]["id"]
            r["basis"] = "名前が一致(方位 180〜300°・200km 以内で 1 つ)" + (
                "。補った山(地名検索)" if r["candidates"][0]["src"] == "gsi_search" else "")
        elif not r["candidates"]:
            r["status"], r["chosen"], r["basis"] = "対応なし", None, "材料にも地名検索にも無い"
        elif r["map_name"] == "荒川岳":
            r["status"], r["chosen"] = "3つ並べる", None
            r["basis"] = "悪沢岳(東岳)・中岳・前岳のどれを指すかを決めない(指示書 8 の 1)"
        else:
            plain = [x_ for x_ in r["candidates"] if "＜" not in x_["name"]]
            if len(plain) == 1:
                r["status"], r["chosen"] = "対応(候補が複数)", plain[0]["id"]
                r["basis"] = ("名前が一致する候補が複数。＜山頂名＞の付かない『" + plain[0]["name"] + "』を採った(ほかの候補も並べる)")
            else:
                r["status"], r["chosen"], r["basis"] = "不確か", None, "名前が一致する候補が複数で決められない"
        if r["map_name"] in ALIASES:
            r["basis"] += f"。呼び名の違い: {r['map_name']} → {'/'.join(ALIASES[r['map_name']])}"
        del r["hits"]

    # 並び順(地図の左→右 と 方位)。荒川岳・不確かは、候補の方位の範囲で並べる
    def rep_az(r):
        if r.get("chosen"):
            return next(x_ for x_ in r["candidates"] if x_["id"] == r["chosen"])["azimuth_deg"]
        if r["candidates"]:
            return sum(x_["azimuth_deg"] for x_ in r["candidates"]) / len(r["candidates"])
        return None
    seq = [(r["order"], r["map_name"], rep_az(r)) for r in map_rows if rep_az(r) is not None]
    inversions_adjacent = [(a[1], b[1], a[2], b[2]) for a, b in zip(seq, seq[1:]) if g.angle_diff_deg(b[2], a[2]) < 0]
    inversions_all = [(a[1], b[1]) for i, a in enumerate(seq) for b in seq[i + 1:] if g.angle_diff_deg(b[2], a[2]) < 0]
    say(f"地図の並び順: 隣り合う組の入れ替わり {len(inversions_adjacent)} 組、全部の組 {len(inversions_all)} 組")

    def chosen_eval(r):
        if r.get("chosen"):
            return next(x_ for x_ in r["candidates"] if x_["id"] == r["chosen"])
        return None
    map_ids = set()
    for r in map_rows:
        for x_ in r["candidates"]:
            if r.get("chosen") in (None, x_["id"]):
                map_ids.add(x_["id"])
    hidden_or_marginal = []
    for r in map_rows:
        for x_ in r["candidates"]:
            if r.get("chosen") not in (None, x_["id"]):
                continue
            vd = x_["methods"][PRIMARY_METHOD]["visible_deg"]
            if vd is None or vd < 0.10:
                hidden_or_marginal.append({"map_name": r["map_name"], "name": x_["name"], "visible_deg": vd,
                                           "by_method": {m: x_["methods"][m]["visible_deg"] for m in REPORT_METHODS}})

    # 地図が選ばなかった山(方位 180〜300°・計算では見える・地図に無い)
    not_chosen = []
    for m, d, az in sector_cands + [(m, *g.vincenty_inverse(base["lat"], base["lon"], m["lat"], m["lon"])) for m in sup_mats]:
        if m["id"] in map_ids:
            continue
        if not (SECTOR[0] <= (az if isinstance(az, float) else 0) <= SECTOR[1]):
            continue
        e = eval_rai(m)
        mm = e["methods"][PRIMARY_METHOD]
        if mm["visible"]:
            not_chosen.append({"id": m["id"], "name": m["name"], "src": m["src"], "ele_m": m["ele_m"], **e})
    not_chosen = list({x_["id"]: x_ for x_ in not_chosen}.values())
    not_chosen.sort(key=lambda x_: -x_["methods"][PRIMARY_METHOD]["visible_deg"])
    for i, x_ in enumerate(not_chosen):
        x_["rank"] = i + 1
    top30 = not_chosen[:30]

    # ---- 利用者の 12 座・写真(PeakFinder)・地図 の 3 つの表 ----
    famous_ids = {}
    for qn in USER_FAMOUS:
        if qn == "牛奥ノ雁ヶ腹摺山":
            m = next((x_ for x_ in sup_mats if x_["name"] == qn), None)
        else:
            nm = {"悪沢岳": "東岳（悪沢岳）", "聖岳": "聖岳＜前聖岳＞", "富士山": "富士山＜剣ヶ峯＞",
                  "御嶽山": "御嶽山＜剣ヶ峰＞", "甲斐駒ヶ岳": "駒ヶ岳"}.get(qn, qn)
            m, _ = c.find_material(all_mats, nm, s1.FAMOUS_HINT_ELE.get(qn), base)
        famous_ids[qn] = m["id"] if m else None
    photo_ids = {}
    for k, chk in checks.items():
        if vps[k]["photo"]["role"] != "primary":
            continue
        for x in chk["rows"]:
            if x.get("match"):
                photo_ids.setdefault(x["match"]["id"], set()).add(k)
    # 補った山でラベルが付いたもの
    for e in supplements:
        if "material" in e and any(w.startswith("(a)") for w in e["why"]):
            for w in e["why"]:
                if w.startswith("(a) 写真") and w[6] in "ABCD":
                    photo_ids.setdefault(e["material"]["id"], set()).add(w[6])
    union = set(photo_ids) | map_ids | {v for v in famous_ids.values() if v}
    by_id = {m["id"]: m for m in all_mats}
    combined = []
    for i_ in union:
        m = by_id[i_]
        e = eval_rai(m)
        combined.append({"id": i_, "name": m["name"], "src": m["src"], "ele_m": m["ele_m"],
                         "in_photo": sorted(photo_ids.get(i_, [])), "in_map": i_ in map_ids,
                         "in_user12": i_ in famous_ids.values(),
                         "azimuth_deg": e["azimuth_deg"], "distance_km": e["distance_km"],
                         "visible_deg": e["methods"][PRIMARY_METHOD]["visible_deg"],
                         "visible_m": e["methods"][PRIMARY_METHOD]["visible_m"]})
    combined.sort(key=lambda x_: x_["azimuth_deg"])
    sets = {"photo": {x_["id"] for x_ in combined if x_["in_photo"]}, "map": {x_["id"] for x_ in combined if x_["in_map"]},
            "user12": {x_["id"] for x_ in combined if x_["in_user12"]}}
    overlap = {"photo": len(sets["photo"]), "map": len(sets["map"]), "user12": len(sets["user12"]),
               "all3": len(sets["photo"] & sets["map"] & sets["user12"]),
               "photo&map": len(sets["photo"] & sets["map"]), "photo&user12": len(sets["photo"] & sets["user12"]),
               "map&user12": len(sets["map"] & sets["user12"]),
               "photo_only": len(sets["photo"] - sets["map"] - sets["user12"]),
               "map_only": len(sets["map"] - sets["photo"] - sets["user12"]),
               "user12_only": len(sets["user12"] - sets["photo"] - sets["map"]), "union": len(union)}
    say(f"3つの出どころ: {overlap}")

    # ---- 写真の答え合わせを、補った座標でやり直す(特に写真E) ----
    recheck = {}
    for k, chk in checks.items():
        fit = chk.get("fits", {}).get("tan")
        if not fit:
            continue
        v = vps[k]
        rows = []
        for x in chk["rows"]:
            m = None
            how = None
            if x.get("match"):
                m = next(q for q in materials if q["id"] == x["match"]["id"])
                how = "段階1"
            else:
                toks = s1.label_tokens(x["label"])
                if toks:
                    e = next((e for e in supplements if e["query"] == toks[0]), None)
                    if e and "material" in e:
                        m, how = e["material"], "地名検索で補った"
            if m is None:
                rows.append({"label": x["label"], "x_px": x["x_px"], "match": None})
                continue
            ev = evaluate(v, m, which="photo", cfg="z11_stage1steps_skip100")
            rows.append({"label": x["label"], "x_px": x["x_px"], "match": m["name"], "how": how,
                         "azimuth_deg": ev["azimuth_deg"], "distance_km": ev["distance_km"],
                         "visible_deg_saddle20": ev["methods"]["saddle_20m"]["visible_deg"],
                         "visible_deg_stage1": ev["methods"]["stage1_300m"]["visible_deg"]})
        matched = [r_ for r_ in rows if r_["match"]]
        az = [r_["azimuth_deg"] for r_ in matched]
        xs = [r_["x_px"] for r_ in matched]
        rf = g.fit_camera(az, xs) if len(matched) >= 3 else None
        for r_ in matched:
            r_["resid_px_stage1fit"] = c.rnd(r_["x_px"] - float(g.project_x([r_["azimuth_deg"]], fit["cx"], fit["f"], fit["az0_deg"])[0]), 1)
        if rf:
            for r_, rp in zip(matched, rf["residual_px"]):
                r_["resid_px_refit"] = c.rnd(rp, 1)
        mism = g.order_mismatches([(r_["match"], r_["x_px"], r_["azimuth_deg"]) for r_ in matched])
        recheck[v["name"]] = {"n_labels": len(rows), "n_matched_stage1": sum(1 for r_ in matched if r_["how"] == "段階1"),
                              "n_matched_now": len(matched), "order_mismatches": mism,
                              "refit": {kk: rf[kk] for kk in ("cx", "f", "az0_deg", "rms_px")} if rf else None,
                              "hfov_deg_refit": c.rnd(g.horizontal_fov_deg(rf["f"], s1.IMAGE_W), 2) if rf else None,
                              "rows": rows}
        say(f"[{v['name']}] 対応 {recheck[v['name']]['n_matched_stage1']} → {len(matched)} / {len(rows)}、"
            f"並びの入れ替わり {len(mism)}、当てはめ直しの rms {rf['rms_px']:.1f}px" if rf else "")

    # ---- 雁ヶ腹摺山(牛奥ノ・笹子)と写真A(富士山の写った写真)の範囲 ----
    photo_fuji = next(k for k, chk in checks.items() if vps[k]["photo"]["role"] == "primary"
                      and any("富士山" in x["label"] for x in chk["rows"]))
    rng = checks[photo_fuji]["view_range_deg"]
    gang = []
    for qn in ("牛奥ノ雁ヶ腹摺山", "笹子雁ヶ腹摺山"):
        m = next((x_ for x_ in sup_mats if x_["name"] == qn), None)
        if not m:
            gang.append({"name": qn, "status": "補えなかった"})
            continue
        e = eval_rai(m)
        inside = 0 <= g.angle_diff_deg(e["azimuth_deg"], rng[0]) <= g.angle_diff_deg(rng[1], rng[0])
        ev_a = evaluate(vps[photo_fuji], m, which="photo", cfg="z11_stage1steps_skip100")
        gang.append({"name": qn, **e, "ele_m": m["ele_m"], "provenance": m["provenance"],
                     "in_photo_fuji_range": inside, "photo": vps[photo_fuji]["name"], "photo_range_deg": rng,
                     "from_photo_viewpoint": {"azimuth_deg": ev_a["azimuth_deg"], "distance_km": ev_a["distance_km"],
                                              "visible_deg_saddle20": ev_a["methods"]["saddle_20m"]["visible_deg"]}})

    def strip(e):
        e = dict(e)
        if "material" in e:
            e["material"] = {k: (sorted(v) if isinstance(v, set) else v) for k, v in e["material"].items()}
        return e
    c.dump({"note": "地名検索で補った山。座標は注記の点の 500m 以内で標高タイル z11 がいちばん高いセル、標高は参考値。"
                    "1003山とは src(gsi_search)で区別する。commit しない。",
            "supplements": [strip(e) for e in supplements], "skipped_labels": skipped_labels,
            "search": {"calls_this_run": searcher.log, "calls_total": searcher.calls,
                       "stopped": searcher.stopped_reason}}, "supplement.json")
    c.dump({"note": "登山地図の展望図(手元の表)との答え合わせ。commit しない。", "primary": {
        "cfg": PRIMARY_CFG, "height": PRIMARY_HEIGHT, "method": PRIMARY_METHOD},
        "rows": map_rows, "order_inversions_adjacent": inversions_adjacent, "order_inversions_all": inversions_all,
        "hidden_or_marginal": hidden_or_marginal, "not_chosen_top30": top30, "n_not_chosen_visible": len(not_chosen),
        "not_chosen_all": [{"rank": x_["rank"], "name": x_["name"], "visible_deg": x_["methods"][PRIMARY_METHOD]["visible_deg"]}
                           for x_ in not_chosen],
        "gangahara": gang}, "map_check.json")
    c.dump({"note": "写真(PeakFinder)・登山地図・利用者の 12 座の 3 つ。out/ にだけ置く。", "overlap": overlap,
            "rows": combined, "famous_ids": famous_ids}, "combined_sources.json")
    with open(os.path.join(c.OUT_DIR, "combined_sources.md"), "w", encoding="utf-8") as fh:
        fh.write("| 方位 | 山 | 標高 | 距離km | 見えている高さ° | m | 写真 | 地図 | 12座 |\n|---|---|---|---|---|---|---|---|---|\n")
        for x_ in combined:
            fh.write(f"| {x_['azimuth_deg']:.1f} | {x_['name']}{'(補)' if x_['src'] == 'gsi_search' else ''} | {x_['ele_m']:.0f} | "
                     f"{x_['distance_km']:.1f} | {x_['visible_deg'] if x_['visible_deg'] is None else format(x_['visible_deg'], '+.3f')} | "
                     f"{'' if x_['visible_m'] is None else format(x_['visible_m'], '.0f')} | {''.join(x_['in_photo'])} | "
                     f"{'○' if x_['in_map'] else ''} | {'○' if x_['in_user12'] else ''} |\n")
    c.dump({"note": "写真の答え合わせを補った座標でやり直したもの。", "recheck": recheck}, "photo_recheck.json")
    c.dump({"materials_added": [{k: (sorted(v) if isinstance(v, set) else v) for k, v in m.items()} for m in sup_mats]},
           "supplement_materials.json")
    # ---- 3 段階の候補ごとに、写真のラベルの山・地図の山がどこに入るか(第1部の visibility.json から) ----
    vpath = os.path.join(c.OUT_DIR, "visibility.json")
    if os.path.exists(vpath):
        with open(vpath, encoding="utf-8") as fh:
            v1 = json.load(fh)
        lab_ids = set(v1.get("photo_labeled_ids", []))
        tt = {}
        for row in v1["raiiwa_targets"]:
            for mm, cands_ in row.get("tiers", {}).items():
                for tn, cl in cands_.items():
                    e = tt.setdefault(mm, {}).setdefault(tn, {
                        "all": {}, "photo_labeled": {}, "map": {}, "map_not_visible": [], "photo_not_visible": []})
                    e["all"][cl] = e["all"].get(cl, 0) + 1
                    if row["id"] in lab_ids:
                        e["photo_labeled"][cl] = e["photo_labeled"].get(cl, 0) + 1
                        if cl != "見える":
                            e["photo_not_visible"].append(f"{row['name']}({cl})")
                    if row["id"] in map_ids:
                        e["map"][cl] = e["map"].get(cl, 0) + 1
                        if cl != "見える":
                            e["map_not_visible"].append(f"{row['name']}({cl})")
        n_map_in_rows = len(map_ids & {r["id"] for r in v1["raiiwa_targets"]})
        c.dump({"note": "3 段階の候補ごとの数(雷岩から 200km 以内の材料の山)。地図は 1003山にある分だけ"
                        f"({n_map_in_rows} の点)。写真は写真A〜D のラベルで対応が付いた山({len(lab_ids)} 座)。",
                "n_map_points": n_map_in_rows, "n_photo": len(lab_ids), "tiers": tt}, "tiers_table.json")
        f5 = tt.get("frac_5pct", {})
        for tn, e in f5.items():
            say(f"  [距離の5%] {tn}: 全体 {e['all']} 写真 {e['photo_labeled']} {e['photo_not_visible']} "
                f"地図 {e['map']} {e['map_not_visible']}")
    say(f"タイル: {budget.report()}。所要 {time.time() - t0:.0f} 秒")
    c.dump({"log": log, "tiles": budget.report(), "search_calls_total": searcher.calls}, "part2_log.json")


if __name__ == "__main__":
    main()
