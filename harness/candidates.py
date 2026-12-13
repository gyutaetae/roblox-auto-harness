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
  python3 harness/candidates.py pick [N]            심사 → 토너먼트 → pass 만 Elo 순으로 묶음 N개(모자라면 비운다).
                                                    고른 것 중 사전부검 안 한 게 있으면 고르지 않고 그 id 를 찍고 exit 4
  python3 harness/candidates.py premortem <id>      사전부검: 심사 AI 4개가 "망했다면 왜" 이유 3개·갈래 A/B·강점 키우기(docs/refs/premortem/<id>.json)
  python3 harness/candidates.py variants <id> <변형판.json>...   원판+변형판(최대 8)을 한 심사로 비교, 0.3 이상 오른 판만 채택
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
GATES = ("G1", "G3", "G5", "G6", "G7")  # 하나라도 실패면 탈락 — 나중에 못 고치거나 위험한 것만. G2(첫 재미)·G4(시장)·G8(모바일 터치)은 채점표(first60·twist)로
PREMORTEM = ROOT / "docs" / "refs" / "premortem"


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
            err.append(f"{g} 통과 아님 — 관문(G1 한 문장·G3 2주 제작·G5 원작과 안 헷갈림·G6 정책·G7 혼자 성립) 하나라도 걸리면 탈락")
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


def need_premortem(got: list[dict]) -> list[str]:
    """만들기로 고른 것 중 사전부검(변형판 비교까지)을 안 끝낸 것."""
    return [c["id"] for c in got if not (c.get("premortem") or {}).get("result")]


KEEP = ("hook", "body", "part", "gates", "score", "prediction", "ip_free", "fork", "strength_plan")


def adopt(c: dict, res: dict, variants: list[dict], weights: dict | None = None) -> str:
    """비교 결과를 후보에 넣는다. 이긴 판(원판일 수 있음)의 이번 점수로 상태를 다시 매긴다."""
    win = next(r for r in res["table"] if r["tag"] == res["winner"])
    prev = c.get("median")
    if res["adopted"]:
        v = variants[int(res["winner"][1:]) - 1]
        c.setdefault("history", []).append({"hook": c["hook"], "votes": c.get("votes"), "weak": c.get("weak"), "why": "사전부검 전 원판"})
        for k in KEEP:
            if k in v:
                c[k] = v[k]
    c["votes"], c["criteria"], c["weak"] = win["votes"], win["criteria"], win["weak"]
    c.pop("rescue", None)
    c["bar"] = res.get("bar")
    c["premortem"] = {**c.get("premortem", {}), "result": {
        "adopted": res["adopted"], "winner": res["winner"], "base": res["base"], "best": res["best"], "bar": res.get("bar"),
        "drift": round(res["base"] - prev, 2) if isinstance(prev, (int, float)) else None,  # 같은 원판을 다시 쟀을 때 흔들림
        "table": [{"tag": r["tag"], "fork": r.get("fork"), "median": r["median"]} for r in res["table"]]}}
    rule = rating.rubric()["rule"]
    return rating.apply_decision(c, {**rule, "hit_bar": res.get("bar") or rule["hit_bar"]}, weights)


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
    elif cmd == "premortem":
        c = next((o for o in pool if o["id"] == sys.argv[2]), None)
        if not c or c.get("status") != "pass":
            print(f"멈춤: {sys.argv[2]} 는 통과(pass) 후보가 아님")
            sys.exit(1)
        got = rating.premortem(c)
        if len(got) < rating.rubric()["rule"]["min_judges"]:
            print(f"멈춤: 사전부검 답이 {len(got)}개뿐 — 다시 돌린다")
            sys.exit(1)
        PREMORTEM.mkdir(parents=True, exist_ok=True)
        f = PREMORTEM / f"{c['id']}.json"
        f.write_text(json.dumps({"id": c["id"], "asked": dt.date.today().isoformat(), "answers": got}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        c["premortem"] = {"asked": dt.date.today().isoformat(), "file": str(f.relative_to(ROOT))}
        save(pool)
        print(json.dumps(got, ensure_ascii=False, indent=1))
    elif cmd == "variants":
        c = next((o for o in pool if o["id"] == sys.argv[2]), None)
        if not c or not (c.get("premortem") or {}).get("asked") or c["premortem"].get("result"):
            print(f"멈춤: {sys.argv[2]} 는 사전부검 질문을 했고 아직 비교 전인 후보가 아님")
            sys.exit(1)
        variants = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[3:]]
        cap = rating.rubric()["rule"].get("max_variants", 8)
        if not 1 <= len(variants) <= cap:
            print(f"탈락: 변형판은 1~{cap}개(갈림길 3개까지 → 2^3)")
            sys.exit(1)
        rest = [o for o in pool if o is not c]
        for i, v in enumerate(variants, 1):
            v["id"] = c["id"]
            err = check(v, rest)
            if err or not str(v.get("fork", "")).strip():
                print(f"탈락: 변형판 {i} — " + " / ".join(err + ([] if str(v.get("fork", "")).strip() else ["fork(어느 갈래 조합인지) 없음"])))
                sys.exit(1)
        weights = rating.calibrate(pool)
        res = rating.compare_variants(c, variants, weights=weights)
        if res["winner"] is None:
            print("멈춤: 원판을 다시 재지 못함(심사 답 부족) — 다시 돌린다")
            sys.exit(1)
        f = ROOT / c["premortem"]["file"]
        d = json.loads(f.read_text(encoding="utf-8"))
        d["compare"] = res
        d["variants"] = variants
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        st = adopt(c, res, variants, weights)
        save(pool)
        for r in res["table"]:
            print(f"{r['tag']:4} {str(r.get('fork') or '원판'):14} 중앙 {r['median']}")
        print(f"{'채택 ' + res['winner'] if res['adopted'] else '원판 유지'} — 원판 {res['base']} · 최고 {res['best']} · 이번 히트작 평균 {res.get('bar')} → 상태 {st}")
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
        need = need_premortem(got)
        if need:  # 만들기 전에 "망했다면 왜"로 한 번 더 — 사전부검·변형판 비교가 끝난 것만 묶음이 된다
            save(pool)
            print("사전부검 먼저: " + " ".join(need) + " — candidates.py premortem <id> → 변형판 → variants <id> …")
            sys.exit(4)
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
