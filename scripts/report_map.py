"""探索モードのレポートの地図「登山レーダー」(行ける山の地図。呼び名は利用者の決定 2026-12-08)。scripts/render_report.py --map を付けたときだけ使う(2026-12-08)。

- payload(...): 数値データ(--json-out)から、地図に置くものを集める(scripts/report_baseline.py が呼ぶ)。数字は数値データのまま。
- render(payload): 1 つで完結した HTML の部品(図・ボタン・つまみ・押したときの文・凡例。外のファイルを読まない)。
描く部分は biyori_map(ビヨリコンシェルの地図の写し)。説明は docs/report-map.md。標準ライブラリのみ・通信しない・同じ入力なら同じ出力。
"""
import json
from datetime import date
import re
import sys
from html import escape
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
import cloud_grid  # noqa: E402  地図の枠と出発地(雲の格子と同じ枠を使う)
import sky_above  # noqa: E402  頭の上の雲の文(数値データに sky_above があるときだけ。2026-12-09)
from biyori_map import base as B  # noqa: E402

NAME = "登山レーダー"            # 地図の呼び名(利用者の決定 2026-12-08。ホシビヨリは「星空レーダー」、コンシェルは「週末レーダー」)
TAGLINE = "予報から、行ける山を探す地図です。"      # 「レーダー」が今の観測と読まれないように、名前のすぐ下に出す
# 出発地(利用者の決定 2026-12-08: 東京駅。座標はホシビヨリ generate_report.py の TOKYO_LAT・TOKYO_LON と同じ値)。値は cloud_grid.py に置く
ORIGIN = cloud_grid.MAP_ORIGIN
RINGS_KM = (100, 200)          # 出発地からの輪(直線距離)
LABEL_TOP = 5                  # おすすめ(picks)が無いときに名前を出す、行ける山の数(レポートの並びの上から)
# マーク(2026-12-11。利用者が 2026-12-10 に見本で決めた見た目): 白い丸の中に緑の山マーク 1〜3 つ。大きさで良し悪しを表さない
# (行ける山・見送る山は同じ大きさ。小さい山が「低い山」に読めるため)。数の決まりは仮置き: 3 つ = g、2 つ = c、1 つ = s、基準未満 l は点
R_MARK = 5.5                   # 山マーク 1〜3 つの丸の半径(行ける山・見送る山で同じ)。2026-12-20: 7 → 5.5(共通の決まり 2「小さい = 候補」。コンシェルの R_TIER[3])
R_TOP = 10.0                   # 名前を出す山(おすすめ・その日の上位)のマークの半径(2026-12-11)。2026-12-20: 9.5 → 10(「大きい = おすすめ」。コンシェルの R_TIER[1])
R_GO, R_SKIP, R_LOW = R_MARK, 4.5, 2.2  # マークの半径(行ける山・見送る山・基準未満)
GREEN = "#3B6D11"              # 陸地と山マークの緑(利用者の決定 2026-12-10)。共通の決まりの山の色 #3B6D4A にしていないのは、
                               # この色を確かめるテスト(test_cloud_height_map)があるため(2026-12-20。報告書の決めてほしいこと)
PEAK = "M-3.6,2.9L0,-3.3L3.6,2.9Z"        # 山マーク 1 つ(丸の半径 12 の座標で、幅 7.2)
PEAK_AT = {1: ((0, 0),), 2: ((-4.2, 0.4), (4.2, 0.4)), 3: ((0, -3.9), (-4.4, 3.6), (4.4, 3.6))}   # 1 つは中央、2 つは横並び、3 つは三角
MIN_GAP_PX = 9.0               # 近すぎる山を離す間(中心の間。押しやすさのため)
START_TIER = 2                 # つまみの最初の位置(1 = 行ける山だけ、2 = 見送る山も、3 = 基準未満の山も)
LOW_DOT = "#8E8C84"
NO_COORD_NOTE = "この数値データには山の座標が無いため、地図は出していません。"
# 2026-12-12(利用者の決定 2026-12-11 夜: 登山レーダーと星空レーダーを合わせられる所は合わせる): 先の日を選んだときの 1 行。
# 星空レーダーの「先の予報なので、雲の出方は変わりやすいです(粗い予報で塗っています)。」と前半が同じ言い回し
FAR_NOTE = "先の予報なので、雲の出方は変わりやすいです。"
FAR_FROM_DAYS = 3              # 数値データの作成日(generated)から数えてこの日数より先の日(今日を 1 日目として 4 日目から)。仮置き

DATE_RE = re.compile(r"^\d{4}-(\d\d)-(\d\d)\((.)\)$")
NAME_RE = re.compile(r"^(.*)\((\d+)m\)$")


def _md(label):
    m = DATE_RE.match(label or "")
    return (f"{int(m.group(1))}/{int(m.group(2))}", m.group(3)) if m else (str(label), "")


def _short(name):
    """ラベル用の短い名前(括弧の前。正本の「山は名前の括弧の前」と同じ)。"""
    return name.split("(")[0]


def category(score, hazard_class, min_score):
    """その日の山の種類: g = 行ける山、c = 行ける山(危険信号が注意)、s = 見送る山(基準点以上だが警戒以上)、l = 基準未満。"""
    if score is None or score < min_score:
        return "l"
    return "s" if hazard_class == "warning" else "c" if hazard_class == "caution" else "g"


