# 登山レーダー・雲の格子: PC での作業の報告(2026-12-09)

指示書: `docs/map-20261208-instructions.md`(もとの指示書)と、その続き `C:/temp/biyori-map-part2-instructions-20261208.md`。
**クラウドの作業場で作った分(第 1〜3 部・呼び名・展望図の呼び名)の報告は `C:/temp/map-20261208/cloud/cloud-result.md`**。ここには、この PC で足した分だけを書く。全体の報告は `C:/temp/map-20261208/result.md`。

## 1. 取り込み

- 束 `yamabiyori-map.bundle` は `git bundle verify` で OK。`feature/report-map` の先頭 `6e4b6ea`、`feature/cloud-grid` の先頭 `5069396`(表のとおり)。取り込んだ commit は書き換えていない。
- この PC(Windows 11・Python 3.15.0rc1)のテスト: main `Ran 282 tests` `OK (skipped=1)`、`feature/report-map` `Ran 316 tests` `OK (skipped=1)`、`feature/cloud-grid` `Ran 335 tests` `OK (skipped=1)`。クラウド(Linux・Python 3.13)と同じ件数で、落ちたテストは無かった。

## 2. 実通信(各 1 回。429 なし)

| 実行 | 雲の格子の行 | 実行時間の内訳 |
|---|---|---|
| `--limit 3 --cloud-grid --json-out out/explore-limit3.json` | 224 マスのうち 224 マスを取得(状態 ok) / 通信 224 回 / 65.9 秒 | 全体 69.9 秒 / 通信 67.8 秒 / 間隔の調整 0.0 秒 / それ以外 2.0 秒 |
| 全 76 座 `--cloud-grid --out out/explore.txt --json-out out/explore.json` | 272 マスのうち 272 マスを取得(状態 ok) / 通信 62 回 / 52.3 秒 | 全体 253.3 秒 / 通信 85.3 秒 / 間隔の調整 155.9 秒 / それ以外 12.1 秒 |

- 全 76 座の格子 272 マスのうち 210 マスは、直前の `--limit 3` の保存(3 時間)が使われた(だから新しい通信は 62 回)。**格子の保存が無いときの全 76 座の時間は未実測。**
- `cloud_cover_low` は ECMWF IFS 0.25 度の予報の API で 15 日分返った(全部の日・全部のマスに値)。`fetched_at` は格子のいちばん古い取得の時刻、`oldest_fetched_at` は山の予報だけの時刻で入った。
- 探索の出力に `取得失敗` の行は無し。終了コード 0。

## 3. 行ける山のマスの雲の段階(`cloud_grid.py --check out/explore.json`。そのまま写す)

```
雲の格子(下層の雲・0.25 度): 272 マスのうち 272 マスを取得(状態 ok)
日付        行ける山  少ない  半分ほど  多い  値なし
2026-12-09         0       0         0     0       0
2026-12-10         5       0         0     5       0
2026-12-11         5       0         2     3       0
2026-12-12         7       1         2     4       0
2026-12-13        14       4         9     1       0
2026-12-14         0       0         0     0       0
2026-12-15         5       4         1     0       0
2026-12-16        33      33         0     0       0
2026-12-17         0       0         0     0       0
2026-12-18        30      25         5     0       0
2026-12-19        12       5         3     4       0
2026-12-20         0       0         0     0       0
2026-12-21        14       9         5     0       0
2026-12-22        20      12         7     1       0
2026-12-23        20       8         8     4       0
```

**行ける山が「多い」(下層の雲 60 % 以上)のマスに並ぶ日**: 12/10(5 座のうち 5 座)、12/11(5 座のうち 3 座)、12/12(7 座のうち 4 座)、12/19(12 座のうち 4 座)、12/23(20 座のうち 4 座)、12/13・12/22(各 1 座)。直していない(利用者が見て決める)。

## 4. この PC で足した commit

- `32786fe`(`feature/cloud-grid`): 実測を時間の目安に足した。`AGENTS.md` の表に 2 行、`time_estimates.py` に定数 2 つ(`EXPLORE_ALL_CLOUD_GRID_SEC = 253.3`・`EXPLORE_LIMIT3_CLOUD_GRID_SEC = 69.9`)、表と定数の照合のテスト 1 つ(`tests/test_wait_notice.py`)、`report_style.md` に 1 行、`CHANGELOG.md` の「未実測」を実測の値に。テスト `Ran 336 tests` `OK (skipped=1)`。
- この報告書の commit。

## 5. 見本

- `C:/temp/map-20261208/yama-explore-map.html`: 全 76 座の数値データから `scripts/render_report.py --map` で作ったレポート(雲つき。0.8 秒・通信なし)。
- **幅 380・900 ピクセルで目で見ることはしていない**(この PC の Chrome の拡張がつながっていなかった)。

## 6. 読んで気づいたこと(直していない)

- 続きの指示書の第 A 部 1 は「`feature/report-map` の先頭が `0ca1c45`」と書くが、同じ指示書の表・クラウドの報告とも `6e4b6ea`(`0ca1c45` の次の展望図の呼び名の commit)。表のほうが正しいと見て進めた。
- `cloud_grid.go_mountain_levels` は、`score` が `None` の山があると比べるところで落ちる書き方(今回のデータでは起きなかった)。
- 雲のマスの値は、マスの中心の緯度・経度で Open-Meteo に問い合わせた値(Open-Meteo が近い格子点を選ぶ)。中心がちょうど ECMWF の格子点の間にあるので、どの格子点の値かは Open-Meteo 次第(粗い目安としては問題ない)。ホシビヨリは、マスの四隅の格子点を平均する形にした(`hoshibiyori` の `docs/report-map.md`)。描き方は同じで、値の作り方が少し違う。
- `--cloud-grid` の時間は「雲の格子 N マスの予報を取ります」の 1 行に目安を出していない(今回の実測は保存が一部あるときの 1 回だけなので、そのまま)。
