#!/usr/bin/env python3
"""roblox-auto-harness 러너. 표준 라이브러리만 쓴다.

  python3 harness/run.py loop            큐가 빌 때까지 task 를 돌리고, 비면 다음 할 일을 스스로 고른다(멈추지 않음)
  python3 harness/run.py task <dir>      task 하나의 phase 를 끝까지 돌린다
  python3 harness/run.py status          큐·막힌 task·열린 결정 카드
  python3 harness/run.py measure         구성요소(스킬·에이전트)별 실측 비교 — 살릴지 뺄지 판단 근거
  python3 harness/run.py burn [시간]     agy 몫(Gemini / Claude·GPT, 5시간·주간)이 시간당 몇 %p 닳는지·바닥까지 몇 시간

원칙
- 완료 판정은 에이전트가 아니라 러너가 한다: 에이전트가 phase 를 completed 로 적어도
  게이트(린트·빌드·테스트)가 '이 task 가 새로 깨뜨린 테스트' 없이 통과해야 인정한다.
- 막혀도 쉬지 않는다: 재시도를 다 쓰면 그 task 를 미루고(deferred) tasks/ATTENTION.md 에 남긴 뒤 다음으로 간다.
- 사용량 한도: 대체 모델로 한 번 → 그래도 막히면 초기화 시각까지 기다린다.
- 멈추기: tasks/STOP 파일을 만든다(지우면 다시 돈다).
뿌리: greatSumini/cc-system(MIT)의 phase 러너를 다시 쓴 것.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "tasks"
TOP = TASKS / "index.json"
STATE = ROOT / ".harness"
METRICS = STATE / "metrics.jsonl"
LOG = TASKS / "run.log"
ATTENTION = TASKS / "ATTENTION.md"
STOP = TASKS / "STOP"
CONT_MARK = "## 이어서 하기 (러너가 붙임)"
LIMIT_KEYS = ("usage limit", "limit reached", "hit your", "rate_limit", "rate limit", "weekly limit",
              "5-hour limit", "quota", "credit balance", "usage credits", "exhausted")
SECRET_NAME_RE = re.compile(r"(^|/)(\.env(\..+)?|.*\.pem|.*\.key|id_rsa.*|credentials.*\.json|roblox\.json)$")
SECRET_OK_RE = re.compile(r"\.env\.example$")
SECRET_TEXT_RE = re.compile(r"(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                            r"\"apiKey\"\s*:\s*\"[A-Za-z0-9+/=_-]{20,}\")")


# ---------------------------------------------------------------- 기본 도구

def now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def iso() -> str:
    return now().isoformat(timespec="seconds")


def log(msg: str) -> None:
    line = f"[{now().strftime('%m-%d %H:%M')}] {msg}"
    print(line, flush=True)
    TASKS.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def config() -> dict:
    return load(ROOT / "harness.json", {}) or {}


def record(kind: str, **data) -> None:
    STATE.mkdir(exist_ok=True)
    with METRICS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": iso(), "type": kind, **data}, ensure_ascii=False) + "\n")


def sh(cmd: str, timeout: int) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "PATH": f"{Path.home()}/.rokit/bin:{os.environ.get('PATH', '')}"})
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, f"timeout {timeout}s"


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def attention(msg: str) -> None:
    with ATTENTION.open("a", encoding="utf-8") as f:
        f.write(f"- [{now().strftime('%m-%d %H:%M')}] {msg}\n")
    log("ATTENTION: " + msg)


# ---------------------------------------------------------------- 큐

def top() -> dict:
    return load(TOP, {"tasks": []}) or {"tasks": []}


def set_task_status(task_dir: str, status: str, **extra) -> None:
    d = top()
    for t in d["tasks"]:
        if t.get("dir") == task_dir:
            t["status"] = status
            t[f"{status}_at"] = iso()
            t.update(extra)
    save(TOP, d)


def pending_tasks() -> list[str]:
    return [t["dir"] for t in top()["tasks"] if t.get("status") == "pending"]


def judges_ready() -> bool:
    """후보 심사(game "refs" task)에 쓸 목소리가 min_judges 만큼 남았나. 모자라면 refs task 는 미루고 게임 구현만 한다
    (예: Gemini 주간 몫이 바닥 → 심사·검색은 몫이 돌아올 때까지 기다리고, 그동안 밀린 구현을 claude 로)."""
    cfg = config()
    judges = (cfg.get("rating") or {}).get("judges")
    if not judges:
        return True
    rb = load(ROOT / "harness" / "rubric.json", {}) or {}
    need = int((cfg.get("rating") or {}).get("min_judges") or rb.get("rule", {}).get("min_judges", 3))
    b, ok = cfg.get("budget", {}), 0
    for j in judges:
        ext = cfg.get("external", {}).get(j) or {}
        if ext and Path(ext["cmd"][0]).name == "agy":
            ok += not over_cap("agy:" + ext.get("model", ""), "main")
        elif j == "second" and not ext:
            u = claude_usage("second")
            ok += u.get("weekly", 0) < b.get("second_weekly_max", 101) and u.get("session", 0) < b.get("second_session_max", 98)
        else:
            ok += 1
    return ok >= need


def runnable() -> list[str]:
    """지금 돌릴 수 있는 대기 task — 심사 목소리가 모자라면 refs(후보·심사) task 는 뺀다."""
    todo = pending_tasks()
    if todo and not judges_ready():
        todo = [t for t in todo if (load(TASKS / t / "index.json", {}) or {}).get("game") != "refs"]
    return todo


# ---------------------------------------------------------------- 구성요소 실측(A/B)

def components_off(task_dir: str) -> list[str]:
    """task index 의 components_off 를 우선 쓰고, 없으면 ab=true 인 trial 구성요소를 task 번호 홀짝으로 끈다."""
    idx = load(TASKS / task_dir / "index.json", {}) or {}
    if "components_off" in idx:
        return list(idx["components_off"])
    m = re.match(r"(\d+)", task_dir)
    odd = bool(m and int(m.group(1)) % 2)
    comps = config().get("components", {})
    return [k for k, v in comps.items() if v.get("status") == "removed" or (v.get("status") == "trial" and v.get("ab") and odd)]


# ---------------------------------------------------------------- 게임(여러 게임 관리)

GAMES = ROOT / "games"
LIVE = ("building", "live", "kept")  # 접은(killed)·보관(archived) 게임은 검사·탐색에서 뺀다


def task_game(task_dir: str) -> str:
    """task 의 game 필드. 없거나 games/ 에 없는 게임이면 오류 — 다른 게임에 잘못 고치고 배포하는 것을 막는 안전장치."""
    g = (load(TASKS / task_dir / "index.json", {}) or {}).get("game")
    if g in ("packages", "refs") or (g and (GAMES / g / "game.json").exists()):
        return g
    raise SystemExit(f"{task_dir}: index.json 에 game 이 없거나 games/{g}/game.json 이 없음")


def live_games() -> list[str]:
    return sorted(p.parent.name for p in GAMES.glob("*/game.json") if (load(p, {}) or {}).get("status") in LIVE)


def changed_paths(task_dir: Path) -> list[str]:
    """이 task 가 바꾼 파일 — 러너가 이 task 이름으로 만든 커밋 + 아직 커밋 안 된 변경.
    task 가 도는 동안 사람이 하네스를 고쳐 커밋해도 이 task 의 범위 위반으로 세지 않는다."""
    start = (task_dir / ".start-commit").read_text().strip() if (task_dir / ".start-commit").exists() else "HEAD"
    own = git("log", "--format=", "--name-only", "--fixed-strings", f"--grep=({task_dir.name})", f"{start}..HEAD").stdout.split()
    tracked = own + git("diff", "--name-only", "HEAD").stdout.split()
    untracked = git("ls-files", "--others", "--exclude-standard").stdout.split()
    return sorted(set(tracked + untracked))


def scope_violation(game: str, task_dir: Path) -> str | None:
    """game task 는 자기 게임 폴더(+tasks·decisions·docs)만, packages task 는 packages 만 고친다."""
    allowed = ("tasks/", "decisions/", "docs/refs/")
    own = {"packages": "packages/", "refs": "docs/refs/"}.get(game, f"games/{game}/")
    bad = [p for p in changed_paths(task_dir) if not p.startswith(own) and not p.startswith(allowed)]
    return ("범위 밖 수정(" + own + " 밖): " + ", ".join(bad[:6])) if bad else None


# ---------------------------------------------------------------- 게이트(러너가 완료를 판정)

def failing_tests(game: str = "example") -> set[str] | None:
    cmd = config().get("gate", {}).get("tests", "").replace("{game}", game)
    if not cmd:
        return set()
    rc, out = sh(cmd, int(config().get("gate", {}).get("timeout_sec", 900)))
    fails = {ln.strip()[5:].strip() for ln in out.splitlines() if ln.strip().startswith("FAIL ")}
    if rc != 0 and not fails:
        if "0개" in out or "passed" not in out:
            return None  # 러너 자체가 안 돌았다
        fails.add("(테스트 러너 비정상 종료)")
    return fails


def gate_games(game: str) -> list[str]:
    """packages 를 고치면 살아 있는 모든 게임을 다시 검사한다."""
    return live_games() if game == "packages" else [] if game == "refs" else [game]


def all_failing(game: str) -> set[str] | None:
    out: set[str] = set()
    for g in gate_games(game):
        f = failing_tests(g)
        if f is None:
            return None
        out |= {f"{g}: {x}" for x in f}
    return out


def test_baseline(task_dir: Path) -> set[str]:
    f = task_dir / ".test-baseline.json"
    data = load(f)
    if isinstance(data, list):
        return set(data)
    base = all_failing(task_game(task_dir.name)) or set()
    save(f, sorted(base))
    return base


def scan_secrets() -> list[str]:
    r = git("status", "--porcelain", "-z", "--untracked-files=all")
    hits = []
    for entry in r.stdout.split("\0"):
        if len(entry) < 4 or "D" in entry[:2]:
            continue
        rel = entry[3:]
        if SECRET_NAME_RE.search(rel) and not SECRET_OK_RE.search(rel):
            hits.append(f"{rel} (비밀값 파일 이름)")
            continue
        p = ROOT / rel
        try:
            if p.is_file() and p.stat().st_size < 2_000_000 and SECRET_TEXT_RE.search(p.read_text(encoding="utf-8", errors="ignore")):
                hits.append(f"{rel} (비밀값 패턴)")
        except OSError:
            pass
    return hits


def gate(task_dir: Path) -> str | None:
    """통과하면 None, 실패하면 이유."""
    hits = scan_secrets()
    if hits:
        return "비밀값 의심: " + "; ".join(hits[:5])
    game = task_game(task_dir.name)
    bad = scope_violation(game, task_dir)
    if bad:
        return bad
    g = config().get("gate", {})
    for name in gate_games(game):
        for cmd in g.get("commands", []):
            cmd = cmd.replace("{game}", name)
            rc, out = sh(cmd, int(g.get("timeout_sec", 900)))
            if rc != 0:
                return f"`{cmd}` 실패(exit {rc}): " + "\n".join(out.strip().splitlines()[-8:])[-700:]
    now_fail = all_failing(game)
    if now_fail is None:
        return "테스트 러너가 돌지 않았거나 실행한 테스트가 0개"
    new = sorted(now_fail - test_baseline(task_dir))
    if new:
        return "이 task 가 새로 깨뜨린 테스트: " + "; ".join(new[:6])
    return None


# ---------------------------------------------------------------- claude 호출

def claude_cmd(model: str, prompt: str) -> list[str]:
    """모델 이름이 `agy:` 로 시작하면 Antigravity CLI(agy — 구글 구독으로 Gemini·Claude 를 돌린다), 아니면 claude CLI."""
    if model.startswith("agy:"):
        return [os.environ.get("AGY_BIN", "agy"), "-p", prompt, "--model", model[4:], "--mode", "auto",
                "--dangerously-skip-permissions", "--output-format", "json"]
    return [os.environ.get("CLAUDE_BIN", "claude"), "-p", "--dangerously-skip-permissions",
            "--model", model, "--output-format", "json", prompt]


def agy_usage() -> dict:
    """agy 구독의 남은 몫(%) — {"gemini": {"weekly": 73, "session": 59}, "claude": {…}}. 못 읽으면 {}."""
    if os.environ.get("AGY_BIN"):  # 가짜 agy(테스트)
        return {}
    hit = _USAGE.get("agy")
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    try:
        txt = subprocess.run(["agy", "usage"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return hit[1] if hit else {}
    out: dict = {}
    for line in txt.splitlines():
        m = re.match(r"(Gemini|Claude)\b.*?\t(Weekly|Five Hour) Limit Remaining\t(\d+)%", line)
        if m:
            out.setdefault(m.group(1).lower(), {})["weekly" if m.group(2) == "Weekly" else "session"] = int(m.group(3))
    _USAGE["agy"] = (time.time(), out)
    if out:  # 몫이 얼마나 빨리 닳는지 재려고 10분마다 남긴다(run.py burn)
        record("usage", src="agy", **{f"{k}_{w}": v for k, p in out.items() for w, v in p.items()})
    return out


def over_cap(model: str, account: str) -> bool:
    """이 모델의 몫이 상한에 닿았나 — claude 는 모델별 주간 한도(budget.model_weekly_max),
    agy 는 모델 묶음(Gemini / Claude·GPT)의 남은 몫이 budget.agy_min_left(%) 밑이거나 5시간 몫이 바닥."""
    b = config().get("budget", {})
    if model.startswith("agy:"):
        pool = agy_usage().get("gemini" if "gemini" in model else "claude", {})
        return pool.get("weekly", 100) < b.get("agy_min_left", 10) or pool.get("session", 100) < 2
    cap = b.get("model_weekly_max")
    return bool(cap) and any(k in model.lower() and v >= cap for k, v in claude_usage(account).items()
                             if k not in ("weekly", "session", "resets"))


def account_env(account: str) -> dict:
    acc = config().get("accounts", {}).get(account, {})
    env = dict(os.environ)
    if acc.get("config_dir"):
        env["CLAUDE_CONFIG_DIR"] = os.path.expanduser(acc["config_dir"])
    return env


_USAGE: dict[str, tuple[float, dict]] = {}


def claude_usage(account: str = "main") -> dict:
    """구독 사용량(%) — {"weekly": 44.4, "fable": 44.7, "session": 12.0, "resets": "…"}. 로그인 토큰으로 Anthropic 사용량 API.
    못 읽으면 {} (그때는 막지 않는다 — 한도에 닿으면 call_claude 가 원래대로 기다린다)."""
    import urllib.request
    if os.environ.get("CLAUDE_BIN"):  # 가짜 claude(테스트)면 구독 사용량이 없다
        return {}
    hit = _USAGE.get(account)
    if hit and time.time() - hit[0] < 600:  # 10분 안에 다시 묻지 않는다(자주 물으면 429)
        return hit[1]
    d = config().get("accounts", {}).get(account, {}).get("config_dir") or os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"
    try:
        tok = json.loads(Path(os.path.expanduser(d), ".credentials.json").read_text())["claudeAiOauth"]["accessToken"]
        req = urllib.request.Request("https://api.anthropic.com/api/oauth/usage",
                                     headers={"Authorization": "Bearer " + tok, "anthropic-beta": "oauth-2025-04-20"})
        r = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception:  # noqa: BLE001 — 못 읽으면 마지막으로 읽은 값(없으면 막지 않는다)
        return hit[1] if hit else {}
    out: dict = {}
    for lim in r.get("limits") or []:
        name = (((lim.get("scope") or {}).get("model") or {}).get("display_name") or "").lower()
        key = {"weekly_all": "weekly", "session": "session"}.get(lim.get("kind"), name if lim.get("kind") == "weekly_scoped" else "")
        if key:
            out[key] = float(lim.get("percent_precise") or lim.get("percent") or 0)
            if key == "weekly":
                out["resets"] = lim.get("resets_at")
    _USAGE[account] = (time.time(), out)
    return out


def budget_wait() -> int:
    """메인 계정 주간 사용량이 budget.main_weekly_max(%) 이상이면 새 작업을 시작하지 않는다 — 사람이 쓸 몫을 남긴다.
    기다릴 초(0 = 진행)."""
    cfg = config()
    cap = cfg.get("budget", {}).get("main_weekly_max")
    if not cap or all(str(m).startswith("agy:") for k, m in cfg.get("models", {}).items() if k != "fallback"):
        return 0  # 러너가 claude 구독을 안 쓰면 막을 이유가 없다
    u = claude_usage("main")
    if u.get("weekly", 0) < cap:
        return 0
    try:
        left = int((dt.datetime.fromisoformat(u["resets"]) - dt.datetime.now(dt.timezone.utc)).total_seconds())
    except (KeyError, TypeError, ValueError):
        left = 3600
    log(f"사용량 상한: 메인 주간 {u['weekly']:.0f}% ≥ {cap}% — 새 작업 멈춤(초기화까지 {max(left, 0) // 3600}시간)")
    return max(600, min(left + 120, 3600))  # 한 시간마다 다시 본다


def hit_limit(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in LIMIT_KEYS) and ("limit" in t or "quota" in t or "credit" in t)


def reset_wait_sec(text: str) -> int:
    m = re.search(r"resets? (?:at )?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", text.lower())
    if not m:
        return 30 * 60
    h = int(m.group(1)) % 12 + (12 if m.group(3) == "pm" else 0)
    t = now().replace(hour=h, minute=int(m.group(2) or 0), second=0, microsecond=0)
    if t <= now():
        t += dt.timedelta(days=1)
    return int((t - now()).total_seconds()) + 180


def call_claude(prompt: str, model: str, account: str = "main", timeout: int = 3600) -> dict:
    """claude -p 한 번. 한도면 대체 모델 → 그래도 한도면 초기화까지 기다렸다 다시. 결과 dict(+meta)."""
    fb = config().get("models", {}).get("fallback", "claude-opus-5-5")
    models = [model] + [f for f in ([fb] if isinstance(fb, str) else fb) if f != model]
    models.sort(key=lambda m: over_cap(m, account))  # 몫이 상한에 닿은 모델은 뒤로(대체 모델부터)
    last = ""
    while True:
        for m in models:
            t0 = time.time()
            try:
                r = subprocess.run(claude_cmd(m, prompt), cwd=ROOT, capture_output=True, text=True,
                                   timeout=timeout, env=account_env(account))
                out, rc = (r.stdout or "") + (r.stderr or ""), r.returncode
            except subprocess.TimeoutExpired as e:
                out, rc = f"timeout {timeout}s " + str(e.stdout or "")[-500:], 124
            meta = {"model": m, "account": account, "rc": rc, "seconds": round(time.time() - t0)}
            try:
                j = json.loads(r.stdout) if rc != 124 else {}
                meta.update(cost_usd=j.get("total_cost_usd"), turns=j.get("num_turns"),
                            in_tokens=(j.get("usage") or {}).get("input_tokens"),
                            out_tokens=(j.get("usage") or {}).get("output_tokens"))
                if m.startswith("agy:") and j.get("status") not in (None, "SUCCESS") and rc == 0:
                    rc = meta["rc"] = 1  # agy 는 실패해도 0 으로 끝날 수 있다
            except (ValueError, NameError):
                pass
            if hit_limit(out) and rc != 0:
                log(f"  {m}({account}) 사용량 한도")
                last = out
                continue
            return {"rc": rc, "text": out, "meta": meta}
        wait = reset_wait_sec(last)
        log(f"  모든 모델 한도 — {wait // 60}분 기다림")
        time.sleep(wait)


# ---------------------------------------------------------------- phase·task 실행

PREAMBLE = """당신은 {project} 의 개발자다. 아래 phase 하나만 한다.
규칙:
1. CLAUDE.md 와 phase 파일이 적은 문서의 '그 절'만 읽는다. 게임의 기준은 그 게임의 game.md(게임 한 장)다 — 흔한 기본값으로 빈칸을 채우지 마라. 문서에 없으면 지어내지 말고 index.json note 에 '가설'로 남긴다.
2. phase 의 완료 조건을 직접 확인하고 tasks/{task_dir}/index.json 의 이 phase status 를 completed 또는 error(+error_message) 로 바꾼다. 러너가 그 뒤에 린트·빌드·테스트로 다시 판정한다 — 테스트를 끄거나 느슨하게 만들어 통과시키지 마라.
3. phase 에 적힌 것만 한다. 사용자 결정이 필요하면 멈추지 말고 추천값으로 진행한 뒤 decisions/ 에 결정 카드를 남긴다(docs/templates/decision-card.md).
4. 출력은 줄여서 본다(`... 2>&1 | tail -30`). 같은 파일을 통째로 다시 읽지 않는다.
5. 커밋은 러너가 한다. 너는 커밋하지 마라.
{vmc}{off}
--- phase 내용 ---
"""


def preamble(task_dir: str, off: list[str]) -> str:
    game = task_game(task_dir)
    where = "이 task 의 게임: " + {
        "packages": "packages/(공용) — 살아 있는 모든 게임의 테스트로 다시 검사된다. 저장 데이터 형식은 예전 것과 호환되게.\n",
        "refs": "docs/refs/(조사·후보) — 이 폴더만 고친다. 게임 코드는 만지지 않는다.\n",
    }.get(game, f"games/{game}/ — 이 폴더만 고친다(다른 게임·packages/ 수정은 러너가 막는다). 기준 문서는 games/{game}/game.md.\n")
    vmc = ""
    vflag = config().get("vmc", {}).get("enabled", "auto")
    if vflag is True or (vflag == "auto" and subprocess.run(["sh", "-c", "command -v vmc-harness"], capture_output=True).returncode == 0):
        vmc = "6. VMC 가드: 첫 편집 전에 `vmc-harness declare --intent \"<한 줄 목표>\" --scope \"<경로,경로>\"` 를 한 번 실행한다.\n"
    offs = f"이번 task 에서 꺼 둔 구성요소(실측 비교용, 쓰지 마라): {', '.join(off)}\n" if off else ""
    return where + PREAMBLE.format(project=config().get("project", "game"), task_dir=task_dir, vmc=vmc, off=offs)


def add_continuation(phase_file: Path, reason: str) -> None:
    t = phase_file.read_text(encoding="utf-8")
    note = (f"\n\n{CONT_MARK}\n이전 시도가 끝나지 못했다 — 이유: {reason[:900]}\n"
            "`git status`·`git diff` 로 이미 한 일을 먼저 보고, 처음부터 다시 하지 말고 빠진 것만 마저 한다.\n")
    if CONT_MARK in t:
        t = t[: t.index(CONT_MARK) - 2]
    phase_file.write_text(t + note, encoding="utf-8")


def commit(msg: str) -> None:
    git("add", "-A")
    if git("diff", "--cached", "--quiet").returncode != 0:
        git("commit", "-q", "-m", msg)


def park_wip(task_dir: str, n: int) -> str | None:
    """미완성 코드 변경을 deferred/<task> 브랜치에 커밋해 두고 main 작업 트리는 마지막 커밋으로 되돌린다.
    tasks/ 기록(상태·이어서 하기 메모)은 main 에 남긴다."""
    if not git("status", "--porcelain", "--", ".", ":(exclude)tasks").stdout.strip():
        return None
    branch = f"deferred/{task_dir}"
    cur = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    git("stash", "push", "-u", "-m", f"park-{task_dir}", "--", ".", ":(exclude)tasks")
    git("branch", "-f", branch, cur)
    git("checkout", "-q", branch)
    git("stash", "pop", "-q")
    git("add", "-A", "--", ".", ":(exclude)tasks")
    git("commit", "-q", "-m", f"wip({task_dir}): phase {n} 미완성(미룸)")
    git("checkout", "-q", cur)
    return branch


def run_task(task_dir: str) -> str:
    """'completed' | 'deferred'"""
    tdir = TASKS / task_dir
    ipath = tdir / "index.json"
    cfg = config()
    max_retries = int(cfg.get("phase", {}).get("max_retries", 3))
    off = components_off(task_dir)
    game = task_game(task_dir)
    if not (tdir / ".start-commit").exists():
        (tdir / ".start-commit").write_text(git("rev-parse", "HEAD").stdout.strip())
    test_baseline(tdir)
    commit(f"docs({task_dir}): plan")
    log(f"{task_dir}: 시작 game={game} (꺼 둔 구성요소: {off or '없음'})")
    retries: dict[int, int] = {}
    while True:
        if STOP.exists():
            log("STOP 파일 — 멈춤")
            sys.exit(0)
        idx = load(ipath)
        phase = next((p for p in idx["phases"] if p["status"] != "completed"), None)
        if phase is None:
            set_task_status(task_dir, "completed")
            record("task", task=task_dir, result="completed", retries=sum(retries.values()), off=off,
                   playtest=idx.get("playtest"), cards=len(list((ROOT / "decisions").glob(f"{task_dir}*.md"))))
            log(f"{task_dir}: 완료")
            return "completed"
        n = phase["phase"]
        pfile = tdir / f"phase{n}.md"
        model = phase.get("model") or idx.get("model") or "build"
        account = phase.get("account", "main")
        if account != "main":
            model = cfg.get("accounts", {}).get(account, {}).get("model", model)
        model = cfg.get("models", {}).get(model, model)  # 역할 이름(build·check…)이나 옛 모델 이름 → harness.json models 의 실제 모델
        timeout = int(phase.get("timeout_sec") or cfg.get("phase", {}).get("timeout_sec", 3600))
        log(f"{task_dir} phase {n} {phase.get('name', '')}: {model}/{account}")
        res = call_claude(preamble(task_dir, off) + pfile.read_text(encoding="utf-8"), model, account, timeout)
        save(tdir / f"phase{n}-output.json", {"rc": res["rc"], "meta": res["meta"], "tail": res["text"][-4000:]})
        phase = next(p for p in load(ipath)["phases"] if p["phase"] == n)
        reason = None
        if phase["status"] == "completed":
            reason = gate(tdir)
            if reason is None:
                commit(f"feat({task_dir}): phase {n} — {phase.get('name', '')}")
                record("phase", task=task_dir, phase=n, status="completed", retries=retries.get(n, 0), off=off, **res["meta"])
                continue
            log(f"  게이트 실패: {reason[:200]}")
        elif phase["status"] == "error":
            reason = phase.get("error_message", "error")
        else:
            reason = f"index.json 을 갱신하지 못하고 끝남(rc={res['rc']})"
        retries[n] = retries.get(n, 0) + 1
        record("phase", task=task_dir, phase=n, status="retry", reason=reason[:300], off=off, **res["meta"])
        if retries[n] > max_retries:
            set_task_status(task_dir, "deferred", reason=reason[:300])
            record("task", task=task_dir, result="deferred", retries=sum(retries.values()), off=off)
            branch = park_wip(task_dir, n)
            attention(f"{task_dir} phase {n} 를 {max_retries}번 넘게 못 끝내 미룸 — {reason[:300]}"
                      + (f" (미완성 변경은 브랜치 {branch})" if branch else ""))
            commit(f"chore({task_dir}): deferred at phase {n}")
            return "deferred"
        d = load(ipath)
        for p in d["phases"]:
            if p["phase"] == n:
                p["status"] = "pending"
                p.pop("error_message", None)
        save(ipath, d)
        add_continuation(pfile, reason)
        log(f"  다시 시도 {retries[n]}/{max_retries}")


# ---------------------------------------------------------------- 다음 할 일 고르기 + 계획

def auto_tasks_today() -> int:
    today = now().date().isoformat()
    n = 0
    for line in (METRICS.read_text(encoding="utf-8").splitlines() if METRICS.exists() else []):
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("type") == "next" and j.get("ts", "").startswith(today) and j.get("created"):
            n += 1
    return n


def choose_and_plan() -> bool:
    """큐가 비었을 때: next-task 스킬로 고르고 plan-and-build 스킬로 task 를 만든다. 만들었으면 True."""
    cfg = config()
    before = {t["dir"] for t in top()["tasks"]}
    fails: set[str] = set()
    for g in live_games():
        fails |= {f"{g}: {x}" for x in (failing_tests(g) or set())}
    STATE.mkdir(exist_ok=True)
    (STATE / "failing-tests.txt").write_text("\n".join(sorted(fails or [])), encoding="utf-8")
    inbox = ROOT / cfg.get("loop", {}).get("inbox", "tasks/inbox.md")
    has_inbox = inbox.exists() and any(l.strip().startswith("- ") for l in inbox.read_text(encoding="utf-8").splitlines())
    if not fails and not has_inbox and auto_tasks_today() >= int(cfg.get("loop", {}).get("max_auto_tasks_per_day", 6)):
        log("오늘 스스로 만든 task 상한 — 쉼")
        return False
    log("큐 비었음 → 다음 할 일 고르기")
    note = "" if judges_ready() else (
        "\n\n[러너 알림] 지금은 심사 목소리가 모자라다(rating.judges 의 몫 바닥). 후보 심사·사전부검·스카우트처럼 "
        "game \"refs\" 인 일은 고르지 말고, 게임 구현(미룬 task 이어 하기·이미 고른 게임의 다음 조각)만 고른다.")
    r = call_claude("`.claude/skills/next-task/SKILL.md` 를 읽고 그대로 따른다(헤드리스 — 사람에게 묻지 않는다)." + note,
                    cfg.get("models", {}).get("next_task", "claude-opus-5-5"))
    choice = load(TASKS / "next.json", {}) or {}
    if not choice.get("goal"):
        record("next", created=False, why=r["text"][-300:])
        log("고를 일이 없음(또는 사람 결정 대기)")
        return False
    log(f"고름: {choice['goal'][:120]} ({choice.get('source')})")
    call_claude("`.claude/skills/plan-and-build/SKILL.md` 를 읽고 그대로 따라 아래 목표의 task 를 만든다(헤드리스 — 사람에게 묻지 않는다, "
                "phase 실행은 하지 마라 — 러너가 한다).\n\n목표:\n" + json.dumps(choice, ensure_ascii=False, indent=1),
                cfg.get("models", {}).get("plan", "claude-fable-5-2"))
    created = [t["dir"] for t in top()["tasks"] if t["dir"] not in before]
    record("next", created=bool(created), source=choice.get("source"), goal=choice["goal"][:200], tasks=created)
    (TASKS / "next.json").unlink(missing_ok=True)
    commit("docs: plan " + ", ".join(created) if created else "docs: next-task notes")
    return bool(created)


def after_task(task_dir: str) -> None:
    cfg = config().get("publish", {})
    idx = load(TASKS / task_dir / "index.json", {}) or {}
    kind = cfg.get("after_task", "saved")
    if kind == "none":
        return
    if cfg.get("auto_published") and idx.get("playtest") == "pass":
        kind = "published"
    game = task_game(task_dir)
    if game in ("packages", "refs"):
        return  # 공용 코드·조사 문서는 배포하지 않는다
    rc, out = sh(f"python3 harness/publish.py --game {game} --{kind}", 600)
    log(f"  배포({kind}): " + out.strip().splitlines()[-1][:200] if out.strip() else f"  배포({kind}) rc={rc}")


def loop() -> None:
    log("loop 시작")
    while True:
        if STOP.exists():
            log("STOP 파일 — 대기")
            time.sleep(60)
            continue
        wait = budget_wait()
        if wait:
            time.sleep(wait)
            continue
        todo = runnable()
        if todo:
            if run_task(todo[0]) == "completed":
                after_task(todo[0])
            continue
        if not choose_and_plan() or not runnable():  # 심사 못 하는 refs task 만 생겼으면 다시 고르지 말고 쉰다
            time.sleep(int(config().get("loop", {}).get("idle_sleep_sec", 1800)))


# ---------------------------------------------------------------- 보기

def status() -> None:
    for t in top()["tasks"]:
        print(f"{t.get('status', '?'):10} {t['dir']}  {t.get('reason', '')[:80]}")
    cards = sorted(p.name for p in (ROOT / "decisions").glob("*.md") if "status: open" in p.read_text(encoding="utf-8"))
    print(f"\n열린 결정 카드 {len(cards)}개: " + ", ".join(cards))
    if ATTENTION.exists():
        print("\nATTENTION:\n" + "\n".join(ATTENTION.read_text(encoding="utf-8").splitlines()[-10:]))
    print("\nSTOP 켜짐" if STOP.exists() else "\n러너 동작 중(또는 대기)")


def measure() -> None:
    """구성요소별로 켠 task 와 끈 task 를 비교한다. 표본이 적으면 판정하지 않는다."""
    rows = [json.loads(l) for l in METRICS.read_text(encoding="utf-8").splitlines() if l.strip()] if METRICS.exists() else []
    tasks = [r for r in rows if r["type"] == "task"]
    phases = [r for r in rows if r["type"] == "phase"]
    cost: dict[str, float] = {}
    secs: dict[str, int] = {}
    for p in phases:
        cost[p["task"]] = cost.get(p["task"], 0) + float(p.get("cost_usd") or 0)
        secs[p["task"]] = secs.get(p["task"], 0) + int(p.get("seconds") or 0)

    def stat(ts: list[dict]) -> str:
        if not ts:
            return "표본 없음"
        done = sum(1 for t in ts if t["result"] == "completed")
        return (f"n={len(ts)} 완료율 {done / len(ts):.0%} · 재시도 {sum(t['retries'] for t in ts) / len(ts):.1f} · "
                f"비용 ${sum(cost.get(t['task'], 0) for t in ts) / len(ts):.2f} · "
                f"시간 {sum(secs.get(t['task'], 0) for t in ts) / len(ts) / 60:.0f}분 · "
                f"결정카드 {sum(t.get('cards', 0) for t in ts) / len(ts):.1f}")

    print(f"전체: {stat(tasks)}")
    asks = [r for r in rows if r["type"] == "ask"]
    for name, c in config().get("components", {}).items():
        on = [t for t in tasks if name not in t.get("off", [])]
        offs = [t for t in tasks if name in t.get("off", [])]
        used = sum(1 for a in asks if a.get("component") == name)
        print(f"\n[{name}] ({c.get('status')}, 호출 {used}회)\n  켬: {stat(on)}\n  끔: {stat(offs)}")
        if len(on) >= 3 and len(offs) >= 3:
            print("  → 판정 가능: 켬이 완료율·재시도·결정카드에서 나쁘지 않고 비용 증가가 이득보다 작으면 keep, 아니면 remove")
        else:
            print("  → 표본 부족(각 3개 이상 필요) — trial 유지")


def burn(hours: float = 6) -> None:
    """agy 몫이 얼마나 빨리 닳나 — 최근 N시간 usage 기록에서 시간당 %p 감소(초기화로 오른 것은 뺀다), 지금 속도면 바닥까지 몇 시간,
    그동안 어느 모델이 몇 분 돌았나."""
    since = (now() - dt.timedelta(hours=hours)).isoformat(timespec="seconds")
    rows, runs = [], {}
    for line in (METRICS.read_text(encoding="utf-8").splitlines() if METRICS.exists() else []):
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("ts", "") < since:
            continue
        if j.get("type") == "usage" and j.get("src") == "agy":
            rows.append(j)
        elif j.get("type") in ("phase", "ask"):
            m = j.get("model") or j.get("who") or "?"
            runs[m] = runs.get(m, 0) + int(j.get("seconds") or 0)
    if len(rows) < 2:
        print(f"최근 {hours}시간 usage 기록이 2개 미만 — 루프가 더 돌아야 잴 수 있다")
        return
    span = (dt.datetime.fromisoformat(rows[-1]["ts"]) - dt.datetime.fromisoformat(rows[0]["ts"])).total_seconds() / 3600
    for k in sorted({k for r in rows for k in r if k.endswith(("_weekly", "_session"))}):
        vals = [r[k] for r in rows if k in r]
        used = sum(max(0, a - b) for a, b in zip(vals, vals[1:]))
        rate = used / span if span else 0
        left = f"{vals[-1] / rate:.1f}시간 뒤 바닥" if rate else "닳지 않음"
        print(f"{k:16} 지금 {vals[-1]:>3}% 남음 · {rate:.1f}%p/시간 · {left}")
    print(f"({span:.1f}시간 동안 {len(rows)}번 잼) 모델별 돈 시간(분):",
          ", ".join(f"{m} {s // 60}" for m, s in sorted(runs.items(), key=lambda x: -x[1])))


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "loop":
        loop()
    elif cmd == "task" and len(sys.argv) > 2:
        if run_task(sys.argv[2]) == "completed":
            after_task(sys.argv[2])
    elif cmd == "status":
        status()
    elif cmd == "measure":
        measure()
    elif cmd == "burn":
        burn(float(sys.argv[2]) if len(sys.argv) > 2 else 6)
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
