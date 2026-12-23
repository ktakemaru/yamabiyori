#!/usr/bin/env python3
"""診断モードのレポート(HTML)を、1 つのコマンドで作る(2026-12-24)。

    ./venv/Scripts/python.exe -X utf8 scripts/make_report.py --mountain 大菩薩嶺 --dates 2026-12-26,2026-12-27

今あるプログラムを順に呼ぶだけで、計算も見た目もここには書かない:
  1. mountain_weather_detail.py(数値。--out・--json-out)
  2. scripts/fetch_synoptic.py(天気図・ひまわり。1 回だけ)
  3. mountain_weather_detail.py --panorama(天気入り360°パノラマ。1 の予報の保存を使う。ここで止まっても 1 は残る)
  4. scripts/render_report.py(HTML)

- 天気図・写真・パノラマは、取れなければ外して HTML を作り、終わりに「入らなかったもの: 名前: 理由」を出す。予報が取れないときだけ失敗(終了コード 2)。
- 早く見たいときは --no-panorama で先に作り、あとで付けずにもう一度実行するとパノラマが足される(予報は保存を使う。
  天気図は、取得から 3 時間以内で全部そろっていれば取り直さない)。
- 画像を見て解説を書いたら --reuse --commentary <JSON>(通信しないで HTML だけ作り直す。--dates を省くと前の日付のまま)。
- パノラマの日付は、--dates の最初の日(無ければ翌日)。
- 探索モード・計画モード・登録外の山(--name)は対象外。
できるもの(既定): out/make_report/<山の ID>/ の report.html・data.json・diagnosis.txt・synoptic.json・commentary.json・images/
"""
import argparse
import html
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for _p in (str(ROOT), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.append(_p)

DETAIL = ROOT / "mountain_weather_detail.py"
SYNOPTIC = SCRIPTS / "fetch_synoptic.py"
RENDER = SCRIPTS / "render_report.py"
OUT_ROOT = ROOT / "out" / "make_report"
SYNOPTIC_REUSE = timedelta(hours=3)      # この時間以内の天気図は取り直さない(気象庁のサイトへは 1 診断 1 回)
PANORAMA, PHOTO, MAPS = "天気入り360°パノラマ", "写真", "天気図・ひまわり画像"


class ReportError(Exception):
    """HTML を作れない(終了コード 2)。"""


def run_program(script, args, show_progress=False):
    """今あるプログラムを 1 つ実行する。返り値は (終了コード, 標準出力, 標準エラー)。show_progress のときは標準エラーを画面にそのまま流す。"""
    p = subprocess.run([sys.executable, "-X", "utf8", str(script), *map(str, args)], cwd=ROOT, stdout=subprocess.PIPE,
                       stderr=None if show_progress else subprocess.PIPE, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout or "", p.stderr or ""


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def tail(text, n=3):
    """空でない終わりの n 行(失敗の理由を、そのまま見せるため)。"""
    return " / ".join([line.strip() for line in text.splitlines() if line.strip()][-n:])


def parse_dates(text):
    out = []
    for part in text.split(","):
        part = part.strip()
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", part):
                raise ValueError(part)
            date.fromisoformat(part)
        except ValueError:
            raise ReportError(f"--dates の「{part}」は日付として読めません。YYYY-MM-DD を , でつないでください") from None
        if part not in out:
            out.append(part)
    return out


def load_commentary(path, dates_text, saved=None):
    """解説 JSON に --dates を入れて返す。両方に日付があって食い違えばエラー。saved は --reuse のときの前の解説。"""
    dates = parse_dates(dates_text) if dates_text else None
    cm = {}
    if path:
        try:
            cm = read_json(path)
        except (OSError, ValueError) as e:
            raise ReportError(f"解説 JSON を読めません: {path}({e})") from None
        if not isinstance(cm, dict):
            raise ReportError(f"解説 JSON の形が違います: {path}")
    elif saved:
        cm = dict(saved)
        if dates:
            cm["dates"] = dates              # 前の解説の日付は、前の --dates を写したもの。今回の指定に替える
    if dates and cm.get("dates") and set(cm["dates"]) != set(dates):
        raise ReportError(f"--dates({'・'.join(dates)})と解説 JSON の dates({'・'.join(map(str, cm['dates']))})が食い違っています。どちらかに合わせてください")
    if dates:
        cm["dates"] = dates
    elif path and not cm.get("dates") and saved and saved.get("dates"):
        cm["dates"] = saved["dates"]
    return cm


def find_mountain(text):
    import mountain_weather_detail as det
    mtn, candidates = det.resolve_mountain(text)
    if mtn is None:
        if candidates:
            raise ReportError(f"「{text}」に当てはまる山が複数あります: " + "、".join(f"{i}:{m['name']}" for i, m in candidates))
        raise ReportError(f"「{text}」に当てはまる山がありません(mountain_weather_detail.py --list で一覧)")
    return mtn


def estimate_line(mtn, dates, panorama, run):
    """始めの 1 行。パノラマの時間は --panorama-estimate の答えをそのまま使う(自分で見積もらない)。"""
    head = f"{mtn['name']}のレポートを作ります"
    if not panorama:
        return head + "(パノラマなし)"
    args = ["--mountain", mtn["id"], "--panorama-estimate"] + (["--panorama-date", dates[0]] if dates else [])
    m = re.search(r"時間の目安: (.+?)[((]", run(DETAIL, args)[1])
    return head + (f"(時間の目安: パノラマに{m.group(1)}。ほかに予報と天気図の取得)" if m else "(パノラマの時間の目安は出せませんでした)")


def fetch_forecast(mtn, work, run):
    data, text = work / "data.json", work / "diagnosis.txt"
    code, out, _ = run(DETAIL, ["--mountain", mtn["id"], "--out", text, "--json-out", data], show_progress=True)
    if code != 0:
        # 理由(429 の本文など)は --out のファイルの終わりにある。そのまま見せる
        why = tail(text.read_text(encoding="utf-8-sig")) if text.exists() else ""
        raise ReportError(f"予報を取れませんでした: {why or tail(out) or f'終了コード {code}'}")
    return read_json(data)


def fetch_synoptic(mtn, work, run, now):
    path = work / "synoptic.json"
    if path.exists():
        try:
            old = read_json(path)
            age = now - datetime.strptime(old["fetched_at"], "%Y-%m-%d %H:%M")
            if old["images"] and not old["failed"] and age <= SYNOPTIC_REUSE and all((work / i["src"]).exists() for i in old["images"]):
                print(f"天気図は {old['fetched_at']} に取ったものを使います")
                return
        except (KeyError, TypeError, ValueError, OSError):
            pass
        path.unlink()
    code, out, err = run(SYNOPTIC, ["--mountain", mtn["id"], "--out-dir", work / "images", "--rel-to", work, "--out", path])
    if code != 0 or not path.exists():
        write_json(path, {"images": [], "failed": [{"what": MAPS, "reason": tail(err or out, 1) or f"終了コード {code}"}],
                          "fetched_at": now.strftime("%Y-%m-%d %H:%M")})


def fetch_panorama(mtn, dates, work, data, run):
    """パノラマを作り、結果(またはできなかった理由)を data["panorama"] に入れる。"""
    temp_json, temp_text = work / "panorama.json", work / "panorama.txt"
    for p in (temp_json, temp_text):
        p.unlink(missing_ok=True)
    args = ["--mountain", mtn["id"], "--out", temp_text, "--json-out", temp_json, "--panorama"] + (["--panorama-date", dates[0]] if dates else [])
    code, out, _ = run(DETAIL, args, show_progress=True)
    got = read_json(temp_json).get("panorama") if code == 0 and temp_json.exists() else None
    if got is None:
        why = tail(temp_text.read_text(encoding="utf-8-sig"), 1) if temp_text.exists() else tail(out, 1)
        got = {"error": why or f"終了コード {code}"}
    data["panorama"] = got
    write_json(work / "data.json", data)


def panorama_args(data, dates):
    """→ (render_report.py に渡す引数, 入らない理由 or None)。"""
    pano = data.get("panorama")
    if not pano:
        return [], "まだ作っていません(--reuse も --no-panorama も付けずに実行すると足されます)"
    if pano.get("error"):
        return [], pano["error"]
    if dates and pano.get("date") not in dates:
        return [], f"手元の図は {pano.get('date')} の分で、指定の日ではありません"
    args = []
    for f in pano.get("files", []):
        path = ROOT / f["path"]
        if path.exists():
            args += ["--panorama-viewpoint-html" if f.get("kind") == "viewpoint" else "--panorama-html", path]
    return args, None if args else "図のファイルがありません"


def dropped_by_weight(page):
    """render_report.py が、ページの重さの上限のために省いたもの(ページに書いてある文から拾う)。→ [(名前, 理由)]"""
    out = []
    m = re.search(r"<p>(ページの重さの上限\([^)]*\)のため)、次の画像を省きました: (.+?)。</p>", page)
    if m:
        out.append((html.unescape(m.group(2)), m.group(1)))
    m = re.search(r"※ (ページの重さの上限\([^)]*\)のため)、山の写真を省きました", page)
    if m:
        out.append((PHOTO, m.group(1)))
    return out


def render(work, out_html, extras, run):
    """HTML を作る。extras({名前: 引数})のどれかのせいで作れないときは、それを外して作り直す。→ [(外した名前, 理由)]"""
    base = ["--data", work / "data.json", "--commentary", work / "commentary.json", "--out", out_html]
    names = [n for n in (PANORAMA, PHOTO, MAPS) if extras.get(n)]
    tries = [[]] + [[n] for n in names] + ([names] if len(names) > 1 else [])
    first = None
    for dropped in tries:
        args = [a for n in names if n not in dropped for a in extras[n]]
        code, out, err = run(RENDER, base + args)
        if code == 0:
            for line in err.splitlines():
                if line.strip():
                    print(line)
            return ([(n, f"載せようとすると HTML を作れませんでした({first})") for n in dropped]
                    + dropped_by_weight(Path(out_html).read_text(encoding="utf-8")))
        first = first or tail(err or out, 1) or f"終了コード {code}"
    raise ReportError(f"HTML を作れませんでした: {first}")


def make(args, run=run_program, now=None):
    """→ (HTML のパス, [(入らなかったもの, 理由)])"""
    now = now or datetime.now()
    mtn = find_mountain(args.mountain)
    work = Path(args.work_dir).resolve() if args.work_dir else OUT_ROOT / mtn["id"]
    out_html = Path(args.out).resolve() if args.out else work / "report.html"
    saved_path = work / "commentary.json"
    saved = read_json(saved_path) if args.reuse and saved_path.exists() else None
    commentary = load_commentary(args.commentary, args.dates, saved)       # 食い違いは、通信の前に止める
    dates = commentary.get("dates")

    if args.reuse:
        if not (work / "data.json").exists():
            raise ReportError(f"取得済みのデータがありません: {work / 'data.json'}(--reuse を付けずに実行してください)")
        data = read_json(work / "data.json")
        if (data.get("mountain") or {}).get("id") != mtn["id"]:
            raise ReportError(f"取得済みのデータは別の山のものです: {work / 'data.json'}")
        print(f"{data.get('generated')} に取った{mtn['name']}のデータで、HTML だけを作り直します(通信しません)")
    else:
        work.mkdir(parents=True, exist_ok=True)
        print(estimate_line(mtn, dates, not args.no_panorama, run), flush=True)
        data = fetch_forecast(mtn, work, run)

    have = {d["date"] for d in data["days"]}
    missing = [d for d in dates or [] if d not in have]
    if dates and len(missing) == len(dates):
        raise ReportError(f"指定の日({'・'.join(dates)})の予報がありません。予報があるのは {min(have)}〜{max(have)} です")
    if not args.reuse:
        fetch_synoptic(mtn, work, run, now)
        if not args.no_panorama:
            fetch_panorama(mtn, dates, work, data, run)

    omitted = [(d, "予報の範囲の外です") for d in missing]
    if data.get("confidence_error"):
        omitted.append(("確信度", data["confidence_error"]))
    extras = {}
    if (work / "synoptic.json").exists():
        extras[MAPS] = ["--synoptic", work / "synoptic.json"]
        omitted += [(f.get("what", MAPS), f.get("reason", "")) for f in read_json(work / "synoptic.json").get("failed", [])]
    else:
        omitted.append((MAPS, "取得済みのファイルがありません"))
    import report_photo
    if mtn["name"] in report_photo.load():
        extras[PHOTO] = ["--photo"]
    else:
        omitted.append((PHOTO, "この山の写真の登録がありません"))
    if args.no_panorama:
        omitted.append((PANORAMA, "--no-panorama を付けたため"))
    else:
        extras[PANORAMA], why = panorama_args(data, dates)
        if why:
            omitted.append((PANORAMA, why))
        else:
            for note in data["panorama"].get("notes", []):
                print(f"(パノラマ: {note})")

    write_json(saved_path, commentary)
    omitted += render(work, out_html, extras, run)
    return out_html, omitted


def main(argv=None, run=run_program, now=None):
    ap = argparse.ArgumentParser(description="診断モードのレポート(HTML)を 1 つのコマンドで作る")
    ap.add_argument("--mountain", required=True, metavar="番号|山名", help="山(mountain_weather_detail.py --mountain と同じ)")
    ap.add_argument("--dates", metavar="YYYY-MM-DD,…", help="出す日(省略時は 14 日全部)。解説 JSON の dates に渡す")
    ap.add_argument("--commentary", metavar="JSON", help="解説 JSON(形は scripts/report_baseline.py の冒頭)")
    ap.add_argument("--no-panorama", action="store_true", help="天気入り360°パノラマを付けない(先に本体だけ見たいとき)")
    ap.add_argument("--reuse", action="store_true", help="取得済みのファイルで、通信せずに HTML だけを作り直す")
    ap.add_argument("--out", metavar="HTML", help="HTML の出力先(既定 out/make_report/<山の ID>/report.html)")
    ap.add_argument("--work-dir", metavar="フォルダ", help="途中のファイルの置き場(既定 out/make_report/<山の ID>)")
    args = ap.parse_args(argv)
    try:
        path, omitted = make(args, run, now)
    except ReportError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    for name, why in omitted:
        print(f"入らなかったもの: {name}: {why}")
    print(f"HTML: {path}")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    sys.exit(main())
