"""展望図の実証 段階3.5 第B部: 記号的な、もこもこした雲の絵(docs/panorama-stage3.5-instructions.md 4 章)。

利用者の決定(2026-11-18): 雲は半透明でもこもこした記号。大きさと透け具合は雲量に比例。位置は予報の高さ。
重なった所は白が濃くなる。山頂の印は雲の上に重ねて必ず見せる。

決まり(式の係数はどれも「仮」。採用は利用者):
- 1 つの雲 = 横に並べて重ねた白い丸 + 下に敷いた角の丸い帯。丸と帯には透け具合を付けず、雲 1 つをまとめた
  <g opacity="…"> に透け具合を付ける(1 つの雲の中は同じ濃さ、別の雲と重なった所だけ白が濃くなる)。
- ぼかし・グラデーション・影は使わない。
- 形は、山の id と高さから決まる乱数の種で作る(同じ入力なら同じ絵)。
- 不透明度 = OPACITY_MIN + OPACITY_SPAN × c/100(仮: 0.15 + 0.80 × c/100)。
- 幅 = 最小 + (最大 − 最小) × c/100。最大・最小は距離で決める(遠い山の雲は小さく):
  最大 = 予報の格子 1 つ分(CELL_KM、約 5km)を、その距離から見た角度。ただし MAX_DEG_CAP〜MAX_DEG_FLOOR の間に収める。
  最小 = 最大 × MIN_RATIO。ただし MIN_DEG_FLOOR(見分けられる最小の大きさ)より小さくしない。角度 × 図の 1° の画素数。
- 描き始めの雲量 START_PCT(仮 10%)。これ未満は描かない。見比べ用に 5%・10%・20%(START_CHOICES)。
"""
from __future__ import annotations

import hashlib
import math
import random

START_PCT = 10.0
START_CHOICES = (5.0, 10.0, 20.0)
OPACITY_MIN = 0.15
OPACITY_SPAN = 0.80
CELL_KM = 5.0            # 気象庁 MSM の格子の間隔(約 5km)。雲 1 つの「実の大きさ」の目安(仮)
MAX_DEG_CAP = 4.0        # 近い山でも、雲 1 つの幅はこれ以上にしない(仮)
MAX_DEG_FLOOR = 1.2      # 遠い山でも、雲量 100% の雲の幅はこれより小さくしない(仮)
MIN_RATIO = 0.35         # 雲量が描き始めの値ちょうどのときの幅 = 最大 × これ(仮)
MIN_DEG_FLOOR = 0.6      # 見分けられる最小の幅(仮。24 画素/° の図で 14 画素あまり)
HEIGHT_RATIO = 0.42      # 雲の高さ = 幅 × これ(画素。縦の強調はかけない)
CLOUD_FILL = "#ffffff"
CLOUD_STROKE = "#9aa7b4"  # 白い空の上でも形が分かるよう、細い縁(グループの不透明度がかかる)


def opacity(c_pct: float) -> float:
    c = max(0.0, min(100.0, float(c_pct)))
    return OPACITY_MIN + OPACITY_SPAN * c / 100.0


def size_bounds_deg(dist_km: float) -> tuple:
    """距離 → (最小の幅, 最大の幅)(度)。"""
    d = max(0.5, float(dist_km))
    mx = math.degrees(math.atan(CELL_KM / d))
    mx = max(MAX_DEG_FLOOR, min(MAX_DEG_CAP, mx))
    mn = max(MIN_DEG_FLOOR, mx * MIN_RATIO)
    return mn, max(mn, mx)


def width_deg(c_pct: float, dist_km: float) -> float:
    mn, mx = size_bounds_deg(dist_km)
    c = max(0.0, min(100.0, float(c_pct)))
    return mn + (mx - mn) * c / 100.0


def should_draw(c_pct, start_pct: float = START_PCT) -> bool:
    return c_pct is not None and float(c_pct) >= start_pct


def seed_of(*parts) -> int:
    s = "|".join(str(p) for p in parts)
    return int(hashlib.sha256(s.encode("utf-8")).hexdigest()[:12], 16)


def cloud_shape(seed: int, width_px: float) -> dict:
    """雲 1 つの形(中心 0,0 の相対座標)。丸 4〜6 個を横に並べ、真ん中ほど大きく・高く。下に角の丸い帯。"""
    rnd = random.Random(seed)
    w = float(width_px)
    h = w * HEIGHT_RATIO
    n = rnd.randint(4, 6)
    base_y = h * 0.18           # 帯の上の線(雲の下のほう)
    circles = []
    for i in range(n):
        t = (i + 0.5) / n                       # 0〜1
        bump = math.sin(math.pi * t)            # 真ん中ほど大きい
        r = h * (0.28 + 0.30 * bump) * (0.88 + 0.24 * rnd.random())
        cx = (t - 0.5) * w * 0.78 + (rnd.random() - 0.5) * w * 0.05
        cy = base_y - r * (0.55 + 0.35 * bump)
        circles.append((round(cx, 2), round(cy, 2), round(r, 2)))
    band = {"x": round(-w * 0.46, 2), "y": round(base_y - h * 0.16, 2), "w": round(w * 0.92, 2),
            "h": round(h * 0.34, 2), "rx": round(h * 0.17, 2)}
    return {"circles": circles, "band": band, "width": w, "height": h}


def cloud_svg(x: float, y: float, c_pct: float, width_px: float, seed: int, title: str = "") -> str:
    """雲 1 つの SVG。(x, y) は雲の中心(その高さ)。透け具合は <g> にだけ付ける。"""
    sh = cloud_shape(seed, width_px)
    b = sh["band"]
    op = opacity(c_pct)
    t = f"<title>{title}</title>" if title else ""
    body = "".join(f'<circle cx="{x + cx:.1f}" cy="{y + cy:.1f}" r="{r:.1f}"/>' for cx, cy, r in sh["circles"])
    body += f'<rect x="{x + b["x"]:.1f}" y="{y + b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="{b["rx"]:.1f}"/>'
    return (f'<g class="cloud" opacity="{op:.3f}" fill="{CLOUD_FILL}" stroke="{CLOUD_STROKE}" stroke-width="0.6">'
            f"{t}{body}</g>")


def cloud_items(peak: dict, levels: list, viewer_m: float, angle_fn, occlude_deg: float, start_pct: float = START_PCT,
                px_per_deg: float = 24.0) -> list:
    """1 つの山の雲(気圧面ごと)。levels: [(高さ m, 雲量 %, 気圧面 hPa)]。angle_fn(高さ, 距離 m) → 見上げ角。
    occlude_deg: その山より手前の地形の、その方位の見上げ角(これより下の雲は手前の山に隠れるので描かない)。
    返り値: [{"hpa", "alt_m", "c", "angle", "width_px", "seed", "hidden"}](描くかどうかの理由付き)。"""
    out = []
    for alt, c, hpa in levels:
        if not should_draw(c, start_pct):
            continue
        ang = angle_fn(alt, peak["dist_km"] * 1000.0)
        wd = width_deg(c, peak["dist_km"])
        out.append({"hpa": hpa, "alt_m": alt, "c": c, "angle": ang, "width_px": wd * px_per_deg,
                    "seed": seed_of(peak.get("row_id", peak.get("label")), hpa),
                    "hidden": occlude_deg is not None and ang < occlude_deg})
    return out
