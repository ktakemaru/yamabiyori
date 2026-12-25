# 地図の背景と都市の点の出典(2026-12-08)

`biyori_map/base.py`(地図を描く部品)が読むデータの記録です。作り方と項目は、下に書いてあるとおりです(開発用: ビヨリコンシェルの `concierge/data/map/README.md`(791061d。公開していない)の写しで、**変えたのは範囲だけ**)。

範囲: **経度 135.5〜142.8・緯度 32.8〜39.0**(コンシェルは 経度 136.0〜142.8・緯度 32.8〜38.2)。
広げた理由: ヤマビヨリの蔵王山(北緯 38.14 度)が枠の端になることと、ホシビヨリの西の端の地点(東経 135.87 度)が入らないこと。

## 陸地の形 `land.json`

| 項目 | 値 |
|---|---|
| 元のデータ | Natural Earth 1:10m Physical Vectors「Land」(`ne_10m_land`) |
| 取得元 | `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson` |
| 取得した日 | 2026-12-08(1 回だけ。HTTP 200・10,157,965 バイト) |
| 取得したファイルの sha256 | `1ac90796408bc6ad6911d69448485d3c4dbf2190370080368a09976e1c9f7416`(コンシェルが 2026-12-07 に取得したファイルと同じ値。`land.json` の `source.sha256` にも入れた) |
| 利用条件 | パブリックドメイン(https://www.naturalearthdata.com/about/terms-of-use/)。図の下に「海岸線: Natural Earth」と入れる |
| 結果 | 輪 26・点 1067・18,394 バイト |

作り方(`tools/build_map_land.py`。Python の標準ライブラリだけ。レポートを作る側からは呼ばない): 範囲で切り出す → 陸地の外側の輪だけを使う(湖などの穴は捨てる。**県境・湖は描かない**)→ 線を間引く(図の上で 0.5 ピクセルほど)。

## 都市の点 `cities.json`

| 項目 | 値 |
|---|---|
| 元のデータ | Natural Earth 1:10m Cultural Vectors「Populated Places」(`ne_10m_populated_places`) |
| 取得元 | `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_populated_places.geojson` |
| 取得した日 | 2026-12-08(1 回だけ。HTTP 200・19,359,003 バイト) |
| 取得したファイルの sha256 | `9b8e3de09048ef00dfc70357dbb9fa324493f214b5e0ae4daf1aa79a8d10116b`(コンシェルが取得したファイルと同じ値) |
| 利用条件 | パブリックドメイン(同上)。図の下に「海岸線と都市: Natural Earth」と入れる |
| 結果 | 20 か所(山形市・仙台市・新潟市・福島市・富山市・長野市・金沢市・宇都宮市・前橋市・水戸市・福井市・東京都・甲府市・横浜市・岐阜市・名古屋市・大津市・静岡市・津市・大阪市) |

作り方(`tools/build_map_cities.py`): 範囲に入る、日本の首都・県庁所在地の印のある点だけ。名前は Natural Earth の日本語の名前。**さいたま市・千葉市は、このデータに県庁所在地の印が無いため入っていない**(足していない)。

## 作り直すとき(リポジトリの直下で)

```
python -X utf8 tools/build_map_land.py --src <手元の ne_10m_land.geojson> --fetched-on <取得した日>
python -X utf8 tools/build_map_cities.py --src <手元の ne_10m_populated_places.geojson> --fetched-on <取得した日>
python -X utf8 tools/build_map_land.py --fetch      # 取得元から 1 回取得して作る(通信する)
```

ホシビヨリにも同じファイルを置く(中身を変えない)。作り直すときは、このリポジトリ(ヤマビヨリ)の道具を使い、できたファイルをホシビヨリへ写す。
