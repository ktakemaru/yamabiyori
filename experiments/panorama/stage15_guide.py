"""展望図の実証 段階1.5 第3部: 案内文の下書きを、計算の表と 1 つずつ突き合わせる。

使い方(リポジトリのルートで。stage15_draw.py の後に):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_guide.py [--spec out/panorama/daibosatsu/stage15/guide_spec.json]

guide_spec.json(out/ に置く。commit しない)は、方角ごとの文と、その文が言っていること(主張)の組:
    {"intro": "...", "sections": [{"title": "...", "sentences": [{"text": "...", "claims": [["right_of", "山A", "山B"], ...]}]}]}
主張の種類:
    ["dist", 山, km, 許容km]           距離が km ± 許容
    ["dist_range", [山...], 下限, 上限]  どれも下限〜上限 km
    ["right_of", A, B] / ["left_of", A, B]  A は B の右(方位が大きい)/左
    ["order_right", [山...]]          左から右へこの順(方位が増える)
    ["nearer", A, B] / ["farther", A, B]
    ["az_diff", A, B, 度, 許容]        A の方位 − B の方位
    ["similar_dist", A, B, 許容km]
    ["farthest", A, [山...]]          A がこの中でいちばん遠い
    ["highest_angle", A, [山...]]     A がこの中でいちばん高く見える(見上げ角が大きい)
    ["visible", A] / ["hidden", A]     計算(図と同じ測り方)で見える/隠れる
    ["blocker_at", A, km, 許容]        A を隠す手前の地形までの距離
    ["dir16", A, "南南西"]             方位を 16 方位で言うと
    ["outside", A, 方位の下限, 上限]     その方位の範囲の外
表: draft_table.json(図の山)に、visibility.json(確かめに使った山)と map_check.json(雁ヶ腹摺山)を足したもの。
出力: guide_draft.md(下書き)・guide_draft_check.md(主張ごとの突き合わせ)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage15_common as c  # noqa: E402
import geometry as g  # noqa: E402

DIR16 = ["北", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東",
         "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西"]


def dir16(az: float) -> str:
    return DIR16[int(((az + 11.25) % 360) // 22.5)]


def load_table(out_dir=c.OUT_DIR, method="frac_5pct") -> dict:
    t = {}
    with open(os.path.join(out_dir, "draft_table.json"), encoding="utf-8") as fh:
        for r in json.load(fh)["rows"]:
            t[r["display"]] = {"az": r["azimuth_deg"], "dist": r["distance_km"], "angle": r["summit_angle_deg"],
                               "visible": r["visible"], "visible_deg": r["visible_deg"], "blocker_km": None,
                               "from": "draft_table"}
    p = os.path.join(out_dir, "visibility.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            v = json.load(fh)
        for r in v["check_mountains"]:
            if r.get("found") and r["label"] not in t:
                z = r["z14_z14height"][method]
                t[r["label"]] = {"az": r["azimuth_deg"], "dist": r["distance_km"], "angle": r["summit_angle_deg"],
                                 "visible": z["visible"], "visible_deg": z["visible_deg"], "blocker_km": z["other_at_km"],
                                 "from": "visibility.json"}
        for r in v["raiiwa_targets"]:
            key = r["name"]
            if key not in t and r["src"] == "gsi1003" and "腹摺" in key:
                z = r["results"]["z14near_fine_skip30|z14"][method]
                t[key] = {"az": r["azimuth_deg"], "dist": r["distance_km"], "angle": r["summit_angle_deg"],
                          "visible": z["visible"], "visible_deg": z["visible_deg"], "blocker_km": z["other_at_km"],
                          "from": "visibility.json"}
    p = os.path.join(out_dir, "map_check.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            for r in json.load(fh).get("gangahara", []):
                if "azimuth_deg" in r and r["name"] not in t:
                    z = r["methods"][method]
                    t[r["name"]] = {"az": r["azimuth_deg"], "dist": r["distance_km"], "angle": r["summit_angle_deg"],
                                    "visible": z["visible"], "visible_deg": z["visible_deg"],
                                    "blocker_km": z["other_at_km"], "from": "map_check.json"}
    return t


def check_claim(cl: list, t: dict) -> tuple:
    """(合っているか, 計算の値の説明)。表に無い山は (False, '表に無い')。"""
    kind = cl[0]

    def get(n):
        if n not in t:
            raise KeyError(n)
        return t[n]
    try:
        if kind == "dist":
            _, a, km, tol = cl
            d = get(a)["dist"]
            return abs(d - km) <= tol, f"{a} {d:.1f}km"
        if kind == "dist_range":
            _, names, lo, hi = cl
            ds = {n: get(n)["dist"] for n in names}
            return all(lo <= d <= hi for d in ds.values()), "、".join(f"{n} {d:.1f}km" for n, d in ds.items())
        if kind in ("right_of", "left_of"):
            _, a, b = cl
            dd = g.angle_diff_deg(get(a)["az"], get(b)["az"])
            return (dd > 0) if kind == "right_of" else (dd < 0), f"{a} {get(a)['az']:.1f}° / {b} {get(b)['az']:.1f}°(差 {dd:+.1f}°)"
        if kind == "order_right":
            names = cl[1]
            azs = [get(n)["az"] for n in names]
            ok = all(g.angle_diff_deg(b, a) > 0 for a, b in zip(azs, azs[1:]))
            return ok, " → ".join(f"{n} {a:.1f}°" for n, a in zip(names, azs))
        if kind in ("nearer", "farther"):
            _, a, b = cl
            da, db = get(a)["dist"], get(b)["dist"]
            return (da < db) if kind == "nearer" else (da > db), f"{a} {da:.1f}km / {b} {db:.1f}km"
        if kind == "az_diff":
            _, a, b, deg, tol = cl
            dd = g.angle_diff_deg(get(a)["az"], get(b)["az"])
            return abs(dd - deg) <= tol, f"{a} − {b} = {dd:+.2f}°"
        if kind == "similar_dist":
            _, a, b, tol = cl
            da, db = get(a)["dist"], get(b)["dist"]
            return abs(da - db) <= tol, f"{a} {da:.1f}km / {b} {db:.1f}km"
        if kind == "farthest":
            _, a, names = cl
            ds = {n: get(n)["dist"] for n in names}
            return max(ds, key=ds.get) == a, "、".join(f"{n} {d:.1f}km" for n, d in sorted(ds.items(), key=lambda x: -x[1])[:3])
        if kind == "highest_angle":
            _, a, names = cl
            ds = {n: get(n)["angle"] for n in names}
            return max(ds, key=ds.get) == a, "、".join(f"{n} {d:+.2f}°" for n, d in sorted(ds.items(), key=lambda x: -x[1])[:3])
        if kind in ("visible", "hidden"):
            a = cl[1]
            v = get(a)["visible"]
            return (v is True) if kind == "visible" else (v is False), f"{a} 見えている高さ {get(a)['visible_deg']:+.3f}°"
        if kind == "blocker_at":
            _, a, km, tol = cl
            b = get(a)["blocker_km"]
            return (b is not None and abs(b - km) <= tol), f"{a} を隠す地形 {b}km"
        if kind == "dir16":
            _, a, word = cl
            w = dir16(get(a)["az"])
            return w == word, f"{a} {get(a)['az']:.1f}° = {w}"
        if kind == "outside":
            _, a, lo, hi = cl
            az = get(a)["az"]
            return not (lo <= az <= hi), f"{a} {az:.1f}°"
    except KeyError as e:
        return False, f"表に無い: {e}"
    return False, f"知らない主張: {kind}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default=os.path.join(c.OUT_DIR, "guide_spec.json"))
    args = ap.parse_args()
    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    t = load_table()
    md = [f"# 雷岩からの展望 案内文の下書き\n\n{spec['intro']}\n"]
    ck = ["# 案内文の下書きの突き合わせ\n",
          "文に出てくる山名・左右・距離などを、計算の表(図と同じ測り方)と 1 つずつ照らした。\n",
          "| 方角 | 文 | 主張 | 計算の値 | 結果 |", "|---|---|---|---|---|"]
    n_ok = n_all = 0
    for sec in spec["sections"]:
        md.append(f"\n## {sec['title']}\n")
        for i, s in enumerate(sec["sentences"], 1):
            md.append(s["text"])
            for cl in s["claims"]:
                ok, why = check_claim(cl, t)
                n_all += 1
                n_ok += int(ok)
                ck.append(f"| {sec['title']} | {i} | `{json.dumps(cl, ensure_ascii=False)}` | {why} | {'合う' if ok else '**合わない**'} |")
        md.append("")
    ck.insert(2, f"\n結果: {n_ok} / {n_all} 合う。\n")
    with open(os.path.join(c.OUT_DIR, "guide_draft.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    with open(os.path.join(c.OUT_DIR, "guide_draft_check.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(ck) + "\n")
    print(f"突き合わせ: {n_ok} / {n_all} 合う")
    return 0 if n_ok == n_all else 1


if __name__ == "__main__":
    sys.exit(main())