def payload(data, days, pick_labels=(), cloud=None):
    """数値データ → 地図に置くもの。days: 地図に出す日(並びを直したあとの日。report_baseline.ranked_day)。
    pick_labels: おすすめの山(数値データの山の名前。例 '霧ヶ峰(車山)(1925m)')。cloud: 雲の格子(第3部。無ければ None)。
    山の座標(data["mountains"])が無いときは None(地図を出さない)。"""
    mts = data.get("mountains")
    if not isinstance(mts, list) or not mts or not days:
        return None
    min_score = data["min_score"]
    by_id = {m["id"]: i for i, m in enumerate(mts) if m.get("id") and m.get("lat") is not None and m.get("lon") is not None}
    if not by_id:
        return None
    out_m = [{"id": m["id"], "name": m["name"], "elevation_m": m.get("elevation_m"), "lat": m["lat"], "lon": m["lon"],
              "cats": [None] * len(days), "info": [""] * len(days)} for m in mts if m.get("id") in by_id]
    pos = {m["id"]: k for k, m in enumerate(out_m)}
    picks = set(pick_labels or ())
    sky = data.get("sky_above") if isinstance(data.get("sky_above"), dict) else {}
    sky_hours = tuple(sky.get("hours") or sky_above.HOURS)
    out_d = []
    for di, d in enumerate(days):
        rows = {r.get("id"): r for r in d["rows"]}
        sky_day = (sky.get("days") or {}).get(d["date"]) or {}
        n = {"go": 0, "skip": 0, "low": 0}
        sky_go_overcast = 0
        label_ids = []
        for a in d["all"]:
            k = pos.get(a.get("id"))
            if k is None:
                continue
            m = out_m[k]
            c = category(a["score"], a["hazard_class"], min_score)
            m["cats"][di] = c
            n["go" if c in ("g", "c") else "skip" if c == "s" else "low"] += 1
            elev = f"({m['elevation_m']}m)" if m.get("elevation_m") is not None else ""
            head = f"{m['name']}{elev}"
            if c == "l":
                m["info"][di] = f"{head} — {a['score']:.1f}点(基準の {min_score:.0f} 点未満)。"
                continue
            kind = "見送る山" if c == "s" else "行ける山"
            r = rows.get(a.get("id"))
            if r is None:                      # 基準点以上だが、表の行が無い(上位だけを出す設定のとき)
                m["info"][di] = f"{head} — {kind}。{a['score']:.1f}点。"
                continue
            hz = r["cells"]["hazard"] if a["hazard_class"] != "none" else "危険信号なし"
            wind = f"稜線の風 {r['ridge_wind_ms']:.1f} m/s。" if r.get("ridge_wind_ms") is not None else ""
            m["info"][di] = f"{head} — {kind}。{a['score']:.1f}点。{hz}。{wind}"
            sv = sky_day.get(a.get("id"))
            if sv:                             # 2026-12-09: 頭の上の雲(段階が出るときだけ 1 文)
                m["info"][di] += sky_above.popup_sentence(sv, sky_hours)
                if c in ("g", "c") and sv.get("stage") == "overcast":
                    sky_go_overcast += 1
            if a.get("mountain") in picks:
                label_ids.append(m["id"])
        if not picks:                          # おすすめが無いとき: 行ける山の、レポートの並びの上から
            label_ids = [r["id"] for r in d["rows"] if r.get("id") in pos and r["hazard_class"] != "warning"][:LABEL_TOP]
        date_text, wd = _md(d["label"])
        out_d.append({"date": d["date"], "md": date_text, "wd": wd, "counts": n, "labels": label_ids, "sky_overcast": sky_go_overcast})
    return {"min_score": min_score, "origin": dict(ORIGIN), "rings_km": list(RINGS_KM), "days": out_d, "mountains": out_m,
            "picks": bool(picks), "cloud": cloud, "far": far_days(data.get("generated"), out_d)}


def start_day(days):
    """最初に開く日: 行ける山が 1 座以上ある最初の日(どの日にも無ければ最初の日)。2026-12-09。
    今日の行ける山が 0 座だと、開いた瞬間が「山が無く、全面が雲」の地図になるため(利用者の返事はまだ。要らなければこの関数を 0 を返す形に戻す)。"""
    return next((i for i, d in enumerate(days) if d["counts"]["go"] > 0), 0)


def count_line(d, min_score):
    n = d["counts"]
    return f"{d['md']}({d['wd']}): 行ける山 {n['go']} 座・見送る山 {n['skip']} 座・基準未満 {n['low']} 座"


def empty_line(d, min_score):
    n = d["counts"]
    if n["go"]:
        return ""
    if n["skip"]:
        return f"この日は、行ける山がありません({min_score:.0f} 点以上の {n['skip']} 座は、どれも危険信号が警戒以上です)。"
    return f"この日は、行ける山がありません({min_score:.0f} 点以上の山がありません)。"


def peaks_svg(n):
    """山マーク n 個(1〜3)を、半径 12 の白い丸の中に置いた SVG(縮める前)。"""
    out = '<circle r="12" fill="#FFFFFF" stroke="#5F5E5A" stroke-width="1"/>'
    for x, y in PEAK_AT[n]:
        out += f'<path transform="translate({x},{y})" d="{PEAK}" fill="{GREEN}"/>'
    return out


