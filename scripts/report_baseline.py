"""`--json-out` の数値データ(診断モード・探索モード)から、レポート仕様(render_report.py の JSON)を組み立てる。

エージェントが何も書かなくても、数値部分(表・危険信号・集計・出典)が揃ったページになる。
エージェントが足すのは commentary(天気図の読み取りなどの解説)だけ。標準ライブラリのみ。

commentary.json(すべて省略可):
  {"title": "...", "sub": ["..."], "overview": "総評(1〜3文)",
   "alert": {"heading": "...", "body": "..."},
   "synoptic": {"title": "...", "note": "...", "analysis": [{"tag": "気圧配置", "text": "..."}]},
   "forecast_maps": {"analysis": [{"tag": "+24h", "text": "..."}]},
   "footer_extra": ["..."], "dates": ["2026-10-17", "2026-10-18"]}
  picks: ["天上山(カチカチ山)", "霧ヶ峰(車山)"] — 探索モードで、おすすめの山の日ごとの数値表を先頭(総評の次)に出す(山名は数値データの山に一意に当たる名前。
         標高や括弧の補足は省略可)。表の数値は自動で入る。picks を指定すると、日別タブの要約から「上位: …」の列挙を外す(おすすめと食い違わないように)。
         おすすめの山は日ごとのランキングにも「★」つきで必ず出る(上位の外なら表の下に足す)。表には「順位」(同点は同じ順位)が入る。
         picks_title: 表の見出し。avoid: ["美ヶ原", ...] — 避ける山の表(同じ列)。avoid_title: その見出し。
  dates: 出す日だけに絞る(「今週末」なら土日の2日)。診断モードでは先頭の大きなカード・表・確信度などがその日だけになり、
         1〜2日なら時間ごとの降水確率・雲量・風の表も載る(日帰り・1泊2日の計画向け)。
         探索モードでは日別タブと山域サマリーがその日だけになる。省略時は従来どおり(診断=全日、探索=今日から7日)。
synoptic.json(scripts/fetch_synoptic.py の出力): 天気図・ひまわり画像の保存先と、取得に失敗したものの理由。
"""
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from report_data import access_label, hazard_severity, rank_key, shown_score, tie_note  # noqa: E402  同点の並び・同点の数は探索モードと同じ関数で決める
sys.path.append(str(Path(__file__).resolve().parent))   # scripts/(report_map を読むため)
import report_map  # noqa: E402  探索モードの地図(--map を付けたときだけ使う。2026-12-08)
import sky_above  # noqa: E402  頭の上の雲の文(数値データに sky_above があるときだけ使う。2026-12-09)

DATE_RE = re.compile(r"^\d{4}-(\d\d)-(\d\d)\((.)\)$")
NAME_RE = re.compile(r"^(.*)\((\d+)m\)$")
HAZARD_PLAIN = "危険信号なし"
MAX_LIST = 8

# 日ごとのランキングの形(2026-11-24)。"single": 1つの表、"split": 「行ける山」と「見送る山」(危険信号が警戒以上)の2つの表。
# 既定は、利用者が見本2枚を見比べて single に決めた(render_report.py の --ranking-layout の既定もこの値)。
RANKING_LAYOUTS = ("single", "split")
RANKING_LAYOUT_DEFAULT = "single"
SKIP_TOP_DEFAULT = 5          # split の見送る山の表に出す座数(仮の値)


# 表の列の最小幅(px)。長めの文字列(危険信号・地形など)の列が細くなって1文字ずつ折り返すのを防ぐ。
COL_WIDTH = {"date": 150, "hazard": 210, "score": 64, "wind": 84, "cape": 70, "cloud": 100, "vis": 90,
             "wet": 190, "chill": 80, "mm": 90, "terrain": 230, "name": 140, "region": 100, "access": 100, "rank": 36, "place": 150}


def sized(cols):
    return [dict(c, width=COL_WIDTH[c["key"]]) if c["key"] in COL_WIDTH and "width" not in c else c for c in cols]


def md(label):
    """'2026-10-12(月)' → '10/12(月)'。"""
    m = DATE_RE.match(label or "")
    return f"{int(m.group(1))}/{int(m.group(2))}({m.group(3)})" if m else str(label)


def tab_parts(label):
    m = DATE_RE.match(label or "")
    return (f"{int(m.group(1))}/{int(m.group(2))}", m.group(3)) if m else (str(label), "")


def score_text(v):
    return "-" if v is None else f"{v:.1f}"


def level_of(score):
    return "safe" if score >= 80 else "caution" if score >= 40 else "warning"


def joined(items, limit=MAX_LIST):
    items = list(items)
    shown = "、".join(items[:limit])
    return shown + (f" ほか{len(items) - limit}日" if len(items) > limit else "")


def num(v, suffix="", digits=None, thousands=False):
    if v is None:
        return "-"
    if digits is not None:
        v = int(round(v)) if digits == 0 else round(v, digits)
    text = f"{v:,}" if thousands else f"{v}"
    return text + suffix


def hazard_cell(row):
    """危険信号のセル。無ければ '-'(レンダラーが灰色の '-' にする)。"""
    if row["hazard_class"] == "none":
        return "-"
    return {"text": row["cells"]["hazard"], "class": row["hazard_class"]}


# ----------------------------------------------------------------------------- 天気図・衛星画像
def synoptic_images(syn):
    """fetch_synoptic.py の出力 → (実況+ひまわり, 予想天気図, 出典の集合, 失敗理由の文字列)。"""
    now, fc, attributions = [], [], []
    failed = []
    if syn:
        for im in syn.get("images", []):
            item = {"src": im["src"], "alt": im.get("cap", ""), "cap": im.get("cap", "")}
            (fc if im.get("kind", "").startswith("jma_plus") else now).append(item)
            if im.get("attribution") and im["attribution"] not in attributions:
                attributions.append(im["attribution"])
        failed = [f"{f.get('what', '?')}({f.get('reason', '')})" for f in syn.get("failed", [])]
    return now, fc, attributions, "、".join(failed)


