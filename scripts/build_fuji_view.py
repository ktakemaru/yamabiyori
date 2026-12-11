"""富士山が見える山の事実のファイル fuji_view.json を、12/1 の実験の結果から作り直す(2026-12-11。通信しない)。

使い方(リポジトリの直下で):
  ./venv/Scripts/python.exe -X utf8 scripts/build_fuji_view.py            # fuji_view.json を書く
  ./venv/Scripts/python.exe -X utf8 scripts/build_fuji_view.py --check    # 今のファイルと同じか確かめるだけ(違えば 1)

元: experiments/fuji_visible/results.json(experiments/fuji_visible/fuji_visible.py の出力。docs/fuji-visible-experiment.md)。
実験の分け方(見える / きわどい / 見えない)をそのまま写す。新しい境は作らない。写真の位置・日付は入れない。
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join("experiments", "fuji_visible", "results.json")
OUT = "fuji_view.json"
CLASSES = ["見える", "きわどい", "見えない"]
NOTE = "地形の上では見える位置です。樹林で見えない山頂もあり、その日に見えるかは雲と視程によります。"


def build(res: dict) -> dict:
    mountains = {}
    for r in res["rows"]:
        if r["result"] not in CLASSES:
            raise ValueError(f"{r['id']}: 実験の分け方に無い結果 {r['result']}")
        m = {"name": r["name"], "result": r["result"], "dist_km": r["dist_km"], "az_deg": r["az_deg"], "az_name": r["az_name"],
             "certainty": r["certainty"], "viewer": r["viewer_source"], "viewer_ele_m": r["viewer_ele_m"]}
        vp = r.get("viewpoint")
        if vp:   # 山頂から 300m 以内の展望地からも計算した山(2 座)
            m["viewpoint"] = {"label": vp["label"], "result": vp["result"], "dist_from_summit_m": vp["dist_from_summit_m"]}
        mountains[r["id"]] = m
    return {
        "schema": "yamabiyori-fuji-view/1",
        "source": SRC.replace(os.sep, "/"),
        "experiment_generated_at": res["generated_at"],
        "fuji": {"id": res["fuji"]["id"], "name": res["fuji"]["name"]},
        "classes": CLASSES,
        "note": NOTE,
        "not_judged": "その日に富士山の方向が晴れるか(富士山の方向の雲・視程)は、まだ判定していません。",
        "attribution": res["attribution"],
        "mountains": dict(sorted(mountains.items())),
    }


def text(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fuji_view.json を実験の結果から作り直す(通信しない)")
    ap.add_argument("--check", action="store_true", help="書かずに、今の fuji_view.json と同じか確かめる")
    a = ap.parse_args(argv)
    with open(os.path.join(ROOT, SRC), encoding="utf-8") as f:
        body = text(build(json.load(f)))
    path = os.path.join(ROOT, OUT)
    if a.check:
        with open(path, encoding="utf-8") as f:   # 改行は読み替える(Windows の取り出しは CRLF)
            same = f.read() == body
        print("同じ" if same else "違う(作り直してください)")
        return 0 if same else 1
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    print(f"[OK] {OUT} を書きました({len(json.loads(body)['mountains'])} 座)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