MARK_COUNT = {"g": 3, "c": 2, "s": 1}     # その日の種類 → 山マークの数(l は点。仮置き)


TIER_TEXT = ("", "行ける山だけ", "見送る山({min:.0f} 点以上だが、危険信号が警戒以上)も", "基準未満の山も(対象の {n} 座すべて)")

CSS = (
    ".ymap{max-width:460px;margin:0 auto}"
    ".ymap-chips{display:grid;grid-template-columns:repeat(var(--ymap-n,7),minmax(0,1fr));gap:4px;padding:2px 0 8px}"
    ".ymap-chip{font:inherit;color:inherit;border:1px solid var(--line);background:var(--surface);border-radius:10px;padding:5px 0;"
    "cursor:pointer;line-height:1.25;text-align:center;font-size:13px}"
    ".ymap-chip small,.ymap-chip span{display:block;font-size:11px;font-weight:400;color:var(--muted)}"
    '.ymap-chip[aria-pressed="true"]{border-color:var(--accent);background:var(--accent-soft);color:var(--accent-ink);font-weight:700}'
    ".ymap-cnt{font-weight:700;margin:0 0 4px}.ymap-emp{color:var(--warn);font-weight:700;margin:0 0 4px}"
    ".ymap svg.ymap-svg{display:block;background:#fff;border-radius:10px;touch-action:manipulation}"
    ".ymap .mk{cursor:pointer}"
    '.ymap-svg[data-t="1"] .ly-s,.ymap-svg[data-t="1"] .ly-l,.ymap-svg[data-t="2"] .ly-l{display:none}'
    ".ymap-svg.nc .ymap-cw{display:none}"
    ".ymap-row{display:flex;align-items:center;gap:10px;margin:8px 0 0}.ymap-row input{flex:1;min-width:0}"
    ".ymap-hrow{display:flex;align-items:center;gap:10px;margin:0 0 6px}.ymap-hrow[hidden]{display:none}"
    ".ymap-hrow input{flex:1;min-width:0;height:32px}.ymap-hm{font-weight:700;min-width:4.2em;text-align:right}"
    ".ymap-sub{color:var(--muted);font-size:12.5px;margin:2px 0 6px}"
    ".ymap-info{min-height:3.2em;margin:8px 0;padding:8px 10px;background:var(--surface-2);border-radius:8px}"
    ".ymap-lg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--muted)}"
    ".ymap-lg span{display:inline-flex;align-items:center;gap:4px}"
    ".ymap-ck{display:inline-flex;align-items:center;gap:6px;margin:8px 0 2px;font-size:13px}"
    "th.ymap-th{cursor:pointer}th.ymap-th.ymap-sel{outline:2px solid var(--accent);outline-offset:-2px;border-radius:6px}"
) + B.CSS

JS = (
    "(function(){var root=document.getElementById('ymap');if(!root)return;var D=JSON.parse(document.getElementById('ymap-data').textContent);"
    "var svg=root.querySelector('.ymap-svg'),day=D.start,tier=+svg.getAttribute('data-t');"
    "function q(s){return root.querySelector(s);}"
    "function show(keep){"
    "svg.querySelectorAll('.mk').forEach(function(g){var c=D.c[+g.getAttribute('data-k')][day],v=g.getAttribute('data-v');"
    "g.style.display=(c===v||(v==='g'&&c==='c'))?'':'none';"
    "if(v==='g'){var r=g.querySelector('.rc');if(r)r.style.display=(c==='c')?'':'none';"
    "var m3=g.querySelector('.m3'),m2=g.querySelector('.m2');if(m3)m3.style.display=(c==='c')?'none':'';if(m2)m2.style.display=(c==='c')?'':'none';"
    "var top=D.top[day].indexOf(+g.getAttribute('data-k'))>=0,z=g.querySelector('.sz');if(z)z.setAttribute('transform','scale('+(top?D.sz[1]:D.sz[0])+')');}});"
    "D.top[day].forEach(function(k){var g=svg.querySelector('.ly-g .mk[data-k=\"'+k+'\"]');if(g)g.parentNode.appendChild(g);});"
    "svg.querySelectorAll('[data-d]').forEach(function(e){e.style.display=(+e.getAttribute('data-d')===day)?'':'none';});"
    "root.querySelectorAll('.ymap-chip').forEach(function(b){b.setAttribute('aria-pressed',(+b.getAttribute('data-day')===day)?'true':'false');});"
    "document.querySelectorAll('th.ymap-th').forEach(function(t){t.classList.toggle('ymap-sel',t.getAttribute('data-day')===D.dates[day]);});"
    "q('.ymap-cnt').textContent=D.cnt[day];var e=q('.ymap-emp');e.textContent=D.emp[day];e.hidden=!D.emp[day];"
    "q('.ymap-lvn').textContent=D.shown[day][tier-1]+' 座';q('.ymap-lvd').textContent=D.tiers[tier];"
    "var cn=q('.ymap-cn');if(cn)cn.textContent=D.cnote?D.cnote[day]:'';"
    "if(!keep)q('.ymap-info').textContent=D.hint;}"
    "root.addEventListener('click',function(ev){var b=ev.target.closest('.ymap-chip');if(b){day=+b.getAttribute('data-day');show();return;}"
    "var g=ev.target.closest('.mk');if(g)q('.ymap-info').textContent=D.i[+g.getAttribute('data-k')][day];});"
    "q('.ymap-lv').addEventListener('input',function(ev){tier=+ev.target.value;svg.setAttribute('data-t',tier);show(true);});"
    "var cc=q('.ymap-cc');if(cc)cc.addEventListener('change',function(ev){svg.classList.toggle('nc',!ev.target.checked);q('.ymap-cl').hidden=!ev.target.checked;"
    "var hr=q('.ymap-hrow');if(hr)hr.hidden=!ev.target.checked;});"
    "var hv=q('.ymap-hv');if(hv)hv.addEventListener('input',function(ev){var h=+ev.target.value;q('.ymap-hm').textContent=D.hm[h]+'m';"
    "svg.querySelectorAll('[data-h]').forEach(function(e){e.style.display=(+e.getAttribute('data-h')===h)?'':'none';});});"
    "document.querySelectorAll('th[data-day]').forEach(function(t){var i=D.dates.indexOf(t.getAttribute('data-day'));if(i<0)return;"
    "t.classList.add('ymap-th');t.addEventListener('click',function(){day=i;show();});});"
    "show();})();"
)


