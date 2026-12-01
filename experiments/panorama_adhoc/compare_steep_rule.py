"""実験: 案 A(縦の強調をやめる境目 8°)を、どの範囲の「輪郭のいちばん高い所」で決めるかの見比べ(2026-12-02、夜間の作業 第 3 部)。
決まりは変えない。表を出すだけ(通信しない。第 2 部と一時的な地点の保存した輪郭を読む)。

(ア) 全方位のいちばん高い所(いまの決まり)
(イ) 開く方角を中心に 90° の範囲のいちばん高い所(76 座は「広く」で開く方角 open["90"]、一時的な地点はその図の開く方角)
(ウ) 開く方角を中心に 45° の範囲のいちばん高い所(76 座は「標準」で開く方角 open["45"]、一時的な地点は同じ方角)
参考(エ) 3km より先だけの輪郭のいちばん高い所(76 座の図が縦の上端を決めるのに使う far_top。8° 以上の山と一時的な地点だけ)
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
STEEP = 8.0


def _d(a, b):
    return np.abs(((a - b) + 180.0) % 360.0 - 180.0)


def adhoc_row(key, name, open_az, open_rule):
    with open(os.path.join(DATA, f"skyline_{key}.json"), encoding="utf-8") as fh:
        d = json.load(fh)
    az = np.asarray(d["az"])[:-1] % 360.0
    top = np.asarray(d["top_deg"])[:-1]
    far = np.asarray([np.nan if x is None else x for x in d["far_top_deg"]])[:-1]
    j = int(np.argmax(top))
    return {"id": "一時", "name": name, "a": float(top[j]), "a_az": float(az[j]), "a_km": d["top_dist_m"][j] / 1000.0,
            "open90": open_az, "open45": open_az, "b": float(np.max(top[_d(az, open_az) <= 45.0])),
            "c": float(np.max(top[_d(az, open_az) <= 22.5])), "e": float(np.nanmax(far)), "open_rule": open_rule}


def rows():
    with open(os.path.join(DATA, "skyline_76.json"), encoding="utf-8") as fh:
        m = json.load(fh)["mountains"]
    try:
        with open(os.path.join(DATA, "steep_figures.json"), encoding="utf-8") as fh:
            steep = json.load(fh)
    except OSError:
        steep = {}
    out = []
    for k, r in m.items():
        out.append({"id": k, "name": r["name"], "a": r["max"]["deg"], "a_az": r["max"]["az"], "a_km": r["max"]["dist_km"],
                    "open90": r["open"]["90"]["az"], "open45": r["open"]["45"]["az"],
                    "b": r["open"]["90"]["max_in_90"]["deg"], "c": r["open"]["45"]["max_in_45"]["deg"],
                    "e": steep.get(k, {}).get("far_top_max", {}).get("deg"),
                    "open_rule": r["open"]["45"]["rule"]})
    out.append(adhoc_row("bukou", "武甲キャンプ場", 186.6, "辞書の山(武甲山)の方角"))
    out.append(adhoc_row("fumoto", "ふもとっぱらキャンプ場", 105.9, "富士山の方角(利用者の指定)"))
    return out


def main():
    rs = rows()
    yn = lambda v: "8°以上" if v is not None and v >= STEEP else "未満"
    print("| id | 地点 | (ア)全方位 | (イ)開く方角±45° | (ウ)開く方角±22.5° | 参考(エ)3km より先 | 開く方角(90/45) | 判定(ア/イ/ウ) |")
    print("|---|---|---|---|---|---|---|---|")
    rs.sort(key=lambda r: -r["a"])
    for r in rs:
        if r["a"] < 5.0 and r["id"] != "一時":
            continue
        e = "—" if r["e"] is None else f"{r['e']:.2f}°"
        print(f"| {r['id']} | {r['name']} | {r['a']:.2f}°({r['a_az']:.0f}°・{r['a_km']:.2f}km) | {r['b']:.2f}° | {r['c']:.2f}° | {e} "
              f"| {r['open90']:.0f}°/{r['open45']:.0f}° | {yn(r['a'])}/{yn(r['b'])}/{yn(r['c'])} |")
    n = {k: sum(1 for r in rs if r[k] >= STEEP) for k in ("a", "b", "c")}
    print(f"\n8° 以上の数(76 座 + 一時的な地点 2): (ア) {n['a']}・(イ) {n['b']}・(ウ) {n['c']}")
    ch = [r for r in rs if (r["a"] >= STEEP) != (r["b"] >= STEEP) or (r["a"] >= STEEP) != (r["c"] >= STEEP)]
    print("判定が変わる地点: " + "・".join(f"{r['name']}" for r in ch))
    print("(表は (ア) が 5° 以上の山と一時的な地点だけ。全部は data/skyline_76.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
