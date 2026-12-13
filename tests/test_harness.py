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
                "gates": {g: {"pass": ok, "evidence": "근거 문장이 있다"} for g in ("G1", "G2", "G3", "G4", "G5", "G6")},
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
        rule = R.rubric()["rule"]
        self.assertEqual(R.decide({"a": 6, "b": 6, "c": 7, "d": 6}, 0, rule), "pass")      # 첫 MVP 같은 점수
        self.assertEqual(R.decide({"a": 4, "b": 2, "c": 4, "d": 4}, 0, rule), "drop")        # 중앙값 5 미만 → 고치지 않고 버림      # 바닥(4 이하)이 있어 pass 불가 → 고칠 차례
        self.assertEqual(R.decide({"a": 2, "b": 3, "c": 3, "d": 3}, 0, rule), "drop")
        self.assertEqual(R.decide({"a": 5, "b": 6, "c": 5, "d": 6}, 0, rule), "revise")
        self.assertEqual(R.decide({"a": 5, "b": 6, "c": 5, "d": 6}, 2, rule), "drop")      # 두 번 고쳐도 안 되면
        self.assertEqual(R.decide({"a": 9, "b": 9, "c": 9, "d": 4}, 0, rule), "revise")    # 바닥 점수 하나 — 중앙 9 라 고칠 가치    # 바닥 점수
        # 출시 결과를 잘 맞힌 AI 표는 무겁다
        self.assertEqual(R.decide({"a": 6, "b": 6, "c": 5, "d": 5}, 0, rule, {"a": 1.5, "b": 1.5}), "pass")

    def test_rescue_strength_with_one_weakness(self):
        sys.path.insert(0, str(REPO / "harness"))
        import rating as R
        rule = R.rubric()["rule"]
        crit = {"first60": 6, "comeback": 2, "depth": 5, "social": 4, "clip": 9, "twist": 6}
        c = {"votes": {"a": 4.2, "b": 4.0, "c": 4.4, "d": 4.1}, "criteria": {j: crit for j in "abcd"}}
        self.assertEqual(R.apply_decision(c, rule), "revise")                      # 영상 9 강점 → 살림
        self.assertEqual(set(c["rescue"]["fix"]), {"comeback", "social"})
        easy = {"votes": c["votes"], "criteria": {j: {**crit, "clip": 5, "first60": 9} for j in "abcd"}}
        self.assertEqual(R.apply_decision(easy, rule), "drop")                     # 첫 60초만 높은 건 강점으로 안 침
        flat = {"votes": c["votes"], "criteria": {j: {k: 4 for k in crit} for j in "abcd"}}
        self.assertEqual(R.apply_decision(flat, rule), "drop")                     # 강점 없음 → 버림

    def test_rate_revise_and_tourney(self):
        sys.path.insert(0, str(REPO / "harness"))
        import candidates as C
        import rating as R
        rb = R.rubric()
        good = {c["key"]: 7 for c in rb["criteria"]}
        mid = {c["key"]: 5 for c in rb["criteria"]}
        def fake(who, prompt):
            if '"p0"' in prompt:
                return '{"p0": "A"}' if prompt.index("aa-one") < prompt.index("bb-two") else '{"p0": "B"}'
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
        R.tourney(pool, rounds=1, asker=fake)
        self.assertGreater(pool[0]["elo"], 1200)                                       # 두 순서 모두 aa 승
        self.assertEqual([c["id"] for c in C.pick(pool, 3)], ["aa-one", "bb-two"])     # 통과작만, 모자라면 비움

if __name__ == "__main__":
    unittest.main()

