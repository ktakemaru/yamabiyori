"""展望図の実証 段階3.9 第1部: せまい画面(スマートフォン)での名前の置き直しと、開いたときの方角。純粋な関数だけ。

名前の置き方(指示書 3.1。値はどれも仮):
- 画面上の文字の大きさ: 百名山 13px・76 座 11.5px・そのほか 10.5px。段の高さ 16px。名前の左右の空き 7px。
- 縮尺(画面の幅に入る方位の幅): 「広く」90°・「標準」45°・「拡大」20°。「広く」では、そのほかの山の名前は出さない(点だけ)。
- 名前の幅は、全部の時刻の文字のうち、いちばん長いもので見積もる(時刻のボタンで名前が動かないように)。
- 置き方は全周(0〜360°)で 1 回決め、横に動かしても変わらない。画面の幅は「幅の区切り」(WIDTH_BUCKETS)ごとに
  前もって計算し、ページは実際の幅以下でいちばん大きい区切りの置き方を使う(せまい幅で重ならない置き方は、
  広い幅では文字が相対的に小さくなるので、やはり重ならない)。
- 百名山・76 座は、必ず名前を出す: (1) 4 段の中で、名前どうしも引き出し線も重ならない所 → (2) 段を EXTRA_ROWS まで増やして
  重ならない所 → (3) EXTRA_ROWS 段の中で、名前どうしは重ならず、引き出し線と名前の重なりがいちばん少ない所 → (4) MAX_ROWS 段まで同じ → (5) 名前どうしの重なりがいちばん短い所(図の縦が名前の段で埋まらないように)。そのほかの山は (1) だけで、
  置けなければ名前を出さず点だけ。
"""
from __future__ import annotations

FS_SCREEN = (13.0, 11.5, 10.5)      # 百名山・76 座・そのほか(画面上の px。仮)
ROW_H_SCREEN = 16.0
PAD_SCREEN = 7.0                    # 名前の左右の空き(仮)
LEAD_HALF_SCREEN = 3.0              # 引き出し線のために空けておく幅の半分
SIDE_OFF_SCREEN = 5.0               # 名前を点の左右に振るときの、点からのずれ
BASE_ROWS = 4
EXTRA_ROWS = 6                      # 百名山・76 座が置けないとき、まずここまで段を増やす(仮)
MAX_ROWS = 8                        # 段の上限(横向きの画面は LAND_MAX_ROWS)。これでも置けなければ名前どうしの重なりがいちばん短い所(仮)
ZOOMS = (90, 45, 20)                # 「広く」「標準」「拡大」(画面の幅に入る方位の幅。仮)
ZOOM_LABELS = {90: "広く", 45: "標準", 20: "拡大"}
WIDTH_BUCKETS = (320, 360, 390, 430, 480, 560, 640, 720, 800, 844)
WIDE_MIN_PX = 900                   # これ以上は広い画面(全周を横に送る形。仮)
OPEN_WIDE_ZOOM_MIN_PX = 560         # せまい画面で、これ以上なら「広く」で開く(仮)
LAND_MAX_ROWS = 5                   # 横向きの画面の段の上限(図の高さが約 200〜250px しかないため。仮)
LAND_RIDGE_MAX_PX = 246            # 横向きでは、図の山並みの下の端を上からこの px までに収める(実機の枠で使える高さ 約 200〜250px。仮)
FRAME_GUTTER_PX = 16                # せまい画面の、図の枠の左右の余白の合計
TIER_OF = {"大": 0, "中": 1, "小": 2}
ANCHORS = ("middle", "start", "end")


def text_w(text: str, font_px: float) -> float:
    """CJK 1 文字 = 1.02 × 大きさ、ASCII・数字は 0.6 倍(段階1.5 の見積もりより少し広め)。"""
    return sum(font_px * 1.02 if ord(ch) > 0x2E7F else font_px * 0.6 for ch in text)


def name_box(x_scr: float, w: float, anchor: str):
    if anchor == "middle":
        return x_scr - w / 2.0, x_scr + w / 2.0
    if anchor == "start":
        return x_scr - SIDE_OFF_SCREEN, x_scr - SIDE_OFF_SCREEN + w
    return x_scr + SIDE_OFF_SCREEN - w, x_scr + SIDE_OFF_SCREEN


def _hit(intervals, a, b):
    return any(a < q1 and b > q0 for q0, q1 in intervals)


