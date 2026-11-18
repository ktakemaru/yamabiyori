# 展望図の実証(実験)

ヤマビヨリ2.0の候補「天気入り展望図」の実証。題材は大菩薩嶺の雷岩付近。
既定の動作(`mountain_weather_*.py`)には一切関わらない。既存のモジュールは import して使うだけ。

- 段階1: **地形の計算で、写真に写った山を正しく言い当てられるか**を、PeakFinder(山名を写真に重ねるアプリ)のラベルを正解として確かめた。
  結果は `docs/panorama-stage1-report.md`。
- 段階1.5: 「見えるか」「どれだけ見えるか」の測り方の直し、材料に無い山の補い(国土地理院の地名検索)、登山地図の展望図との答え合わせ、
  展望図の試作(見た目の案 A・B・C)と案内文の下書き。結果は `docs/panorama-stage1.5-report.md`。
- 段階1.5 の続き: 案B を土台に、縦の強調を 1.5・2・3 倍にした版と見比べのページ、名前と頂の対応の確かめ。結果は `docs/panorama-stage1.5-draft-b-note.md`。
- 段階2: 山名辞書の最初の版(日本百名山・76 座の印、呼び名、似た名前の組)、雷岩の図と案内文の本番の形
  (百名山と 76 座は見えていれば必ず名前を出す。縦 1.5 倍が標準)、同じ仕組みを 76 座の山頂に広げた全周の図と一覧。
  結果は `docs/panorama-stage2-report.md`。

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

### 段階2 のファイル
| ファイル | 中身 |
|---|---|
| `dictionary/hyakumeizan.json` | 日本百名山 100 座。材料(1003 山)の山を、山名・標高・都道府県で指す(座標は入れない)。代表の峰・不確かの印・対応の根拠 |
| `dictionary/mountains76.json` | 76 座の id と、1003 山との対応(段階1 の対応。m050 だけ名前で照合し直した)・図に使う名前 |
| `dictionary/similar_names.json` | 同じ名前・ほとんど同じ名前の山の組(百名山か 76 座を含む組だけ)と、見分けの手がかり(標高・都道府県) |
| `stage2_dictionary_build.py` | 上の 3 つを作り、材料と照らす(百名山の一覧の表はこのファイルにある)。通信しない |
| `peak_dictionary.py` | 辞書を読み、材料の山に格(大=百名山・中=76 座)と呼び名を当てる。同じ呼び名の重なりを直す |
| `stage2_common.py` | 段階2 の標高タイル(ズームごとに上限 1500 枚・1 枚ごとに 1 秒以上あける・台帳 `cache/panorama/stage2_tile_ledger.json`)、まとめて引く標高、地名検索の上限 |
| `stage2_fetch_tiles.py` | 標高タイルを前もって取る(雷岩 → 5 座 → 残りの山。z11 は 200km・z14 は 3km 以内) |
| `stage2_view.py` | 「見えるか」を numpy でまとめて計算する(3 条件・距離の 5%・鞍部(深さ 200m)・場所として扱う) |
| `stage2_place.py` | 1 つの展望地の表・小の山の選び方(案1・案2)・名前を出す山の点の高さと稜線・足もとの地形 |
| `stage2_draw.py` | 遠近を重ねた図(層を 8 つに細かく、大・中は削らない置き方、埋もれる山の稜線) |
| `stage2_raiiwa.py` | 第2部: 雷岩の図(1.5 倍・2 倍・全周・小の案2・稜線の確かめ用)と案内文・突き合わせ |
| `stage2_summits.py` | 第3部: 76 座の山頂の全周の図・見える山の表・一覧(`--viewer gsi1003` は 1003 山の点を視点にした比べ) |
| `stage2_symmetry.py` | 第3部: 計算どうしのつじつま(見える・見えないの対称性、雷岩と大菩薩嶺、富士山) |
| `stage2_raster.py` | 書き出した SVG を Pillow で PNG に描き直す(目で確かめるため。ブラウザの描画とは違う) |
| `../../tests/test_panorama_dictionary.py`・`test_panorama_stage2.py` | 辞書(材料が無い環境では照合のテストを skip)と、区分・名前の置き方・小の選び方などのテスト |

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

