#!/usr/bin/env python3
"""섞기 후보 풀(docs/refs/candidates.jsonl). 관문·점수·중복·묶음 다양성을 코드로 강제한다.

  python3 harness/candidates.py add <후보.json>     검사 통과하면 풀에 넣는다(실패면 이유와 exit 1)
  python3 harness/candidates.py rate                여러 AI 교차 점수 · 여럿이 구리다면 버림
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


JUDGES = ["codex", "grok", "gemini", "second"]
GOOD, BAD = 7, 3  # 0~10 점에서 좋다 ≥7, 구리다 ≤3


def ask_one(who: str, batch: list[dict]) -> dict:
    """심사 AI 하나에게 후보 묶음 점수(0~10)를 받는다. 우리 점수는 보여 주지 않는다(따라가지 않게)."""
    import subprocess, tempfile
    items = [{k: c[k] for k in ("id", "hook", "body", "part", "prediction") if k in c} for c in batch]
    prompt = ("너는 로블록스 게임 기획 심사위원이다. 아래 후보마다 '혼자 만드는 MVP 로 출시했을 때 D1 재방문·친구 초대가 "
              "장르 중앙값을 넘을 가능성'을 0~10 정수로 매겨라. 흔하거나 원작과 헷갈리면 낮게. 다른 말 없이 JSON 한 줄만: "
              '{"<id>": <점수>, ...}\n\n' + json.dumps(items, ensure_ascii=False))
    f = Path(tempfile.mktemp(suffix=".txt"))
    f.write_text(prompt, encoding="utf-8")
    try:
        out = subprocess.run([sys.executable, str(ROOT / "harness/ask.py"), who, "--component", "cross-rate", "-f", str(f)],
                             capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL).stdout
    except subprocess.TimeoutExpired:
        return {}
    finally:
        f.unlink(missing_ok=True)
    import re
    for m in reversed(re.findall(r"\{[^{}]*\}", out)):
        try:
            d = json.loads(m)
            return {k: max(0, min(10, int(v))) for k, v in d.items() if isinstance(v, (int, float))}
        except (ValueError, TypeError):
            continue
    return {}


def rate(pool: list[dict]) -> tuple[int, list[str]]:
    """아직 교차 점수가 없는 후보를 여러 AI 가 동시에 매긴다. 여럿이 구리다고 하면 풀에서 뺀다(dropped)."""
    from concurrent.futures import ThreadPoolExecutor
    todo = [c for c in pool if not c.get("picked") and not c.get("dropped") and "votes" not in c]
    if not todo:
        return 0, []
    with ThreadPoolExecutor(len(JUDGES)) as ex:
        res = dict(zip(JUDGES, ex.map(lambda w: ask_one(w, todo), JUDGES)))
    dropped = []
    for c in todo:
        v = {w: r[c["id"]] for w, r in res.items() if c["id"] in r}
        v["claude"] = round(total(c) / 3)
        c["votes"] = v
        bad = sum(1 for x in v.values() if x <= BAD)
        if len(v) >= 3 and bad >= 2 and bad * 2 >= len(v):
            c["dropped"] = "cross:" + ",".join(f"{w}={x}" for w, x in v.items())
            dropped.append(c["id"])
    return len(todo), dropped


def cross_key(c: dict) -> tuple:
    v = sorted(c.get("votes", {}).values()) or [0]
    return (sum(1 for x in v if x >= GOOD), v[len(v) // 2], total(c))


def pick(pool: list[dict], n: int, need_good: int = 0) -> list[dict]:
    """교차 점수(좋다는 AI 수 → 중앙값 → 우리 점수) 순으로, 부품 종류·몸통 동사가 겹치지 않게 n개. 부품 종류가 3가지뿐이라 n>3 이면 동사만 다르게."""
    free = sorted((c for c in pool if not c.get("picked") and not c.get("dropped")), key=cross_key, reverse=True)
    out: list[dict] = []
    for c in free:
        if cross_key(c)[0] < need_good:
            continue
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
        free = [c for c in pool if not c.get("picked") and not c.get("dropped")]
        by = {t: sum(1 for c in free if c["part"]["type"] == t) for t in PART_TYPES}
        print(f"풀 {len(free)}개 남음 / 목표 {cfg.get('pool_target', 100)} · 전체 {len(pool)} · 부품 {by}")
    elif cmd == "rate":
        n, dropped = rate(pool)
        save(pool)
        print(f"교차 심사 {n}개 · 버림 {len(dropped)}개 {dropped}")
    elif cmd == "pick":
        n_rated, dropped = rate(pool)  # 고르기 전에 늘 교차 심사
        if n_rated:
            print(f"교차 심사 {n_rated}개 · 버림 {dropped}", file=sys.stderr)
        n = int(sys.argv[2]) if len(sys.argv) > 2 else int(cfg.get("batch_size", 4))
        live = sum(1 for c in pool if not c.get("picked") and not c.get("dropped"))
        need = 2 if live < int(cfg.get("pool_target", 100)) else 0  # 풀이 덜 찼으면 여럿이 좋다고 한 것만
        got = pick(pool, n, need)
        if len(got) < n:
            print(f"합의된 후보 부족({len(got)}/{n}) — 새 후보부터 채운다(풀 채우기 task)", file=sys.stderr)
            got = []
        ids = {c["id"] for c in got}
        for c in pool:
            if c["id"] in ids:
                c["picked"] = dt.date.today().isoformat()
        save(pool)
        print(json.dumps(got, ensure_ascii=False, indent=1))
    elif cmd == "list":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        for c in sorted((c for c in pool if not c.get("dropped")), key=cross_key, reverse=True)[:n]:
            g, med, _ = cross_key(c)
            print(f"{total(c):2}/30 좋다{g} 중앙{med:2} {'*' if c.get('picked') else ' '} {c['id']:30} [{c['part']['type']}] {c['hook']}")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