def synoptic_section(cm, now_images, failed_text, syn_given, title_default, note_default):
    """気圧配置の節(id=synoptic)。画像・解説が無いときは、無いことを明示した省略表示にする(黙って薄くしない)。"""
    c = (cm or {}).get("synoptic") or {}
    analysis = [a for a in c.get("analysis", []) if a.get("text")]
    images = now_images
    section = {"type": "section", "id": "synoptic", "title": c.get("title") or title_default}
    if not images and not analysis:
        reason = failed_text or ("天気図・衛星画像を取得していません(fetch_synoptic.py 未実施)" if not syn_given else "取得できた画像がありません")
        section["omitted"] = f"{reason}。気圧配置の解説もありません。数値の表のみのレポートです"
        return section
    section["note"] = c.get("note") or (note_default if images else None)
    content = []
    if images:
        content.append({"type": "images", "items": images})
    else:
        section["images_omitted"] = failed_text or "取得できた画像がありません"
    if not analysis:
        analysis = [{"tag": "注記", "text": "画像は添付しましたが、読み取りの解説は付いていません。"}]
    content.append({"type": "analysis", "items": analysis})
    section["content"] = content
    return section


def forecast_maps_section(cm, fc_images):
    c = (cm or {}).get("forecast_maps") or {}
    analysis = [a for a in c.get("analysis", []) if a.get("text")]
    if not fc_images and not analysis:
        return None
    content = []
    if fc_images:
        content.append({"type": "images", "items": fc_images})
    if analysis:
        content.append({"type": "analysis", "items": analysis})
    return {"type": "section", "id": "forecast_maps", "title": c.get("title") or "前線の接近 — 予想天気図(+24h/+48h)",
            "note": c.get("note") or "気象庁 予想天気図(実況と同一セッションで取得)", "content": content}


# ----------------------------------------------------------------------------- フッター
def footer(data, attributions, has_analysis, extra, kind, msm_only=False):
    p = ["データ出典: Open-Meteo(気象庁MSM+ECMWF IFS 0.25、山頂標高へジオポテンシャル高度で補間)。"
         "他社の登山天気予報サービスは参照していません。スコアは雲量・視程・降水(活動時間中の雨天割合)の重み付き幾何平均。"
         "視程は1,000m以上なら減点しません(遠くの眺めの良さではなく、ガスで道が見えにくい危険を見る値です)。"
         "危険信号(雷/強風/低体温症)はスコアに含まれない別枠評価です。降水タイミングは直前の再確認を推奨します。"]
    if kind == "explore":
        p.append("MSM範囲外(約3日より先)の雨天割合・降水量はECMWF降水確率の期待値ベースの粗い見積もりです。"
                 "ランキング表の危険信号は一括計算のため、個別診断(診断モード)より見逃しが起きやすいです。有望な山ほど、行く前に診断モードで個別に確認してください。")
    elif msm_only:
        p.append("このページの日は気象庁MSM(約3日先まで)の範囲内です。ECMWFアンサンブル確信度は参考値で、スコアには含まれません。")
    else:
        p.append("MSM範囲外(約3日より先)はECMWFのみの粗い見積もりです。ECMWFアンサンブル確信度は参考値で、スコアには含まれません。")
    if data.get("terrain_attribution"):
        p.append("地形(山頂風向に対する風上/風下の時間数と地形性上昇流)はスコアには未反映の参考情報です。" + data["terrain_attribution"])
    if attributions:
        p.append("天気図・衛星画像: " + " / ".join(attributions) + "。公共データ利用規約(第1.0版)に基づき出典表記。")
    if has_analysis:
        p.append("天気図・衛星画像の読み取りはAIによる目視の定性的な補足であり、点予報の数値を置き換えるものではありません。")
    p.extend(extra or [])
    scr = "mountain_weather_mvp.py" if kind == "explore" else "mountain_weather_detail.py"
    p.append(f"生成: ヤマビヨリ{'探索' if kind == 'explore' else '診断'}モード({scr})、{data.get('generated', '')}時点のデータ。")
    return p


SRC_LINE = "{m}月{d}日時点 ・ ヤマビヨリ(予報: Open-Meteo)"     # カードの下の 1 行(ページの共通の決まり 4。2026-12-20)


def src_line(data):
    """カード(おすすめの表・診断の結論)の下の「○月○日時点 ・ 発信元」。日付は数値データの generated。読めなければ None。"""
    m = re.match(r"^\d{4}-(\d\d)-(\d\d)", str(data.get("generated") or ""))
    return {"type": "srcline", "text": SRC_LINE.format(m=int(m.group(1)), d=int(m.group(2)))} if m else None


# ----------------------------------------------------------------------------- 診断モード
def auto_summary_diagnosis(days):
    """数値だけから言える事実を並べた要約(気象の解釈は書かない)。"""
    if len(days) == 1:      # 1日だけ(日付を指定したとき): 「1日間で最も…」ではなく、その日の事実だけ
        d = days[0]
        hz = d["cells"]["hazard"] if d["hazard_class"] != "none" else HAZARD_PLAIN
        src = "気象庁MSM+ECMWF" if d.get("model") == "MSM" else "ECMWFのみの粗い見積もり"
        return f"{md(d['label'])}のスコアは **{score_text(d['score'])}点** です(危険信号はスコアとは別枠: {hz})。予報は{src}です。"
    best = max(days, key=lambda d: d["score"])
    good = [md(d["label"]) for d in days if d["score"] >= 80]
    bad = [md(d["label"]) for d in days if d["score"] < 40]
    warn = [md(d["label"]) for d in days if d["hazard_class"] == "warning"]
    parts = [f"{len(days)}日間で最もスコアが高いのは **{md(best['label'])}の{score_text(best['score'])}点** です。"]
    parts.append(f"スコア80以上の日: {joined(good)}。" if good else "スコア80以上の日はありません。")
    if bad:
        parts.append(f"スコア40未満(崩れる日): {joined(bad)}。")
    if warn:
        parts.append(f"警戒以上の危険信号がある日: {joined(warn)}(危険信号はスコアとは別枠です)。")
    msm = [d for d in days if d.get("model") == "MSM"]
    if msm and len(msm) < len(days):
        parts.append(f"{md(msm[-1]['label'])}まではMSM+ECMWF、それ以降はECMWFのみの粗い見積もりです。")
    return "".join(parts)


