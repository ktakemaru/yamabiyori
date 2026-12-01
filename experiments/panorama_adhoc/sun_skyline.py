"""実験: 太陽が空の輪郭(地形の稜線)を越える時刻と場所(2026-12-02、夜間の作業 第 1 部)。

- 太陽の位置は sun_times._sun(赤緯と均時差。NOAA の太陽計算と同じ近似式。標準ライブラリだけ)から、時角を通して求める。
- 平らな地平線の時刻: 太陽の中心の(屈折を入れない)高度が -0.833° を越える時刻。sun_times.sun_times と同じ決まり(答え合わせ用)。
- 稜線を越える時刻: 「太陽の上端の見かけの高さ」が、その方位の空の輪郭の高さ以上になったとき、日が当たり始める(朝)。
  夕はその逆で、上端が輪郭の下に入ったとき(最後に見えていた分)。
    上端の見かけの高さ = 中心の高度 + 大気の屈折(Saemundsson の式、高度によって変わる。6° で約 0.14°) + 太陽の半径 0.267°
  空の輪郭は図と同じ値(terrain.split_skyline のいちばん外の層。地球の丸みと地上の屈折を入れた見上げる角度)を、
  0.1° きざみの方位の間で線形補間して使う。
- 時刻は 1 分きざみ。1 日の中で輪郭を何度もまたぐ(山の切れ目で一度出てまた隠れる)ときは、すべて crossings に残し、
  朝は最初に出た時刻、夕は最後に入った時刻を答えにする。
- 木・建物・雲は入っていない。予報の計算・スコアには使わない(実験の表示だけ)。
"""
from __future__ import annotations

import math
import os
import sys
from datetime import date, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import sun_times  # noqa: E402

SUN_SEMI_DEG = 0.267      # 太陽の見かけの半径(度。年間 0.262〜0.271 の中ほど)
FLAT_DEG = sun_times.HORIZON_DEG
JST_MIN = sun_times.JST_OFFSET_MIN


def sun_altaz(lat: float, lon: float, day: date, minute_jst: float):
    """その日の日本時間 minute_jst 分(0〜1440)の太陽の (高度[度、屈折なし], 方位[度、北から時計回り])。"""
    utc = minute_jst - JST_MIN
    d = day
    while utc < 0:
        d, utc = d - timedelta(days=1), utc + 1440
    decl, eqt = sun_times._sun(d, utc)
    tst = utc + eqt + 4.0 * lon                    # 真太陽時(分)
    h = math.radians(tst / 4.0 - 180.0)            # 時角
    phi = math.radians(lat)
    sin_alt = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(h)
    alt = math.asin(max(-1.0, min(1.0, sin_alt)))
    az = math.atan2(math.sin(h), math.cos(h) * math.sin(phi) - math.tan(decl) * math.cos(phi))
    return math.degrees(alt), (math.degrees(az) + 180.0) % 360.0


def refraction_deg(alt_deg: float) -> float:
    """真の高度 → 見かけとの差(度)。Saemundsson の式(標準の気温・気圧)。-1° より下は -1° の値で止める。"""
    h = max(alt_deg, -1.0)
    return (1.02 / math.tan(math.radians(h + 10.3 / (h + 5.11)))) / 60.0


def upper_limb_apparent(alt_deg: float) -> float:
    return alt_deg + refraction_deg(alt_deg) + SUN_SEMI_DEG


def skyline_at(sky_az, sky_top, az: float) -> float:
    """空の輪郭の高さ(度)を、方位 az で線形補間する。sky_az は 0〜360 の昇順(360 を含んでよい)。"""
    a = np.asarray(sky_az, dtype=float)
    t = np.asarray(sky_top, dtype=float)
    return float(np.interp(az % 360.0, a, t, period=360.0))


def _hhmm(m: int) -> str:
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def day_track(lat, lon, day_str, sky_az=None, sky_top=None):
    """1 分ごとの (分, 高度, 方位, 上端の見かけの高さ, 輪郭の高さ or None)。"""
    day = date.fromisoformat(day_str)
    out = []
    for m in range(0, 1441):
        alt, az = sun_altaz(lat, lon, day, m)
        sk = None if sky_az is None else skyline_at(sky_az, sky_top, az)
        out.append((m, alt, az, upper_limb_apparent(alt), sk))
    return out


