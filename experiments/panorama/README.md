# 展望図の実証(実験)

ヤマビヨリ2.0の候補「天気入り展望図」の実証。題材は大菩薩嶺の雷岩付近。
既定の動作(`mountain_weather_*.py`)には一切関わらない。既存のモジュールは import して使うだけ。

- 段階1: **地形の計算で、写真に写った山を正しく言い当てられるか**を、PeakFinder(山名を写真に重ねるアプリ)のラベルを正解として確かめた。
  結果は `docs/panorama-stage1-report.md`。
- 段階1.5: 「見えるか」「どれだけ見えるか」の測り方の直し、材料に無い山の補い(国土地理院の地名検索)、登山地図の展望図との答え合わせ、
  展望図の試作(見た目の案 A・B・C)と案内文の下書き。結果は `docs/panorama-stage1.5-report.md`。
- 段階1.5 の続き: 案B を土台に、縦の強調を 1.5・2・3 倍にした版と見比べのページ、名前と頂の対応の確かめ。結果は `docs/panorama-stage1.5-draft-b-note.md`。

## ファイル
| ファイル | 中身 |
|---|---|
| `geometry.py` | 段階1の計算の部品(通信しない)。方位と距離(Vincenty の逆問題)、見上げ角と「余裕」、稜線の輪郭、横位置の当てはめ |
| `stage1_daibosatsu.py` | 段階1の実行用。材料を読み、計算し、`out/panorama/daibosatsu/` に書く |
| `visibility.py` | 段階1.5: 見えている高さ(その山自身の斜面を外す。距離・距離の割合・最初の鞍部の 3 通り)と、足もとの見上げ角(通信しない) |
| `stage15_common.py` | 段階1.5 の共通部品: 視点(写真A〜E は labels JSON の並び順から実行時に付ける)、材料、標高タイル(z11・z14。段階1.5 の合計枚数に上限) |
| `stage15_part1.py` | 第1部: 測り方の比べ方・刻みへの強さ・足もと(z14。雷岩とその周り 15m の 4 点)・3 段階の候補 → `stage15/visibility.json` |
| `gsi_search.py` | 国土地理院の地名検索を、保存と回数の台帳(合計の上限・1 つの名前の上限)つきで引く部品 |
| `stage15_part2.py` | 第2部: 地名検索で山を補う・登山地図の展望図との答え合わせ・写真の答え合わせのやり直し・3 段階の候補ごとの数(`tiers_table.json`) |
| `provisional_names.json` | **仮**の格(主役・準主役)と呼び名。山名だけで座標は無い。脇役は手元の地図の表から実行時に読む |
| `stage15_draw.py` | 第3部: 展望図の試作 `draft_A/B/C.html`(1 つのファイルで完結)と、確かめの数字 `draft_check.json` |
| `stage15_draw_b.py` | 案B の縦の強調だけを変えた版 `draft_B_x15/x20/x30.html` と見比べの `draft_B_compare.html`、名前と頂の対応の数字と右端(北西)の輪郭の地形 `draft_B_exag_check.json`(通信しない) |
| `stage15_guide.py` | 第3部: 案内文の下書き(`out/` の `guide_spec.json`)を、計算の表と主張ごとに突き合わせる |
| `../../tests/test_panorama_geometry.py`・`test_panorama_stage1.py` | 段階1のテスト |
| `../../tests/test_panorama_visibility.py` | 見えている高さのテスト(平地の円すい・手前の山・2 つの頂・火口) |
| `../../tests/test_panorama_draw_b.py` | 名前と頂の対応の数え方(線の交差・点の重なりなど)のテスト |
| `../../tests/test_panorama_stage15.py` | 地名検索の部品(偽の通信)・名前の重なり・案内文の突き合わせのテスト |

## 動かし方(リポジトリのルートで)
```
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage1_daibosatsu.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_part1.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_part2.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_draw.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_guide.py
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage15_draw_b.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 -m unittest tests.test_panorama_visibility tests.test_panorama_stage15 tests.test_panorama_draw_b
```
- `--data-dir` に `peakfinder_labels.json`(撮影地点・ラベル)・GPX・写真・登山地図の展望図の表(`map_labels_raiiwa_west.json`)を置く。
  **利用者の記録と、市販の地図から書き取った表なので、リポジトリに入れない。** 撮影地点の座標・時刻・地図の山名の一覧はコードに書かず、実行時にここから読む。
