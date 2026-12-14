"""러너 동작 시험 — 가짜 claude 로 돌린다. 실행: python3 -m unittest discover -s tests"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

FAKE_CLAUDE = textwrap.dedent(r'''
    #!/usr/bin/env python3
    import json, os, re, sys
    from pathlib import Path
    args = sys.argv[1:]
    model = args[args.index("--model") + 1]
    prompt = args[-1]
    root = Path.cwd()
    log = root / "fake-calls.log"
    with log.open("a") as f:
        f.write(model + "\n")
    mode = (root / "fake-mode").read_text().strip() if (root / "fake-mode").exists() else "ok"
    if mode == "limit" and model == "build-model":
        print("You've hit your usage limit · resets 3am"); sys.exit(1)
    m = re.search(r"tasks/([^/\s]+)/index\.json", prompt)
    if m:
        p = root / "tasks" / m.group(1) / "index.json"
        d = json.loads(p.read_text())
        ph = next(x for x in d["phases"] if x["status"] != "completed")
        ph["status"] = "completed"
        p.write_text(json.dumps(d))
        game = d.get("game", "g1")
        out = root / ("elsewhere" if mode == "outside" else f"games/{game}")
        out.mkdir(parents=True, exist_ok=True)
        (out / f"work-{m.group(1)}-{ph['phase']}.txt").write_text("done")
        if mode == "break":
            (root / "games" / game / "broken").write_text("1")
        if mode == "human":  # task 가 도는 동안 사람이 하네스를 고쳐 커밋
            import subprocess
            (root / "harness" / f"human-{ph['phase']}.txt").write_text("x")
            subprocess.run(["git", "add", "harness"], cwd=root)
            subprocess.run(["git", "commit", "-q", "-m", "chore: human edit"], cwd=root)
    print(json.dumps({"total_cost_usd": 0.01, "num_turns": 2, "usage": {"input_tokens": 10, "output_tokens": 5}}))
''').lstrip()


class HarnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "harness", self.tmp / "harness")
        cfg = json.loads((REPO / "harness.json").read_text())
        cfg["models"] = {"build": "build-model", "fallback": "fallback-model", "check": "x", "plan": "x", "next_task": "x"}
        cfg["gate"] = {"commands": ["true"], "tests": "if [ -f games/{game}/broken ]; then echo 'FAIL a.spec › breaks'; exit 1; fi; echo '1 passed, 0 failed'",
                       "timeout_sec": 30}
        cfg["phase"] = {"timeout_sec": 30, "max_retries": 1}
        cfg["publish"] = {"after_task": "none"}
        cfg["vmc"] = {"enabled": False}
        cfg["accounts"] = {"main": {"config_dir": ""}}
        (self.tmp / "harness.json").write_text(json.dumps(cfg))
        fake = self.tmp / "fake-claude"
        fake.write_text(FAKE_CLAUDE)
        fake.chmod(0o755)
        self.env = {**os.environ, "CLAUDE_BIN": str(fake)}
        for c in (["git", "init", "-q", "-b", "main"], ["git", "config", "user.email", "t@t"], ["git", "config", "user.name", "t"]):
            subprocess.run(c, cwd=self.tmp, check=True)
        (self.tmp / ".gitignore").write_text(".harness/\nfake-calls.log\nfake-mode\ntasks/*/.start-commit\n")
        (self.tmp / "games/g1").mkdir(parents=True)
        (self.tmp / "games/g1/game.json").write_text(json.dumps({"slug": "g1", "status": "building"}))
        self.make_task("1-first", 2)
        subprocess.run(["git", "add", "-A"], cwd=self.tmp, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.tmp, check=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_task(self, d, n):
        tdir = self.tmp / "tasks" / d
        tdir.mkdir(parents=True)
        (tdir / "index.json").write_text(json.dumps({"task": d, "game": "g1", "phases": [{"phase": i, "name": f"p{i}", "status": "pending"} for i in range(n)]}))
        for i in range(n):
            (tdir / f"phase{i}.md").write_text(f"# phase {i}\n할 일")
        top = self.tmp / "tasks" / "index.json"
        data = json.loads(top.read_text()) if top.exists() else {"tasks": []}
        data["tasks"].append({"id": int(d.split("-")[0]), "name": d, "dir": d, "status": "pending"})
        top.write_text(json.dumps(data))

    def run_task(self, d):
        return subprocess.run([sys.executable, "harness/run.py", "task", d], cwd=self.tmp, env=self.env,
                              capture_output=True, text=True, timeout=120)

    def top_status(self, d):
        return next(t for t in json.loads((self.tmp / "tasks/index.json").read_text())["tasks"] if t["dir"] == d)["status"]

    def metrics(self):
        return [json.loads(l) for l in (self.tmp / ".harness/metrics.jsonl").read_text().splitlines()]

    def test_agy_backend_falls_back_when_pool_exhausted(self):
        """`agy:` 모델은 agy CLI 로 — 몫이 바닥난 답(status≠SUCCESS + quota)이면 다음 대체 모델로 넘어간다."""
        fake = self.tmp / "fake-agy"
        fake.write_text("#!/bin/sh\necho \"$@\" >> agy-calls.log\ncase \"$*\" in *dead*) echo '{\"status\":\"ERROR\",\"response\":\"weekly quota exhausted\"}';; "
                        "*) echo '{\"status\":\"SUCCESS\",\"response\":\"hi\",\"num_turns\":2,\"usage\":{\"input_tokens\":5,\"output_tokens\":7}}';; esac\n")
        fake.chmod(0o755)
        cfg = json.loads((self.tmp / "harness.json").read_text())
        cfg["models"]["fallback"] = ["agy:good"]
        (self.tmp / "harness.json").write_text(json.dumps(cfg))
        r = subprocess.run([sys.executable, "-c", "import sys,json; sys.path.insert(0,'harness'); import run; "
                            "print(json.dumps(run.call_claude('p', 'agy:dead')['meta']))"],
                           cwd=self.tmp, env={**self.env, "AGY_BIN": str(fake)}, capture_output=True, text=True)
        meta = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual((meta["model"], meta["rc"], meta["turns"], meta["out_tokens"]), ("agy:good", 0, 2, 7))
        calls = (self.tmp / "agy-calls.log").read_text()
        self.assertIn("--model dead", calls)
        self.assertIn("--model good --mode auto", calls)

    def test_ask_routes_by_cli_not_name(self):
        """ask.py 는 이름이 아니라 external.<이름>.cmd 의 CLI 로 부른다 — search·second 를 agy 에 걸 수 있다."""
        cfg = json.loads((self.tmp / "harness.json").read_text())
        cfg["external"]["search"] = {"cmd": ["agy", "--mode", "plan"], "model": "gemini-4-hydrogen-high"}
        cfg["external"]["second"] = {"cmd": ["agy", "--mode", "plan"], "model": "claude-opus-5-5-high"}
        (self.tmp / "harness.json").write_text(json.dumps(cfg))
        r = subprocess.run([sys.executable, "-c", "import sys,json; sys.path.insert(0,'harness'); import ask; "
                            "print(json.dumps([ask.build(w, 'q', [])[0] for w in ('search', 'second')]))"],
                           cwd=self.tmp, env=self.env, capture_output=True, text=True)
        search, second = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(search, ["agy", "--mode", "plan", "--model", "gemini-4-hydrogen-high", "-p", "q"])
        self.assertEqual(second, ["agy", "--mode", "plan", "--model", "claude-opus-5-5-high", "-p", "q"])

    def test_burn_rate_ignores_resets(self):
        """burn: 남은 % 가 줄어든 만큼만 센다 — 5시간 초기화로 오른 것은 빼고."""
        (self.tmp / ".harness").mkdir(exist_ok=True)
        rows = [("2026-12-14T10:00:00+09:00", 80), ("2026-12-14T11:00:00+09:00", 70), ("2026-12-14T12:00:00+09:00", 100),
                ("2026-12-14T13:00:00+09:00", 90)]
        (self.tmp / ".harness/metrics.jsonl").write_text("".join(json.dumps({"ts": t, "type": "usage", "src": "agy", "gemini_session": v}) + "\n"
                                                                for t, v in rows))
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0,'harness'); import run, datetime as dt; "
                            "run.now = lambda: dt.datetime.fromisoformat('2026-12-14T13:30:00+09:00'); run.burn(6)"],
                           cwd=self.tmp, env=self.env, capture_output=True, text=True)
        self.assertIn("gemini_session   지금  90% 남음 · 6.7%p/시간 · 13.5시간 뒤 바닥", r.stdout, r.stderr)

    def test_happy_path_completes_and_commits_each_phase(self):
        r = self.run_task("1-first")
        self.assertEqual(self.top_status("1-first"), "completed", r.stdout + r.stderr)
        log = subprocess.run(["git", "log", "--oneline"], cwd=self.tmp, capture_output=True, text=True).stdout
        self.assertIn("phase 0", log)
        self.assertIn("phase 1", log)
        kinds = [m["type"] for m in self.metrics()]
        self.assertEqual(kinds.count("phase"), 2)
        self.assertIn("task", kinds)

    def test_gate_rejects_new_failing_test_then_defers(self):
        (self.tmp / "fake-mode").write_text("break")
        r = self.run_task("1-first")
        self.assertEqual(self.top_status("1-first"), "deferred", r.stdout + r.stderr)
        self.assertIn("새로 깨뜨린 테스트", (self.tmp / "tasks/ATTENTION.md").read_text())
        self.assertIn("이어서 하기", (self.tmp / "tasks/1-first/phase0.md").read_text())
        # 미완성 변경은 main 이 아니라 deferred 브랜치로
        self.assertFalse((self.tmp / "games/g1/broken").exists())
        branches = subprocess.run(["git", "branch"], cwd=self.tmp, capture_output=True, text=True).stdout
        self.assertIn("deferred/1-first", branches)
        self.assertIn("* main", branches)
        files = subprocess.run(["git", "show", "--stat", "deferred/1-first"], cwd=self.tmp, capture_output=True, text=True).stdout
        self.assertIn("broken", files)

    def test_preexisting_failure_does_not_block(self):
        (self.tmp / "games/g1/broken").write_text("1")  # task 시작 전부터 깨져 있음
        r = self.run_task("1-first")
        self.assertEqual(self.top_status("1-first"), "completed", r.stdout + r.stderr)

    def test_edit_outside_own_game_is_rejected(self):
        (self.tmp / "fake-mode").write_text("outside")
        r = self.run_task("1-first")
        self.assertEqual(self.top_status("1-first"), "deferred", r.stdout + r.stderr)
        self.assertIn("범위 밖 수정", (self.tmp / "tasks/ATTENTION.md").read_text())

    def test_human_commit_during_task_is_not_scope_violation(self):
        (self.tmp / "fake-mode").write_text("human")
        r = self.run_task("1-first")
        self.assertEqual(self.top_status("1-first"), "completed", r.stdout + r.stderr)

    def test_refs_tasks_wait_when_judges_out_of_quota(self):
        """심사 목소리(agy Gemini)의 몫이 바닥이면 refs task 는 건너뛰고 게임 구현 task 만 돌린다."""
        self.make_task("2-scout", 1)
        idx = self.tmp / "tasks/2-scout/index.json"
        d = json.loads(idx.read_text()); d["game"] = "refs"; idx.write_text(json.dumps(d))
        cfg = json.loads((self.tmp / "harness.json").read_text())
        cfg["external"]["gemini"] = {"cmd": ["agy"], "model": "gemini-x"}
        cfg["rating"] = {"judges": ["gemini", "second"], "min_judges": 2}
        (self.tmp / "harness.json").write_text(json.dumps(cfg))
        code = ("import sys,json; sys.path.insert(0,'harness'); import run; run.over_cap = lambda m, a: {out}; "
                "print(json.dumps([run.judges_ready(), run.runnable()]))")
        def ask(out):
            r = subprocess.run([sys.executable, "-c", code.format(out=out)], cwd=self.tmp, env=self.env, capture_output=True, text=True)
            return json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(ask("'gemini' in m"), [False, ["1-first"]])
        self.assertEqual(ask("False"), [True, ["1-first", "2-scout"]])

    def test_task_without_game_stops(self):
        idx = self.tmp / "tasks/1-first/index.json"
        d = json.loads(idx.read_text()); d.pop("game"); idx.write_text(json.dumps(d))
        r = self.run_task("1-first")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("game", r.stdout + r.stderr)

    def test_usage_limit_falls_back_to_other_model(self):
        (self.tmp / "fake-mode").write_text("limit")
        r = self.run_task("1-first")
        self.assertEqual(self.top_status("1-first"), "completed", r.stdout + r.stderr)
        calls = (self.tmp / "fake-calls.log").read_text().split()
        self.assertIn("fallback-model", calls)
        self.assertTrue(all(m["model"] == "fallback-model" for m in self.metrics() if m["type"] == "phase"))

    def test_ab_components_off_on_odd_tasks(self):
        sys.path.insert(0, str(self.tmp / "harness"))
        try:
            import importlib
            import run as runmod
            importlib.reload(runmod)
            cfg = {"components": {"x": {"status": "trial", "ab": True}, "y": {"status": "trial", "ab": False},
                                  "z": {"status": "removed"}}}
            (self.tmp / "harness.json").write_text(json.dumps(cfg))
            self.make_task("2-second", 1)
            self.assertEqual(sorted(runmod.components_off("1-first")), ["x", "z"])
            self.assertEqual(runmod.components_off("2-second"), ["z"])
        finally:
            sys.path.pop(0)


class JudgeTest(unittest.TestCase):
    def test_decide_against_benchmark(self):
        sys.path.insert(0, str(REPO / "harness"))
        from judge import DEFAULTS as r, decide
        self.assertEqual(decide({"d1": (0.12, 0.10), "s": (11, 9.8)}, 14, r), "keep")
        self.assertEqual(decide({"d1": (0.08, 0.10), "s": (7, 9.8)}, 14, r), "kill")
        self.assertEqual(decide({"d1": (0.12, 0.10), "s": (7, 9.8)}, 14, r), "hold")
        self.assertEqual(decide({"d1": (0.12, 0.10), "s": (11, 9.8)}, 10, r), "wait")
        self.assertEqual(decide({"d1": (0.12, None), "s": (11, 9.8)}, 20, r), "wait")
        self.assertEqual(decide({"d1": (0.12, None), "s": (11, 9.8)}, 28, r), "no-traffic")


class CandidatesTest(unittest.TestCase):
    def cand(self, i, bg, pg, t, verb, ok=True, ip=True):
        return {"id": i, "hook": "심어서 모으는데 밤에 털린다", "body": {"game": bg, "verb": verb, "stack": "coins"},
                "part": {"game": pg, "type": t, "what": "x"},
                "gates": {g: {"pass": ok, "evidence": "근거 문장이 있다"} for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7")},
                "score": {"d1": 3, "social": 2, "ladder": 2, "show": 1, "novel": 1, "cheap": 1},
                "prediction": {"vs_benchmark": "above", "why": "시계", "first_death": "지루"}, "ip_free": ip}

    def test_gates_ip_duplicates_and_batch_diversity(self):
        sys.path.insert(0, str(REPO / "harness"))
        from candidates import check, pick
        a = self.cand("a", "A", "B", "tension", "plant")
        self.assertEqual(check(a, []), [])
        self.assertTrue(check(self.cand("b", "C", "D", "clock", "dig", ok=False), []))
        self.assertTrue(check(self.cand("c", "C", "D", "clock", "dig", ip=False), []))
        self.assertTrue(check(self.cand("d", "A", "B", "tension", "dig"), [a]))   # 같은 원작 조합
        self.assertTrue(check(self.cand("e", "A", "A", "clock", "dig"), []))      # 같은 원작
        pool = [a, self.cand("f", "C", "D", "tension", "dig"), self.cand("g", "E", "F", "clock", "fish"),
                self.cand("h", "G", "H", "social", "plant"), self.cand("i", "I", "J", "social", "mine")]
        for c in pool:
            c["status"] = "pass"
        got = pick(pool, 4)
        self.assertEqual(len({c["part"]["type"] for c in got}), 3)
        self.assertEqual(len({c["body"]["verb"] for c in got}), len(got))

    def test_rating_decide_rule(self):
        sys.path.insert(0, str(REPO / "harness"))
        import rating as R
        rule = {**R.rubric()["rule"], "hit_bar": 6.0, "peak_margin": 0.5}
        self.assertEqual(R.decide({"a": 6, "b": 6, "c": 7, "d": 6}, 0, rule), "pass")          # 히트작 평균만큼
        self.assertEqual(R.decide({"a": 3.3, "b": 3.7, "c": 3.2, "d": 3.0}, 0, rule), "drop")  # 실패작 대
        self.assertEqual(R.decide({"a": 5.6, "b": 5.6, "c": 6, "d": 5.5}, 0, rule, None, {"clip": 9}), "pass")   # 조금 뒤처져도 튀는 강점
        self.assertEqual(R.decide({"a": 5.6, "b": 5.6, "c": 6, "d": 5.5}, 0, rule, None, {"solo": 9, "first60": 9}), "revise")
        self.assertEqual(R.decide({"a": 5, "b": 5, "c": 5, "d": 5}, 2, rule), "drop")          # 두 번 고쳐도 안 되면
        self.assertEqual(R.wmedian({"a": 4, "b": 6, "c": 6, "d": 8}), 6)
        self.assertEqual(R.wmedian({"a": 4, "b": 6, "c": 5, "d": 8}, {"a": 3}), 4.5)           # 잘 맞힌 AI 가 무겁다

    def test_rescue_strength_with_one_weakness(self):
        sys.path.insert(0, str(REPO / "harness"))
        import rating as R
        rule = R.rubric()["rule"]
        crit = {"first60": 6, "comeback": 2, "depth": 5, "social": 4, "clip": 9, "twist": 6}
        c = {"votes": {"a": 4.2, "b": 4.0, "c": 4.4, "d": 4.1}, "criteria": {j: crit for j in "abcd"}}
        self.assertEqual(R.apply_decision(c, rule), "revise")
        self.assertEqual(set(c["rescue"]["fix"]), {"comeback", "social"})                # 영상 9 는 두고 약점만
        easy = {"votes": c["votes"], "criteria": {j: {**crit, "clip": 5, "first60": 9} for j in "abcd"}}
        R.apply_decision(easy, rule)
        self.assertNotIn("rescue", easy)                                                    # 첫 60초만 높은 건 강점 아님

    def test_rate_revise_and_pick_by_lead(self):
        sys.path.insert(0, str(REPO / "harness"))
        import candidates as C
        import rating as R
        rb = R.rubric()
        good = {c["key"]: 7 for c in rb["criteria"]}
        mid = {c["key"]: 5 for c in rb["criteria"]}
        def fake(who, prompt):
            out = {}
            for cid in ("aa-one", "bb-two", "cc-mid"):
                if cid in prompt:
                    out[cid] = {**(mid if cid == "cc-mid" else good), "weak": "약점"}
            return json.dumps(out)
        pool = [self.cand(i, f"g{n}", f"h{n}", t, v) for n, (i, t, v) in enumerate(
            [("aa-one", "clock", "dig"), ("bb-two", "social", "throw"), ("cc-mid", "tension", "fish")])]
        out = R.rate(pool, asker=fake)
        self.assertEqual(sorted(out["pass"]), ["aa-one", "bb-two"])
        self.assertEqual(out["revise"], ["cc-mid"])
        self.assertNotIn("score", json.dumps(R.blind(pool[0])))                       # 블라인드
        pool[1]["median"] = 7.5                                                         # 히트작 평균보다 더 위인 것부터
        self.assertEqual([c["id"] for c in C.pick(pool, 3)], ["bb-two", "aa-one"])     # 통과작만, 모자라면 비움

    def test_bar_is_hits_judged_in_same_run(self):
        sys.path.insert(0, str(REPO / "harness"))
        import rating as R
        rb = R.rubric()
        keys = [c["key"] for c in rb["criteria"]]
        refs = R.ref_hits()
        self.assertTrue(refs and all(r["id"].startswith("ref-") for r in refs))
        def fake(who, prompt):  # 이번 심사에서는 히트작이 모두 8점 → 7점 후보는 문턱 밑
            out = {r["id"]: {**{k: 8 for k in keys}, "weak": "w"} for r in refs if f'"{r["id"]}"' in prompt}
            if '"aa-one"' in prompt:
                out["aa-one"] = {**{k: 7 for k in keys}, "weak": "w"}
            return json.dumps(out)
        pool = [self.cand("aa-one", "A", "B", "clock", "dig")]
        out = R.rate(pool, asker=fake)
        self.assertEqual(out["bar"], [8.0])
        self.assertEqual(pool[0]["status"], "revise")
        self.assertEqual(pool[0]["bar"], 8.0)

    def test_premortem_variants_adopt_only_clear_gain(self):
        sys.path.insert(0, str(REPO / "harness"))
        import candidates as C
        import rating as R
        rb = R.rubric()
        keys = [c["key"] for c in rb["criteria"]]
        def fake_for(scores):  # scores: {tag: 점수}
            def fake(who, prompt):
                if "1년 뒤" in prompt:
                    return json.dumps({"causes": [{"why": "빈 서버", "criterion": "solo", "fix": "a"}],
                                       "strength": "s", "amplify": "x"})
                return json.dumps({f"aa-one--{t}": {**{k: v for k in keys}, "weak": "w"} for t, v in scores.items()
                                   if f"aa-one--{t}" in prompt})
            return fake
        c = self.cand("aa-one", "A", "B", "clock", "dig")
        c.update(status="pass", median=6.0)
        self.assertEqual(len(R.premortem(c, asker=fake_for({}))), len(R.JUDGES))
        v1, v2 = {**self.cand("aa-one", "A", "B", "clock", "dig"), "hook": "고친 판 하나"}, \
                 {**self.cand("aa-one", "A", "B", "clock", "dig"), "hook": "고친 판 둘"}
        res = R.compare_variants(c, [v1, v2], asker=fake_for({"v0": 6, "v1": 6, "v2": 7}))
        self.assertTrue(res["adopted"])
        self.assertEqual(res["winner"], "v2")
        self.assertEqual(C.adopt(c, res, [v1, v2]), "pass")
        self.assertEqual(c["hook"], "고친 판 둘")
        self.assertEqual(C.need_premortem([c]), [])
        d = self.cand("bb-two", "C", "D", "social", "fish")
        self.assertEqual(C.need_premortem([d]), ["bb-two"])                          # 안 했으면 pick 이 막는다
        same = R.compare_variants(c, [v1], asker=fake_for({"v0": 6, "v1": 6}))       # 흔들림 범위 안이면 원판
        self.assertFalse(same["adopted"])

    def test_gate_stats_and_prune_rule(self):
        sys.path.insert(0, str(REPO / "harness"))
        import candidates as C
        log = Path(tempfile.mkdtemp()) / "gate-stats.jsonl"
        old, C.GATE_LOG = C.GATE_LOG, log
        try:
            for i in range(3):
                c = self.cand(f"x{i}", "A", "B", "clock", "dig")
                if i == 0:
                    c["gates"]["G7"]["pass"] = False
                C.log_gates(c, C.check(c, []))
            C.log_gates(self.cand("x1", "A", "B", "clock", "dig"), [])                     # 같은 후보 다시 넣어도 한 번
            st = C.gate_stats()
        finally:
            C.GATE_LOG = old
        self.assertEqual(st["G7"], {"seen": 3, "caught": 1})
        self.assertEqual(st["G1"], {"seen": 3, "caught": 0})

if __name__ == "__main__":
    unittest.main()