def layout_names(items, deg: float, width_px: float, px_per_deg: float = 24.0, max_rows: int = None):
    """items: [{"x": 図の x(SVG 単位), "tier": 0/1/2, "texts": [全部の時刻の文字]}](並びは図の順)。
    返り値: {"rows": [段(0 が下)or -1(名前を出さない)], "anc": [置き方], "n_rows": 使った段の数, "k": 縮尺}。"""
    k = (width_px - FRAME_GUTTER_PX) / (deg * px_per_deg)
    mx = MAX_ROWS if max_rows is None else max_rows
    ex = min(EXTRA_ROWS, mx)
    base = min(BASE_ROWS, mx)
    n = len(items)
    rows_out, anc_out = [-1] * n, ["middle"] * n
    names = {}                       # 段 → [(a, b)]
    corridors = {}                   # 段 → [(a, b)](上の段の名前の引き出し線が通る所)
    order = sorted(range(n), key=lambda i: (items[i]["tier"], items[i]["x"]))
    for i in order:
        it = items[i]
        t = it["tier"]
        if deg >= 90 and t == 2:
            continue
        fs = FS_SCREEN[t]
        w = max((text_w(s, fs) for s in it["texts"]), default=fs)
        xs = it["x"] * k

        def overlap_names(r, a, b):
            return _hit(names.get(r, []), a, b)

        def crossings(r, a, b):
            n = sum(1 for q0, q1 in corridors.get(r, []) if a < q1 and b > q0)
            for u in range(r):
                n += sum(1 for q0, q1 in names.get(u, []) if q0 < xs < q1)
            return n

        def search(rows, strict):
            best = None
            for r in rows:
                for anchor in ANCHORS:
                    a, b = name_box(xs, w, anchor)
                    a, b = a - PAD_SCREEN, b + PAD_SCREEN
                    if overlap_names(r, a, b):
                        continue
                    c = crossings(r, a, b)
                    if strict and c == 0:
                        return r, anchor
                    if not strict and (best is None or c < best[0]):
                        best = (c, r, anchor)
            return None if strict or best is None else best[1:]

        got = search(range(base), True)
        if got is None and t < 2:
            got = search(range(base, ex), True)
            if got is None:
                got = search(range(ex), False)
            if got is None:
                got = search(range(ex, mx), False)
            if got is None:
                # 段は MAX_ROWS まで。それでも置けなければ、名前どうしの重なりがいちばん短い所に出す(出さないよりよい)
                best = None
                for r in range(mx):
                    for anchor in ANCHORS:
                        a, b = name_box(xs, w, anchor)
                        ov = sum(max(0.0, min(b, q1) - max(a, q0)) for q0, q1 in names.get(r, []))
                        key = (ov, crossings(r, a, b), r)
                        if best is None or key < best[0]:
                            best = (key, r, anchor)
                got = best[1:]
        if got is None:
            continue
        r, anchor = got
        a, b = name_box(xs, w, anchor)
        names.setdefault(r, []).append((a - PAD_SCREEN / 2.0, b + PAD_SCREEN / 2.0))
        for u in range(r):
            corridors.setdefault(u, []).append((xs - LEAD_HALF_SCREEN, xs + LEAD_HALF_SCREEN))
        rows_out[i], anc_out[i] = r, anchor
    used = [r for r in rows_out if r >= 0]
    return {"rows": rows_out, "anc": anc_out, "n_rows": (max(used) + 1) if used else 0, "k": k}


def layout_reference(items, deg: float, width_px: float, px_per_deg: float = 24.0):
    """参考の見本(phone_reference_build.py の JS)の置き方を、比べるために Python に写したもの。段は 4 まで。
    置けない名前は出さない(百名山でも)。"""
    k = (width_px - FRAME_GUTTER_PX) / (deg * px_per_deg)
    fsz = [13.0, 11.5, 10.5]
    n = len(items)
    rows = [[] for _ in range(4)]
    rows_out, anc_out = [-1] * n, ["middle"] * n
    order = sorted(range(n), key=lambda i: (items[i]["tier"], i))
    pad = 7.0
    for i in order:
        it = items[i]
        if deg >= 90 and it["tier"] == 2:
            continue
        xs = it["x"] * k
        w = max(sum((0.58 if ord(c) < 256 else 1.02) * fsz[it["tier"]] for c in s) for s in it["texts"])
        opts = [("middle", xs - w / 2, xs + w / 2), ("start", xs - 5, xs + w), ("end", xs - w, xs + 5)]
        done = -1
        anc = "middle"
        for p in range(2 if it["tier"] == 0 else 1):
            if done >= 0:
                break
            for r in range(4):
                if done >= 0:
                    break
                for o in opts:
                    a, b = o[1] - pad, o[2] + pad
                    ok = not _hit(rows[r], a, b)
                    if p == 0 and ok:
                        for u in range(r):
                            if any(xs > q0 and xs < q1 for q0, q1 in rows[u]):
                                ok = False
                                break
                    if ok:
                        rows[r].append((a, b))
                        for u2 in range(r):
                            rows[u2].append((xs - 3, xs + 3))
                        done, anc = r, o[0]
                        break
        rows_out[i], anc_out[i] = done, anc
    used = [r for r in rows_out if r >= 0]
    return {"rows": rows_out, "anc": anc_out, "n_rows": (max(used) + 1) if used else 0, "k": k, "font": fsz,
            "ascii": 0.58}


