#!/usr/bin/env python3
"""섞기 후보 풀(docs/refs/candidates.jsonl). 관문·점수·중복·묶음 다양성을 코드로 강제한다.

  python3 harness/candidates.py add <후보.json>     검사 통과하면 풀에 넣는다(실패면 이유와 exit 1)
  python3 harness/candidates.py status              풀 크기 · 목표 · 부품 종류별 개수
  python3 harness/candidates.py pick [N]            아직 안 쓴 후보에서 묶음 N개(부품 종류가 서로 다르게, 점수 순)를 골라 picked 로 표시
  python3 harness/candidates.py list [N]            점수 순 위 N개

후보 JSON 모양:
{
 "id": "kebab-slug", "hook": "한 문장 갈고리",
 "body": {"game": "원작 이름", "universeId": "…", "verb": "…", "stack": "…"},
 "part": {"game": "원작 이름", "universeId": "…", "type": "tension|clock|social", "what": "…"},
 "gates": {"G1": {"pass": true, "evidence": "…"}, … "G6": {…}},
 "score": {"d1": 0-3, "social": 0-3, "ladder": 0-3, "show": 0-3, "novel": 0-3, "cheap": 0-3},
 "prediction": {"vs_benchmark": "above|below", "why": "…", "first_death": "…"},
 "ip_free": true
}
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / "docs" / "refs" / "candidates.jsonl"
WEIGHTS = {"d1": 3, "social": 2, "ladder": 2, "show": 1, "novel": 1, "cheap": 1}
PART_TYPES = ("tension", "clock", "social")
GATES = ("G1", "G2", "G3", "G4", "G5", "G6")


def load_pool() -> list[dict]:
    return [json.loads(l) for l in POOL.read_text(encoding="utf-8").splitlines() if l.strip()] if POOL.exists() else []


def total(c: dict) -> int:
    return sum(WEIGHTS[k] * int(c["score"][k]) for k in WEIGHTS)


def norm(s: str) -> str:
    return re.sub(r"\W+", "", str(s).lower())


def check(c: dict, pool: list[dict]) -> list[str]:
    """빈 목록이면 통과. 순수 함수(테스트 대상)."""
    err = []
    for k in ("id", "hook", "body", "part", "gates", "score", "prediction"):
        if k not in c:
            err.append(f"{k} 없음")
    if err:
        return err
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", c["id"]):
        err.append("id 는 kebab-case")
    if not (5 <= len(c["hook"]) <= 60):
        err.append("hook 은 한 문장(5~60자)")
    for k in ("game", "verb", "stack"):
        if not str(c["body"].get(k, "")).strip():
            err.append(f"body.{k} 없음")
    if c["part"].get("type") not in PART_TYPES:
        err.append("part.type 은 tension|clock|social 중 하나(부품은 딱 하나)")
    for k in ("game", "what"):
        if not str(c["part"].get(k, "")).strip():
            err.append(f"part.{k} 없음")
    if norm(c["body"].get("game")) == norm(c["part"].get("game")):
        err.append("몸통과 부품은 서로 다른 원작에서")
    if c.get("ip_free") is not True:
        err.append("ip_free 가 true 가 아님 — 원작 IP·브랜드·캐릭터·밈에 기대면 탈락")
    for g in GATES:
        v = c["gates"].get(g) or {}
        if v.get("pass") is not True:
            err.append(f"{g} 통과 아님 — 관문 하나라도 걸리면 탈락")
        elif len(str(v.get("evidence", "")).strip()) < 8:
            err.append(f"{g} 근거가 비었음")
    for k in WEIGHTS:
        if not isinstance(c["score"].get(k), int) or not 0 <= c["score"][k] <= 3:
            err.append(f"score.{k} 는 0~3 정수")
    p = c["prediction"]
    if p.get("vs_benchmark") not in ("above", "below") or not str(p.get("why", "")).strip() or not str(p.get("first_death", "")).strip():
        err.append("prediction 은 vs_benchmark(above|below)·why·first_death 필요")
    combo = (norm(c["body"].get("game")), norm(c["part"].get("game")), c["part"].get("type"))
    shape = (norm(c["body"].get("verb")), norm(c["body"].get("stack")), c["part"].get("type"), norm(c["part"].get("what")))
    for o in pool:
        if o["id"] == c["id"]:
            err.append(f"id 중복: {o['id']}")
        if (norm(o["body"]["game"]), norm(o["part"]["game"]), o["part"]["type"]) == combo:
            err.append(f"같은 원작 조합이 이미 있음: {o['id']}")
        if (norm(o["body"]["verb"]), norm(o["body"]["stack"]), o["part"]["type"], norm(o["part"]["what"])) == shape:
            err.append(f"같은 모양(동사·쌓이는 것·부품)이 이미 있음: {o['id']} — 비슷한 게임 반복은 스팸 규정 위험")
    return err


def pick(pool: list[dict], n: int) -> list[dict]:
    """안 쓴 후보에서 점수 순으로, 부품 종류·몸통 동사가 겹치지 않게 n개. 부품 종류가 3가지뿐이라 n>3 이면 동사만 다르게."""
    free = sorted((c for c in pool if not c.get("picked")), key=total, reverse=True)
    out: list[dict] = []
    for c in free:
        types = [o["part"]["type"] for o in out]
        verbs = {norm(o["body"]["verb"]) for o in out}
        if norm(c["body"]["verb"]) in verbs:
            continue
        if c["part"]["type"] in types and len(set(types)) < len(PART_TYPES):
            continue
        out.append(c)
        if len(out) == n:
            break
    return out


def save(pool: list[dict]) -> None:
    POOL.parent.mkdir(parents=True, exist_ok=True)
    POOL.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in pool), encoding="utf-8")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    pool = load_pool()
    cfg = json.loads((ROOT / "harness.json").read_text(encoding="utf-8")).get("scout", {})
    if cmd == "add":
        c = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        err = check(c, pool)
        if err:
            print("탈락: " + " / ".join(err))
            sys.exit(1)
        c["added"] = dt.date.today().isoformat()
        c["total"] = total(c)
        pool.append(c)
        save(pool)
        print(f"추가: {c['id']} ({c['total']}/30) — 풀 {len(pool)}개")
    elif cmd == "status":
        free = [c for c in pool if not c.get("picked")]
        by = {t: sum(1 for c in free if c["part"]["type"] == t) for t in PART_TYPES}
        print(f"풀 {len(free)}개 남음 / 목표 {cfg.get('pool_target', 100)} · 전체 {len(pool)} · 부품 {by}")
    elif cmd == "pick":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else int(cfg.get("batch_size", 4))
        got = pick(pool, n)
        ids = {c["id"] for c in got}
        for c in pool:
            if c["id"] in ids:
                c["picked"] = dt.date.today().isoformat()
        save(pool)
        print(json.dumps(got, ensure_ascii=False, indent=1))
    elif cmd == "list":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        for c in sorted(pool, key=total, reverse=True)[:n]:
            print(f"{total(c):2}/30 {'*' if c.get('picked') else ' '} {c['id']:30} [{c['part']['type']}] {c['hook']}")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
