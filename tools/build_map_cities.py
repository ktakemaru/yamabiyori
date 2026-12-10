"""地図の都市の点を作る道具。ビヨリコンシェル tools/build_map_cities.py(791061d)の写しで、変えたのは範囲と出力先だけ(2026-12-08)。
範囲を広げた理由: ヤマビヨリの蔵王山(北緯 38.14 度)と、ホシビヨリの西の端の地点(東経 135.87 度)を入れるため。

もとの説明: 答えの地図の都市の点を作る道具(2026-12-07 夜の自動運転 第8部。答える側からは呼ばない。Python の標準ライブラリだけ)。

Natural Earth の 10m の都市の点(populated places。パブリックドメイン。https://www.naturalearthdata.com/about/terms-of-use/)から、
陸地の形(tools/build_map_land.py)と同じ枠(経度 135.5〜142.8・緯度 32.8〜39.0)に入る、日本の県庁所在地と首都だけを
biyori_map/data/cities.json に書く(名前は Natural Earth の日本語の名前 name_ja。無ければ置かない)。

使い方(リポジトリの直下で):
  python -X utf8 tools/build_map_cities.py --src <ne_10m_populated_places.geojson のパス> --fetched-on <取得した日>   # 通信しない
  python -X utf8 tools/build_map_cities.py --fetch                                                                  # 取得元から 1 回取得して作る
出典の記録は biyori_map/data/README.md。版の番号はファイルに無いので、取得したファイルの sha256 を cities.json の source に入れる。"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_populated_places.geojson"
BBOX = (135.5, 32.8, 142.8, 39.0)              # build_map_land.py と同じ枠
KEEP = ("Admin-0 capital", "Admin-1 capital", "Admin-1 region capital")   # 首都・県庁所在地(FEATURECLA。名古屋は region capital)
OUT = Path(__file__).resolve().parent.parent / "biyori_map" / "data" / "cities.json"


def _p(props, *keys):
    for k in keys:
        if props.get(k) not in (None, ""):
            return props[k]
    return None


def build(doc):
    out = []
    for f in doc.get("features") or []:
        pr = f.get("properties") or {}
        capital = _p(pr, "FEATURECLA", "featurecla") == "Admin-0 capital"
        if _p(pr, "ADM0_A3", "adm0_a3") != "JPN" or _p(pr, "FEATURECLA", "featurecla") not in KEEP:
            continue
        lon, lat = (f.get("geometry") or {}).get("coordinates") or (None, None)
        if lon is None or not (BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]):
            continue
        name = _p(pr, "NAME_JA", "name_ja")
        if not name:
            continue
        out.append({"name": name, "name_en": _p(pr, "NAME", "name"), "lat": round(float(lat), 4), "lon": round(float(lon), 4),
                    "kind": "capital" if capital else "prefecture_capital"})
    out.sort(key=lambda x: (-x["lat"], x["lon"]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--src", help="手元の ne_10m_populated_places.geojson")
    g.add_argument("--fetch", action="store_true", help=f"{URL} から 1 回取得する")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--fetched-on", help="取得した日(YYYY-MM-DD)")
    a = ap.parse_args(argv)
    if a.fetch:
        with urllib.request.urlopen(URL, timeout=120) as r:
            raw = r.read()
    else:
        raw = Path(a.src).read_bytes()
    cities = build(json.loads(raw.decode("utf-8")))
    out = {"source": {"name": "Natural Earth 1:10m Cultural Vectors「Populated Places」(ne_10m_populated_places)", "url": URL,
                      "fetched_on": a.fetched_on, "sha256": hashlib.sha256(raw).hexdigest(),
                      "terms": "https://www.naturalearthdata.com/about/terms-of-use/"},
           "bbox": list(BBOX), "classes": list(KEEP), "cities": cities}
    text = json.dumps(out, ensure_ascii=False, indent=1)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(f"{a.out}: 都市 {len(cities)}・{len(text.encode('utf-8'))} バイト")
    return 0


if __name__ == "__main__":
    sys.exit(main())
