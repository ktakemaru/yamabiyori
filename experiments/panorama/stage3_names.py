"""展望図の実証 段階3 第2部-B: 図に出す呼び名の手直し(格の決め方・見える・見えないは変えない。変えるのは図に出す文字だけ)。

決まり(docs/panorama-stage3-instructions.md 7 章 3):
1. 図に出す名前の表で 1 件だけ直す: m055「木曽御嶽山」は図では「御嶽山」(MOUNTAINS の name は変えない)。
2. 括弧(「谷川岳(オキノ耳)」「男体山(654m)」「大山(193m)」など)は、**同じ図の中に同じ名前の山が 2 つ以上出るときだけ**付ける。
   段階2.5 までは、図に出ない候補の山も含めた全部の山で同じ名前を探して括弧を付けていた(stage2_place.global_labels)。
   段階3 は、その図に名前を出す山(大・中の見える/きわどい + 選んだ小)が出そろってから、その中だけで同じ名前を探す。
   括弧の中身の決め方(76 座は MOUNTAINS の name、それ以外は自分の峰の名前か標高)は段階2 の dedupe_labels のまま。
3. 蛭ヶ岳(百名山の丹沢山の代表として赤)と丹沢山(76 座として青)が並ぶ件は変えない(どの図で起きるかを報告するだけ)。
"""
from __future__ import annotations

import re

import peak_dictionary as pdict

# 図に出す名前の表(76 座の id → 図に出す名前)。段階2.5 の NAME_OVERRIDE_M76(m002 → 赤岳)に 1 件足す。
DISPLAY_OVERRIDE_M76 = {"m055": "御嶽山"}

BRACKET_RE = re.compile(r"[（(].*?[）)]")


def apply_overrides(marks: dict) -> tuple:
    """段階2.5 の印(stage25_names.apply の返り値)のうち、76 座の図に出す名前を表で直した写しと、変えた一覧。"""
    out, changed = {}, []
    for mid, mk in marks.items():
        mk2 = dict(mk)
        ids = mk.get("m76_ids") or []
        if ids and ids[0] in DISPLAY_OVERRIDE_M76:
            new = DISPLAY_OVERRIDE_M76[ids[0]]
            if mk2.get("display") != new:
                changed.append({"material_id": mid, "m76_id": ids[0], "stage25": mk2.get("display"), "stage3": new})
                mk2["display"] = new
        out[mid] = mk2
    return out, changed


def figure_labels(rows: list) -> list:
    """図に名前を出す行(順番どおり)の呼び名。同じ図に同じ呼び名が 2 つ以上あるときだけ括弧を付ける
    (付け方は peak_dictionary.dedupe_labels)。"""
    items = [{"display": r["display"], "tier": r["tier"] or "小", "own_name": r.get("own_name"),
              "alt_name": r.get("alt_name"), "ele_m": r["ele_m"]} for r in rows]
    return [x["display"] for x in pdict.dedupe_labels(items)]


def has_bracket(label: str) -> bool:
    return bool(BRACKET_RE.search(label))


def bracket_check(labels: list) -> dict:
    """括弧つきの名前が、同じ図に同じ元の名前の山が 2 つ以上あるときだけ出ているか。
    返り値: {"bracketed": [...], "without_pair": [...]}(without_pair は空であるべき)。"""
    base = [BRACKET_RE.sub("", x).strip() for x in labels]
    out = {"bracketed": [], "without_pair": []}
    for lab, b in zip(labels, base):
        if not has_bracket(lab):
            continue
        out["bracketed"].append(lab)
        if base.count(b) < 2:
            out["without_pair"].append(lab)
    return out
