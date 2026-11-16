"""国土地理院の地名検索(地理院地図の検索窓が使う公開の入口)を、回数の上限と保存つきで引く部品。

入口: https://msearch.gsi.go.jp/address-search/AddressSearch?q=<名前>
- 結果は cache/panorama/gsi_search/<名前>.json に保存し、同じ名前を二度引かない(保存があればそれを読む)。
- 1 回ごとに 1 秒以上あける。回数は呼んだ回数(保存から読んだ分は数えない)を数え、上限を超えたら引かない。
- HTTP 429 か、同じ種類の失敗が 5 回続いたら、以降は引かない。
- 結果の写しは commit しない(cache/ は git の管理外)。
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SEARCH_DIR = os.path.join(ROOT, "cache", "panorama", "gsi_search")
SEARCH_URL = "https://msearch.gsi.go.jp/address-search/AddressSearch"
USER_AGENT = "yamabiyori-panorama/0.1 (personal mountain-view experiment; script-based, low-volume, cached)"
DELAY_SEC = 1.2


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]', "_", name)


class GsiSearch:
    """max_calls は、台帳(cache_dir/_ledger.json)に残る全部の実行の合計。1 つの名前は max_per_name 回まで。"""

    def __init__(self, max_calls: int = 80, cache_dir: str = SEARCH_DIR, session=None, max_per_name: int = 1):
        self.max_calls = max_calls
        self.max_per_name = max_per_name
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.ledger_path = os.path.join(cache_dir, "_ledger.json")
        self.ledger = []
        if os.path.exists(self.ledger_path):
            with open(self.ledger_path, encoding="utf-8") as fh:
                self.ledger = json.load(fh)
        self.calls = len(self.ledger)
        self.log = []           # (名前, 状態) この実行で実際に通信した分だけ
        self.stopped_reason = None
        self._fail_streak = {}
        self._last = 0.0

    def path(self, name: str) -> str:
        return os.path.join(self.cache_dir, _safe(name) + ".json")

    def cached(self, name: str):
        p = self.path(name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                return json.load(fh)["results"]
        return None

    def search(self, name: str, *, allow_fetch: bool = True):
        """候補のリスト [{"name","lon","lat","raw"}] を返す。引けなければ None。"""
        c = self.cached(name)
        if c is not None:
            return c
        if not allow_fetch or self.stopped_reason or self.calls >= self.max_calls:
            return None
        if sum(1 for e in self.ledger if e["query"] == name) >= self.max_per_name:
            return None
        wait = DELAY_SEC - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self.calls += 1
        try:
            r = self.session.get(SEARCH_URL, params={"q": name}, timeout=20)
            status = r.status_code
        except requests.RequestException as e:
            status = type(e).__name__
            r = None
        self._last = time.time()
        self.log.append((name, status))
        self.ledger.append({"query": name, "status": status, "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        with open(self.ledger_path, "w", encoding="utf-8") as fh:
            json.dump(self.ledger, fh, ensure_ascii=False, indent=1)
        if status != 200:
            self._fail_streak[status] = self._fail_streak.get(status, 0) + 1
            if status == 429:
                self.stopped_reason = "HTTP 429"
            elif self._fail_streak[status] >= 5:
                self.stopped_reason = f"同じ種類の失敗が5回 ({status})"
            return None
        self._fail_streak = {}
        try:
            data = r.json()
        except ValueError:
            self.log[-1] = (name, "JSONでない応答")
            return None
        results = parse_results(data)
        with open(self.path(name), "w", encoding="utf-8") as fh:
            json.dump({"query": name, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "results": results,
                       "raw": data}, fh, ensure_ascii=False, indent=1)
        return results


def parse_results(data) -> list:
    """応答(GeoJSON 風の Feature のリスト)を [{"name","lon","lat","raw"}] にする。形が違えば空。"""
    out = []
    if not isinstance(data, list):
        return out
    for f in data:
        try:
            lon, lat = f["geometry"]["coordinates"][:2]
            out.append({"name": f["properties"].get("title", ""), "lon": float(lon), "lat": float(lat),
                        "raw": f["properties"]})
        except (KeyError, TypeError, ValueError):
            continue
    return out