def scores_note(days):
    """診断モードのスコア表の注記(予報モデルの説明)。days は表に出す日(dates で絞ったあと)。"""
    msm_days = [d for d in days if d.get("model") == "MSM"]
    msm_n = len(msm_days)
    if 0 < msm_n < len(days):
        return f"{md(msm_days[0]['label'])}〜{md(msm_days[-1]['label'])}は気象庁MSM+ECMWF決定論のマージ(実測に近い)、それ以降はECMWF決定論のみ(ECMWFタグ)。"
    if days and msm_n == len(days):   # dates で MSM の日だけに絞ったとき(2026-12-18 の石割山 12/19 で「ECMWF決定論のみ」と出ていた)
        return "気象庁MSM+ECMWF決定論のマージ(実測に近い)。"
    return "ECMWF決定論のみの見積もり。"


def diagnosis_spec(data, cm, syn):
    m, days = data["mountain"], data["days"]
    if not days:
        raise ValueError("data に days がありません")
    first_of_data = days[0]
    if cm.get("dates"):
        wanted = set(cm["dates"])
        days = [d for d in days if d["date"] in wanted]
        if not days:
            raise ValueError(f"commentary の dates {sorted(wanted)} に当たる日が data にありません")
    labels = {d["label"] for d in days} if cm.get("dates") else None
    now_images, fc_images, attributions, failed_text = synoptic_images(syn)
    sun = {d["date"]: d for d in (data.get("sun_times") or {}).get("days") or []}

    def stats_of(t):
        s = sun.get(t["date"])
        sun_row = [{"l": "日の出/日没", "v": f"{s['sunrise'] or '-'} / {s['sunset'] or '-'}"}] if s else []
        return sun_row + [
            {"l": "稜線風速", "v": num(t["ridge_wind_ms"], " m/s")},
            {"l": "稜線雲量(較正/生)", "v": t["cells"]["cloud"] + "%"},
            {"l": "視程", "v": num(t["ridge_visibility"], " m", thousands=True)},
            {"l": "雨天割合", "v": re.sub(r"^([\d.]+)", r"\1%", t["cells"]["wet"])},
            {"l": "体感温度", "v": num(t["chill"], "℃")},
            {"l": "全日降水", "v": num(t["day_total_precip_mm"], " mm")},
            {"l": "雷CAPE", "v": num(t["cape"], digits=0)},
            {"l": "地形", "v": t["cells"]["terrain"]},
        ]

    def hazard_text(t):
        return t["cells"]["hazard"] if t["hazard_class"] != "none" else HAZARD_PLAIN

    t = days[0]
    conf_by_label = {c["label"]: c for c in data.get("confidence") or []}

    def day_panel(d):
        rows = [{"l": "危険信号", "v": hazard_text(d)}] + [{"l": x["l"], "v": x["v"]} for x in stats_of(d)]
        c = conf_by_label.get(d["label"])
        if c:
            rows.append({"l": "確信度(参考)", "v": f"{c['confidence']:.0f}(雲量/降水/気温 {c['cloud']:.0f}/{c['precip']:.0f}/{c['temp']:.0f})"})
        title = f"{md(d['label'])} — 総合スコア **{score_text(d['score'])}** / 100"
        return {"title": title, "rows": rows}

    if cm.get("dates") and len(days) > 1:
        # 日付を指定した(週末など)ときは、先頭を「今日+翌2日の要約」ではなく、指定した各日を同じ項目で並べる
        hero = {"type": "section", "id": "hero", "title": "指定日の見込み",
                "content": [{"type": "panels", "panels": [day_panel(d) for d in days]}]}
    elif not cm.get("dates") and cm.get("hero") != "today" and len(days) > 1:
        # 日付の指定が無いときは「いつ行くか」を選ぶ質問なので、先頭を今日ではなく、スコアの高い日の候補にする
        # (今日の様子を聞かれたときは commentary に "hero": "today" を入れる)
        gen = (data.get("generated") or "")[:10]
        future = [d for d in days if d["date"] > gen] or days    # 今日(生成日)はもう行けないので、明日以降から選ぶ
        best = sorted(future, key=lambda d: (-d["score"], d["date"]))[:3]
        hero = {"type": "section", "id": "hero", "title": "行く日の候補(スコアの高い3日)",
                "note": f"明日以降の{len(future)}日間のうち、スコアの高い順です。危険信号はスコアとは別枠なので、各日の危険信号も確かめてください。",
                "content": [{"type": "panels", "panels": [day_panel(d) for d in best]}]}
    else:
        if cm.get("dates") and len(days) == 1:
            # 1日だけ指定: 右側は、その日の次の2日(日程を変えるときの目安)にする(空白にしない)
            full = data["days"]
            at = next(i for i, x in enumerate(full) if x["date"] == t["date"])
            next_days = full[at + 1:at + 3]
        else:
            next_days = days[1:3]
        hero = {
            "type": "hero", "id": "hero",
            "label": f"{'今日 ' if t is first_of_data else ''}{md(t['label'])} — 稜線帯滞在の総合スコア", "score": score_text(t["score"]),
            "hazard": ({"class": t["hazard_class"], "text": t["cells"]["hazard"]} if t["hazard_class"] != "none"
                       else {"class": "safe", "text": HAZARD_PLAIN}),
            "stats": stats_of(t),
            "next": [{"d": md(d["label"]), "s": score_text(d["score"]), "class": level_of(d["score"]),
                      "h": f"雨天割合{d['cells']['wet'].split('(')[0]}%・" + hazard_text(d)}
                     for d in next_days],
        }
    blocks = [hero] + [b for b in [src_line(data)] if b] + [{"type": "summary", "text": auto_summary_diagnosis(days)}]   # 結論の下に「時点 ・ 発信元」(2026-12-20)
    if sun:
        blocks.append({"type": "note", "text": data["sun_times"]["note"]})
    if cm.get("overview"):
        blocks.append({"type": "analysis", "items": [{"tag": "総評", "text": cm["overview"]}]})
    if cm.get("alert"):
        blocks.append({"type": "alert", **cm["alert"]})

    blocks.append(synoptic_section(cm, now_images, failed_text, syn is not None, "気圧配置と実況",
                                   "気象庁 実況天気図・ひまわり画像(出典:気象庁ホームページ)"))
    fm = forecast_maps_section(cm, fc_images)
    if fm:
        blocks.append(fm)

    note = scores_note(days)
    if data.get("precip_timing_note"):
        note += " " + data["precip_timing_note"]
    cols = [
        {"key": "date", "label": "日付", "kind": "nowrap"},
        {"key": "hazard", "label": "危険信号(雷/強風/低体温症)", "kind": "badge"},
        {"key": "score", "label": "スコア", "kind": "score"},
        {"key": "wind", "label": "稜線風速", "kind": "num"},
        {"key": "cape", "label": "雷CAPE", "kind": "num"},
        {"key": "cloud", "label": "雲量%(較正/生)", "kind": "num"},
        {"key": "vis", "label": "視程", "kind": "num"},
        {"key": "wet", "label": "雨天割合%(活動時間)", "kind": "num"},
        {"key": "chill", "label": "体感温度", "kind": "num"},
        {"key": "mm", "label": "降水量(全日)", "kind": "num"},
        {"key": "terrain", "label": "地形", "kind": "text"},
    ]
    rows = [{
        "date": {"text": d["label"], "tag": d.get("model", "")},
        "hazard": hazard_cell(d), "score": d["score"],
        "wind": num(d["ridge_wind_ms"], " m/s"), "cape": num(d["cape"], digits=0), "cloud": d["cells"]["cloud"],
        "vis": num(d["ridge_visibility"], " m", thousands=True), "wet": d["cells"]["wet"],
        "chill": num(d["chill"], "℃"), "mm": num(d["day_total_precip_mm"], " mm"), "terrain": d["cells"]["terrain"],
    } for d in days]
    blocks.append({"type": "section", "id": "scores", "title": f"{len(days)}日間の登山向けスコア", "note": note,
                   "content": [{"type": "table", "min_width": 1000, "columns": sized(cols), "rows": rows}]})

    if cm.get("dates") and len(days) <= 2:
        # 山と日が決まっている(日帰り・1泊2日)ときは、時間ごとの降水確率・雲量・風を載せる
        hourly = data.get("hourly")
        hrows = [h for h in (hourly or {}).get("rows", []) if h["date"] in {d["date"] for d in days}]
        if not hrows:
            blocks.append({"type": "note", "text": "時間ごとの降水確率・雲量・風は、この数値データに含まれていません(診断モードを `--json-out` 付きで実行し直してください)。"})
        else:
            lb = hourly["labels"]
            # 低層雲・中層雲・高層雲は 2026-11-14 以降の JSON にだけある(古い JSON では列ごと出さない)
            keys = (["precip"] + (["precip_mm"] if "precip_mm" in lb else []) + ["cloud"]
                    + [k for k in ("cloud_low", "cloud_mid", "cloud_high") if k in lb]
                    + ["cloud_summit", "cloud_1000m", "cloud_2000m", "cloud_3000m",
                       "wind10", "wind_summit", "wind_1000m", "wind_2000m", "wind_3000m", "upslope"])
            hcols = [{"key": "time", "label": "時刻", "kind": "nowrap"}] + [
                {"key": k, "label": lb[k], "kind": "num" if k != "upslope" else "text"} for k in keys]
            groups = []
            for d in days:
                grows = [{k: h[k] for k in ["time"] + keys} for h in hrows if h["date"] == d["date"]]
                if grows:
                    groups.append({"label": md(d["label"]), "rows": grows})
            blocks.append({"type": "section", "id": "hourly", "title": "時間ごとの降水確率・雲量・風",
                           "note": "日の出の少し前から日の入りまで1時間ごと。総雲量・低層雲・中層雲・高層雲は、地上から見上げた空全体の雲量(地上付近の雲だけではなく、山頂より高い雲も含む。総雲量が高くても低層雲が低ければ、山の上に高い雲が広がっているだけのことがある)。雲量の山頂・1000/2000/3000mはその標高の値(気圧面から補間)。風は地上(10m)・山頂・標高1000/2000/3000m付近。地形風は山頂風/稜線帯下端風の風上・風下と上昇流。",
                           "content": [{"type": "table", "min_width": 1700 + 90 * sum(k in lb for k in ("cloud_low", "cloud_mid", "cloud_high")),
                                        "columns": hcols, "groups": groups}]})

    panels = []
    cloud_sea = [o for o in data.get("cloud_sea") or [] if labels is None or o["label"] in labels]
    transitions = [x for x in data.get("transitions") or [] if labels is None or x["label"] in labels]
    if cloud_sea:
        panels.append({"title": "雲海・快晴チャンス", "note": "日の出前後に、山頂付近は晴れていて、その下(低い雲の層、または山頂より低い標高)が雲に覆われる予報の時刻。中層雲・高層雲は数えません。山頂から雲海を見下ろせるチャンスの目安です。参考値であり、実際に見えるかは大気の状態や視界に左右されます。",
                       "rows": [{"l": f"{md(o['label'])} {o['time']}",
                                 "v": cloud_sea_text(o)}
                                for o in cloud_sea]})
    if transitions:
        panels.append({"title": "天候の変わり目", "note": "1日の中で降水確率が大きく変化する日。早出/待機の判断材料に。",
                       "items": [f"**{md(x['label'])}**: {x['note']}" for x in transitions]})
    if panels:
        blocks.append({"type": "section", "content": [{"type": "panels", "panels": panels}]})

    confidence = [c for c in data.get("confidence") or [] if labels is None or c["label"] in labels]
    # アンサンブルの予報範囲外で確信度を出せない日(最後の日など)は、0ではなく「出していない」と明記する
    conf_gap_note = ""
    if confidence:
        have = {c["label"] for c in confidence}
        first = min(d["date"] for d in days if d["label"] in have)
        gap = [md(d["label"]) for d in days if d["date"] > first and d["label"] not in have]
        early = [md(d["label"]) for d in days if d["date"] < first]
        if gap:
            conf_gap_note = f" {joined(gap)}はアンサンブルのデータが無く、確信度を出していません(0ではなく、評価できていない日です)。"
        if early and cm.get("dates"):
            conf_gap_note += f" {joined(early)}は、確信度を2日先以降の日だけ出すため、対象外です。"
    elif cm.get("dates") and data.get("confidence"):
        blocks.append({"type": "note", "text": f"ECMWFアンサンブル確信度は、2日先以降の日だけ出します。{joined([md(d['label']) for d in days])}は対象外です(気象庁MSMの範囲内、約3日先までの日です)。"})
    if confidence:
        conf_rows = [{"date": md(c["label"]), "label": c["forecast"],
                      "conf": {"text": f"{c['confidence']:.0f}", "score": c["confidence"]},
                      "detail": f"{c['cloud']:.0f}/{c['precip']:.0f}/{c['temp']:.0f}"} for c in confidence]
        blocks.append({"type": "section", "id": "confidence", "title": "ECMWFアンサンブル確信度(2日先以降)",
                       "note": "51メンバーのブレの大きさの目安。参考値であり、スコアには含まれません。" + conf_gap_note,
                       "content": [{"type": "table", "min_width": 520, "columns": [
                           {"key": "date", "label": "日付", "kind": "nowrap"}, {"key": "label", "label": "予報"},
                           {"key": "conf", "label": "確信度", "kind": "confbar"},
                           {"key": "detail", "label": "内訳(雲量/降水/気温)", "kind": "num"}], "rows": conf_rows}]})
    elif data.get("confidence_error"):
        blocks.append({"type": "note", "text": f"ECMWF確信度は取得できませんでした(点予報には影響しません): {data['confidence_error']}"})

    has_analysis = bool([a for a in (cm.get("synoptic") or {}).get("analysis", []) if a.get("text")])
    return {
        "mode": "diagnosis", "eyebrow": "ヤマビヨリ · 診断モード", "title": cm.get("title") or m["name"],
        "sub": cm.get("sub") or [f"**{m['elevation_m']}m**", m.get("region", ""), access_label(m.get("access", "")), f"{m['lat']}, {m['lon']}"],
        "blocks": blocks,
        "footer": footer(data, attributions, has_analysis, cm.get("footer_extra"), "diagnosis",
                         msm_only=bool(cm.get("dates")) and all(d.get("model") == "MSM" for d in days)),
    }