# 先の日がある地図だけ、日を替えたときに「先の予報」の 1 行を出し分ける(先の日が無い地図のスクリプトは今までと 1 文字も同じ)
JS_FAR = ("var e=q('.ymap-emp');", "var fn=q('.ymap-fn');if(fn)fn.hidden=!D.far[day];var e=q('.ymap-emp');")


def far_days(generated, days):
    """数値データの作成日(YYYY-MM-DD)→ 日ごとに「先の日」か(作成日から FAR_FROM_DAYS 日より先)。作成日が読めなければ全部 False。"""
    try:
        base = date.fromisoformat(str(generated))
    except ValueError:
        return [False] * len(days)
    out = []
    for d in days:
        try:
            out.append((date.fromisoformat(d["date"]) - base).days >= FAR_FROM_DAYS)
        except (KeyError, TypeError, ValueError):
            out.append(False)
    return out


def render(p):
    """payload(...) の返り値 → HTML の部品。"""
    if not p:
        return f'<div class="ref-note">※ {escape(NO_COORD_NOTE)}</div>'
    mts, days, min_score = p["mountains"], p["days"], p["min_score"]
    org = p["origin"]
    fr = cloud_grid.map_frame(mts, org)          # 雲の格子と同じ枠(対象の山の全部と出発地が入る枠)
    ox, oy = fr.xy(org["lat"], org["lon"])
    pos = [list(fr.xy(m["lat"], m["lon"])) for m in mts]
    B.spread(pos, [[ox, oy]], MIN_GAP_PX, (B.FX0 + 5, B.FX1 - 5, B.FY0 + 5, B.FY1 - 5))
    start = start_day(days)
    bg, land_d = _background(fr)

    svg = [f'<svg class="ymap-svg" data-t="{START_TIER}" viewBox="0 0 {B.W} {B.H}" width="100%" role="img" font-family="sans-serif">',
           f"<title>{NAME}</title>", B.defs("ymapfc"),
           # 値が無いマスの斜線(緑の地面の上で見えるように白い線。biyori_map の #bmhx は暗い線なので使わない)
           '<defs><pattern id="ymaphx" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           '<line x1="0" y1="0" x2="0" y2="6" stroke="#FFFFFF" stroke-opacity="0.8" stroke-width="1.2"/></pattern></defs>',
           f'<defs><g id="ymap-m3">{peaks_svg(3)}</g><g id="ymap-m2">{peaks_svg(2)}</g><g id="ymap-m1">{peaks_svg(1)}</g></defs>',
           '<g clip-path="url(#ymapfc)">', bg]
    cloud = p.get("cloud")
    cloud_html = _cloud_layers(cloud, days, fr, start) if cloud else ""
    if cloud_html:
        svg.append(f'<g class="ymap-cw">{cloud_html}</g>')
        svg.append(_coast(land_d))
    obox = (ox - 7, oy - 7, ox + 7 + B.text_w(org["name"], 11) + 3, oy + 7)
    mboxes = [(x - 5, y - 5, x + 5, y + 5) for x, y in pos]
    cities, city_boxes = B.cities_svg(fr, B.load_cities(), mboxes + [obox], ox, oy)
    svg.append(_on_green(B.rings_svg(fr, ox, oy, p["rings_km"], city_boxes + [obox])))
    svg.append(_on_green(cities))

    sg = R_MARK / 12
    ss = R_SKIP / 12
    st = R_TOP / 12
    top0 = set(days[start]["labels"])            # 最初に開く日の、名前を出す山(大きく描く)
    hit = '<circle r="11" fill="#fff" fill-opacity="0"/>'

    def shown(k, v):
        c = mts[k]["cats"][start]
        return "" if (c == v or (v == "g" and c == "c")) else ' style="display:none"'

    lo, sk, go = [], [], []
    for k, (x, y) in enumerate(pos):
        at = f'data-k="{k}" transform="translate({B.f1(x)},{B.f1(y)})"'
        lo.append(f'<g class="mk" data-v="l" {at}{shown(k, "l")}>{hit}<circle r="{R_LOW}" fill="{LOW_DOT}"/></g>')
        sk.append(f'<g class="mk" data-v="s" {at}{shown(k, "s")}>{hit}<g transform="scale({ss:.3f})"><use href="#ymap-m1"/>'
                  f'<circle r="{12 + 1.2 / ss:.1f}" fill="none" stroke="{B.RIM["警戒"]}" stroke-width="{2 / ss:.2f}"/></g></g>')
        is_c = mts[k]["cats"][start] == "c"
        rim_off = "" if is_c else ' style="display:none"'
        m3_off, m2_off = (' style="display:none"', "") if is_c else ("", ' style="display:none"')
        s0 = st if mts[k]["id"] in top0 else sg
        go.append(f'<g class="mk" data-v="g" {at}{shown(k, "g")}>{hit}<g class="sz" transform="scale({s0:.3f})">'
                  f'<use class="m3" href="#ymap-m3"{m3_off}/><use class="m2" href="#ymap-m2"{m2_off}/>'
                  f'<circle class="rc" r="13.4" fill="none" stroke="{B.RIM["注意"]}" stroke-width="2.6"{rim_off}/></g></g>')
    svg.append(f'<g class="ly-l">{"".join(lo)}</g><g class="ly-s">{"".join(sk)}</g><g class="ly-g">{"".join(go)}</g>')
    svg.append(B.origin_svg(ox, oy, org["name"]))

    idx = {m["id"]: k for k, m in enumerate(mts)}
    top_k = [[idx[mid] for mid in d["labels"] if mid in idx and mts[idx[mid]]["cats"][di] in ("g", "c")] for di, d in enumerate(days)]
    for di, d in enumerate(days):                 # 日ごとの名前のラベル(重なって置けない名前は出さない。押せば出る)
        taken = [obox] + city_boxes + [(pos[k][0] - R_GO, pos[k][1] - R_GO, pos[k][0] + R_GO, pos[k][1] + R_GO)
                                       for k, m in enumerate(mts) if m["cats"][di] in ("g", "c")]
        off = "" if di == start else ' style="display:none"'
        for mid in d["labels"]:
            k = idx.get(mid)
            if k is None or mts[k]["cats"][di] not in ("g", "c"):
                continue
            x, y = pos[k]
            own = (x - R_GO, y - R_GO, x + R_GO, y + R_GO)
            got = B.place_label(x, y, _short(mts[k]["name"]), R_TOP, [b for b in taken if b != own])
            if got is None:
                continue
            taken.append(got[3])
            svg.append(f'<text class="bm-lb" data-d="{di}" x="{B.f1(got[0])}" y="{B.f1(got[1])}" text-anchor="{got[2]}"{off}>{escape(_short(mts[k]["name"]))}</text>')
    svg.append("</g>" + B.border() + "</svg>")

    counts = [d["counts"] for d in days]
    tiers = [t.format(min=min_score, n=len(mts)) for t in TIER_TEXT]
    hint = "マークを押すと、山の名前と予報が出ます。"
    data = {"start": start, "dates": [d["date"] for d in days], "c": [m["cats"] for m in mts], "i": [m["info"] for m in mts],
            "cnt": [count_line(d, min_score) for d in days], "emp": [empty_line(d, min_score) for d in days],
            "shown": [[n["go"], n["go"] + n["skip"], n["go"] + n["skip"] + n["low"]] for n in counts], "tiers": tiers, "hint": hint,
            "top": top_k, "sz": [round(sg, 3), round(st, 3)]}
    far = list(p.get("far") or [])
    if any(far):                          # 2026-12-12: 先の日がある地図だけ
        data["far"] = far
    hmode = bool(cloud_html) and _height_usable(cloud)
    if cloud_html:
        data["cnote"] = [_cloud_day_note(cloud, d["date"], hmode) + _sky_day_note(cloud, d) for d in days]
    if hmode:
        data["hm"] = list(cloud["heights_m"])
    chips = ""
    if len(days) > 1:
        chips = (f'<div class="ymap-chips" role="group" aria-label="日付" style="--ymap-n:{min(len(days), 7)}">'
                 + "".join(f'<button type="button" class="ymap-chip" data-day="{i}" aria-pressed="{"true" if i == start else "false"}">'
                           f'{escape(d["md"])}<small>({escape(d["wd"])})</small><span>{d["counts"]["go"]}座</span></button>' for i, d in enumerate(days))
                 + "</div>")
    rim_c = f'<circle r="13" fill="none" stroke="{B.RIM["注意"]}" stroke-width="2"/>'
    rim_s = f'<circle r="13" fill="none" stroke="{B.RIM["警戒"]}" stroke-width="2"/>'
    legend = (f'<span>{B.legend_mark(peaks_svg(3))} 行ける山(山 3 つ)</span>'
              f'<span>{B.legend_mark(peaks_svg(2) + rim_c)} 行ける山・危険信号が注意(山 2 つ)</span>'
              f'<span>{B.legend_mark(peaks_svg(1) + rim_s)} 見送る山・警戒以上(小さい印)</span>'
              f'<span>{B.legend_mark(f"""<circle r="4" fill="{LOW_DOT}"/>""")} 基準未満</span>'
              f'<span>{B.legend_mark(B.MARKS["origin"], 10)} 出発地</span>')
    e0 = data["emp"][start]
    label_rule = ("名前を出しているのは、おすすめの山です。" if p.get("picks")
                  else f"名前を出しているのは、その日の行ける山のうち、ランキングの上から {LABEL_TOP} 座までです。")
    label_rule += "名前を出す山は、マークを大きくしています。"
    parts = [f"<style>{CSS}</style>", '<div class="ymap" id="ymap">', chips,
             f'<p class="ymap-cnt">{escape(data["cnt"][start])}</p>',
             f'<p class="ymap-emp"{"" if e0 else " hidden"}>{escape(e0)}</p>',
             (f'<p class="ymap-sub ymap-fn"{"" if far[start] else " hidden"}>{escape(FAR_NOTE)}</p>' if any(far) else ""),
             _height_slider(cloud) if hmode else "",
             "".join(svg),
             f'<div class="ymap-row"><label for="ymap-lv" class="ymap-sub" style="margin:0">表示する山</label>'
             f'<input type="range" id="ymap-lv" class="ymap-lv" min="1" max="3" step="1" value="{START_TIER}">'
             f'<span class="ymap-lvn">{data["shown"][start][START_TIER - 1]} 座</span></div>',
             f'<p class="ymap-sub ymap-lvd">{escape(tiers[START_TIER])}</p>',
             f'<div class="ymap-info">{escape(hint)}</div>',
             f'<div class="ymap-lg">{legend}</div>',
             _cloud_controls(cloud, data["cnote"][start], hmode) if cloud_html else _cloud_missing(cloud),
             f'<p class="ymap-sub" style="margin-top:8px">{escape(label_rule)}重なって置けない名前は省いています(マークを押すと出ます)。'
             f'近すぎる山は、押しやすいように少し離して置いています。点線の輪は出発地({escape(org["name"])})から直線で '
             f'{"・".join(str(k) for k in p["rings_km"])} km です。</p>',
             f'<p class="ymap-sub">出典: 予報はヤマビヨリ(Weather data by Open-Meteo.com、CC BY 4.0)。{_cloud_source(cloud, hmode) if cloud_html else ""}'
             "海岸線と都市は Natural Earth。位置は緯度経度から置いた目安です。</p>",
             "</div>",
             '<script type="application/json" id="ymap-data">' + _json_for_script(data) + "</script>",
             f"<script>{JS.replace(*JS_FAR) if any(far) else JS}</script>"]
    return "".join(x for x in parts if x)


