#!/usr/bin/env python3
"""킬 게이트: 게시한 MVP 를 살릴지 접을지 공식 Roblox 분석 API 숫자로 판정한다.

  python3 harness/killgate.py <universeId> --since YYYY-MM-DD [--json]

키: 환경변수 ROBLOX_ANALYTICS_KEY, 없으면 publish.secrets_file 의 "analyticsKey"(없으면 "apiKey").
권한: universe-analytics 시스템의 universe.analytics:read. 분당 30회 제한.
기준: harness.json "killgate" (기본 days 14, extend_days 28, min_new_users 1000, d1 0.10, session_min 10).
판정: keep(살림 — 주 1회 업데이트) | kill(접음) | wait(아직 기간 안) | no-traffic(기간이 끝났는데 신규가 모자람 — 갈고리·썸네일 문제)
근거 숫자: GameAnalytics 2026 Roblox 리포트 — 한 해 중 MAU 100만을 넘은 500여 게임의 D1 중앙값 10.3%, 세션 중앙값 9.8분.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://apis.roblox.com/analytics-query-api"
DEFAULTS = {"days": 14, "extend_days": 28, "min_new_users": 1000, "d1": 0.10, "session_min": 10}


def cfg() -> dict:
    c = json.loads((ROOT / "harness.json").read_text(encoding="utf-8"))
    return {**DEFAULTS, **c.get("killgate", {})}, c


def api_key(c: dict) -> str | None:
    if os.environ.get("ROBLOX_ANALYTICS_KEY"):
        return os.environ["ROBLOX_ANALYTICS_KEY"]
    p = Path(os.path.expanduser(c.get("publish", {}).get("secrets_file", "")))
    if p.is_file():
        s = json.loads(p.read_text(encoding="utf-8"))
        return s.get("analyticsKey") or s.get("apiKey")
    return None


def query(key: str, universe: str, body: dict) -> list[dict]:
    """values 목록. 오래 걸리는 질의(done=false)는 path 를 폴링한다."""
    req = urllib.request.Request(f"{API}/v1/universes/{universe}/metrics", data=json.dumps(body).encode(),
                                 method="POST", headers={"x-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.loads(r.read())
    for _ in range(30):
        if j.get("done"):
            return (j.get("response") or {}).get("values", [])
        time.sleep(4)
        with urllib.request.urlopen(urllib.request.Request(f"{API}/{j['path']}", headers={"x-api-key": key}), timeout=60) as r:
            j = json.loads(r.read())
    raise TimeoutError("분석 질의가 끝나지 않음")


def decide(new_users: float, d1: float | None, session: float | None, age_days: int, k: dict) -> str:
    """순수 판정 함수(테스트 대상)."""
    if new_users >= k["min_new_users"] and age_days >= k["days"]:
        ok = d1 is not None and session is not None and d1 >= k["d1"] and session >= k["session_min"]
        return "keep" if ok else "kill"
    if age_days < k["days"] or (new_users < k["min_new_users"] and age_days < k["extend_days"]):
        return "wait"
    return "no-traffic"


def main() -> None:
    if len(sys.argv) < 4 or "--since" not in sys.argv:
        print(__doc__)
        sys.exit(2)
    universe = sys.argv[1]
    since = dt.date.fromisoformat(sys.argv[sys.argv.index("--since") + 1])
    k, c = cfg()
    key = api_key(c)
    if not key:
        print("건너뜀: 분석 API 키 없음")
        return
    start = f"{since.isoformat()}T00:00:00Z"
    end = f"{(dt.date.today() + dt.timedelta(days=1)).isoformat()}T00:00:00Z"
    age = (dt.date.today() - since).days
    try:
        # 신규 플레이어: DAU 를 IsNewUser 로 나눠 '새 사용자' 쪽 합계
        new_series = query(key, universe, {"metric": "DailyActiveUsers", "granularity": "OneDay", "breakdown": ["IsNewUser"],
                                           "startTime": start, "endTime": end})
        new_by_day: dict[str, float] = {}
        for s in new_series:
            val = str((s.get("breakdowns") or [{}])[0].get("value", "")).lower()
            if val in ("true", "1", "yes", "new"):
                for p in s.get("dataPoints", []):
                    new_by_day[p["time"][:10]] = float(p["value"])
        new_users = sum(new_by_day.values())
        d1_pts = (query(key, universe, {"metric": "ForwardD1Retention", "granularity": "OneDay", "startTime": start,
                                        "endTime": end}) or [{}])[0].get("dataPoints", [])
        w = [(float(p["value"]), new_by_day.get(p["time"][:10], 0)) for p in d1_pts]
        d1 = (sum(v * n for v, n in w) / sum(n for _, n in w)) if w and sum(n for _, n in w) else None
        ses = (query(key, universe, {"metric": "AverageSessionLengthMinutes", "granularity": "None", "startTime": start,
                                     "endTime": end}) or [{}])[0].get("dataPoints", [])
        session = float(ses[0]["value"]) if ses else None
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        print(f"실패: 분석 API — {e} (키 권한 universe.analytics:read 확인)")
        sys.exit(1)
    verdict = decide(new_users, d1, session, age, k)
    out = {"universeId": universe, "since": since.isoformat(), "ageDays": age, "newUsers": round(new_users),
           "d1": None if d1 is None else round(d1, 4), "sessionMin": None if session is None else round(session, 1),
           "verdict": verdict, "rule": k}
    print(json.dumps(out, ensure_ascii=False) if "--json" in sys.argv else
          f"{verdict}: 신규 {out['newUsers']}명 · D1 {out['d1']} · 세션 {out['sessionMin']}분 · {age}일째")


if __name__ == "__main__":
    main()