def count_conflicts(items, lay, ascii_ratio=0.6, cjk_ratio=1.02):
    """名前どうしの重なり(同じ段で箱が重なる組)と、名前と引き出し線の重なり(上の段の名前の引き出し線が、
    下の段の名前の箱を横切る組)を数える。箱は文字の幅だけ(空きを含めない)。"""
    k = lay["k"]
    boxes = []
    for i, it in enumerate(items):
        r = lay["rows"][i]
        if r < 0:
            continue
        fs = FS_SCREEN[it["tier"]]
        w = max(sum(fs * (cjk_ratio if ord(c) > 0x2E7F else ascii_ratio) for c in s) for s in it["texts"])
        a, b = name_box(it["x"] * k, w, lay["anc"][i])
        boxes.append((r, a, b, it["x"] * k, i))
    nn = nl = 0
    for p in range(len(boxes)):
        r1, a1, b1, x1, _ = boxes[p]
        for q in range(p + 1, len(boxes)):
            r2, a2, b2, x2, _ = boxes[q]
            if r1 == r2 and a1 < b2 and a2 < b1:
                nn += 1
        for q in range(len(boxes)):
            r2, a2, b2, x2, _ = boxes[q]
            if q != p and r2 > r1 and a1 < x2 < b1:
                nl += 1
    return {"name_name": nn, "name_lead": nl}


def missing_required(items, lay):
    """百名山・76 座で名前を出していない数(0 であること)。"""
    return sum(1 for i, it in enumerate(items) if it["tier"] < 2 and lay["rows"][i] < 0)


# ---------------------------------------------------------------------------
# 3.4 開いたときの方角
# ---------------------------------------------------------------------------
FUJI = "富士山"
FUJI_MARGIN_SHARE = 0.1     # 富士山を画面の端から幅の 10% より内に入れる(名前が切れないように。仮)


def _count_in(hy, k, window_deg):
    n = 0
    for a in hy:
        d = ((a - k) + 180.0) % 360.0 - 180.0
        if abs(d) <= window_deg / 2.0:
            n += 1
    return n


def _middle_of_best_run(ks, step):
    """ks: 方位(昇順)。全周でつながる連続の区間のうち、いちばん長いもの(同じなら方位の小さいほう)の真ん中。"""
    if not ks:
        return None
    runs, cur = [], [ks[0]]
    for a in ks[1:]:
        if abs(a - cur[-1] - step) < 1e-6:
            cur.append(a)
        else:
            runs.append(cur)
            cur = [a]
    runs.append(cur)
    if len(runs) > 1 and abs(runs[0][0] - 0.0) < 1e-6 and abs(runs[-1][-1] + step - 360.0) < 1e-6:
        runs[0] = runs[-1] + runs[0]
        runs.pop()
    best = max(runs, key=lambda r: (len(r), -min(r)))
    return best[len(best) // 2] % 360.0


def fuji_visible(peaks) -> bool:
    return any(p.get("label") == FUJI for p in peaks)


def open_direction39(peaks, window_deg: float, viewer_is_fuji: bool = False, step: float = 1.0):
    """返り値: (方位, その範囲の百名山の数, 富士山が入るか, 決まり)。
    - 富士山が見える(図に名前が出る)視点: 富士山を画面の端から 10% より内に入れたまま、百名山がいちばん多く入る方位。
      同じ数の方位が続くときは、その続きの真ん中(富士山を真ん中に寄せるのではない)。
    - 富士山が見えない視点・富士山そのものが視点: これまでの決まり(段階3.8 の open_direction と同じ)。"""
    hy = [p["az"] % 360.0 for p in peaks if p.get("tier") == "大"]
    fu = [p["az"] % 360.0 for p in peaks if p.get("label") == FUJI]
    if fu and not viewer_is_fuji:
        f = fu[0]
        half = window_deg / 2.0 * (1.0 - 2 * FUJI_MARGIN_SHARE)
        cands = []
        k = 0.0
        while k < 360.0 - 1e-9:
            d = ((f - k) + 180.0) % 360.0 - 180.0
            if abs(d) <= half:
                cands.append((k, _count_in(hy, k, window_deg)))
            k += step
        nmax = max(n for _, n in cands)
        az = _middle_of_best_run([k for k, n in cands if n == nmax], step)
        return az, nmax, True, "富士山を入れる"
    best = None
    k = 0.0
    while k < 360.0 - 1e-9:
        n = 0
        has_f = False
        for p in peaks:
            if p.get("tier") != "大":
                continue
            d = ((p["az"] % 360.0 - k) + 180.0) % 360.0 - 180.0
            if abs(d) <= window_deg / 2.0:
                n += 1
                has_f = has_f or p.get("label") == FUJI
        key = (n, has_f)
        if best is None or key > best[0]:
            best = (key, k)
        k += step
    (n, has_f), az = best
    return az, n, has_f, ("富士山が視点" if viewer_is_fuji else "百名山がいちばん多い")


def dir_name(az):
    names = ("北", "北東", "東", "南東", "南", "南西", "西", "北西")
    return names[int(((az % 360.0) + 22.5) // 45.0) % 8]