def _json_for_script(data):
    """<script> の中に置く JSON の文字列("</" を "<\\/" にする)。
    Python 3.11 までは f-string の式の中にバックスラッシュを書けないので、f-string の外で作る(2026-12-10)。"""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


# ---- 雲(全面の雲の格子。数値データに cloud_grid があるときだけ。cloud_grid.py) ----
# 2026-12-11: 高さ別の雲(cloud_grid の height_days)があれば、「見る高さ」のつまみで、その高さの雲の段階を塗る(利用者が 2026-12-10 に見本で決めた色)。
# height_days が無い・空の数値データでは、つまみを出さず、今までの下層の雲を「この高さは雲の中」の色で塗る(説明の文も今までの文)。
CLOUD_TEXT = ("白い所は、選んだ高さにある雲の予報です。{h0}〜{h1} 時で平均したものです({deg} 度のマスごと。ECMWF)。"
              "気圧面の値から高さを補っているので、高さは目安です。"
              "雲は予報です(今の観測ではありません)。山ごとの点数に使う雲量とは別の値です。")
CLOUD_TEXT_LOW = ("雲の色は、下層の雲(山を隠す低い雲)の予報を、{h0}〜{h1} 時で平均したものです({deg} 度のマスごと。ECMWF)。"
                  "雲は予報です(今の観測ではありません)。山ごとの点数に使う雲量とは別の値です。")
