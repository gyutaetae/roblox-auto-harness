#!/usr/bin/env python3
"""후보 심사 — 채점표 교차 심사 · 시작 문턱 · 고쳐서 재심사 · 짝 비교 토너먼트(Elo) · 출시 결과로 보정.

candidates.py 가 부른다(rate · pick · revise-list · tourney · top). 채점표와 눈금은 harness/rubric.json,
실제 출시 결과로 생긴 눈금은 docs/refs/anchors.jsonl(judge.py 가 쓴다).

흐름
1. 심사: 외부 AI 4개(Codex·Grok·Gemini·두 번째 Claude)가 우리 점수·예측·원작 이름을 모른 채,
   채점표 항목마다 0~10 과 약점 한 줄을 낸다. 8개씩 끊고 AI 마다 순서를 섞는다(위치 편향).
   만든 Claude 의 자체 점수는 표에 넣지 않는다(자기 편향). 기록만 남겨 나중에 맞힌 정도를 본다.
2. 결정(rubric.json "rule", 아래 decide 참고 — 실제 성공·실패작 검증 세트로 맞춘 값):
   drop   — 무게 중앙값 4 미만.
   pass   — 중앙값 6 이상, 또는 5 이상이면서 first60 말고 튀는 항목(8 이상)이 있음.
   revise — 중앙값 5 이상이면 고친다. 4~5 는 튀는 강점이 있을 때만(rescue: 약한 항목만 고친다), 아니면 drop. 최대 max_revisions 번, 넘으면 drop.
   검증: `candidates.py validate` — 실제 성공·실패작을 이름 가리고 심사해 규칙이 둘을 가르는지 본다(채점표를 바꾸면 돌린다).
3. 토너먼트: pass 후보끼리만 짝 비교. 같은 짝을 순서 바꿔 두 번 물어 둘 다 같은 쪽이면 승, 엇갈리면 무승부.
   Elo(시작 1200, K=32). pick 은 Elo 순.
4. 보정: judge.py 가 출시 판정을 후보와 anchors.jsonl 에 남기면, 심사 AI 마다 "6점 이상 줬는데 keep 이었나"
   적중률을 세어(3건 이상부터) 표 무게(weight)를 바꾼다. 실제 잘된·망한 우리 게임은 다음 심사의 눈금이 된다.
"""
from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUBRIC = ROOT / "harness" / "rubric.json"
ANCHORS = ROOT / "docs" / "refs" / "anchors.jsonl"
JUDGES = ["codex", "grok", "gemini", "second"]
BATCH = 8


def rubric() -> dict:
    return json.loads(RUBRIC.read_text(encoding="utf-8"))


def anchors() -> list[dict]:
    """눈금: rubric.json 의 실제 사례 + 우리 출시 결과(anchors.jsonl). 우리 것이 더 값지므로 앞에."""
    own = [json.loads(l) for l in ANCHORS.read_text(encoding="utf-8").splitlines() if l.strip()] if ANCHORS.exists() else []
    return own[-6:] + rubric().get("anchors", [])


def blind(c: dict) -> dict:
    """심사에 보여 줄 것만 — 우리 점수·예측·원작 이름은 뺀다(따라가지 않게)."""
    return {"id": c["id"], "hook": c["hook"], "verb": c["body"].get("verb"), "stack": c["body"].get("stack"),
            "part": {"type": c["part"].get("type"), "what": c["part"].get("what")},
            "first_minute": (c.get("gates", {}).get("G2") or {}).get("evidence", ""),
            "similar_games": (c.get("gates", {}).get("G4") or {}).get("evidence", ""),
            "when_alone": (c.get("gates", {}).get("G7") or {}).get("evidence", "")}


def ask(who: str, prompt: str, timeout: int = 1800) -> str:
    f = Path(tempfile.mktemp(suffix=".txt"))
    f.write_text(prompt, encoding="utf-8")
    try:
        return subprocess.run([sys.executable, str(ROOT / "harness/ask.py"), who, "--component", "cross-rate", "-f", str(f)],
                              capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL).stdout
    except subprocess.TimeoutExpired:
        return ""
    finally:
        f.unlink(missing_ok=True)


