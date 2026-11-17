"""展望図の実証 段階2.5 第3部: 図に出す呼び名(格の決め方は段階2 のまま。変えるのは図に出す文字だけ)。

決まり(docs/panorama-stage2.5-instructions.md 5 章):
1. 76 座は MOUNTAINS の name から括弧の補足を外したもの(辞書の display)。百名山でもある 42 座も同じ。
   例外: m002 は「八ヶ岳(赤岳)」で、外すと「八ヶ岳」になり、指示書が直したい問題そのもの(赤岳に「八ヶ岳」と出る)に戻る。
   指示書の例(赤岳)に合わせ、この 1 座だけ「赤岳」にする(NAME_OVERRIDE_M76。報告書に書く)。
2. 76 座でない百名山は、1003 山の山名から ＜山頂名＞・（別名）を外したもの。ただし次のどれかなら段階2 の呼び名のまま:
   (a) 外した山名が、1003 山の中で 2 つ以上の山に使われている(例: 駒ヶ岳 → 魚沼駒ヶ岳、くじゅう連山 → 九重山)。
   (b) 百名山の呼び名が、外した（別名）か＜山頂名＞の部分そのもの(例: 東岳（悪沢岳）→ 悪沢岳、水晶岳（黒岳）→ 黒岳)。
   (c) 2 つの名前に共通の 2 文字が無い(別の名前で呼ばれている。例: 鳳凰山 / 観音ヶ岳、大峰山 / 八経ヶ岳)。
3. それ以外の山は段階2 のまま。
"""
from __future__ import annotations

import re
from collections import Counter

import peak_dictionary as pdict

NAME_OVERRIDE_M76 = {"m002": "赤岳"}


def alias_parts(name: str) -> list:
    return [x.strip() for x in re.findall(r"[＜（(](.*?)[＞）)]", name)]


def shares_bigram(a: str, b: str) -> bool:
    ga = {a[i:i + 2] for i in range(len(a) - 1)}
    gb = {b[i:i + 2] for i in range(len(b) - 1)}
    return bool(ga & gb)


def hyakumeizan_label(hy_name: str, material_name: str, same_name_count: int):
    """76 座でない百名山の呼び名と、その理由。返り値 (呼び名, 理由)。"""
    stripped = pdict.strip_decor(material_name)
    if stripped == hy_name:
        return hy_name, "同じ"
    if same_name_count >= 2:
        return hy_name, "段階2 のまま(1003 山に同じ山名が複数)"
    if hy_name in alias_parts(material_name):
        return hy_name, "段階2 のまま(百名山の呼び名が別名・山頂名の部分)"
    if not shares_bigram(hy_name, stripped):
        return hy_name, "段階2 のまま(名前に共通の部分が無い)"
    return stripped, "1003 山の山名"


def m76_label(entry: dict):
    if entry["id"] in NAME_OVERRIDE_M76:
        return NAME_OVERRIDE_M76[entry["id"]], f"例外(括弧を外すと「{entry['display']}」)"
    return entry["display"], "MOUNTAINS の name"


def apply(marks: dict, materials: list, dictionary: pdict.PeakDictionary) -> tuple:
    """段階2 の印(PeakDictionary.attach の返り値)の display を、段階2.5 の呼び名に直した写しと、変わった一覧を返す。"""
    cnt = Counter(pdict.strip_decor(m["name"]) for m in materials if m["src"] == "gsi1003")
    by_id = {m["id"]: m for m in materials}
    m76 = dictionary.m76_by_id
    out, changed = {}, []
    for mid, mk in marks.items():
        mk2 = dict(mk)
        if mk.get("m76_ids"):
            e = m76[mk["m76_ids"][0]]
            lab, why = m76_label(e)
            mk2["display"] = lab
            mk2["alt_name"] = e["name"] if e["name"] != lab else None
        elif mk.get("hyakumeizan"):
            mat = by_id[mid]
            lab, why = hyakumeizan_label(mk["hyakumeizan"], mat["name"], cnt[pdict.strip_decor(mat["name"])])
            mk2["display"] = lab
        else:
            out[mid] = mk2
            continue
        mk2["name_rule"] = why
        if mk2["display"] != mk["display"]:
            changed.append({"material_id": mid, "tier": mk["tier"], "stage2": mk["display"], "stage25": mk2["display"], "why": why})
        out[mid] = mk2
    return out, changed


def names_table(dictionary: pdict.PeakDictionary, materials: list) -> list:
    """百名山 100 座の「百名山の呼び名 / 1003 山の山名 / 今回図に出す名前」。"""
    cnt = Counter(pdict.strip_decor(m["name"]) for m in materials if m["src"] == "gsi1003")
    m76_by_hy = {e["hyakumeizan_no"]: e for e in dictionary.m76 if e.get("hyakumeizan_no")}
    rows = []
    for h in dictionary.hy:
        mat = h["material"]["name"]
        if h["no"] in m76_by_hy:
            lab, why = m76_label(m76_by_hy[h["no"]])
            why = f"76 座 {m76_by_hy[h['no']]['id']}: {why}"
        else:
            lab, why = hyakumeizan_label(h["name"], mat, cnt[pdict.strip_decor(mat)])
        rows.append({"no": h["no"], "hyakumeizan": h["name"], "material": mat, "label": lab, "why": why,
                     "changed": lab != h["name"]})
    return rows