段階2(通信は `stage2_fetch_tiles.py` だけ。ほかは手元のタイルで計算する):
```
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_dictionary_build.py
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_fetch_tiles.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_raiiwa.py --data-dir C:/temp/daibosatsu
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_summits.py
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_symmetry.py
./venv/Scripts/python.exe -X utf8 -m unittest tests.test_panorama_dictionary tests.test_panorama_stage2
```
- 出力は `out/panorama/daibosatsu/stage2/`(雷岩)と `out/panorama/summits/`(76 座。`index.html` が一覧)。
- 台帳 `cache/panorama/stage2_tile_ledger.json` が無ければ、段階2 を始める前の枚数を書いて置く(`stage2_common.TileLedger` の案内のとおり)。
- 所要(タイルが手元にあれば): 雷岩 約1分、76 座 約1時間(名前の多い山は 1 座数分)、つじつまの確かめ 数分。

段階2.1(OSM の展望地を数える。通信は Overpass に 1 回だけ。結果は `docs/panorama-osm-viewpoints-report.md`)と
段階2.5(視点の直し・展望地の図・足もとの描き方・呼び名。結果は `docs/panorama-stage2.5-report.md`):
```
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage21_osm_viewpoints.py [--offline]
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_summits.py --plan-tiles [--fetch]
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_summits.py [--ids m003,m008] [--skip-done]
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage25_checks.py
./venv/Scripts/python.exe -X utf8 -m unittest tests.test_panorama_osm_viewpoints tests.test_panorama_viewpoints tests.test_panorama_stage25
```
| ファイル | 中身 |
|---|---|
| `stage21_osm_viewpoints.py` | 76 座の中心(1003 山の点、無ければ MOUNTAINS)から 150・300・500・1000m 以内の OSM 展望地を数える。応答は `cache/panorama/osm/`(commit しない) |
| `viewpoints.py` | 段階2.5 第1部: 山ごとの視点(山頂の点、300m 以内・−50m 以上・名前優先・近い順の OSM 展望地。30m 以内は山頂と同じ扱い) |
| `stage25_draw.py` | 第2部: 3km 以内の双線形補間、足もと/その先に分けた輪郭、足もとの壁の幅、図の上端と「上は省略」 |
| `stage25_names.py` | 第3部: 図に出す呼び名(76 座は MOUNTAINS の name、76 座でない百名山は 1003 山の山名。例外と段階2 のままにする条件) |
| `stage25_summits.py` | 第4部: 図の作り直し(`out/panorama/summits_v2/`)。標高タイルは台帳 `cache/panorama/stage25_tile_ledger.json`(z14 1500・z11 300 枚まで) |
| `stage25_checks.py` | 確かめ(段階2 の比べ用との一致、足もとの壁、対称性、富士山、大菩薩嶺、呼び名の表 `out/panorama/dictionary_names.md`) |
| `audit_mountain_coordinates.py` | 76 座の座標の点検(1003 山の同じ名前の点・いちばん近い点・座標の地点の標高・OSM の natural=peak、Open-Meteo の格子が変わるか)。`--offline` で通信なし。出力 `out/panorama/audit/`、結果は `docs/mountains-coordinate-audit-report.md`。MOUNTAINS は変えない |

