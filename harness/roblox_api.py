#!/usr/bin/env python3
"""Roblox 공개 웹 API로 다른 게임의 공개 숫자를 읽는다(로그인 없음, 읽기만). teardown·mashup-scout 가 쓴다.

  python3 harness/roblox_api.py game <placeId|universeId> [...]   요약 JSON(동접·방문·즐겨찾기·좋아요율·생성/업데이트·패스 가격)
  python3 harness/roblox_api.py snapshot <id> [...]              요약을 docs/refs/teardowns/data/<universeId>.jsonl 에 한 줄 추가(추세용)
  python3 harness/roblox_api.py trend <universeId>               쌓인 스냅샷으로 동접·방문 증가 보기
  python3 harness/roblox_api.py chart [top-trending|up-and-coming|top-playing-now|fun-with-friends|top-revisited]
                                                                공식 차트 목록(광고 표시된 게임은 뺀다)

공개 페이지에 보이는 정보만 쓴다. 게임 파일·스크립트·에셋을 가져오는 일(saveinstance 등)은 하지 않는다.
요청 사이 1초 쉬고, 429 면 기다렸다 한 번 더 — 대량 수집용이 아니다.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "refs" / "teardowns" / "data"


def get(url: str):
    for attempt in range(2):
        req = urllib.request.Request(url, headers={"User-Agent": "roblox-auto-harness/0.1 (+public stats reader)"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(1)
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 0:
                time.sleep(30)
                continue
            return None
        except (urllib.error.URLError, ValueError):
            return None


def universe_of(i: str) -> str | None:
    """placeId 를 universeId 로. 이미 universeId 면 그대로(게임 조회가 되면 universe 로 본다)."""
    j = get(f"https://apis.roblox.com/universes/v1/places/{i}/universe")
    if j and j.get("universeId"):
        return str(j["universeId"])
    j = get(f"https://games.roblox.com/v1/games?universeIds={i}")
    return i if j and j.get("data") else None


def summary(i: str) -> dict:
    u = universe_of(i)
    if not u:
        return {"id": i, "error": "게임을 찾지 못함"}
    g = (get(f"https://games.roblox.com/v1/games?universeIds={u}") or {}).get("data", [{}])[0]
    v = (get(f"https://games.roblox.com/v1/games/votes?universeIds={u}") or {}).get("data", [{}])[0]
    passes = (get(f"https://apis.roblox.com/game-passes/v1/universes/{u}/game-passes?passView=Full&pageSize=50") or {}).get("gamePasses", [])
    up, down = v.get("upVotes", 0), v.get("downVotes", 0)
    created = g.get("created", "")[:10]
    age_days = (dt.date.today() - dt.date.fromisoformat(created)).days if created else None
    return {
        "universeId": u, "rootPlaceId": g.get("rootPlaceId"), "name": g.get("name"),
        "creator": (g.get("creator") or {}).get("name"), "playing": g.get("playing"), "visits": g.get("visits"),
        "favorites": g.get("favoritedCount"), "likeRatio": round(up / (up + down), 3) if up + down else None,
        "maxPlayers": g.get("maxPlayers"), "created": created, "updated": g.get("updated", "")[:10],
        "ageDays": age_days, "visitsPerDay": round(g["visits"] / age_days) if age_days and g.get("visits") else None,
        "description": (g.get("description") or "")[:600],
        "passes": [{"name": p.get("displayName") or p.get("name"), "price": p.get("price"), "forSale": p.get("isForSale")}
                   for p in passes],
        "fetched": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    cmd, ids = sys.argv[1], sys.argv[2:]
    if cmd == "game":
        print(json.dumps([summary(i) for i in ids], ensure_ascii=False, indent=1))
    elif cmd == "snapshot":
        DATA.mkdir(parents=True, exist_ok=True)
        for i in ids:
            s = summary(i)
            if "error" in s:
                print(f"{i}: {s['error']}")
                continue
            s.pop("description", None)
            with (DATA / f"{s['universeId']}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
            print(f"{s['name']}: 동접 {s['playing']} · 방문 {s['visits']} · 좋아요율 {s['likeRatio']}")
    elif cmd == "chart":
        import uuid
        j = get(f"https://apis.roblox.com/explore-api/v1/get-sort-content?sessionId={uuid.uuid4()}&sortId={ids[0]}") or {}
        for g in j.get("games", []):
            if g.get("isSponsored"):
                continue
            up, down = g.get("totalUpVotes") or 0, g.get("totalDownVotes") or 0
            print(f"{g['universeId']}\t{g.get('rootPlaceId')}\t{g.get('playerCount')}\t"
                  f"{(up / (up + down)) if up + down else 0:.2f}\t{g.get('genreL1', '')}\t{g.get('name')}")
    elif cmd == "trend":
        f = DATA / f"{ids[0]}.jsonl"
        rows = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
        if len(rows) < 2:
            print("스냅샷이 2개 이상 필요")
            return
        a, b = rows[0], rows[-1]
        print(f"{b['name']}: {a['fetched'][:10]} → {b['fetched'][:10]} · 동접 {a['playing']} → {b['playing']} · "
              f"방문 +{(b['visits'] or 0) - (a['visits'] or 0):,}")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