# ----------------------------------------------------------------------------- 探索モード
def deck_label(band):
    """雲海の層の表示名。'低層雲' は「低い雲の層(低層雲)」、'1000m帯' は「標高1000m付近」と読み替える。
    2026-11-14 より前の JSON の 'surface' は全層の雲量(総雲量)だったので、「地表付近」とは書かない。"""
    if band == "低層雲":
        return "低い雲の層(低層雲)"
    if band == "surface":
        return "空全体(総雲量。旧版の判定で、中層・高層の雲も含むため雲海とは限らない)"
    m = re.match(r"^(\d+)m帯$", str(band))
    return f"標高{m.group(1)}m付近" if m else str(band)


def cloud_sea_text(o):
    head = f"山頂付近は雲{num(o['summit_cloud_pct'], '%', digits=0)}(ほぼ晴れ) / "
    if o["deck_band"] == "surface":
        # 2026-11-14 より前の JSON。総雲量は空全体の雲量なので「下の」とは書かない
        return head + (f"総雲量{num(o['deck_cloud_pct'], '%', digits=0)}"
                       "(旧版の判定。中層・高層の雲も含むため、下に雲海があるとは限りません)")
    text = head + f"下の{deck_label(o['deck_band'])}は雲{num(o['deck_cloud_pct'], '%', digits=0)}"
    if o.get("deck_humidity_pct") is not None:
        text += f"(湿度{num(o['deck_humidity_pct'], '%', digits=0)})"
    return text


