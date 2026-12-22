"""レポートに載せる山の代表写真(2026-12-23)。render_report.py --photo のときだけ使う。通信はしない。

写真と、その作者・ライセンスは photos/ にある(photos.json が正本。CREDITS.md はここから作る)。
- 診断: ページの題名のすぐ下に 1 枚。
- 探索: 山域サマリー(と地図)のすぐ下に、最初に出す日の「行ける山」の上位 3 座(おすすめの山の指定があれば、その山)。
- 写真が無い山・登録外の地点では、何も足さない。

使い方(CREDITS.md の作り直し): python -X utf8 scripts/report_photo.py --write-credits
"""
import json
import sys
from pathlib import Path

PHOTO_DIR = Path(__file__).resolve().parent.parent / "photos"
INDEX = PHOTO_DIR / "photos.json"
CREDITS = PHOTO_DIR / "CREDITS.md"
EXPLORE_MAX = 3          # 探索で出す座数
NOTE = "代表写真です。今の様子や予報の天気ではありません。"
CHANGED = "縮小しています"
# 使ってよいライセンス(CC0・パブリックドメイン・CC BY・CC BY-SA)と、そのリンク
FREE = ("CC0", "Public domain")
LICENSE_JA = {"Public domain": "パブリックドメイン"}


def load(path=None):
    """→ {山の名前: 写真の情報}。"""
    data = json.loads(Path(path or INDEX).read_text(encoding="utf-8"))
    return {p["name"]: p for p in data["photos"]}


def item(photo):
    """photos.json の 1 件 → ページに出す形。"""
    subject = f" — {photo['subject']}" if photo.get("subject") else ""
    return {**photo, "path": str(PHOTO_DIR / photo["file"]), "caption": photo["name"] + subject,
            "license_ja": LICENSE_JA.get(photo["license"], photo["license"])}


def credit_line(photo):
    """出典の欄・CREDITS.md に書く 1 行(作品名・作者・ライセンス・元のページ・変えたこと)。"""
    p = item(photo)
    url = f"({p['license_url']})" if p.get("license_url") else ""
    return f"写真「{p['title']}」({p['caption']}) 作者: {p['author']} / {p['license_ja']}{url} / {p['source']} / {CHANGED}"


def _explore_names(data, commentary, n_days):
    from report_baseline import find_mountain, md, ranked_day, split_name, split_rows
    cm = commentary or {}
    if cm.get("picks"):
        return [split_name(find_mountain(data, n))[0] for n in cm["picks"]], None
    days = [d for d in data["days"] if d["date"] in set(cm["dates"])] if cm.get("dates") else data["days"][:n_days]
    for d in days:
        go = split_rows(ranked_day(d))[0] if d.get("all") else []
        if go:                                    # 行ける山が 1 座以上ある最初の日
            return [split_name(r["mountain"])[0] for r in go], md(d["label"])
    return [], None


def add_photos(spec, data, commentary=None, n_days=7, photos=None):
    """仕様(spec)に写真のブロックを 1 つ足す。足した写真の情報の一覧を返す(無ければ空で、spec は変えない)。"""
    photos = load() if photos is None else photos
    blocks = spec["blocks"]
    if data.get("mode") == "diagnosis":
        got = [photos[data["mountain"]["name"]]] if data["mountain"]["name"] in photos else []
        block = {"type": "photos", "id": "photo", "layout": "single", "items": [item(p) for p in got]}
        at = 0
    else:
        names, label = _explore_names(data, commentary, n_days)
        got = [photos[n] for n in names if n in photos][:EXPLORE_MAX]
        title = "写真で見る、おすすめの山" if label is None else f"写真で見る、{label}の上位の山"
        block = {"type": "section", "id": "photo", "title": title,
                 "content": [{"type": "photos", "layout": "row", "items": [item(p) for p in got]}]}
        at = max((i + 1 for i, b in enumerate(blocks) if b.get("id") in ("regions", "map")), default=0)
    if not got:
        return []
    blocks.insert(at, block)
    foot = spec.get("footer") or []
    spec["footer"] = (foot if isinstance(foot, list) else [foot]) + [credit_line(p) for p in got]
    return got


def credits_text(photos=None):
    """photos/CREDITS.md の中身。"""
    rows = list((load() if photos is None else photos).values())
    out = ["# 山の写真のクレジット", "",
           "`scripts/report_photo.py --write-credits` が作ります(手で直さない)。それぞれの写真は、作者のライセンスに従います"
           "(このリポジトリの MIT ライセンスの対象外)。どれも縮小しています。CC BY-SA の写真は、縮小したものも同じ CC BY-SA です。", "",
           "| ファイル | 山(写っているもの) | 作品名 | 作者 | ライセンス | 元のページ | 確かめた日 |", "|---|---|---|---|---|---|---|"]
    cell = lambda s: str(s).replace("|", "\\|")
    for p in rows:
        i = item(p)
        lic = f"[{i['license_ja']}]({p['license_url']})" if p.get("license_url") else i["license_ja"]
        out.append(f"| {p['file']} | {cell(i['caption'])} | {cell(p['title'])} | {cell(p['author'])} | {lic} | {p['source']} | {p['checked']} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] != ["--write-credits"]:
        sys.exit("使い方: python -X utf8 scripts/report_photo.py --write-credits")
    CREDITS.write_text(credits_text(), encoding="utf-8", newline="\n")
    print(f"書き出しました: {CREDITS}")
