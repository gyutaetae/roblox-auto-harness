#!/usr/bin/env python3
"""rojo build → Roblox Open Cloud 로 place 를 올린다.

  python3 harness/publish.py --saved        저장만(플레이어에게 안 보임) — 기본
  python3 harness/publish.py --published    게시(플레이어에게 보임)
  python3 harness/publish.py --dry-run

키·ID: 환경변수 ROBLOX_API_KEY·ROBLOX_UNIVERSE_ID·ROBLOX_PLACE_ID, 없으면 harness.json publish.secrets_file
({"apiKey","universeId","placeId"}, 권한 600). 키 권한: universe-places:write (+ 게시엔 universe:publish 가 필요할 수 있음).
설정이 없으면 '건너뜀'으로 끝난다(exit 0) — 하네스를 멈추지 않는다. 키는 앞 4자만 찍는다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLACE = ROOT / ".harness" / "cache" / "place.rbxl"
API = "https://apis.roblox.com"


def secrets() -> dict | None:
    if os.environ.get("ROBLOX_API_KEY"):
        return {"apiKey": os.environ["ROBLOX_API_KEY"], "universeId": os.environ.get("ROBLOX_UNIVERSE_ID"),
                "placeId": os.environ.get("ROBLOX_PLACE_ID")}
    cfg = json.loads((ROOT / "harness.json").read_text(encoding="utf-8"))
    p = Path(os.path.expanduser(cfg.get("publish", {}).get("secrets_file", "")))
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def main() -> None:
    kind = "Published" if "--published" in sys.argv else "Saved"
    s = secrets()
    if not s or not s.get("apiKey") or not s.get("universeId") or not s.get("placeId"):
        print("건너뜀: 배포 키·ID 설정 없음")
        return
    if "--dry-run" in sys.argv:
        print(f"건너뜀(--dry-run): {kind}")
        return
    PLACE.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PATH": f"{Path.home()}/.rokit/bin:{os.environ.get('PATH', '')}"}
    b = subprocess.run(["rojo", "build", "default.project.json", "-o", str(PLACE)], cwd=ROOT / "roblox",
                       capture_output=True, text=True, env=env)
    if b.returncode != 0:
        print("실패: rojo build — " + (b.stderr or b.stdout)[-300:])
        sys.exit(1)
    url = f"{API}/universes/v1/{s['universeId']}/places/{s['placeId']}/versions?versionType={kind}"
    body = PLACE.read_bytes()
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "x-api-key": s["apiKey"], "Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                v = json.loads(r.read() or b"{}").get("versionNumber")
                print(f"올림({kind}) — 버전 {v} · 키 {s['apiKey'][:4]}…")
                return
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(min(60, int(e.headers.get("retry-after") or 5)))
                continue
            hint = " — 키 권한 확인(universe-places:write)" if e.code in (401, 403) else ""
            print(f"실패: HTTP {e.code}{hint}")
            sys.exit(1)
        except urllib.error.URLError as e:
            print(f"실패: 네트워크 {e.reason}")
            sys.exit(1)


if __name__ == "__main__":
    main()