- 国土地理院「日本の主な山岳標高」の GeoJSON を、**ブラウザで取得して** `cache/panorama/gsi_1003/` に置いておく
  (<https://www.gsi.go.jp/kihonjohochousa/kihonjohochousa41139.html> の GeoJSON の zip を展開した `.geojson`)。
  スクリプトは国土地理院のそのサイトには接続しない。ファイルが無ければ、この手順を案内して止まる。リポジトリには入れない。
- 標高タイルは `mountain_terrain.DemTileStore` で取り、`terrain_cache/` に保存する(段階1は z11、段階1.5 は視点から 3km 以内だけ z14 も)。
  段階1.5 は `cache/panorama/stage15_tile_ledger.json` の作業前の枚数との差の合計が 200 枚を超えたら取らない。`--no-fetch` は手元のタイルだけで計算する。
- 地名検索(第2部)は `cache/panorama/gsi_search/` に保存し、台帳 `_ledger.json` で全部の実行の回数を数える(合計 80 回・1 つの名前 2 回まで、1.2 秒あける)。
- 第3部は第2部の出力(`map_check.json`・`supplement_materials.json`)を読む。案内文の文そのもの(`guide_spec.json`)は `out/` に置く(地図の山名を含むため commit しない)。
- 所要: タイルが手元にあれば、第1部 約3分、第2部 約1分、第3部 約1分。

## 計算の中身
- 方位・距離: WGS84 の Vincenty(逆問題は `geometry.py`、順問題は `mountain_terrain.vincenty_direct`)。
- 見上げ角: `mountain_terrain.apparent_elevation_angle_deg`(地球の丸み+屈折、k=0.13)。目の高さ 1.6m。
- 段階1の余裕 = 山頂の見上げ角 − 途中の地形の見上げ角の最大(山頂の手前 300m は取らない)。その山自身の斜面が入るので、大きな山ほど小さく出る。
- 段階1.5 の**見えている高さ** = 山頂の見上げ角 − ほかの山(その山自身として外した範囲より手前)の見上げ角の最大。m に直すと 距離 × tan。
  外し方は 距離(1・3・5km)/距離の割合(5%・10%)/最初の鞍部(遊び 20・50m、深さ 200・500m)。試作の図は仮に「距離の 5%」を使う。
- 視点の標高は、使う標高データとそろえる(z14 を使うなら z14 のマスの値)。写真の表示値と z14 を組み合わせると目の高さが地面より下になる。
- 横位置の当てはめ: `x = cx + f·tan(方位 − 中心の方位)`。

## 出どころ
- 山の座標・標高: 国土地理院「日本の主な山岳標高(1003山)」2026-03-31 版。手元で使うだけで再配布しない。無い山はヤマビヨリの `MOUNTAINS`。
- 補った山: 国土地理院の地名検索(地理院地図の検索窓の入口)。名前の点の 500m 以内で標高タイルがいちばん高いマスを山頂とし、標高は参考値。`src: gsi_search` で 1003山と区別する。
- 標高: 国土地理院 標高タイル(`cyberjapandata.gsi.go.jp`)。
- 利用条件(国土地理院コンテンツ利用規約)の確認は利用者の承認待ち。

## 分かっている限界
- 木は計算に入らない(地面の標高だけ)。
- 足もとがさえぎる方位は、立つ位置が 15m ずれるだけで変わる(雷岩の東 15m では西〜西南西がさえぎられる)。z14 でも岩の形は分からない。
- 距離で外す測り方は、山頂の手前にある隣の高い山の地形まで外すことがある(駒津峰)。
- z11(約 76m)の標高では、山の自分の尾根のこぶが「最初の鞍部」に見えることがある(甲斐駒ヶ岳・乗鞍岳)。火口のある山(富士山)では、深さの条件が無いと火口で止まる。
- 見えている高さが ±0.1° ほどの山は、刻みや足もとの扱いで結論が変わる(段階1.5 の報告書 2.4・2.6)。
- 地名検索の名前の点は山頂ではない。500m 以内の最高マスを山頂とするやり方は、近くて平たい山でずれることがある。
- 試作の図は、ブラウザで開いて見ていない(SVG の数字で確かめただけ)。
- 案B は層を距離で分けるので、同じ層の奥にもっと高い地形がある山は、頂が同じ色の面に埋もれて形が描かれない(身延山など 4 座。倍率によらない)。
