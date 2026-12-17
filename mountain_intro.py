"""山の簡単な説明の材料(2026-12-17。利用者の決定)。診断モード(山を名指しした答え)だけで使う。文は作らない。数字と方位だけを、今あるデータから取り出す。

使うもの: MOUNTAINS の標高・地域・行き方、terrain_profiles.json(国土地理院の標高タイルから計算した 16 方位の地形)、fuji_view.json。
点数・順位・危険信号には使わない。通信しない。新しいしきい値は作らない:
- 「大きく落ち込む方位」は、風上(谷側)の判定と同じ境(16 方位の平均の REL_DROP_WINDWARD 倍以上。2〜15km 先の平均標高との差)。
- 「風を遮るもの」は、山頂より高く見える地形があるか(仰角が 0 度より上)。「風を受けやすい方位」は、10km 以内にそれが無い方位。
データに無いこと(岩場・鎖場・難しさ・樹林・小屋)は入れない。「吹きさらし」の印(exposure)は、全部の山で同じになり山の特徴を言えないので入れない。
"""
import fuji_view
import mountain_terrain as mt
from report_data import access_label

SCHEMA = "yamabiyori-mountain-intro/1"
NOT_IN_DATA = ["岩場・鎖場", "難しさ", "樹林", "その日の風"]


def _names(azs):
    return [mt.compass16(a) for a in azs]


def ridge(profile):
    """稜線の向き(両端の方位)と、稜線に横から当たる風の方位。"""
    ax = profile.get("ridge_axis_deg")
    if ax is None:
        return None
    return {"axis_deg": ax, "along": _names([ax, ax + 180.0]), "across": _names([ax + 90.0, ax + 270.0])}


def drops(profile):
    """(大きく落ち込む方位の一覧(深い順), 16 方位の平均)。"""
    clean = [v for v in profile["drop_m"] if v is not None]
    mean = sum(clean) / len(clean) if clean else None
    if not mean or mean <= 0:
        return [], mean
    big = [(a, v) for a, v in zip(profile["azimuths_deg"], profile["drop_m"]) if v is not None and v / mean >= mt.REL_DROP_WINDWARD]
    big.sort(key=lambda t: -t[1])
    return [{"az_name": mt.compass16(a), "az_deg": a, "drop_m": round(v), "ratio": round(v / mean, 2)} for a, v in big], mean


def _higher(profile, key):
    return [{"az_name": mt.compass16(a), "az_deg": a, "angle_deg": h}
            for a, h in zip(profile["azimuths_deg"], profile[key]) if h is not None and h > 0]


def facts(mtn, profile=None, fuji=None):
    """1 座の材料。地形のデータが無い山(登録外の地点など)は None。"""
    profile = profile or mt.terrain_for(mtn["name"])
    if not profile:
        return None
    big, mean = drops(profile)
    far = _higher(profile, "horizon_deg")
    blocked = {h["az_deg"] for h in far}
    return {
        "schema": SCHEMA, "id": mtn.get("id"), "name": mtn["name"], "elevation_m": mtn["elevation_m"], "region": mtn["region"],
        "access": access_label(mtn["access"]),
        "ridge": ridge(profile),
        "big_drops": big, "mean_drop_m": None if mean is None else round(mean),
        "wind_open": _names([a for a, h in zip(profile["azimuths_deg"], profile["horizon_deg"]) if h is not None and a not in blocked]),
        "shelter": {"within_3km": _higher(profile, "horizon_near_deg"), "within_10km": far},
        "fuji": fuji if fuji is not None else fuji_view.facts(mtn.get("id")),
        "not_in_data": list(NOT_IN_DATA),
    }