def flat_times(lat, lon, day_str):
    """平らな地平線での日の出・日没(sun_times と同じ -0.833° の決まり。1 分きざみ)。"""
    tr = day_track(lat, lon, day_str)
    up = [alt >= FLAT_DEG for _, alt, _, _, _ in tr]
    rise = next((tr[i][0] for i in range(1, len(tr)) if up[i] and not up[i - 1]), None)
    sets = next((tr[i][0] for i in range(len(tr) - 1, 0, -1) if up[i - 1] and not up[i]), None)
    return {"rise": None if rise is None else _hhmm(rise), "set": None if sets is None else _hhmm(sets - 1),
            "rise_min": rise, "set_min": None if sets is None else sets - 1}


def skyline_events(lat, lon, day_str, sky_az, sky_top, ref_az=None):
    """朝に太陽が輪郭の上に出る時刻・夕に輪郭の下に入る時刻と、そのときの方位・輪郭の高さ。
    ref_az を渡すと、その方位(例: 富士山の山頂)から太陽の出る・入る方位まで何度離れているか(右 = 時計回りが +)。"""
    tr = day_track(lat, lon, day_str, sky_az, sky_top)
    vis = [lim >= sk for _, _, _, lim, sk in tr]
    crossings = []
    for i in range(1, len(tr)):
        if vis[i] != vis[i - 1]:
            m, alt, az, lim, sk = tr[i] if vis[i] else tr[i - 1]   # 見えている側の分
            crossings.append({"kind": "出る" if vis[i] else "入る", "time": _hhmm(m), "min": m, "az": round(az, 1),
                              "skyline_deg": round(sk, 2), "sun_center_alt_deg": round(alt, 2),
                              "upper_limb_apparent_deg": round(lim, 2)})
    rise = next((c for c in crossings if c["kind"] == "出る"), None)
    sett = next((c for c in reversed(crossings) if c["kind"] == "入る"), None)
    flat = flat_times(lat, lon, day_str)
    ref_rise, ref_set = sun_times.sun_times(lat, lon, day_str)
    res = {"date": day_str, "rise": rise, "set": sett, "crossings": crossings, "flat": flat,
           "flat_sun_times": {"rise": ref_rise, "set": ref_set},
           "sunlit_minutes": int(sum(vis))}
    if rise and flat["rise_min"] is not None:
        res["rise_delay_min"] = rise["min"] - flat["rise_min"]          # + は平らな地平線より遅い
    if sett and flat["set_min"] is not None:
        res["set_early_min"] = flat["set_min"] - sett["min"]            # + は平らな地平線より早い
    if ref_az is not None:
        def off(c):
            return None if c is None else round(((c["az"] - ref_az) + 180.0) % 360.0 - 180.0, 1)
        res["ref_az"] = ref_az
        res["rise_offset_from_ref_deg"] = off(rise)
        res["set_offset_from_ref_deg"] = off(sett)
    return res


def event_line(name: str, ev: dict) -> str:
    """図の枠の中の 1 行。"""
    def part(c, word):
        if c is None:
            return f"{word}: 輪郭を越えない"
        return f"{word} {c['time']}(方位 {c['az']:.0f}°・輪郭 {c['skyline_deg']:.1f}°)"
    fl = ev["flat"]
    return (f"{ev['date']} 太陽: " + part(ev["rise"], "稜線から出る") + "・" + part(ev["set"], "稜線に入る")
            + f"(平らな地平線なら {fl['rise']}・{fl['set']}。地形だけの計算・1 分きざみ)")


def svg_marks(svg: str, ch: dict, events: list, px_per_deg: float, v_exag: float) -> str:
    """地形だけの図の svg に、太陽が出る・入る場所の小さな印と時刻を足す(図の座標は draw.render_v2 と同じ)。"""
    top_sky = 24 * ch["rows"] + 14 + 8
    amin, amax = ch["angle_range"]
    bottom = ch["height"] - 44

    def X(a):
        return 20 + a * px_per_deg

    def Y(a):
        return min(max(top_sky + (amax - a) * px_per_deg * v_exag, top_sky + 6), bottom - 6)
    parts = ['<g class="sunmk">']
    for k, ev in enumerate(events):
        for c, col in ((ev["rise"], "#e8a000"), (ev["set"], "#d0542a")):
            if c is None:
                continue
            x, y = X(c["az"]), Y(c["skyline_deg"])
            dy = -14 - 13 * k
            label = f"{ev['date'][5:].replace('-', '/')} {'日の出' if c['kind'] == '出る' else '日の入り'} {c['time']}"
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{col}" stroke="#fff" stroke-width="1"/>'
                         f'<text x="{x + 6:.1f}" y="{y + dy:.1f}" font-size="11" fill="{col}" '
                         f'style="paint-order:stroke;stroke:#fff;stroke-width:3px">{label}</text>')
    parts.append("</g>")
    return svg.replace("</svg>", "".join(parts) + "</svg>", 1)