def split_name(label):
    m = NAME_RE.match(label)
    return (m.group(1), f"{m.group(2)}m") if m else (label, "")


def region_table(days, n_dates):
    """山域ごと・日ごとの平均スコア(全山の集計。基準点未満の山も含める)。"""
    use = [d for d in days if d["all"]][:n_dates]
    regions = {}
    for d in use:
        by = {}
        for a in d["all"]:
            by.setdefault(a["region"], []).append(a["score"])
        for r, vals in by.items():
            regions.setdefault(r, {})[d["date"]] = sum(vals) / len(vals)
    cols = [{"key": "region", "label": "山域", "kind": "strong"}] + [
        {"key": d["date"], "label": " ".join(tab_parts(d["label"])), "kind": "num"} for d in use]
    rows = []
    for r, vals in sorted(regions.items(), key=lambda kv: -sum(kv[1].values()) / len(kv[1])):
        row = {"region": r}
        for d in use:
            v = vals.get(d["date"])
            row[d["date"]] = {"text": "-" if v is None else f"{v:.0f}",
                              "class": "" if v is None else "sc-good" if v >= 95 else "sc-mid" if v >= 85 else "sc-poor"}
        rows.append(row)
    return cols, rows, len(use)


def day_summary_explore(day, data, shown, show_top=True, top_rows=None):
    """top_rows: 「上位: …」に挙げる行(既定は day["rows"]。ランキングを分けたときは行ける山)。"""
    top_rows = day["rows"] if top_rows is None else top_rows
    allr, rows = day["all"], day["rows"]
    n_all = len(allr)
    n_min = len(rows)
    parts = [f"{n_all}座中、**{n_min}座が{data['min_score']:.0f}点以上**です。"] if n_all else []
    if rows:
        if show_top and top_rows:
            top = "、".join(f"{split_name(r['mountain'])[0]}({r['score']:.1f})" for r in top_rows[:3])
            parts.append(f"上位: {top}。")
        warn = sum(1 for r in rows if r["hazard_class"] == "warning")
        if warn:
            parts.append(f"うち警戒以上の危険信号がある山は{warn}座(危険信号はスコアとは別枠)。")
    if shown < len(rows):
        parts.append(f"表は上位{shown}座(基準点以上は全{len(rows)}座)。")
    if day.get("timing_note"):
        parts.append(day["timing_note"])
    return "".join(parts)


def find_mountain(data, name):
    """commentary の picks / avoid に書かれた山名を、数値データの山(例: '天上山(カチカチ山)(1140m)')に当てる。"""
    pool = {r["mountain"] for d in data["days"] for r in d["all"]}
    hits = [m for m in pool if m == name or split_name(m)[0] == name]
    if not hits:
        hits = [m for m in pool if split_name(m)[0].startswith(name)]
    if len(hits) != 1:
        raise ValueError(f'山名 "{name}" を数値データの山に一意に当てられません(候補: {sorted(hits) or "なし"})')
    return hits[0]