段階3(描き方と名前の手直し・天気の重ね合わせ。結果は `docs/panorama-stage3-report.md`):
```
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage2_dictionary_build.py          # main の座標で山名辞書を作り直す
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_summits.py --plan-tiles [--fetch]
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_summits.py [--ids m003,m008] [--skip-done] [--no-compare]
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_weather_run.py --estimate [--tomorrow]
./venv/Scripts/python.exe -X utf8 experiments/panorama/stage3_weather_run.py [--verify-file <検証の JSON>] [--tomorrow]
./venv/Scripts/python.exe -X utf8 -m unittest tests.test_panorama_stage3 tests.test_panorama_stage3_weather
```
| ファイル | 中身 |
|---|---|
| `stage3_draw.py` | 3km より先も z11 の補間で描く(`DrawElev3`)、埋もれた山の稜線を輪郭と同じ標本で取る(`ridge_line_v3`)、3〜10km だけの輪郭と跳びの数え方 |
| `stage3_names.py` | 図に出す名前の表(m055 → 御嶽山)、括弧は同じ図に同じ名前が 2 つ以上のときだけ |
| `stage3_summits.py` | 図の作り直し(`out/panorama/summits_v3/`)と段階2.5 の描き方との前後の比べ。標高タイルは台帳 `cache/panorama/stage3_tile_ledger.json`(z14 300・z11 100 枚まで) |
| `stage3_weather.py` | 天気の判定(3 通りの線)・空の背景・雲海・モデルの合わせ方・facts.md と表の照合。通信は本体の `get_with_retry`、保存は `cache/panorama/weather/`(本体の `cache/` には書かない) |
| `stage3_weather_run.py` | 検証日(雷岩、`--verify-file` の JSON から日付と時刻を読む)と明日の 6 つの視点の図・表・facts.md(`out/panorama/weather/`) |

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

段階2 で決めたこと(利用者の決定。指示書 `docs/panorama-stage2-instructions.md` 0 章):
- 見える = 3 条件(段階1.5 の T3 のそろえた条件)のどれでも 0.05° 以上、かつ「距離の 5%」と「鞍部(遊び 20m・深さ 200m)」で
  見える/隠れるが割れない。隠れる = 3 条件のどれでも 0 以下(割れない)。ほかはきわどい。標高タイルが欠けた線は「判定できない」。
- 展望地は「場所」: 代表点 + 半径 25m の円の上の 8 点。どれか 1 点で見えれば見える。
- 格: 大=日本百名山、中=76 座(百名山を除く)、小=名前の無い区間を埋める山(案1。案2 は比べ用)。辞書に手で書かない。
- まとめて計算するときの位置は、視点と山頂を結ぶ大円の上の割合で出す(段階1.5 は Vincenty)。雷岩の 425 座で、区分は段階1.5 と同じ。

## 分かっている限界
- 木は計算に入らない(地面の標高だけ)。
- 足もとがさえぎる方位は、立つ位置が 15m ずれるだけで変わる(雷岩の東 15m では西〜西南西がさえぎられる)。z14 でも岩の形は分からない。
- 距離で外す測り方は、山頂の手前にある隣の高い山の地形まで外すことがある(駒津峰)。
- z11(約 76m)の標高では、山の自分の尾根のこぶが「最初の鞍部」に見えることがある(甲斐駒ヶ岳・乗鞍岳)。火口のある山(富士山)では、深さの条件が無いと火口で止まる。
- 見えている高さが ±0.1° ほどの山は、刻みや足もとの扱いで結論が変わる(段階1.5 の報告書 2.4・2.6)。
- 地名検索の名前の点は山頂ではない。500m 以内の最高マスを山頂とするやり方は、近くて平たい山でずれることがある。
- 試作の図は、ブラウザで開いて見ていない(SVG の数字で確かめただけ)。
- 案B は層を距離で分けるので、同じ層の奥にもっと高い地形がある山は、頂が同じ色の面に埋もれて形が描かれない(身延山など 4 座。倍率によらない)。
  段階2 で層を 8 つに細かくし、埋もれる山にはその山の稜線を描いた。
- 76 座の山頂の図は、視点を MOUNTAINS の座標にしている。座標が山頂から離れている山(赤岳は 1003 山の山頂から約 300m・視点の標高が約 270m 低い)では、
  見える山が大きく減る(段階2 の報告書)。
- 木は計算に入らない。大菩薩嶺の山頂のように樹林で展望の無い山頂でも、計算では見えると出る。
