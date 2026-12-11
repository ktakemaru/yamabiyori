# 富士山が見える山(探索モードの `--fuji-view`)

2026-12-11 に足した(ブランチ `feature/fuji-view`。ヤマビヨリ 2.0 の「体験の切り口」の最初の一歩。利用者のアイデア 2026-11-30)。

## 何をするか

- `mountain_weather_mvp.py --fuji-view`: **地形の上で、山頂から富士山の頂が見える山だけ**で探索する(実験の「見える」59 座。「きわどい」4 座・「見えない」12 座は入れない)。
- `MOUNTAINS` は変えない(並びもそのまま)。`select_pool()` で地域の次に絞り、`--limit` はそのあと。`【対象地域:` の行に条件と座数を出し、その次に注意の 1 行を出す。
- `--json-out` の山の項目(`mountains[]`)には、**`--fuji-view` を付けないときも** `fuji_view`(結果・距離・方位・確かさ・視点。展望地からも計算した 2 座は `viewpoint`)を足す。実験に無い山(富士山そのもの)は項目なし。ビヨリコンシェルなどが、ほかの質問の答えでも使えるようにするため(利用者の決定 2026-12-11)。最上位の `fuji_view`(条件・注意・出典)は、`--fuji-view` のときだけ。
- 点数・順位・危険信号・登山レーダーの見た目は変えない。引数を付けないときの画面のテキストとレポートは変わらない(2026-12-11 に予報の保存の写しで、画面のテキスト(実行時間の秒を除く)と `render_report.py` の出力の sha256 が同じこと、`--json-out` は山の項目の `fuji_view` を除けば同じことを確かめた)。
- 見ていないもの: 樹林・建物、その日の雲と視程。**その日に富士山の方向が晴れるかは、まだ判定していない。** 答えには「地形の上では見える位置です。樹林で見えない山頂もあり、その日に見えるかは雲と視程によります」の意味の文を添える。

## 事実のファイル `fuji_view.json`

- 元は 12/1 の実験の結果 `experiments/fuji_visible/results.json`(作り方・確かさは `docs/fuji-visible-experiment.md`)。実験の分け方(見える / きわどい / 見えない)をそのまま写す。新しい境は作らない。写真の位置・日付は入れない。
- 項目: 山の ID → `name`・`result`・`dist_km`(富士山までの距離)・`az_deg`・`az_name`(富士山の方位)・`certainty`(確かさ。今は全部「タイルで計算」)・`viewer`(視点: 国土地理院の山頂の点か MOUNTAINS の座標)・`viewer_ele_m`、展望地からも計算した山は `viewpoint`。
- 富士山そのもの(m012)は入っていない。

## 作り直す手順(通信しない)

1. 実験をやり直したときだけ: `./venv/Scripts/python.exe -X utf8 experiments/fuji_visible/fuji_visible.py`(手元の標高タイルだけを読む。`docs/fuji-visible-experiment.md`)。
2. `./venv/Scripts/python.exe -X utf8 scripts/build_fuji_view.py`(`fuji_view.json` を書く)。
3. `./venv/Scripts/python.exe -X utf8 scripts/build_fuji_view.py --check`(同じなら 0)と、`tests/test_fuji_view.py`(ファイルが実験の結果から作ったものと同じか・数・ID)。
4. 山を足したときは、実験もやり直す(実験に無い山は `--fuji-view` で選ばれない)。
