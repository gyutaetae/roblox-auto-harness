#!/usr/bin/env python3
"""새 게임 하나를 연다: games/<slug>/ 폴더 + (브라우저 에이전트가 있으면) Roblox 경험 생성 + 배포 키에 그 경험 권한 추가.

  python3 harness/new_game.py <slug> "<경험 이름>"

- 폴더: games/example 을 복사하고 game.json 을 새로 쓴다(이미 있으면 건드리지 않는다).
- 경험: harness.json "browser".cmd (예: Aside CLI)로 Creator Hub 에서 **비공개** 경험을 만들고 universeId·placeId 를 받는다.
- 키: 같은 브라우저 에이전트로 "browser".key_name 키에 그 경험을 universe-places:write·universe:publish·universe.analytics:read 로 추가한다.
  기존 권한·IP 제한·만료는 바꾸지 않고, 재발급·삭제는 하지 않는다.
- 브라우저 설정이 없거나 실패하면 폴더만 만들고 tasks/ATTENTION.md 에 남긴다(하네스는 멈추지 않는다).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import attention, config  # noqa: E402

CREATE = ("Roblox Creator Hub(https://create.roblox.com/dashboard/creations)에서 새 경험을 하나 만든다. 이름: '{name}'. "
          "공개하지 말고 비공개(private) 그대로 둔다. 만든 뒤 경험 설정에서 universe ID 와 시작 place ID 를 확인해 "
          "마지막 줄에 정확히 이 형식으로만 답한다: IDS universe=<숫자> place=<숫자>. 다른 경험은 건드리지 않는다.")
KEY = ("Roblox Creator Hub(https://create.roblox.com/dashboard/credentials?activeTab=ApiKeysTab)에서 API 키 '{key}' 를 연다. "
       "경험 '{name}'(universe {u})을 다음 시스템에 추가한다: universe-places(universe-places:write), universe(universe:publish), "
       "universe-analytics(universe.analytics:read). 이미 있는 다른 경험·권한·IP 제한·만료일은 바꾸지 않는다. "
       "재발급(Regenerate)·삭제·새 키 만들기는 하지 않는다. 저장한 뒤 마지막 줄에 'KEY OK' 또는 'KEY FAIL <이유>'.")


def browse(prompt: str) -> str:
    cmd = config().get("browser", {}).get("cmd")
    if not cmd:
        return ""
    try:
        r = subprocess.run(cmd + [prompt], capture_output=True, text=True, timeout=2400, cwd="/tmp")
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"FAIL {e}"
    out = r.stdout or ""
    try:
        j = json.loads(out[out.index("{"):])
        return str(j.get("answer", ""))
    except ValueError:
        return out[-2000:]


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    slug, name = sys.argv[1], sys.argv[2]
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
        sys.exit("slug 는 kebab-case")
    gdir = ROOT / "games" / slug
    if not gdir.exists():
        shutil.copytree(ROOT / "games" / "example", gdir, ignore=shutil.ignore_patterns("game.json", "game.md"))
        (gdir / "game.json").write_text(json.dumps({"slug": slug, "name": name, "status": "building", "universeId": None,
                                                     "placeId": None, "published_at": None}, ensure_ascii=False, indent=2) + "\n")
        shutil.copy(ROOT / "docs" / "templates" / "game.md", gdir / "game.md")
    g = json.loads((gdir / "game.json").read_text())
    if not g.get("universeId"):
        ans = browse(CREATE.format(name=name))
        m = re.search(r"IDS universe=(\d+) place=(\d+)", ans)
        if not m:
            attention(f"{slug}: 경험 자동 생성 실패 또는 브라우저 설정 없음 — {ans[-200:]}")
            print(f"폴더만 만듦: games/{slug}")
            return
        g["universeId"], g["placeId"] = int(m.group(1)), int(m.group(2))
        (gdir / "game.json").write_text(json.dumps(g, ensure_ascii=False, indent=2) + "\n")
    key = config().get("browser", {}).get("key_name")
    if key and not g.get("key_ok"):
        ans = browse(KEY.format(key=key, name=name, u=g["universeId"]))
        if "KEY OK" in ans:
            g["key_ok"] = True
            (gdir / "game.json").write_text(json.dumps(g, ensure_ascii=False, indent=2) + "\n")
        else:
            attention(f"{slug}: 배포 키 권한 추가 실패 — {ans[-200:]}")
    print(f"games/{slug}: universe {g['universeId']} place {g['placeId']} key_ok={g.get('key_ok', False)}")


if __name__ == "__main__":
    main()
