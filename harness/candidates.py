#!/usr/bin/env python3
"""섞기 후보 풀(docs/refs/candidates.jsonl). 관문·점수·중복·묶음 다양성을 코드로 강제한다.

  python3 harness/candidates.py add <후보.json>     검사 통과하면 풀에 넣는다(실패면 이유와 exit 1)
  python3 harness/candidates.py add <후보.json>     "revises": "<id>" 가 있으면 고칠 차례(revise)인 후보를 고친 판으로 바꾼다
  python3 harness/candidates.py rate                채점표 교차 심사(rating.py) → pass | revise | drop
  python3 harness/candidates.py revise-list         고칠 차례인 후보와 심사 AI 들의 약점
  python3 harness/candidates.py validate [--save]   채점표 검증(실제 성공·실패작을 가리고 심사), --save 면 문턱을 히트작 평균으로
  python3 harness/candidates.py tourney             pass 후보끼리 짝 비교(Elo)
  python3 harness/candidates.py top [N]             Elo 상위(섞기 재료)
  python3 harness/candidates.py status              풀 크기 · 상태별 개수 · 부품 종류별 개수
  python3 harness/candidates.py pick [N]            심사 → 토너먼트 → pass 만 Elo 순으로 묶음 N개(모자라면 비운다)
  python3 harness/candidates.py list [N]            상태·Elo 순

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
sys.path.insert(0, str(ROOT / "harness"))
POOL = ROOT / "docs" / "refs" / "candidates.jsonl"
WEIGHTS = {"d1": 3, "social": 2, "ladder": 2, "show": 1, "novel": 1, "cheap": 1}
PART_TYPES = ("tension", "clock", "social")
GATES = ("G1", "G3", "G5", "G6", "G7", "G8")  # 하나라도 실패면 탈락 — 불가능·위험만. G2(첫 재미)·G4(시장)는 채점표(first60·twist)로 옮김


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
            err.append(f"{g} 통과 아님 — 관문(G1 한 문장·G3 2주 제작·G5 원작과 안 헷갈림·G6 정책·G7 혼자 성립·G8 모바일 터치) 하나라도 걸리면 탈락")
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


import rating  # noqa: E402  (심사·토너먼트·보정)


def pick(pool: list[dict], n: int) -> list[dict]:
    """심사를 통과(pass)한 후보만 Elo 순으로, 부품 종류·몸통 동사가 겹치지 않게 n개. 통과작이 모자라면 모자란 대로 낸다
    (억지로 채우지 않는다 — 쓰레기 게임을 만드느니 늦게 만든다)."""
    free = sorted((c for c in pool if c.get("status") == "pass" and not c.get("picked")), key=lambda c: -c.get("elo", 1200))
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
        old = next((o for o in pool if o["id"] == c.get("revises")), None) if c.get("revises") else None
        if c.get("revises") and (not old or old.get("status") != "revise"):
            print(f"탈락: revises={c.get('revises')} 는 고칠 차례(revise)인 후보가 아님")
            sys.exit(1)
        rest = [o for o in pool if o is not old]
        err = check(c, rest)
        if err:
            print("탈락: " + " / ".join(err))
            sys.exit(1)
        c["added"] = dt.date.today().isoformat()
        c["total"] = total(c)
        c["status"] = "new"
        if old:
            c["revisions"] = int(old.get("revisions", 0)) + 1
            c["history"] = old.get("history", []) + [{"hook": old["hook"], "votes": old.get("votes"), "weak": old.get("weak")}]
            pool = rest
        pool.append(c)
        save(pool)
        print(f"추가: {c['id']} ({'고친 판 ' + str(c['revisions']) if old else '새 후보'}) — 풀 {len(pool)}개")
    elif cmd == "status":
        live = [c for c in pool if not c.get("picked") and c.get("status") != "drop"]
        by = {t: sum(1 for c in live if c["part"]["type"] == t) for t in PART_TYPES}
        st: dict[str, int] = {}
        for c in pool:
            st[c.get("status") or "new"] = st.get(c.get("status") or "new", 0) + 1
        print(f"풀 {len(live)}개 / 목표 {cfg.get('pool_target', 100)} · 상태 {st} · 부품 {by}")
    elif cmd == "rate":
        out = rating.rate(pool)
        save(pool)
        print("심사 결과 " + json.dumps(out, ensure_ascii=False))
    elif cmd == "revise-list":
        for c in pool:
            if c.get("status") == "revise":
                print(json.dumps({"id": c["id"], "hook": c["hook"], "revisions": c.get("revisions", 0),
                                  "votes": c.get("votes"), "profile": rating.profile(c), "rescue": c.get("rescue"),
                                  "weak": c.get("weak")}, ensure_ascii=False))
    elif cmd == "validate":
        rows = rating.validate()
        for r in rows:
            print(f"{r['truth']:4} {r['id']:10} 중앙 {r['median']} → {r['decision']:7} {r['profile']}")
        hit = [r for r in rows if r["truth"] == "hit"]
        flop = [r for r in rows if r["truth"] == "flop"]
        print(f"성공작 통과 {sum(r['decision'] == 'pass' for r in hit)}/{len(hit)} · 버림 {sum(r['decision'] == 'drop' for r in hit)}"
              f" | 실패작 통과 {sum(r['decision'] == 'pass' for r in flop)}/{len(flop)}")
        hm = sorted((r["median"] for r in hit if r["median"] is not None), reverse=True)
        if hm:
            avg, top3 = round(sum(hm) / len(hm), 2), round(sum(hm[:3]) / min(3, len(hm)), 2)
            print(f"히트작 평균 {avg} · 상위 3 평균 {top3} · 실패작 최고 {max(r['median'] or 0 for r in flop)}")
            if "--save" in sys.argv:  # 채점표를 바꾸면 문턱도 실제 히트작에 다시 맞춘다
                rb = json.loads(rating.RUBRIC.read_text(encoding="utf-8"))
                rb["rule"]["hit_bar"] = top3 if rb["rule"].get("hit_bar_mode") == "top3" else avg
                rating.RUBRIC.write_text(json.dumps(rb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"문턱(hit_bar) = {rb['rule']['hit_bar']} 로 저장")
    elif cmd == "tourney":
        g = rating.tourney(pool)
        save(pool)
        print(f"짝 비교 {g}경기")
    elif cmd == "top":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
        for c in sorted((c for c in pool if c.get("status") == "pass"), key=lambda c: -c.get("elo", 1200))[:n]:
            print(json.dumps({"id": c["id"], "elo": c.get("elo"), "hook": c["hook"], "body": c["body"], "part": c["part"],
                              "votes": c.get("votes")}, ensure_ascii=False))
    elif cmd == "pick":
        if cfg.get("hold_pick"):
            print("멈춤: harness.json scout.hold_pick — 사람이 문턱을 정하는 중. 새 묶음을 고르지 않는다(후보 고치기·조합·심사는 계속).")
            sys.exit(3)
        out = rating.rate(pool)  # 고르기 전에 늘 심사 + 토너먼트
        if out:
            print("심사 결과 " + json.dumps(out, ensure_ascii=False), file=sys.stderr)
        rating.tourney(pool)
        n = int(sys.argv[2]) if len(sys.argv) > 2 else int(cfg.get("batch_size", 4))
        got = pick(pool, n)
        ids = {c["id"] for c in got}
        for c in pool:
            if c["id"] in ids:
                c["picked"] = dt.date.today().isoformat()
        save(pool)
        if len(got) < n:
            print(f"통과작 {len(got)}/{n} — 모자란 자리는 비운다. 다음은 고쳐서 재심사(revise-list)·새 후보 채우기", file=sys.stderr)
        print(json.dumps(got, ensure_ascii=False, indent=1))
    elif cmd == "list":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        for c in sorted((c for c in pool if c.get("status") != "drop"), key=lambda c: (c.get("status") == "pass", c.get("elo", 0)), reverse=True)[:n]:
            v = "·".join(str(x) for x in (c.get("votes") or {}).values())
            print(f"{(c.get('status') or 'new'):6} elo{c.get('elo', '-')!s:>7} [{v}] {'*' if c.get('picked') else ' '} {c['id']:28} [{c['part']['type']}] {c['hook']}")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
