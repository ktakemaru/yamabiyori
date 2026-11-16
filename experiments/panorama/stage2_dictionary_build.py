"""展望図の実証 段階2 第1部: 山名辞書の最初の版を作る(dictionary/ の JSON を書き、材料と照らして確かめる)。

使い方(リポジトリのルートで。通信しない):
    ./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_dictionary_build.py [--check-only]

入力: cache/panorama/gsi_1003/ の GeoJSON(国土地理院「日本の主な山岳標高」。読むだけ)、MOUNTAINS(import して読むだけ)。
出力: experiments/panorama/dictionary/hyakumeizan.json・mountains76.json・similar_names.json(座標は入れない)、
      out/panorama/dictionary_check.json(照合の結果。材料の山名を含むので out/ に置く)。

辞書の山の指し方: 1003 山は「山名＜山頂名＞・標高・都道府県」の 3 つ(材料の中で一意)。76 座は MOUNTAINS の id。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stage2_common as c  # noqa: E402
import stage1_daibosatsu as s1  # noqa: E402
from mountain_weather_core import MOUNTAINS  # noqa: E402

DICT_DIR = os.path.join(HERE, "dictionary")

# ---------------------------------------------------------------------------
# 日本百名山(深田久弥『日本百名山』の 100 座。番号は書名の並び)
# (番号, 百名山の呼び名, 材料の山名, 材料の標高, 材料の都道府県, 代表の峰, 不確か, 対応の根拠)
#   代表の峰: 百名山が山のまとまりを指すとき、どの峰を代表にしたか(None は山名そのもの)
#   不確か: 代表の峰に別の考え方がありうるもの(利用者に決めてもらう)
# ---------------------------------------------------------------------------
H = [
    (1, "利尻岳", "利尻山（利尻富士）", 1721, "北海道", None, False, "百名山の呼び名は利尻岳。材料は利尻山"),
    (2, "羅臼岳", "羅臼岳", 1660, "北海道", None, False, ""),
    (3, "斜里岳", "斜里岳", 1547, "北海道", None, False, ""),
    (4, "阿寒岳", "雌阿寒岳", 1499, "北海道", "雌阿寒岳", True, "阿寒岳は雌阿寒岳・雄阿寒岳の総称。最高点の雌阿寒岳を代表に(照合のページの標高 1499m も雌阿寒岳)。雄阿寒岳は材料に無い"),
    (5, "大雪山", "大雪山（ヌタプカウシペ）＜旭岳＞", 2291, "北海道", "旭岳", False, "大雪山は山のまとまり。最高点の旭岳"),
    (6, "トムラウシ", "トムラウシ山", 2141, "北海道", None, False, "材料はトムラウシ山"),
    (7, "十勝岳", "十勝岳", 2077, "北海道", None, False, ""),
    (8, "幌尻岳", "幌尻岳", 2052, "北海道", None, False, ""),
    (9, "後方羊蹄山", "羊蹄山（蝦夷富士）", 1898, "北海道", None, False, "百名山の呼び名は後方羊蹄山。材料は羊蹄山"),
    (10, "岩木山", "岩木山", 1624, "青森県", None, False, "照合のページは 1625m、材料は 1624m"),
    (11, "八甲田山", "八甲田山＜大岳＞", 1584, "青森県", "大岳", False, "八甲田山は山のまとまり。最高点の大岳"),
    (12, "八幡平", "八幡平", 1613, "岩手県", None, False, ""),
    (13, "岩手山", "岩手山", 2038, "岩手県", None, False, ""),
    (14, "早池峰", "早池峰山", 1917, "岩手県", None, False, "百名山の呼び名は早池峰。材料は早池峰山"),
    (15, "鳥海山", "鳥海山＜新山＞", 2236, "山形県", "新山", False, "最高点の新山"),
    (16, "月山", "月山", 1984, "山形県", None, False, ""),
    (17, "朝日岳", "朝日岳＜大朝日岳＞", 1870, "山形県", "大朝日岳", False, "朝日連峰の主峰・最高点の大朝日岳。同じ名前の朝日岳が材料に 4 つある"),
    (18, "蔵王山", "蔵王山＜熊野岳＞", 1841, "山形県", "熊野岳", False, "最高点の熊野岳"),
    (19, "飯豊山", "飯豊山", 2105, "福島県", "飯豊山(本山)", True, "山名の峰(2105m)を代表に。最高点は大日岳(2128m、材料にあり)で、照合のページの標高 2128m はこちら"),
    (20, "吾妻山", "西吾妻山", 2035, "福島県 山形県", "西吾妻山", False, "吾妻連峰の最高点の西吾妻山"),
    (21, "安達太良山", "安達太良山", 1700, "福島県", "安達太良山(本峰)", True, "山名の峰(1700m)を代表に。最高点は鉄山(1709m、材料にあり)で、照合のページの標高 1709m はこちら"),
    (22, "磐梯山", "磐梯山", 1816, "福島県", None, False, ""),
    (23, "会津駒ヶ岳", "駒ヶ岳", 2133, "福島県", None, False, "材料は「駒ヶ岳」。福島県の 2133m"),
    (24, "那須岳", "那須岳＜茶臼岳＞", 1915, "栃木県", "茶臼岳", True, "主峰の茶臼岳(材料の山名も那須岳＜茶臼岳＞)を代表に。最高点は三本槍岳(1917m、材料にあり)で、照合のページの標高 1917m はこちら"),
    (25, "魚沼駒ヶ岳", "駒ヶ岳", 2003, "新潟県", None, False, "越後駒ヶ岳とも。材料は「駒ヶ岳」。新潟県の 2003m"),
    (26, "平ヶ岳", "平ヶ岳", 2141, "群馬県 新潟県", None, False, ""),
    (27, "巻機山", "巻機山", 1967, "群馬県 新潟県", None, False, ""),
    (28, "燧岳", "燧ヶ岳＜柴安嵓＞", 2356, "福島県", "柴安嵓", False, "百名山の呼び名は燧岳。材料は燧ヶ岳。最高点の柴安嵓。青森県の燧岳(781m)は別の山"),
    (29, "至仏山", "至仏山", 2228, "群馬県", None, False, ""),
    (30, "谷川岳", "谷川岳＜オキノ耳＞", 1977, "群馬県 新潟県", "オキノ耳", False, "谷川岳の最高点のオキノ耳"),
    (31, "雨飾山", "雨飾山", 1963, "新潟県 長野県", None, False, ""),
    (32, "苗場山", "苗場山", 2145, "新潟県 長野県", None, False, ""),
    (33, "妙高山", "妙高山", 2454, "新潟県", None, False, ""),
    (34, "火打山", "火打山", 2462, "新潟県", None, False, ""),
    (35, "高妻山", "高妻山", 2353, "新潟県 長野県", None, False, ""),
    (36, "男体山", "男体山", 2486, "栃木県", None, False, "茨城県の男体山(654m)は別の山"),
    (37, "奥白根山", "白根山", 2578, "群馬県 栃木県", None, False, "日光白根山とも。材料は「白根山」。群馬県・栃木県の 2578m"),
    (38, "皇海山", "皇海山", 2144, "栃木県 群馬県", None, False, ""),
    (39, "武尊山", "武尊山", 2158, "群馬県", None, False, ""),
    (40, "赤城山", "赤城山＜黒檜山＞", 1828, "群馬県", "黒檜山", False, "赤城山は山のまとまり。最高点の黒檜山"),
    (41, "草津白根山", "本白根山", 2171, "群馬県", "本白根山", True, "最高点の本白根山を代表に(照合のページの標高 2171m)。山名の白根山(2160m、材料にあり)を代表にする考え方もある"),
    (42, "四阿山", "四阿山", 2354, "長野県 群馬県", None, False, ""),
    (43, "浅間山", "浅間山", 2568, "群馬県 長野県", None, False, ""),
    (44, "筑波山", "筑波山", 877, "茨城県", "女体山", False, "材料の筑波山(877m)は最高点の女体山"),
    (45, "白馬岳", "白馬岳", 2932, "富山県 長野県", None, False, ""),
    (46, "五竜岳", "五龍岳", 2814, "富山県", None, False, "材料の表記は五龍岳"),
    (47, "鹿島槍岳", "鹿島槍ヶ岳", 2889, "富山県 長野県", None, False, "百名山の呼び名は鹿島槍岳。材料は鹿島槍ヶ岳"),
    (48, "剱岳", "剱岳", 2999, "富山県", None, False, ""),
    (49, "立山", "立山＜大汝山＞", 3015, "富山県", "大汝山", True, "最高点の大汝山を代表に。一般に山頂とされるのは雄山(3003m、材料に無い。ヤマビヨリの m065 立山(雄山))"),
    (50, "薬師岳", "薬師岳", 2926, "富山県", None, False, "岩手県の薬師岳(1645m)は別の山"),
    (51, "黒部五郎岳", "黒部五郎岳（中ノ俣岳）", 2840, "富山県 岐阜県", None, False, ""),
    (52, "黒岳", "水晶岳（黒岳）", 2986, "富山県", None, False, "百名山の黒岳は水晶岳。材料は水晶岳（黒岳）"),
    (53, "鷲羽岳", "鷲羽岳", 2924, "富山県 長野県", None, False, ""),
    (54, "槍ヶ岳", "槍ヶ岳", 3180, "長野県", None, False, ""),
    (55, "穂高岳", "奥穂高岳", 3190, "長野県 岐阜県", "奥穂高岳", False, "穂高岳は山のまとまり。最高点の奥穂高岳"),
    (56, "常念岳", "常念岳", 2857, "長野県", None, False, ""),
    (57, "笠ヶ岳", "笠ヶ岳", 2897, "岐阜県", None, False, "長野県の笠ヶ岳(2076m)は別の山"),
    (58, "焼岳", "焼岳", 2455, "長野県 岐阜県", None, False, ""),
    (59, "乗鞍岳", "乗鞍岳＜剣ヶ峰＞", 3026, "岐阜県 長野県", "剣ヶ峰", False, "最高点の剣ヶ峰"),
    (60, "御嶽", "御嶽山＜剣ヶ峰＞", 3067, "長野県", "剣ヶ峰", False, "百名山の呼び名は御嶽。最高点の剣ヶ峰"),
    (61, "美ヶ原", "美ヶ原＜王ヶ頭＞", 2034, "長野県", "王ヶ頭", False, "最高点の王ヶ頭"),
    (62, "霧ヶ峰", "霧ヶ峰＜車山＞", 1925, "長野県", "車山", False, "最高点の車山"),
    (63, "蓼科山", "蓼科山", 2531, "長野県", None, False, "照合のページは 2530m、材料は 2531m"),
    (64, "八ヶ岳", "赤岳", 2899, "長野県 山梨県", "赤岳", False, "八ヶ岳は山のまとまり。最高点の赤岳"),
    (65, "両神山", "両神山", 1723, "埼玉県", None, False, ""),
    (66, "雲取山", "雲取山", 2017, "埼玉県 東京都", None, False, ""),
    (67, "甲武信岳", "甲武信ヶ岳", 2475, "埼玉県 山梨県 長野県", None, False, "百名山の呼び名は甲武信岳。材料は甲武信ヶ岳"),
    (68, "金峰山", "金峰山", 2599, "山梨県 長野県", None, False, "同じ表記の山が熊本県に、金峯山が山形県・鹿児島県にある"),
    (69, "瑞牆山", "瑞牆山", 2230, "山梨県", None, False, ""),
    (70, "大菩薩岳", "大菩薩嶺", 2057, "山梨県", None, False, "百名山の呼び名は大菩薩岳。材料は大菩薩嶺"),
    (71, "丹沢山", "丹沢山＜蛭ヶ岳＞", 1673, "神奈川県", "蛭ヶ岳", True, "丹沢山は山のまとまり。最高点の蛭ヶ岳を代表に(照合のページの標高 1673m)。山名の峰の丹沢山(1567m、材料にあり)を代表にする考え方もある"),
    (72, "富士山", "富士山＜剣ヶ峯＞", 3776, "山梨県 静岡県", "剣ヶ峯", False, "最高点の剣ヶ峯"),
    (73, "天城山", "天城山＜万三郎岳＞", 1405, "静岡県", "万三郎岳", False, "最高点の万三郎岳"),
    (74, "木曽駒ヶ岳", "駒ヶ岳", 2956, "長野県", None, False, "材料は「駒ヶ岳」。長野県の 2956m"),
    (75, "空木岳", "空木岳", 2864, "長野県", None, False, ""),
    (76, "恵那山", "恵那山", 2191, "長野県 岐阜県", None, False, ""),
    (77, "甲斐駒ヶ岳", "駒ヶ岳", 2967, "山梨県 長野県", None, False, "材料は「駒ヶ岳」。山梨県・長野県の 2967m"),
    (78, "仙丈岳", "仙丈ヶ岳", 3033, "山梨県 長野県", None, False, "百名山の呼び名は仙丈岳。材料は仙丈ヶ岳"),
    (79, "鳳凰山", "観音ヶ岳", 2841, "山梨県", "観音ヶ岳", False, "鳳凰山は地蔵ヶ岳・観音ヶ岳・薬師ヶ岳の総称。最高点の観音ヶ岳"),
    (80, "北岳", "北岳", 3193, "山梨県", None, False, "鹿児島県の御岳（北岳）は別の山"),
    (81, "間ノ岳", "間ノ岳", 3190, "山梨県 静岡県", None, False, ""),
    (82, "塩見岳", "塩見岳", 3052, "長野県 静岡県", None, False, ""),
    (83, "悪沢岳", "東岳（悪沢岳）", 3141, "静岡県", None, False, "材料は東岳（悪沢岳）"),
    (84, "赤石岳", "赤石岳", 3121, "長野県 静岡県", None, False, "照合のページは 3120m、材料は 3121m"),
    (85, "聖岳", "聖岳＜前聖岳＞", 3013, "長野県 静岡県", "前聖岳", False, "最高点の前聖岳"),
    (86, "光岳", "光岳", 2592, "静岡県 長野県", None, False, "照合のページは 2591m、材料は 2592m"),
    (87, "白山", "白山＜御前峰＞", 2702, "石川県 岐阜県", "御前峰", False, "最高点の御前峰"),
    (88, "荒島岳", "荒島岳", 1523, "福井県", None, False, ""),
    (89, "伊吹山", "伊吹山", 1377, "滋賀県", None, False, ""),
    (90, "大台ヶ原山", "大台ヶ原山＜日出ヶ岳＞", 1695, "奈良県 三重県", "日出ヶ岳", False, "最高点の日出ヶ岳"),
    (91, "大峰山", "八経ヶ岳", 1915, "奈良県", "八経ヶ岳", False, "大峰山は山のまとまり。最高点の八経ヶ岳"),
    (92, "大山", "大山＜剣ヶ峰＞", 1729, "鳥取県", "剣ヶ峰", False, "最高点の剣ヶ峰。神奈川県の大山(1252m、ヤマビヨリの m027)は別の山"),
    (93, "剣山", "剣山", 1955, "徳島県", None, False, "北海道の剣山(1205m)は別の山"),
    (94, "石鎚山", "石鎚山＜天狗岳＞", 1982, "愛媛県", "天狗岳", False, "最高点の天狗岳"),
    (95, "九重山", "くじゅう連山＜中岳＞", 1791, "大分県", "中岳", True, "最高点の中岳を代表に(照合のページの標高 1791m)。久住山(1786m、材料にあり)を代表にする考え方もある"),
    (96, "祖母山", "祖母山", 1756, "大分県 宮崎県", None, False, ""),
    (97, "阿蘇山", "阿蘇山＜高岳＞", 1592, "熊本県", "高岳", False, "阿蘇山は山のまとまり。最高点の高岳"),
    (98, "霧島山", "霧島山＜韓国岳＞", 1700, "宮崎県 鹿児島県", "韓国岳", False, "霧島山は山のまとまり。最高点の韓国岳"),
    (99, "開聞岳", "開聞岳", 924, "鹿児島県", None, False, ""),
    (100, "宮之浦岳", "宮之浦岳", 1936, "鹿児島県", None, False, ""),
]

# 照合のページ(ja.wikipedia.org「日本百名山」、2026-11-17 に 1 回だけ読んだ)の一覧の名前。
# 1〜27 は表の文字のまま。28〜100 は取得の道具の要約から取ったもので、表の文字そのままとは確かめていない。
WIKI_NAMES = {
    1: "利尻岳", 2: "羅臼岳", 3: "斜里岳", 4: "阿寒岳", 5: "大雪山", 6: "トムラウシ", 7: "十勝岳", 8: "幌尻岳",
    9: "後方羊蹄山", 10: "岩木山", 11: "八甲田山", 12: "八幡平", 13: "岩手山", 14: "早池峰", 15: "鳥海山", 16: "月山",
    17: "朝日岳", 18: "蔵王山", 19: "飯豊山", 20: "吾妻山", 21: "安達太良山", 22: "磐梯山", 23: "会津駒ヶ岳",
    24: "那須岳", 25: "魚沼駒ヶ岳", 26: "平ヶ岳", 27: "巻機山",
    28: "燧岳", 29: "至仏山", 30: "谷川岳", 31: "雨飾山", 32: "苗場山", 33: "妙高山", 34: "火打山", 35: "高妻山",
    36: "男体山", 37: "奥白根山", 38: "皇海山", 39: "武尊山", 40: "赤城山", 41: "草津白根山", 42: "四阿山",
    43: "浅間山", 44: "筑波山", 45: "白馬岳", 46: "五竜岳", 47: "鹿島槍岳", 48: "剱岳", 49: "立山本峰", 50: "薬師岳",
    51: "黒部五郎岳", 52: "黒岳", 53: "鷲羽岳", 54: "槍ヶ岳", 55: "穂高岳", 56: "常念岳", 57: "笠ヶ岳", 58: "焼岳",
    59: "乗鞍岳", 60: "御嶽山", 61: "美ヶ原", 62: "霧ヶ峰", 63: "蓼科山", 64: "八ヶ岳", 65: "両神山", 66: "雲取山",
    67: "甲武信岳", 68: "金峰山", 69: "瑞牆山", 70: "大菩薩岳", 71: "丹沢山", 72: "富士山", 73: "天城山",
    74: "木曽駒ヶ岳", 75: "空木岳", 76: "恵那山", 77: "甲斐駒ヶ岳", 78: "仙丈岳", 79: "鳳凰山", 80: "北岳",
    81: "間ノ岳", 82: "塩見岳", 83: "悪沢岳", 84: "赤石岳", 85: "聖岳", 86: "光岳", 87: "白山", 88: "荒島岳",
    89: "伊吹山", 90: "大台ヶ原山", 91: "大峰山", 92: "大山", 93: "剣山", 94: "石鎚山", 95: "九重山", 96: "祖母山",
    97: "阿蘇山", 98: "霧島山", 99: "開聞岳", 100: "宮ノ浦岳",
}
WIKI_VERBATIM_MAX = 27

# 76 座: 段階1 の対応(stage1_daibosatsu.load_materials: 名前が重なり 3km 以内、無ければ 500m 以内の最寄り)を使う。
# ただし、名前が重ならない対応のうち、別の山の点に付いたものは使わず、名前で照合し直す(理由を記録)。
M76_OVERRIDE = {
    "m050": ("金峰山", 2599, "山梨県 長野県",
             "段階1 の対応は北奥千丈岳(名前が重ならない・38.6m)。MOUNTAINS の m050 の座標は北奥千丈岳の近くにある。"
             "百名山の金峰山と同じ山として、材料の金峰山(2599m)に対応させた。MOUNTAINS の座標は変えていない"),
}


def strip_decor(name: str) -> str:
    """材料の山名から ＜山頂名＞・（別称）・(補足) を外す。"""
    s = re.sub(r"＜.*?＞", "", name)
    s = re.sub(r"[（(].*?[）)]", "", s)
    return s.strip()


def m76_display(name: str) -> str:
    """MOUNTAINS の name から図に使う名前。(補足) は外す(例: 黒岳(御坂山地) → 黒岳)。補足は辞書に残す。"""
    return strip_decor(name)


def material_key(m) -> dict:
    return {"name": m["name"], "ele_m": int(round(m["ele_m"])), "pref": m.get("pref")}


def find_by_key(gsi, name, ele, pref):
    return [m for m in gsi if m["name"] == name and int(round(m["ele_m"])) == int(ele) and m["pref"] == pref]


def build(check_only=False):
    gsi, gsi_file = s1.load_gsi()
    mats, pairs, _, _ = s1.load_materials()
    by_mid = {m["id"]: m for m in mats if m["src"] == "MOUNTAINS"}
    gsi_by_id = {m["id"]: m for m in gsi}
    # stage1 の対応(mountains id → gsi id)。load_materials は対応した 76 座を materials から外し、gsi 側に mountains_ids を付ける
    paired = {}
    for q in mats:
        for mid in q.get("mountains_ids", []):
            paired[mid] = q
    pair_info = {p["mountains"].split(" ")[0]: p for p in pairs}
    problems = []
    # ---- 百名山 ----
    hy = []
    used = {}
    for no, name, mname, ele, pref, rep, unc, note in H:
        hits = find_by_key(gsi, mname, ele, pref)
        if len(hits) != 1:
            problems.append(f"百名山 {no} {name}: 材料の候補が {len(hits)} 件")
        else:
            k = hits[0]["id"]
            if k in used:
                problems.append(f"百名山 {no} {name}: {used[k]} と同じ材料の山")
            used[k] = name
        hy.append({"no": no, "name": name, "material": {"name": mname, "ele_m": ele, "pref": pref},
                   "representative": rep, "uncertain": unc, "note": note,
                   "name_differs_from_material": strip_decor(mname) != name})
    # ---- 76 座 ----
    m76 = []
    gsi_to_hy = {}
    for h in hy:
        hits = find_by_key(gsi, h["material"]["name"], h["material"]["ele_m"], h["material"]["pref"])
        if hits:
            gsi_to_hy[hits[0]["id"]] = h
    for m in MOUNTAINS:
        mid = m["id"]
        entry = {"id": mid, "name": m["name"], "display": m76_display(m["name"]), "material": None,
                 "match": None, "note": ""}
        if mid in M76_OVERRIDE:
            nm, ele, pref, why = M76_OVERRIDE[mid]
            hits = find_by_key(gsi, nm, ele, pref)
            if len(hits) != 1:
                problems.append(f"76座 {mid}: 照合し直しの候補が {len(hits)} 件")
            entry["material"] = {"name": nm, "ele_m": ele, "pref": pref}
            entry["match"] = "name_override"
            entry["note"] = why
            q = hits[0] if hits else None
        elif mid in paired:
            q = paired[mid]
            pi = pair_info.get(mid, {})
            entry["material"] = material_key(q)
            entry["match"] = "stage1_pair_named" if pi.get("name_match") else "stage1_pair_near"
            entry["note"] = f"段階1 の対応(ずれ {pi.get('offset_m')}m)"
        else:
            q = None
            entry["match"] = "mountains_only"
            entry["note"] = "1003 山に対応が無い。MOUNTAINS の座標と標高を使う"
        h = gsi_to_hy.get(q["id"]) if q else None
        entry["hyakumeizan_no"] = h["no"] if h else None
        if h and h["name"] != entry["display"]:
            entry["note"] += f"。百名山の呼び名は「{h['name']}」(図ではこちらを使う)"
        m76.append(entry)
    # ---- 似た名前の組 ----
    groups = similar_groups(gsi, by_mid, hy, m76)
    if not check_only:
        os.makedirs(DICT_DIR, exist_ok=True)
        write(os.path.join(DICT_DIR, "hyakumeizan.json"), {
            "_source": "深田久弥『日本百名山』(新潮社)の 100 座。山名の一覧を ja.wikipedia.org「日本百名山」(2026-11-17 に 1 回読んだ)と照らした"
                       "(1〜27 番は表の文字のまま、28〜100 番は取得の道具の要約と照らしたもので、表の文字そのままとは確かめていない)。"
                       "材料は国土地理院「日本の主な山岳標高」(" + gsi_file + ")。座標は入れない(実行のときに材料から引く)。",
            "_rules": "material は材料の山を一意に決める手がかり(山名・標高・都道府県)。representative は、百名山が山のまとまりを指すときに代表にした峰。"
                      "uncertain は代表の峰に別の考え方がありうるもの。",
            "mountains": hy})
        write(os.path.join(DICT_DIR, "mountains76.json"), {
            "_source": "ヤマビヨリ(mountain_weather_core.MOUNTAINS)の id と name。1003 山との対応は段階1 の対応(stage1_daibosatsu.load_materials)を使い、"
                       "M76_OVERRIDE に書いたものだけ名前で照合し直した。座標は入れない。",
            "_rules": "display は図と文に使う名前(MOUNTAINS の name から (補足) を外したもの)。百名山にも入る山は、図では百名山の呼び名を使う。",
            "mountains": m76})
        write(os.path.join(DICT_DIR, "similar_names.json"), {
            "_source": "国土地理院「日本の主な山岳標高」と MOUNTAINS の山名から機械的に拾った(stage2_dictionary_build.similar_groups)。座標は入れない。",
            "_rules": "飾り(＜山頂名＞・（別称）)を外した名前が同じ、または一方が他方を含む(3 文字以上)山を組にする。"
                      "百名山か 76 座を含む組だけを入れる。見分けの手がかりは標高・都道府県(76 座は MOUNTAINS の地域も)。",
            "groups": groups})
    chk = {"gsi_file": gsi_file, "problems": problems, "n_hyakumeizan": len(hy),
           "n_uncertain": sum(1 for h in hy if h["uncertain"]),
           "n_m76": len(m76), "m76_match": {k: sum(1 for e in m76 if e["match"] == k) for k in
                                           ("stage1_pair_named", "stage1_pair_near", "name_override", "mountains_only")},
           "m76_in_hyakumeizan": sum(1 for e in m76 if e["hyakumeizan_no"]),
           "hyakumeizan_with_m76": len({e["hyakumeizan_no"] for e in m76 if e["hyakumeizan_no"]}),
           "wiki_diff": [{"no": no, "dictionary": n, "page": WIKI_NAMES.get(no),
                          "page_verbatim": no <= WIKI_VERBATIM_MAX} for no, n, *_ in H if WIKI_NAMES.get(no) != n],
           "n_groups": len(groups),
           "name_differs": [h["name"] + " ← " + h["material"]["name"] for h in hy if h["name_differs_from_material"]],
           "m76_display_differs_from_hyakumeizan": [
               {"id": e["id"], "mountains": e["display"], "hyakumeizan": next(h["name"] for h in hy if h["no"] == e["hyakumeizan_no"])}
               for e in m76 if e["hyakumeizan_no"] and next(h["name"] for h in hy if h["no"] == e["hyakumeizan_no"]) != e["display"]]}
    c.dump(chk, os.path.join(c.OUT_ROOT, "dictionary_check.json"))
    return chk


def similar_groups(gsi, by_mid, hy, m76):
    items = []
    for q in gsi:
        items.append({"key": {"name": q["name"], "ele_m": int(round(q["ele_m"])), "pref": q["pref"]},
                      "base": s1.norm(strip_decor(q["name"])), "src": "gsi1003"})
    for e in m76:
        if e["match"] == "mountains_only":
            m = by_mid[e["id"]]
            items.append({"key": {"id": e["id"], "name": m["name"], "ele_m": int(round(m["ele_m"]))},
                          "base": s1.norm(strip_decor(m["name"])), "src": "MOUNTAINS"})
    hy_keys = {(h["material"]["name"], h["material"]["ele_m"], h["material"]["pref"]): h for h in hy}
    m76_keys = {}
    for e in m76:
        if e["material"]:
            m76_keys[(e["material"]["name"], e["material"]["ele_m"], e["material"]["pref"])] = e
    region = {m["id"]: m.get("region") for m in MOUNTAINS}
    # 組を作る: base が同じ、または一方が他方を含む(短いほうが 3 文字以上)
    n = len(items)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[a] = b
    by_base = {}
    for i, it in enumerate(items):
        by_base.setdefault(it["base"], []).append(i)
    for ids in by_base.values():
        for j in ids[1:]:
            union(ids[0], j)
    bases = [b for b in by_base if len(b) >= 3]
    for a in by_base:
        for b in bases:
            if a != b and b in a:
                union(by_base[a][0], by_base[b][0])
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        members = []
        mark = False
        for i in ids:
            it = items[i]
            k = it["key"]
            tag = {}
            if it["src"] == "gsi1003":
                kk = (k["name"], k["ele_m"], k["pref"])
                if kk in hy_keys:
                    tag["hyakumeizan"] = hy_keys[kk]["name"]
                if kk in m76_keys:
                    tag["m76"] = m76_keys[kk]["id"]
                    tag["region"] = region.get(m76_keys[kk]["id"])
            else:
                tag["m76"] = k["id"]
                tag["region"] = region.get(k["id"])
            mark = mark or bool(tag)
            members.append({**k, **tag})
        if mark:
            members.sort(key=lambda x: -x["ele_m"])
            out.append({"names": sorted({strip_decor(x["name"]) for x in members}), "members": members})
    out.sort(key=lambda gr: gr["names"][0])
    return out


def write(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()
    chk = build(args.check_only)
    print(json.dumps({k: v for k, v in chk.items()}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