def parse_json(out: str) -> dict:
    """출력에서 가장 바깥 JSON 객체 하나."""
    s, e = out.find("{"), out.rfind("}")
    while s != -1 and e > s:
        try:
            d = json.loads(out[s:e + 1])
            if isinstance(d, dict):
                return d
        except ValueError:
            pass
        s = out.find("{", s + 1)
    return {}


def score_prompt(items: list[dict], rb: dict) -> str:
    crit = "\n".join(f"- {c['key']}: {c['question']} (0={c['at0']} / 5={c['at5']} / 10={c['at10']})" for c in rb["criteria"])
    anc = "\n".join(f"- {a['name']}: {a['facts']} → 결과: {a['outcome']}" for a in anchors())
    keys = ", ".join(f'"{c["key"]}": n' for c in rb["criteria"])
    return (f"{rb['judge_role']}\n\n채점표(각 0~10 정수):\n{crit}\n\n"
            f"눈금 — 실제로 있었던 일(점수 감각을 여기에 맞춰라. 성공작과 실패작을 떠올려 비교해 매겨라):\n{anc}\n\n"
            "후보마다 항목 점수와, 점수를 가장 깎은 약점 한 줄(고치는 방향 포함)을 낸다. 다른 말 없이 JSON 하나만:\n"
            f'{{"<id>": {{{keys}, "weak": "…"}}, …}}\n\n후보:\n' + json.dumps(items, ensure_ascii=False))


def overall(crit_scores: dict, rb: dict) -> float:
    w = {c["key"]: c["weight"] for c in rb["criteria"]}
    got = {k: v for k, v in crit_scores.items() if k in w and isinstance(v, (int, float))}
    if len(got) < len(w):
        return -1
    return round(sum(w[k] * max(0, min(10, got[k])) for k in w) / sum(w.values()), 1)


def judge_all(cands: list[dict], rb: dict, asker=ask) -> dict:
    """{judge: {id: {crit..., weak, overall}}} — AI 마다 자기 순서로 섞어 8개씩."""
    def one(who: str) -> dict:
        order = cands[:]
        random.shuffle(order)
        res = {}
        chunks = [order[i:i + BATCH] for i in range(0, len(order), BATCH)]
        with ThreadPoolExecutor(min(3, len(chunks)) or 1) as ex:  # 느린 AI(Grok 묶음당 5~10분)도 기다림이 묶음 수만큼 늘지 않게
            outs = list(ex.map(lambda ch: parse_json(asker(who, score_prompt([blind(c) for c in ch], rb))), chunks))
        for d in outs:
            for cid, v in d.items():
                if isinstance(v, dict):
                    o = overall(v, rb)
                    if o >= 0:
                        res[cid] = {**{k: v[k] for k in v if k != "weak"}, "weak": str(v.get("weak", ""))[:200], "overall": o}
        return res
    with ThreadPoolExecutor(len(JUDGES)) as ex:
        return dict(zip(JUDGES, ex.map(one, JUDGES)))


def wmedian(votes: dict, weights: dict | None = None) -> float:
    """무게 중앙값 — 출시 결과를 잘 맞힌 AI 의 표가 더 무겁다(무게 없으면 보통 중앙값). 짝수면 가운데 둘 평균."""
    w = weights or {}
    xs = sorted((x, w.get(j, 1.0)) for j, x in votes.items())
    tot = sum(q for _, q in xs)
    acc, lo, hi = 0.0, None, None
    for x, q in xs:
        acc += q
        if lo is None and acc >= tot / 2:
            lo = x
        if acc > tot / 2:
            hi = x
            break
    return round(((lo if lo is not None else 0) + (hi if hi is not None else lo or 0)) / 2, 2)