def ranked_day(day):
    """日ごとの行を、探索モードと同じ並び(スコア → 危険信号 → 風 → ID)にして番号を付け直した写し。
    2026-11-24 より前の JSON(同点が山の登録順のまま)でも、同じ並びになる。数値は変えない。"""
    rows = sorted(day["rows"], key=rank_key)
    return {**day, "rows": [{**r, "rank": n} for n, r in enumerate(rows, start=1)]}


def place_text(day, mountain, min_score):
    """その日の順位(同点は同じ順位)。例「1位(同点 71 座)」「58位」。基準点未満は「基準点未満」、値が無ければ「-」。"""
    scores = {a["mountain"]: shown_score(a) for a in day["all"]}
    s = scores.get(mountain)
    if s is None:
        return "-"
    if s < min_score:
        return "基準点未満"
    place = 1 + sum(1 for v in scores.values() if v > s)
    same = sum(1 for v in scores.values() if v == s)
    return f"{place}位" + (f"(同点 {same} 座)" if same > 1 else "")


def rank_cells(r, mark=None):
    """ランキングの表の1行。mark: "pick"(★)・"avoid"(避ける)・None。"""
    name, elev = split_name(r["mountain"])
    cell = {"text": ("★ " if mark == "pick" else "") + name, "sub": elev}
    if mark == "avoid":
        cell["tag"] = "避ける"
    return {
        "rank": r["rank"], "name": cell, "region": r["region"], "access": access_label(r["access"]),
        "score": r["score"], "hazard": hazard_cell(r),
        "wind": num(r["ridge_wind_ms"], " m/s"), "cape": num(r["cape"], digits=0), "cloud": r["cells"]["cloud"],
        "vis": num(r["ridge_visibility"], " m", thousands=True), "wet": r["cells"]["wet"],
        "chill": num(r["chill"], "℃"), "mm": num(r["day_total_precip_mm"], " mm"), "terrain": r["cells"]["terrain"],
    }


def low_cells(a, access, mark):
    """基準点未満の日の、おすすめ・避ける山の1行(数値データに載っているスコアと、危険信号の段階だけ)。"""
    hazard = {"caution": "⚠注意", "warning": "⚠警戒以上"}.get(a["hazard_class"], "")
    r = {"rank": "-", "mountain": a["mountain"], "region": a["region"], "access": access, "score": a["score"],
         "hazard_class": a["hazard_class"], "ridge_wind_ms": None, "cape": None, "ridge_visibility": None, "chill": None,
         "day_total_precip_mm": None, "cells": {"hazard": hazard, "cloud": "-", "wet": "-", "terrain": "-"}}
    return rank_cells(r, mark)


def extra_groups(day, table_rows, shown, marks, access, belongs=lambda hazard_class: True):
    """上位の表に入らなかったおすすめの山・避ける山を、表の下に足す分({"label", "rows"} の list)。
    table_rows: その表に並ぶ全部の行(番号つき)。shown: そのうち表に出した行。belongs: その表に入る危険信号の色分けか。"""
    shown_names = {r["mountain"] for r in shown}
    by_row = {r["mountain"]: r for r in table_rows}
    by_all = {a["mountain"]: a for a in day["all"]}
    in_rows = {r["mountain"] for r in day["rows"]}
    where = f"上位 {len(shown)} 座の外" if len(shown) < len(table_rows) else "基準点未満"
    groups = []
    for kind, title in (("pick", "おすすめの山"), ("avoid", "避ける山")):
        rows = []
        for m in (m for m, k in marks.items() if k == kind and m not in shown_names):
            if m in by_row:
                rows.append((by_row[m]["rank"], rank_cells(by_row[m], kind)))
            elif m in by_all and m not in in_rows and belongs(by_all[m]["hazard_class"]):
                rows.append((len(day["all"]) + 1, low_cells(by_all[m], access.get(m, "-"), kind)))
        if rows:
            groups.append({"label": f"{title}({where})", "rows": [c for _, c in sorted(rows, key=lambda x: x[0])]})
    return groups


def numbered(rows):
    return [{**r, "rank": n} for n, r in enumerate(rows, start=1)]


def split_rows(day):
    """日ごとの行を (行ける山, 見送る山) に分ける(どちらも表の中の番号つき)。見送る山 = 危険信号が警戒以上。
    行ける山は今の並び(スコア → 危険信号 → 風 → ID)、見送る山は危険の重い順 → スコアの高い順 → ID の順。"""
    go = [r for r in day["rows"] if r["hazard_class"] != "warning"]
    skip = [r for r in day["rows"] if r["hazard_class"] == "warning"]
    skip.sort(key=lambda r: (-hazard_severity(r["hazards"])[0], -shown_score(r), r.get("id") or ""))
    return numbered(go), numbered(skip)


def shown_text(n, total):
    return f"全{total}座のうち{n}座" if n < total else f"全{total}座"


def sky_notes(data, date):
    """その日の、山の id → 頭の上の雲の 1 行(sky_above.report_line)。数値データに sky_above が無ければ {}(今までと同じ表)。"""
    block = data.get("sky_above")
    if not isinstance(block, dict):
        return {}
    hours = tuple(block.get("hours") or sky_above.HOURS)
    out = {}
    for mid, v in ((block.get("days") or {}).get(date) or {}).items():
        line = sky_above.report_line(v, hours)
        if line:
            out[mid] = line
    return out


