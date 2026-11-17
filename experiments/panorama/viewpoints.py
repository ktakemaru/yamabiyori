"""展望図の実証 段階2.5 第1部: 山ごとに、展望図を描く視点の一覧を決める部品。

決まり(利用者の決定 2026-11-17。docs/panorama-stage2.5-instructions.md 0 章・3 章):
- 山頂の視点(全 76 座): 国土地理院 1003 山の点がある 64 座はその点。無い 12 座は MOUNTAINS の座標(「山頂の点ではない」)。
  高さは、その地点の z14 のマスの標高 + 目の高さ 1.6m(公称の標高で上書きしない)。
- 展望地の視点(OSM の tourism=viewpoint。段階2.1 の保存済みの応答だけを使う。新しく問い合わせない):
  1. 中心(段階2.1 と同じ: 1003 山の点、無ければ MOUNTAINS の座標)から 300m 以内。
  2. 標高差(標高タイル z14 の値どうし。展望地 − 中心)が −50m 以上(−50m ちょうどは使う)。
  3. 名前のある点を優先。同じなら中心に近い点。
  4. 選んだ点が中心から 30m 以内(段階2.1 の「山頂と同じ場所」)なら、山頂の視点と同じ扱い(別の図は作らない。名前だけ借りる)。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

VP_RADIUS_M = 300.0     # 利用者の決定
VP_MIN_DIFF_M = -50.0   # 利用者の決定(50m を超えて低いものは使わない)
SAME_PLACE_M = 30.0     # 段階2.1 の値
EYE_M = 1.6

SRC_SUMMIT = "summit_gsi"
SRC_MOUNTAINS = "mountains_coord"
SRC_OSM = "osm_viewpoint"


def eligible(cands: list, radius_m: float = VP_RADIUS_M, min_diff_m: float = VP_MIN_DIFF_M) -> list:
    """cands: [{"name", "has_name", "dist_m", "dem_diff_m", ...}]。半径と標高差の条件に合うもの。
    標高差が未取得(None)のものは使わない(条件を確かめられないため)。"""
    out = []
    for v in cands:
        if v["dist_m"] > radius_m:
            continue
        if v.get("dem_diff_m") is None or v["dem_diff_m"] < min_diff_m:
            continue
        out.append(v)
    return out


def choose(cands: list, radius_m: float = VP_RADIUS_M, min_diff_m: float = VP_MIN_DIFF_M):
    """決まりのとおりに 1 つ選ぶ。返り値: (選んだ点 or None, 条件に合った点のリスト)。"""
    ok = eligible(cands, radius_m, min_diff_m)
    if not ok:
        return None, ok
    best = sorted(ok, key=lambda v: (0 if v["has_name"] else 1, v["dist_m"]))[0]
    return best, ok


def is_same_place(v, tol_m: float = SAME_PLACE_M) -> bool:
    return v is not None and v["dist_m"] <= tol_m


def source_text(vp: dict) -> str:
    """図に書く「視点の出どころ」。"""
    if vp["source"] == SRC_SUMMIT:
        s = "視点: 山頂(国土地理院の山頂の点)"
    elif vp["source"] == SRC_MOUNTAINS:
        s = "視点: ヤマビヨリの座標(山頂の点ではない)"
    else:
        base = "山頂" if vp.get("center_is_summit") else "ヤマビヨリの座標"
        s = f"視点: {vp['label']}(OpenStreetMap の展望地。{base}の{vp['az_name']} {vp['dist_m']:.0f}m)"
        if not vp.get("center_is_summit"):
            s += "。山頂の点から測った距離ではない"
    if vp.get("borrowed_name"):
        b = vp["borrowed_name"]
        s += f"。OpenStreetMap の展望地「{b['name']}」({b['dist_m']:.0f}m)と同じ場所"
    if vp.get("name_unverified"):
        s += "(展望地の名前の意味は未確認)"
    return s


# ---------------------------------------------------------------------------
# 実データ(手元の保存済み。通信しない)
# ---------------------------------------------------------------------------
NAME_UNVERIFIED_IDS = {"m031"}   # 御岳山の点の名前「大岳山 観測所」(指示書 3.2)


def build(elev=None):
    """76 座の視点の一覧。返り値: {id: {"summit": 視点, "viewpoint": 視点 or None, "osm": 調べ}}。
    elev は stage21_osm_viewpoints.LocalElev(z14→z11。新しいタイルは取らない)。"""
    import stage21_osm_viewpoints as ov

    centers = ov.centers_76()
    data, meta = ov.fetch_cached(ov.overpass_query(ov.bbox(centers)), offline=True)
    elev = elev or ov.LocalElev()
    out = {}
    for c in centers:
        hits = ov.within(c, data["elements"], VP_RADIUS_M)
        cands = [ov.vp_record(h, c, elev) for h in hits]
        best, ok = choose(cands)
        summit = {"kind": "summit", "id": c["id"], "name": c["name"], "lat": c["lat"], "lon": c["lon"],
                  "source": SRC_SUMMIT if c["summit_point"] else SRC_MOUNTAINS, "center_name": c["center_name"],
                  "nominal_ele_m": c["center_ele_m"], "mountains_ele_m": c["mt_ele_m"], "mt_offset_m": c["mt_offset_m"],
                  "osm_used": False}
        vp = None
        if best is not None and is_same_place(best):
            summit["borrowed_name"] = {"name": best["name"], "dist_m": best["dist_m"]}
            summit["osm_used"] = True
            if c["id"] in NAME_UNVERIFIED_IDS:
                summit["name_unverified"] = True
        elif best is not None:
            vp = {"kind": "viewpoint", "id": c["id"], "name": c["name"], "lat": best["lat"], "lon": best["lon"],
                  "source": SRC_OSM, "label": best["name"] if best["has_name"] else "名前のない展望地",
                  "has_name": best["has_name"], "dist_m": best["dist_m"], "az_deg": best["az_deg"],
                  "az_name": best["az_name"], "dem_diff_m": best["dem_diff_m"], "direction_raw": best["direction_raw"],
                  "center_is_summit": c["summit_point"], "nominal_ele_m": c["center_ele_m"], "osm_used": True,
                  "name_unverified": c["id"] in NAME_UNVERIFIED_IDS}
        out[c["id"]] = {"summit": summit, "viewpoint": vp,
                        "osm": {"n_within": len(cands), "n_eligible": len(ok),
                                "rejected_low": [{"name": v["name"], "dist_m": v["dist_m"], "dem_diff_m": v["dem_diff_m"]}
                                                 for v in cands if v.get("dem_diff_m") is not None and v["dem_diff_m"] < VP_MIN_DIFF_M],
                                "chosen": None if best is None else {"name": best["name"], "dist_m": best["dist_m"],
                                                                     "az_deg": best["az_deg"], "dem_diff_m": best["dem_diff_m"],
                                                                     "same_place": is_same_place(best)}}}
    return out, meta