CLOUD_PARTIAL = "雲の値を取れなかったマスがあります(斜線)。"
CLOUD_NONE = "雲の値がありません(探索モードに --cloud-grid を付けて実行すると出ます)。"
CLOUD_FAILED = "雲の値を取れませんでした。"
START_HEIGHT_M = 2000                      # 「見る高さ」のつまみの最初の位置(仮置き)
SEA_COLOR, COAST_COLOR = B.SEA, "#24420A"  # 海は今のまま。海岸線は緑の地面の上で見える濃い緑(2026-12-11)
CLOUD_IN = "#F1EFE8"                       # その高さの雲の色(白いほど多い)
# 段階の 1 文字 → (色, 不透明度)。利用者の決定(2026-12-11): 「頭の上に雲」「足もとに雲」は塗らない(SCW のような単純な雲の表示にする)。
# 数値データの段階 3〜6(頭の上・足もと)は残っているが、地図では雲なしと同じに扱う
STAGE_STYLE = {"1": (CLOUD_IN, 0.55), "2": (CLOUD_IN, 0.9)}   # 塗るのは、その高さの雲だけ(頭の上・足もとの雲は塗らない。SCW と同じ見方)
LOW_STYLE = {1: STAGE_STYLE["1"], 2: STAGE_STYLE["2"]}      # 古い数値データ(下層の雲だけ)の 2 段階