def ranking_tables(day, data, marks, access, top, skip_top, layout, columns):
    """日ごとのランキングの表(見出しつき)のブロック。layout は RANKING_LAYOUTS のどちらか。"""
    def table(groups):
        return {"type": "table", "min_width": 1200, "columns": sized(columns), "groups": groups}

    sky = sky_notes(data, day["date"])

    def marked(rows):
        out = [rank_cells(r, marks.get(r["mountain"])) for r in rows]
        for r, c in zip(rows, out):          # 2026-12-09: 頭の上の雲の 1 行(数値データに sky_above があり、段階が出る山だけ)
            if sky.get(r.get("id")):
                c["_note"] = sky[r.get("id")]
        return out

    if layout == "single":
        shown = day["rows"][:top] if top else day["rows"]
        groups = [{"rows": marked(shown)}] + extra_groups(day, day["rows"], shown, marks, access)
        return [table(groups)] if any(g["rows"] for g in groups) else []

    go, skip = split_rows(day)
    blocks = []
    for rows, limit, belongs in ((go, top, lambda c: c != "warning"), (skip, skip_top, lambda c: c == "warning")):
        shown = rows[:limit] if limit else rows
        groups = [{"rows": marked(shown)}] + extra_groups(day, rows, shown, marks, access, belongs)
        if rows is go and day["rows"]:
            note = (f"({shown_text(len(shown), len(go))}。危険信号なし・注意の山)" if go else
                    f"この日は、危険信号が警戒未満の山がありません(基準点{data['min_score']:.0f}点以上の山のうち)。")
            blocks.append({"type": "summary", "text": "**行ける山** " + note})
        elif rows is skip and skip:
            blocks.append({"type": "summary", "text": "**見送る山(危険信号が警戒以上)** スコアが高くても、危険信号が警戒以上の山です"
                           f"(危険信号はスコアとは別の警告)。{shown_text(len(shown), len(skip))}(危険の重い順)。"})
        if any(g["rows"] for g in groups):
            blocks.append(table(groups))
    return blocks


def legend_text(marks, layout):
    """ランキングの表の下の凡例(おすすめ・避ける山を指定したときだけ)。"""
    kinds = set(marks.values())
    parts = (["★ = おすすめの山"] if "pick" in kinds else []) + (["「避ける」= 避ける山"] if "avoid" in kinds else [])
    return "凡例: " + "、".join(parts) + f"。# は{'それぞれの表の中の' if layout == 'split' else ''}並びの番号です(同点の中も順に数えます)。上の表の「順位」は、同点を同じ順位と数えています。"


def pick_table_section(data, sel, names, sec_id, title, note):
    """名前を指定した山の、日ごとの数値表(探索の数値データから自動で組み立てる。手で写さない)。"""
    access = {r["mountain"]: access_label(r["access"]) for d in data["days"] for r in d["rows"]}
    cols = [
        {"key": "name", "label": "山", "kind": "strong"}, {"key": "access", "label": "アクセス", "kind": "nowrap"},
        {"key": "place", "label": "順位", "kind": "nowrap"},
        {"key": "score", "label": "スコア", "kind": "score"}, {"key": "hazard", "label": "危険信号", "kind": "badge"},
        {"key": "wind", "label": "稜線風速", "kind": "num"}, {"key": "chill", "label": "体感温度", "kind": "num"},
        {"key": "wet", "label": "雨天割合%", "kind": "num"}, {"key": "mm", "label": "降水量(全日)", "kind": "num"},
    ]
    mountains = [find_mountain(data, n) for n in names]
    groups, partial = [], False
    for d in sel:
        by_row = {r["mountain"]: r for r in d["rows"]}
        by_all = {r["mountain"]: r for r in d["all"]}
        trows = []
        for m in mountains:
            name, elev = split_name(m)
            r = by_row.get(m)
            place = place_text(d, m, data["min_score"])
            if r:
                trows.append({"name": {"text": name, "sub": elev}, "access": access_label(r["access"]), "place": place, "score": r["score"],
                              "hazard": hazard_cell(r), "wind": num(r["ridge_wind_ms"], " m/s"),
                              "chill": num(r["chill"], "℃"), "wet": r["cells"]["wet"],
                              "mm": num(r["day_total_precip_mm"], " mm")})
            else:
                partial = True
                a = by_all.get(m)
                trows.append({"name": {"text": name, "sub": elev}, "access": access.get(m, "-"), "place": place,
                              "score": a["score"] if a else "-", "hazard": "-",
                              "wind": "-", "chill": "-", "wet": "-", "mm": "-"})
        groups.append({"label": md(d["label"]), "rows": trows})
    if partial:
        note += " 基準点(" + f"{data['min_score']:.0f}" + "点)未満の日は、スコア以外の値をこの数値データに載せていません(「-」)。"
    return {"type": "section", "id": sec_id, "title": title, "note": note,
            "content": [{"type": "table", "min_width": 1050, "columns": sized(cols), "groups": groups}]}


def map_section(data, sel, cm, marks):
    """「登山レーダー」(行ける山の地図)の節(--map を付けたときだけ。山域サマリーのすぐ下)。置くものは report_map.payload が数値データから集める。"""
    picks = [m for m, kind in marks.items() if kind == "pick"]
    payload = report_map.payload(data, sel, picks, data.get("cloud_grid"))
    note = (f"{report_map.TAGLINE}その日に {data['min_score']:.0f} 点以上で、危険信号が警戒より軽い山を「行ける山」としてマークにしました。"
            "マークが集まっている所が、その日の候補の山域です。")
    return {"type": "section", "id": "map", "title": report_map.NAME, "note": note if payload else "",
            "content": [{"type": "explore_map", "map": payload}]}