def peak(prof: dict, rule: dict) -> float:
    """first60 을 뺀 항목 중 가장 높은 항목 중앙값 — 성공작은 하나가 튄다(검증: 성공 8개 중 7개 ≥7, 실패 6개 모두 ≤5)."""
    return max((v for k, v in prof.items() if k not in rule.get("not_strength", [])), default=0)


def decide(votes: dict, revisions: int, rule: dict, weights: dict | None = None, prof: dict | None = None) -> str:
    """문턱은 실제 히트작에 맞춘다(rule.hit_bar = 이름 가린 히트작 심사 점수의 평균, validate --save 가 갱신).
    pass   : 무게 중앙값 ≥ hit_bar, 또는 hit_bar - peak_margin 이상이면서 튀는 강점(first60·solo 말고 ≥ strong)
    drop   : 4 미만 · revise : 그 사이(4~5 는 rescue 가 있을 때만, apply_decision) · 고치기는 max_revisions 번까지"""
    if len(votes) < rule["min_judges"]:
        return "unrated"
    med = wmedian(votes, weights)
    if med < rule["drop_below"]:
        return "drop"
    bar = rule["hit_bar"]
    if med >= bar or (med >= bar - rule.get("peak_margin", 0) and peak(prof or {}, rule) >= rule["strong"]):
        return "pass"
    return "revise" if revisions < rule["max_revisions"] else "drop"