def _background(fr):
    """海と陸地(陸地は緑)。枠が陸地のデータの範囲から出るとき・データが無いときは、白い背景の模式図(biyori_map.background と同じ)。"""
    land = B.load_land()
    ok = B.land_covers(land, fr)
    rect = f'<rect x="{B.f1(B.FX0)}" y="{B.f1(B.FY0)}" width="{B.f1(B.FX1 - B.FX0)}" height="{B.f1(B.FY1 - B.FY0)}" fill="{SEA_COLOR if ok else "#FFFFFF"}"/>'
    if not ok:
        return rect, ""
    d = B.land_path_d(land, fr)
    return rect + f'<path d="{d}" fill="{GREEN}" stroke="{COAST_COLOR}" stroke-width="0.7"/>', d


def _coast(d):
    """海岸線を雲の上にもう一度描く。"""
    return f'<path d="{d}" fill="none" stroke="{COAST_COLOR}" stroke-width="0.7"/>' if d else ""


def _on_green(svg):
    """緑の地面の上で読めるように、輪と都市の点の線の色だけを直す(文字の白いふちどりは今のまま。2026-12-11)。"""
    ring_old = f'stroke="{B.RING}" stroke-width="0.8"'
    city_old = f'r="2" fill="{B.INK}"/>'
    return svg.replace(ring_old, 'stroke="#FFFFFF" stroke-opacity="0.85" stroke-width="1"').replace(
        city_old, f'r="2.2" fill="{B.INK}" stroke="#FFFFFF" stroke-width="0.8"/>')


def _height_usable(cloud):
    hd = cloud.get("height_days") if isinstance(cloud, dict) else None
    hm = cloud.get("heights_m") if isinstance(cloud, dict) else None
    return isinstance(hd, dict) and any(hd.values()) and isinstance(hm, list) and len(hm) > 0


def _cloud_usable(cloud):
    return isinstance(cloud, dict) and cloud.get("status") in ("ok", "partial") and isinstance(cloud.get("cells"), list) \
        and (any((cloud.get("days") or {}).values()) or _height_usable(cloud))


def _start_height(cloud):
    hm = cloud["heights_m"]
    return hm.index(START_HEIGHT_M) if START_HEIGHT_M in hm else len(hm) // 2


def _cell_rects(fr, deg):
    """枠にかかるマスの全部 → {マスの id: (x, y, 幅, 高さ)}(biyori_map.cloud_cells と同じ切り方)。"""
    import math
    a, b, s_, n = fr.bounds()
    out = {}
    for j in range(math.floor(s_ / deg), math.floor(n / deg) + 1):
        for i in range(math.floor(a / deg), math.floor(b / deg) + 1):
            x0, y1 = fr.xy(j * deg, i * deg)
            x1, y0 = fr.xy((j + 1) * deg, (i + 1) * deg)
            out[f"g{j}_{i}"] = (x0, y0, x1 - x0, y1 - y0)
    return out


def _paint(rects, style_of):
    """マスの並び [(x, y, w, h, 段階か None)] → SVG。style_of: 段階 → (色, 不透明度)か None(塗らない)。None の段階は斜線。"""
    groups, hatch = {}, []
    for x, y, w, h, lv in rects:
        r = f"M{B.f1(x)},{B.f1(y)}h{B.f1(w + 0.4)}v{B.f1(h + 0.4)}h-{B.f1(w + 0.4)}z"
        if lv is None:
            hatch.append(r)
            continue
        st = style_of(lv)
        if st:
            groups.setdefault(st, []).append(r)
    out = [f'<path class="bm-hx" d="{"".join(hatch)}" fill="url(#ymaphx)"/>'] if hatch else []
    for (color, op) in sorted(groups, key=lambda st: (st[0], st[1])):
        out.append(f'<path d="{"".join(groups[(color, op)])}" fill="{color}" fill-opacity="{op}"/>')
    return "".join(out)


def _cloud_layers(cloud, days, fr, start=0):
    """日ごとの雲のマス(その日だけ出す。値の無いマスは斜線)。高さ別の値があれば、日の中に見る高さごとの層(最初は START_HEIGHT_M だけ出す)。
    使える値が無ければ ""。"""
    if not _cloud_usable(cloud):
        return ""
    deg = cloud.get("cell_deg", B.CELL_DEG)
    out = []
    if _height_usable(cloud):
        rect_of = _cell_rects(fr, deg)
        h0 = _start_height(cloud)
        for di, d in enumerate(days):
            codes = (cloud["height_days"] or {}).get(d["date"]) or {}
            off = "" if di == start else ' style="display:none"'
            layers = []
            for hi in range(len(cloud["heights_m"])):
                rects = []
                for cid, (x, y, w, h) in rect_of.items():
                    code = codes.get(cid)
                    lv = code[hi] if isinstance(code, str) and hi < len(code) else None
                    rects.append((x, y, w, h, lv))
                hoff = "" if hi == h0 else ' style="display:none"'
                layers.append(f'<g data-h="{hi}"{hoff}>{_paint(rects, STAGE_STYLE.get)}</g>')
            out.append(f'<g data-d="{di}"{off}>{"".join(layers)}</g>')
        return "".join(out)
    index = {c["id"]: c for c in cloud["cells"]}
    for di, d in enumerate(days):
        cells = B.cloud_cells((cloud["days"] or {}).get(d["date"]) or {}, index, fr, cloud.get("low_pct", B.CLOUD_LOW_PCT),
                              cloud.get("many_pct", B.CLOUD_MANY_PCT), deg)
        off = "" if di == start else ' style="display:none"'
        out.append(f'<g data-d="{di}"{off}>{_paint(cells, LOW_STYLE.get)}</g>')
    return "".join(out)


