"""展望図の実証 段階2: 山名辞書(dictionary/ の JSON)を読み、材料の山に格と呼び名を当てる部品(通信しない)。

格(出し方の段)は、辞書に手で書かず、ここで機械的に決める:
- 大: 日本百名山
- 中: ヤマビヨリの 76 座(百名山を除く)
- 小: それ以外で、その場所から見つけやすい山(選び方は呼ぶ側。stage2_view.choose_minor)
- 出さない: 上のどれでもない山

呼び名:
- 百名山は『日本百名山』の呼び方、76 座は MOUNTAINS の name から (補足) を外したもの。両方に入る山は百名山の呼び方。
- それ以外は、材料の山名から ＜山頂名＞・（別称）を外したもの。ただし、＜山頂名＞の付いた山で、
  同じ山名の中でいちばん高い峰でないもの(丹沢山＜塔ノ岳＞・大雪山＜黒岳＞ など)は、山頂名を呼び名にする
  (外すだけだと、別の峰が同じ呼び名になるため。指示書の決まりに足したもの)。
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DICT_DIR = os.path.join(HERE, "dictionary")

TIER_BIG, TIER_MID, TIER_SMALL = "大", "中", "小"
TIER_RANK = {TIER_BIG: 0, TIER_MID: 1, TIER_SMALL: 2}


def _load(name, dict_dir=DICT_DIR):
    with open(os.path.join(dict_dir, name), encoding="utf-8") as fh:
        return json.load(fh)


def load(dict_dir=DICT_DIR) -> dict:
    return {"hyakumeizan": _load("hyakumeizan.json", dict_dir)["mountains"],
            "m76": _load("mountains76.json", dict_dir)["mountains"],
            "similar": _load("similar_names.json", dict_dir)["groups"]}


def strip_decor(name: str) -> str:
    s = re.sub(r"＜.*?＞", "", name)
    s = re.sub(r"[（(].*?[）)]", "", s)
    return s.strip()


def summit_name(name: str):
    m = re.search(r"＜(.*?)＞", name)
    if not m:
        return None
    return re.sub(r"[（(].*?[）)]", "", m.group(1)).strip()


def tier_of(is_hyakumeizan: bool, is_m76: bool):
    """格の決まり(大・中。小は場所ごとに別に決める)。どれでもなければ None。"""
    if is_hyakumeizan:
        return TIER_BIG
    if is_m76:
        return TIER_MID
    return None


def key_of(m) -> tuple:
    return (m["name"], int(round(m["ele_m"])), m.get("pref"))


class PeakDictionary:
    def __init__(self, dict_dir=DICT_DIR):
        d = load(dict_dir)
        self.hy = d["hyakumeizan"]
        self.m76 = d["m76"]
        self.similar = d["similar"]
        self.hy_by_key = {(h["material"]["name"], h["material"]["ele_m"], h["material"]["pref"]): h for h in self.hy}
        self.m76_by_key = {}
        self.m76_by_id = {e["id"]: e for e in self.m76}
        for e in self.m76:
            if e["material"]:
                self.m76_by_key.setdefault((e["material"]["name"], e["material"]["ele_m"], e["material"]["pref"]),
                                           []).append(e)
        self._base_top = None

    def attach(self, materials: list) -> dict:
        """材料(1003 山 + MOUNTAINS だけの山)に印を付ける。返り値: 材料の id → 印。
        材料に無い百名山・76 座(対応が付かないもの)は missing に入れる。"""
        top = {}
        for m in materials:
            if m["src"] != "gsi1003":
                continue
            b = strip_decor(m["name"])
            if b not in top or m["ele_m"] > top[b]:
                top[b] = m["ele_m"]
        self._base_top = top
        out = {}
        seen_hy, seen_m76 = set(), set()
        for m in materials:
            hy, m76s = None, []
            if m["src"] == "gsi1003":
                k = key_of(m)
                hy = self.hy_by_key.get(k)
                m76s = self.m76_by_key.get(k, [])
            elif m["src"] == "MOUNTAINS":
                e = self.m76_by_id.get(m["id"])
                if e and e["match"] == "mountains_only":
                    m76s = [e]
            tier = tier_of(hy is not None, bool(m76s))
            if hy:
                seen_hy.add(hy["no"])
            for e in m76s:
                seen_m76.add(e["id"])
            out[m["id"]] = {"tier": tier, "display": self.display(m, hy, m76s),
                            "hyakumeizan_no": hy["no"] if hy else None, "hyakumeizan": hy["name"] if hy else None,
                            "m76_ids": [e["id"] for e in m76s], "m76_names": [e["display"] for e in m76s],
                            "uncertain": bool(hy and hy["uncertain"]),
                            "representative": hy.get("representative") if hy else None,
                            "alt_name": (m76s[0]["name"] if (not hy and m76s and m76s[0]["name"] != m76s[0]["display"])
                                         else None),
                            "own_name": summit_name(m["name"]) or strip_decor(m["name"])}
        self.missing = {"hyakumeizan": [h["name"] for h in self.hy if h["no"] not in seen_hy],
                        "m76": [e["id"] for e in self.m76 if e["id"] not in seen_m76]}
        return out

    def display(self, m, hy=None, m76s=()):
        if hy:
            return hy["name"]
        if m76s:
            return m76s[0]["display"]
        return self.default_display(m["name"], m["ele_m"])

    def default_display(self, name: str, ele: float) -> str:
        base = strip_decor(name)
        sn = summit_name(name)
        if sn and self._base_top is not None and ele < self._base_top.get(base, ele):
            return sn
        return base or name


def dedupe_labels(labels: list) -> list:
    """同じ図に同じ呼び名が 2 つ以上あるとき、格の低いほう(同じ格なら両方)に自分の峰の名前か標高を足す。
    labels: [{"display","tier","own_name","ele_m", ...}]。display を書き換えた写しを返す。"""
    out = [dict(x) for x in labels]
    by = {}
    for i, x in enumerate(out):
        by.setdefault(x["display"], []).append(i)
    for name, ids in by.items():
        if len(ids) < 2:
            continue
        best = min(TIER_RANK.get(out[i]["tier"], 9) for i in ids)
        n_best = sum(1 for i in ids if TIER_RANK.get(out[i]["tier"], 9) == best)
        for i in ids:
            x = out[i]
            alt = x.get("alt_name")       # 76 座は MOUNTAINS の name(例: 黒岳(御坂山地))
            own = x.get("own_name")
            if alt and alt != name:
                x["display"] = alt
            elif own and own != name:
                x["display"] = f"{name}({own})"
            elif not (TIER_RANK.get(x["tier"], 9) == best and n_best == 1):
                x["display"] = f"{name}({int(round(x['ele_m']))}m)"
    return out