def profile(c: dict) -> dict:
    """항목별 중앙값(심사 AI 들 사이). {항목: 점수}"""
    per: dict[str, list] = {}
    for d in (c.get("criteria") or {}).values():
        for k, v in d.items():
            if isinstance(v, (int, float)):
                per.setdefault(k, []).append(v)
    return {k: sorted(v)[len(v) // 2] for k, v in per.items()}


def rescue(c: dict, rule: dict) -> dict | None:
    """뚜렷한 강점(항목 중앙값 ≥ strong)이 있는데 약한 항목(≤ weak) 때문에 떨어진 후보 → 그 항목만 고칠 대상.
    전체 평균은 강점 하나를 묻어 버린다(Evade=영상 한 컷, Grow a Garden=다음 날 올 이유)."""
    pr = profile(c)
    strong = {k: v for k, v in pr.items() if v >= rule.get("strong", 8) and k not in rule.get("not_strength", [])}
    weak = {k: v for k, v in pr.items() if v <= rule.get("weak", 4)}
    if strong and 0 < len(weak) <= rule.get("max_fix", 2):  # 약점이 많으면 고치는 게 아니라 다른 게임이 된다
        return {"strength": strong, "fix": weak}
    return None


def apply_decision(c: dict, rule: dict, weights: dict | None = None) -> str:
    st = decide(c["votes"], int(c.get("revisions", 0)), rule, weights, profile(c))
    c["median"] = wmedian(c["votes"], weights)
    if st == "revise":
        r = rescue(c, rule)
        if r:
            c["rescue"] = r  # 강점은 두고 이 항목만 고친다
        elif c["median"] < rule.get("revise_min", 0):
            st = "drop"  # 4~5 는 튀는 강점이 있을 때만 고친다(사람 결정 2026-12-13: 고칠 시간은 5 이상과 강점 있는 것에)
    c["status"] = "new" if st == "unrated" else st
    if st == "pass":
        c.setdefault("elo", 1200)
    return st


VALIDATION = ROOT / "docs" / "refs" / "rubric-validation.json"


def as_cand(i: dict, prefix: str = "") -> dict:
    """검증 세트 한 줄(실제 성공·실패작의 기획 단계 설명) → 심사에 넣을 후보 모양."""
    return {"id": prefix + i["id"], "hook": i["hook"], "body": {"verb": i["verb"], "stack": i["stack"]}, "part": i["part"],
            "gates": {"G2": {"evidence": i["first_minute"]}}}


def ref_hits() -> list[dict]:
    """같은 심사에 섞을 실제 히트작(이름 가림). 심사 AI 는 매번 0.5~1.4점씩 흔들려서(같은 채점표로 다시 재니 히트작 평균
    5.99 → 6.49, 2026-12-13) 다른 날 잰 히트작 평균과 비교하면 문턱이 흔들린다 — 같은 순간에 같이 잰다."""
    if not VALIDATION.exists():
        return []
    return [as_cand(i, "ref-") for i in json.loads(VALIDATION.read_text(encoding="utf-8")) if i.get("truth") == "hit"]


def run_bar(res: dict, refs: list[dict], rule: dict, weights: dict | None = None) -> float:
    """이번 심사에서 같이 잰 히트작들의 무게 중앙값 평균 = 이번 문턱. 히트작을 반 넘게 못 쟀으면 저장된 hit_bar."""
    ms = []
    for r in refs:
        votes = {w: d[r["id"]]["overall"] for w, d in res.items() if r["id"] in d}
        if len(votes) >= rule["min_judges"]:
            ms.append(wmedian(votes, weights))
    if refs and len(ms) * 2 > len(refs):
        top = sorted(ms, reverse=True)
        return round(sum(top[:3]) / 3, 2) if rule.get("hit_bar_mode") == "top3" else round(sum(ms) / len(ms), 2)
    return rule["hit_bar"]


def rate(pool: list[dict], asker=ask) -> dict:
    """심사 안 된(또는 고쳐서 다시 넣은) 후보를 심사하고 status 를 매긴다. 결과 요약을 돌려준다."""
    rb = rubric()
    todo = [c for c in pool if not c.get("picked") and c.get("status") in (None, "new")]
    if not todo:
        return {}
    refs = ref_hits()
    res = judge_all(todo + refs, rb, asker)
    weights = calibrate(pool)
    rule = {**rb["rule"], "hit_bar": run_bar(res, refs, rb["rule"], weights)}
    out: dict[str, list] = {"bar": [rule["hit_bar"]]}
    for c in todo:
        detail = {w: r[c["id"]] for w, r in res.items() if c["id"] in r}
        c["votes"] = {w: d["overall"] for w, d in detail.items()}
        c["criteria"] = {w: {k: v for k, v in d.items() if k not in ("weak", "overall")} for w, d in detail.items()}
        c["weak"] = [f"{w}: {d['weak']}" for w, d in detail.items() if d.get("weak")]
        c.pop("rescue", None)
        c["bar"] = rule["hit_bar"]  # 이 후보를 잰 순간의 히트작 평균
        st = apply_decision(c, rule, weights)
        out.setdefault(st, []).append(c["id"])
    return out


def pair_prompt(pairs: list[tuple[dict, dict]], rb: dict) -> str:
    items = {f"p{i}": {"A": blind(a), "B": blind(b)} for i, (a, b) in enumerate(pairs)}
    anc = "\n".join(f"- {a['name']}: {a['facts']} → 결과: {a['outcome']}" for a in anchors())
    return (f"{rb['judge_role']}\n\n짝마다 '실제로 출시했을 때 플레이어가 더 오래 남고 친구를 더 데려올' 쪽을 고른다. "
            f"판단 기준은 채점표 항목: {', '.join(c['key'] for c in rb['criteria'])}.\n눈금:\n{anc}\n\n"
            '다른 말 없이 JSON 하나만: {"p0": "A"|"B"|"=", …}\n\n' + json.dumps(items, ensure_ascii=False))


def elo_update(ra: float, rb_: float, score_a: float, k: float = 32) -> tuple[float, float]:
    ea = 1 / (1 + 10 ** ((rb_ - ra) / 400))
    return ra + k * (score_a - ea), rb_ + k * ((1 - score_a) - (1 - ea))


def tourney(pool: list[dict], rounds: int = 5, asker=ask) -> int:
    """pass 후보끼리 스위스식 짝 비교. 라운드마다 Elo 가까운 것끼리 짝, 순서 바꿔 두 번. 경기 수를 돌려준다."""
    rb = rubric()
    live = [c for c in pool if c.get("status") == "pass" and not c.get("picked")]
    if len(live) < 2:
        return 0
    games = 0
    for _ in range(rounds):
        live.sort(key=lambda c: (-c.get("elo", 1200), random.random()))
        pairs = [(live[i], live[i + 1]) for i in range(0, len(live) - 1, 2)]
        def one(who: str) -> tuple[dict, dict]:
            fwd = parse_json(asker(who, pair_prompt(pairs, rb)))
            rev = parse_json(asker(who, pair_prompt([(b, a) for a, b in pairs], rb)))
            return fwd, rev
        with ThreadPoolExecutor(len(JUDGES)) as ex:
            results = list(ex.map(one, JUDGES))
        for i, (a, b) in enumerate(pairs):
            for fwd, rev in results:
                f, r = fwd.get(f"p{i}"), rev.get(f"p{i}")
                if f not in ("A", "B", "=") or r not in ("A", "B", "="):
                    continue
                sa = 1.0 if (f == "A" and r == "B") else 0.0 if (f == "B" and r == "A") else 0.5
                a["elo"], b["elo"] = (round(x, 1) for x in elo_update(a.get("elo", 1200), b.get("elo", 1200), sa))
                games += 1
    return games


def calibrate(pool: list[dict]) -> dict:
    """출시 결과(outcome.verdict keep|kill)가 있는 후보로 심사 AI 별 적중률 → 무게. 3건 미만이면 1.0."""
    rule = rubric()["rule"]
    hit: dict[str, list[int]] = {}
    for c in pool:
        v = (c.get("outcome") or {}).get("verdict")
        if v not in ("keep", "kill"):
            continue
        for w, x in (c.get("votes") or {}).items():
            hit.setdefault(w, []).append(int((x >= rule["hit_bar"]) == (v == "keep")))
    return {w: round(0.5 + sum(h) / len(h), 2) if len(h) >= 3 else 1.0 for w, h in hit.items()}


def validate(asker=ask) -> list[dict]:
    """채점표 검증: 실제 성공·실패작(이름을 가린 기획 단계 설명)을 눈금 없이 심사해 규칙이 둘을 가르는지."""
    global anchors
    items = json.loads(VALIDATION.read_text(encoding="utf-8"))
    cands = [as_cand(i) for i in items]
    keep, anchors = anchors, (lambda: [])  # 눈금에 같은 게임이 있으면 정답이 샌다
    try:
        rb = rubric()
        res = judge_all(cands, rb, asker)
    finally:
        anchors = keep
    out = []
    for i in items:
        c = {"votes": {w: r[i["id"]]["overall"] for w, r in res.items() if i["id"] in r},
             "criteria": {w: {k: x for k, x in r[i["id"]].items() if k not in ("weak", "overall")} for w, r in res.items() if i["id"] in r}}
        st = apply_decision(c, rb["rule"]) if c["votes"] else "unrated"
        out.append({"id": i["id"], "truth": i["truth"], "median": c.get("median"), "profile": profile(c), "decision": st})
    return out


# ── 사전부검(pre-mortem) ─────────────────────────────────────────────────────────
# 문턱을 넘어 만들기로 한 후보를, 만들기 전에 "1년 뒤 망했다면 왜?"로 한 번 더 찌른다.
# 1) 심사 AI 4개가 따로(블라인드) 망한 이유 3개 + 이유마다 고치는 길 두 갈래(A/B) + 가장 센 강점 키우는 법을 낸다.
# 2) Claude 가 공통 이유로 갈림길 ≤3개를 만들고, 갈래 조합(최대 2^3=8판)을 후보 모양 그대로 쓴다(강점 키우기는 모든 판에).
# 3) 원판 + 변형판을 같은 심사에 한꺼번에 넣어(같은 눈금·같은 순간) 점수를 비교한다.
#    가장 높은 판이 원판보다 rule.premortem_margin 이상 높을 때만 바꾼다(심사 흔들림에 속지 않게). 아니면 원판 유지.
#    어느 쪽이든 이번에 다시 잰 점수로 상태를 다시 매긴다 — 다시 재서 문턱 밑이면 만들지 않는다.

def premortem_prompt(c: dict, rb: dict) -> str:
    crit = ", ".join(f"{x['key']}({x['question'][:40]})" for x in rb["criteria"])
    return (f"{rb['judge_role']}\n\n이 로블록스 게임을 1~3명이 2주 만에 만들어 출시했다. 1년 뒤 보니 망했다(동접 한 자리, 다음 날 재방문 5% 밑).\n"
            "왜 망했는지 가장 그럴듯한 이유 3개를 낸다 — 빈 서버, 첫 60초, 5~20분 세션, 다음 날 올 이유, 썸네일 한 장, 첫 100명을 어디서 데려오나, "
            f"모바일 조작 같은 '실제로 게임이 죽는 길'에서. 채점표 항목: {crit}.\n"
            "이유마다 서로 다른 고치는 길 두 갈래(A·B — 하나는 작게 고치기, 하나는 구조를 바꾸기)를 낸다. 갈래는 2주 안에 만들 수 있어야 한다.\n"
            "그리고 이 게임에서 가장 센 강점 하나와 그걸 더 키우는 법 하나.\n"
            '다른 말 없이 JSON 하나만: {"causes": [{"why": "…", "criterion": "<항목 key>", "fix_a": "…", "fix_b": "…"}, …], '
            '"strength": "…", "amplify": "…"}\n\n후보:\n' + json.dumps(blind(c), ensure_ascii=False))


def premortem(c: dict, asker=ask) -> dict:
    """{judge: {causes, strength, amplify}} — 답이 빈 AI 는 뺀다."""
    rb = rubric()
    with ThreadPoolExecutor(len(JUDGES)) as ex:
        outs = dict(zip(JUDGES, ex.map(lambda w: parse_json(asker(w, premortem_prompt(c, rb))), JUDGES)))
    return {w: d for w, d in outs.items() if isinstance(d.get("causes"), list) and d["causes"]}


def compare_variants(orig: dict, variants: list[dict], asker=ask, weights: dict | None = None) -> dict:
    """원판과 변형판을 한 심사에 같이 넣어 무게 중앙값을 비교한다. 이긴 판을 돌려준다(원판일 수 있다)."""
    rb = rubric()
    rule = rb["rule"]
    tagged = [{**orig, "id": f"{orig['id']}--v0"}] + [{**v, "id": f"{orig['id']}--v{i + 1}"} for i, v in enumerate(variants)]
    refs = ref_hits()
    res = judge_all(tagged + refs, rb, asker)
    bar = run_bar(res, refs, rule, weights)
    table = []
    for t in tagged:
        detail = {w: r[t["id"]] for w, r in res.items() if t["id"] in r}
        votes = {w: d["overall"] for w, d in detail.items()}
        crit = {w: {k: v for k, v in d.items() if k not in ("weak", "overall")} for w, d in detail.items()}
        ok = len(votes) >= rule["min_judges"]
        table.append({"tag": t["id"].rsplit("--", 1)[1], "votes": votes, "criteria": crit,
                      "weak": [f"{w}: {d['weak']}" for w, d in detail.items() if d.get("weak")],
                      "median": wmedian(votes, weights) if ok else None, "fork": t.get("fork")})
    base = table[0]["median"]
    if base is None:
        return {"table": table, "winner": None, "adopted": False, "bar": bar}  # 원판을 다시 못 쟀으면 비교하지 않는다
    best = max((r for r in table if r["median"] is not None), key=lambda r: r["median"])
    adopted = best["tag"] != "v0" and best["median"] >= base + rule.get("premortem_margin", 0.3)
    win = best if adopted else table[0]
    return {"table": table, "winner": win["tag"], "adopted": adopted, "base": base, "best": best["median"], "bar": bar}