def _cloud_day_note(cloud, date, hmode=False):
    """その日の雲の注記(取れなかったマスがある日だけ)。"""
    n = len((cloud.get("height_days" if hmode else "days") or {}).get(date) or {})
    if n == 0:
        return "この日は、雲の値がありません(斜線)。"
    return CLOUD_PARTIAL if n < len(cloud["cells"]) else ""


def _sky_day_note(cloud, d):
    """雲を塗っている日で、行ける山のうち頭の上が曇りがちの山が 1 座以上あるときの注(2026-12-09。案 c)。"""
    if not d.get("sky_overcast") or not ((cloud.get("days") or {}).get(d["date"]) or (cloud.get("height_days") or {}).get(d["date"])):
        return ""
    return sky_above.MAP_DAY_NOTE


def _swatch(fill=None, op=None, hatch=False):
    """凡例の色見本(緑の地面の上に塗る)。"""
    inner = f'<rect width="14" height="14" fill="{GREEN}"/>'
    if hatch:
        inner = ('<defs><pattern id="ymaphx2" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<line x1="0" y1="0" x2="0" y2="6" stroke="#FFFFFF" stroke-opacity="0.8" stroke-width="1.2"/></pattern></defs>'
                 + inner + '<rect width="14" height="14" fill="url(#ymaphx2)"/>')
    elif fill:
        inner += f'<rect width="14" height="14" fill="{fill}" fill-opacity="{op}"/>'
    return f'<svg width="14" height="14" aria-hidden="true">{inner}<rect width="14" height="14" fill="none" stroke="#5F5E5A" stroke-width="0.5"/></svg>'


def _height_slider(cloud):
    """地図の上の「見る高さ」のつまみ(6 段。最初は 2000 m)。"""
    hm = cloud["heights_m"]
    h0 = _start_height(cloud)
    return ('<div class="ymap-hrow"><label for="ymap-hv" class="ymap-sub" style="margin:0">見る高さ</label>'
            f'<input type="range" id="ymap-hv" class="ymap-hv" min="0" max="{len(hm) - 1}" step="1" value="{h0}" aria-label="見る高さ">'
            f'<span class="ymap-hm">{hm[h0]}m</span></div>')


def _cloud_controls(cloud, note, hmode=False):
    low, many = cloud.get("low_pct", B.CLOUD_LOW_PCT), cloud.get("many_pct", B.CLOUD_MANY_PCT)
    h0, h1 = cloud.get("hours") or (6, 15)
    deg = cloud.get("cell_deg", B.CELL_DEG)
    if hmode:
        legend = (f'<span>{_swatch(*STAGE_STYLE["2"])}{_swatch(*STAGE_STYLE["1"])} この高さの雲(白いほど多い)</span>'
                                    f'<span>{_swatch()} 雲なし</span><span>{_swatch(hatch=True)} 値が無い</span>')
        sub = (f'<p class="ymap-sub" style="margin-top:2px">左が多い({many} % 以上)、右が半分ほど({low}〜{many} %)。'
               "「見る高さ」のつまみで、その高さから見た雲に変わります。</p>")
        text = CLOUD_TEXT
    else:
        legend = (f'<span>{_swatch()} 雲が少ない({low} % 未満)</span><span>{_swatch(*LOW_STYLE[1])} 半分ほど</span>'
                  f'<span>{_swatch(*LOW_STYLE[2])} 多い({many} % 以上)</span><span>{_swatch(hatch=True)} 値が無い</span>')
        sub = ""
        text = CLOUD_TEXT_LOW
    return ('<label class="ymap-ck"><input type="checkbox" class="ymap-cc" checked> 雲を表示する</label>'
            f'<div class="ymap-cl"><div class="ymap-lg">{legend}</div>{sub}'
            f'<p class="ymap-sub" style="margin-top:4px">{escape(text.format(h0=h0, h1=h1, deg=deg))}'
            f'<span class="ymap-cn">{escape(note)}</span></p></div>')


def _cloud_missing(cloud):
    if not cloud:
        return f'<p class="ymap-sub" style="margin-top:8px">{escape(CLOUD_NONE)}</p>'
    why = f"({cloud['stopped']})" if cloud.get("stopped") else ""
    return f'<p class="ymap-sub" style="margin-top:8px">{escape(CLOUD_FAILED + why)}</p>'


def _cloud_source(cloud, hmode=False):
    if hmode:
        return "雲は Open-Meteo(ECMWF IFS 0.25 度)の気圧面の雲量と高さの予報。"
    return "雲は Open-Meteo(ECMWF IFS 0.25 度)の下層の雲の予報。"