def explore_spec(data, cm, syn, n_days=7, top=15, layout=RANKING_LAYOUT_DEFAULT, skip_top=SKIP_TOP_DEFAULT, map_on=False):
    if layout not in RANKING_LAYOUTS:
        raise ValueError(f"ランキングの形は {RANKING_LAYOUTS} のいずれか: {layout!r}")
    days = data["days"]
    if cm.get("dates"):
        wanted = set(cm["dates"])
        sel = [d for d in days if d["date"] in wanted]
    else:
        sel = days[:n_days] if n_days else days
    sel = [ranked_day(d) for d in sel if d["all"]]
    # 山 → "pick"(おすすめ)・"avoid"(避ける)。ランキングの印と、上位の外の行に使う(両方に書かれた山はおすすめ)
    marks = {find_mountain(data, n): "avoid" for n in cm.get("avoid") or []}
    marks.update({find_mountain(data, n): "pick" for n in cm.get("picks") or []})
    access = {r["mountain"]: access_label(r["access"]) for d in data["days"] for r in d["rows"]}
    now_images, fc_images, attributions, failed_text = synoptic_images(syn)
    blocks = []
    if cm.get("overview"):
        blocks.append({"type": "analysis", "items": [{"tag": "総評", "text": cm["overview"]}]})
    # 2026-12-20(ページの共通の決まり 5「結論 → 地図 → カード → 注意 → 出典」): 山域サマリーと地図(--map)を総評のすぐ後へ
    # (地図は山域サマリーのすぐ下のまま。表の日付を押すと地図の日が変わるため)、注意はおすすめの表(カード)のあと
    cols, rows, n_used = region_table(days if not cm.get("dates") else sel, n_days or len(days))
    blocks.append({"type": "section", "id": "regions", "title": "山域サマリー — どの山域がいつ安定しているか",
                   "note": f"{len(rows)}の山域について、日ごとの平均スコア(全{data['pool_size']}座の集計)を平均の高い順に並べました。"
                           "色は95点以上が緑、85〜94点が黄、それ未満が灰です。",
                   "content": [{"type": "table", "min_width": 480, "columns": cols, "rows": rows}]})
    if map_on:
        shown = {d["date"] for d in sel}
        for c in cols:                              # 表の日付を押すと、下の地図がその日に変わる(地図に出している日だけ)
            if c["key"] in shown:
                c["day"] = c["key"]
        blocks.append(map_section(data, sel, cm, marks))
    src = src_line(data)
    if cm.get("picks"):
        blocks.append(pick_table_section(data, sel, cm["picks"], "picks", cm.get("picks_title") or "おすすめの山",
                                         "指定した山の日ごとの数値です(探索の結果そのまま)。危険信号はスコアとは別枠なので、あわせて確認してください。"))
        if src:
            blocks[-1]["content"].append(src)
    if cm.get("avoid"):
        blocks.append(pick_table_section(data, sel, cm["avoid"], "avoid", cm.get("avoid_title") or "避けたほうがよい山(参考)",
                                         "目的に合わないと判断した山の数値です。スコアが高くても、危険信号や体感温度で外しています。"))
        if src:
            blocks[-1]["content"].append(src)
    if cm.get("alert"):
        blocks.append({"type": "alert", **cm["alert"]})
    blocks.append(synoptic_section(cm, now_images, failed_text, syn is not None, "概況",
                                   "気象庁 実況天気図・ひまわり画像(出典:気象庁ホームページ)"))
    fm = forecast_maps_section(cm, fc_images)
    if fm:
        blocks.append(fm)


    rank_cols = [
        {"key": "rank", "label": "#", "kind": "muted"}, {"key": "name", "label": "山", "kind": "strong"},
        {"key": "region", "label": "山域", "kind": "muted"}, {"key": "access", "label": "アクセス", "kind": "nowrap"},
        {"key": "score", "label": "スコア", "kind": "score"},
        {"key": "hazard", "label": "危険信号", "kind": "badge"},
        {"key": "wind", "label": "稜線風速", "kind": "num"}, {"key": "cape", "label": "雷CAPE", "kind": "num"},
        {"key": "cloud", "label": "雲量%(較正/生)", "kind": "num"}, {"key": "vis", "label": "視程", "kind": "num"},
        {"key": "wet", "label": "雨天割合%", "kind": "num"}, {"key": "chill", "label": "体感温度", "kind": "num"},
        {"key": "mm", "label": "降水量(全日)", "kind": "num"}, {"key": "terrain", "label": "地形"},
    ]
    tabs = []
    for d in sel:
        shown_rows = d["rows"][:top] if top else d["rows"]
        label, wk = tab_parts(d["label"])
        tables = ranking_tables(d, data, marks, access, top, skip_top, layout, rank_cols)
        if layout == "split":      # 出した座数は、それぞれの表の上に書く
            text = day_summary_explore(d, data, len(d["rows"]), show_top=not cm.get("picks"), top_rows=split_rows(d)[0])
        else:
            text = day_summary_explore(d, data, len(shown_rows), show_top=not cm.get("picks"))
        content = [{"type": "summary", "text": text}]
        tie = d.get("tie_note") or tie_note(d["rows"])
        if tie:
            content.append({"type": "summary", "text": tie})
        content += tables
        if marks and any(b["type"] == "table" for b in tables):
            content.append({"type": "summary", "text": legend_text(marks, layout)})
        tabs.append({"label": label, "wk": wk, "heading": md(d["label"]), "content": content})
    if layout == "split":
        rank_note = (f"行ける山(危険信号が警戒未満)はスコアの高い順(基準点{data['min_score']:.0f}点以上"
                     + (f"、上位{top}座まで" if top else "") + ")、見送る山(警戒以上)は危険の重い順"
                     + (f"(上位{skip_top}座まで)" if skip_top else "") + "。")
    else:
        rank_note = f"スコアの高い順(基準点{data['min_score']:.0f}点以上" + (f"、上位{top}座まで" if top else "") + ")。"
    blocks.append({"type": "section", "id": "ranking", "title": "日ごとのランキング", "note": rank_note,
                   "content": [{"type": "tabs", "tabs": tabs}]})

    has_analysis = bool([a for a in (cm.get("synoptic") or {}).get("analysis", []) if a.get("text")])
    first, last = (md(sel[0]["label"]), md(sel[-1]["label"])) if sel else ("", "")
    return {
        "mode": "explore", "eyebrow": "探索モード・登山向けランキング", "title": cm.get("title") or "山の天気ランキング",
        "sub": cm.get("sub") or [f"対象: **{data['pool_size']}座**({data['region_label']})", f"{first}〜{last}",
                                 f"生成: **{data['generated']}**"],
        "blocks": blocks,
        "footer": footer(data, attributions, has_analysis, cm.get("footer_extra"), "explore"),
    }


def build_spec(data, commentary=None, synoptic=None, n_days=7, top=15, layout=RANKING_LAYOUT_DEFAULT,
               skip_top=SKIP_TOP_DEFAULT, map_on=False):
    """数値データ(+任意の解説・天気図取得結果)→ render_report.py のレポート仕様。"""
    cm = commentary or {}
    if data.get("schema", "").split("/")[0] != "yamabiyori-report-data":
        raise ValueError("--data は --json-out で保存した数値データ(schema: yamabiyori-report-data)を指定してください")
    if data.get("mode") == "diagnosis":
        return diagnosis_spec(data, cm, synoptic)
    if data.get("mode") == "explore":
        return explore_spec(data, cm, synoptic, n_days=n_days, top=top, layout=layout, skip_top=skip_top, map_on=map_on)
    raise ValueError(f"未対応の mode: {data.get('mode')!r}")
