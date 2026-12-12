#!/usr/bin/env python3
"""게시한 게임을 살릴지 접을지, 공식 Roblox 벤치마크와 비교해 판정한다(기준 숫자를 손으로 정하지 않는다).

  python3 harness/judge.py <slug> [--json]

- 내 숫자: analytics-query-api (게시일부터 오늘까지 ForwardD1Retention 일별 평균, AverageSessionLengthMinutes).
- 비교 기준: analytics-benchmark API 의 같은 기간·같은 지표 백분위(기본 장르 p50 — 같은 장르 게임의 중간).
- 판정: keep(모든 지표가 기준 이상 — 주 1회 업데이트) · kill(모든 지표가 기준 미만) · hold(엇갈림 — 한 번 고치고 재판정)
        · wait(아직 판정 기간 전) · no-traffic(기간이 끝났는데 벤치마크·지표가 안 나옴 — 보통 일일 플레이어가 너무 적음)
- 대상: games/<slug>/game.json 의 universeId·published_at. 결과는 game.json 의 "judge" 에 남긴다.
- 키: ROBLOX_ANALYTICS_KEY, 없으면 publish.secrets_file 의 "analyticsKey" → "apiKey". 권한: universe.analytics:read.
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
API = "https://apis.roblox.com"
DEFAULTS = {"days": 14, "extend_days": 28, "benchmark": "BENCHMARK_TYPE_GENRE", "percentile": 50,
            "metrics": ["ForwardD1Retention", "AverageSessionLengthMinutes"]}


def rules() -> tuple[dict, dict]:
    c = json.loads((ROOT / "harness.json").read_text(encoding="utf-8"))
    return {**DEFAULTS, **c.get("judge", {})}, c


def key_of(c: dict) -> str | None:
    if os.environ.get("ROBLOX_ANALYTICS_KEY"):
        return os.environ["ROBLOX_ANALYTICS_KEY"]
    p = Path(os.path.expanduser(c.get("publish", {}).get("secrets_file", "")))
    if p.is_file():
        s = json.loads(p.read_text(encoding="utf-8"))
        return s.get("analyticsKey") or s.get("apiKey")
    return None


def post(key: str, url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"x-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def mine(key: str, universe: str, metric: str, start: str, end_excl: str) -> float | None:
    gran = "None" if metric == "AverageSessionLengthMinutes" else "OneDay"
    j = post(key, f"{API}/analytics-query-api/v1/universes/{universe}/metrics",
             {"metric": metric, "granularity": gran, "startTime": start, "endTime": end_excl})
    for _ in range(30):
        if j.get("done", True):
            break
        time.sleep(4)
        with urllib.request.urlopen(urllib.request.Request(f"{API}/analytics-query-api/{j['path']}",
                                                           headers={"x-api-key": key}), timeout=60) as r:
            j = json.loads(r.read())
    pts = [float(p["value"]) for v in (j.get("response") or {}).get("values", []) for p in v.get("dataPoints", [])]
    return sum(pts) / len(pts) if pts else None


def bench(key: str, universe: str, metric: str, start: str, end_incl: str, r: dict) -> float | None:
    j = post(key, f"{API}/analytics-benchmark/v1/universes/{universe}/benchmarks",
             {"metric": metric, "startTime": start, "endTime": end_incl, "benchmarkType": r["benchmark"],
              "percentiles": [int(r["percentile"])]})
    pts = [float(p["value"]) for v in (j.get("result") or {}).get("values", []) for p in v.get("dataPoints", [])]
    return sum(pts) / len(pts) if pts else None


def decide(pairs: dict[str, tuple[float | None, float | None]], age_days: int, r: dict) -> str:
    """pairs: 지표 → (내 값, 벤치마크 값). 순수 함수(테스트 대상)."""
    if age_days < r["days"]:
        return "wait"
    known = {m: v for m, v in pairs.items() if v[0] is not None and v[1] is not None}
    if len(known) < len(pairs):
        return "wait" if age_days < r["extend_days"] else "no-traffic"
    above = [m for m, (a, b) in known.items() if a >= b]
    return "keep" if len(above) == len(known) else "kill" if not above else "hold"


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    slug = sys.argv[1]
    gpath = ROOT / "games" / slug / "game.json"
    g = json.loads(gpath.read_text(encoding="utf-8"))
    r, c = rules()
    key = key_of(c)
    if not key or not g.get("universeId") or not g.get("published_at"):
        print("건너뜀: 분석 키·universeId·published_at 중 없는 것이 있음")
        return
    since = dt.date.fromisoformat(g["published_at"][:10])
    today = dt.date.today()
    start = f"{since}T00:00:00Z"
    end_excl = f"{today}T00:00:00Z"                      # 질의 API: 끝 날짜 미포함 → 어제까지
    end_incl = f"{today - dt.timedelta(days=1)}T00:00:00Z"  # 벤치마크 API: 끝 날짜 포함 → 어제까지
    pairs = {}
    try:
        for m in r["metrics"]:
            pairs[m] = (mine(key, str(g["universeId"]), m, start, end_excl), bench(key, str(g["universeId"]), m, start, end_incl, r))
    except (urllib.error.HTTPError, urllib.error.URLError, KeyError, ValueError) as e:
        print(f"실패: 분석 API — {e} (키 권한 universe.analytics:read 확인)")
        sys.exit(1)
    verdict = decide(pairs, (today - since).days, r)
    g["judge"] = {"at": today.isoformat(), "verdict": verdict, "ageDays": (today - since).days,
                  "vs": f"{r['benchmark']} p{r['percentile']}",
                  "metrics": {m: {"mine": a, "benchmark": b} for m, (a, b) in pairs.items()}}
    gpath.write_text(json.dumps(g, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if verdict in ("keep", "kill"):
        feed_back(slug, g, verdict)
    if "--json" in sys.argv:
        print(json.dumps(g["judge"], ensure_ascii=False))
    else:
        print(f"{slug}: {verdict} — " + " · ".join(f"{m} {a} vs {b}" for m, (a, b) in pairs.items()))


def feed_back(slug: str, g: dict, verdict: str) -> None:
    """출시 결과를 후보 풀에 되돌린다 — 심사 AI 보정(rating.calibrate)과 다음 심사의 눈금(anchors.jsonl)."""
    pool_p = ROOT / "docs" / "refs" / "candidates.jsonl"
    if not pool_p.exists():
        return
    pool = [json.loads(l) for l in pool_p.read_text(encoding="utf-8").splitlines() if l.strip()]
    c = next((x for x in pool if x["id"] == (g.get("candidate") or slug)), None)
    if not c:
        return
    c["outcome"] = {"verdict": verdict, "at": g["judge"]["at"], "metrics": g["judge"]["metrics"]}
    pool_p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pool), encoding="utf-8")
    m = " · ".join(f"{k} {v['mine']} (장르 중앙 {v['benchmark']})" for k, v in g["judge"]["metrics"].items())
    anc = {"name": f"우리 게임 {slug}", "facts": f"{c['hook']} — 심사 점수 {c.get('votes')}",
           "outcome": f"{'성공(keep)' if verdict == 'keep' else '실패(kill)'}: {m}", "own": True}
    a = ROOT / "docs" / "refs" / "anchors.jsonl"
    rows = [l for l in (a.read_text(encoding="utf-8").splitlines() if a.exists() else []) if f'"우리 게임 {slug}"' not in l]
    a.write_text("".join(r + "\n" for r in rows) + json.dumps(anc, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
