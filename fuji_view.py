"""富士山が見える山(2026-12-11。探索モードの --fuji-view)。fuji_view.json(scripts/build_fuji_view.py が実験の結果から作る)を読むだけ。

点数・順位・危険信号には使わない。地形の上で山頂から富士山の頂が見える(実験の「見える」)山だけで探索する。「きわどい」は入れない。
樹林・建物・その日の雲と視程は見ていない(その日に富士山の方向が晴れるかは、まだ判定していない)。
"""
import json
import os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuji_view.json")
VISIBLE = "見える"
CONDITION = "富士山が見える山(地形の上で山頂から見える山だけ)"
_DOC = None


def load() -> dict:
    global _DOC
    if _DOC is None:
        with open(PATH, encoding="utf-8") as f:
            _DOC = json.load(f)
    return _DOC


def visible_ids() -> set:
    """実験で「見える」の山の ID。"""
    return {mid for mid, m in load()["mountains"].items() if m["result"] == VISIBLE}


def facts(mid):
    """--json-out の山の項目に足す事実(実験に無い山は None。富士山そのものは実験の対象外)。"""
    m = load()["mountains"].get(mid)
    if m is None:
        return None
    out = {k: m[k] for k in ("result", "dist_km", "az_deg", "az_name", "certainty", "viewer")}
    if m.get("viewpoint"):
        out["viewpoint"] = dict(m["viewpoint"])
    return out


def report_block() -> dict:
    """--json-out の最上位に足す説明(--fuji-view のときだけ)。"""
    d = load()
    return {"condition": CONDITION, "note": d["note"], "not_judged": d["not_judged"], "source": d["source"],
            "experiment_generated_at": d["experiment_generated_at"], "attribution": d["attribution"]}
