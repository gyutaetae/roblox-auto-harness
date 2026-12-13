#!/usr/bin/env python3
"""다른 모델에게 읽기 전용으로 묻는다 — 교차 검증·회의·화면 판정용. 코드는 절대 고치지 않게 부른다.

  python3 harness/ask.py <harness.json external 의 이름(codex·grok·gemini·search…)|second> [--model 모델] [--component 이름] [--image 파일 ...] [-f 프롬프트파일 | "프롬프트"]

- second = Claude 의 목소리. harness.json external.second 가 있으면 그 CLI(예: agy 로 Claude Opus), 없으면 두 번째 Claude 계정(accounts.second).
- 부르는 방식은 이름이 아니라 external.<이름>.cmd 의 CLI(codex·grok·agy)로 정한다 — 역할 이름(search 등)을 아무 CLI 에 걸 수 있다.
- 실패해도 막지 않는다: 답 대신 `(unavailable: 이유)` 를 찍고 exit 0 — 부른 쪽은 그 목소리 없이 계속한다.
- 호출마다 .harness/metrics.jsonl 에 type=ask 로 남겨 `run.py measure` 가 구성요소별 사용량을 센다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import config, record  # noqa: E402

READ_ONLY = ("\n\n[규칙] 너는 검토자다. 파일을 고치거나 명령으로 상태를 바꾸지 마라. 읽고 판단해서 글로만 답하라. "
             "근거(파일·줄·화면)를 대고, 모르면 모른다고 적어라.")


def build(who: str, prompt: str, images: list[str], model: str = "") -> tuple[list[str], dict, str | None]:
    cfg = config()
    ext = cfg.get("external", {}).get(who)
    if model:
        if who == "second" and not ext:
            cfg.setdefault("accounts", {}).setdefault("second", {})["model"] = model
        elif ext and Path(ext["cmd"][0]).name == "codex":
            c = list(ext["cmd"])
            ext["cmd"] = (c[: c.index("-m") + 1] + [model] + c[c.index("-m") + 2:]) if "-m" in c else c + ["-m", model]
        else:
            cfg["external"][who]["model"] = model
    env = dict(os.environ)
    out_file = None
    if images:
        prompt += "\n\n살펴볼 이미지 파일: " + ", ".join(images)
    if who == "second" and not ext:
        acc = cfg.get("accounts", {}).get("second", {})
        env["CLAUDE_CONFIG_DIR"] = os.path.expanduser(acc.get("config_dir", "~/.claude-pro2"))
        cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", prompt, "--model", acc.get("model", "claude-opus-5-5"),
               "--disallowedTools", "Edit,Write,NotebookEdit,Bash"]
    elif not ext:
        raise SystemExit(f"모르는 대상: {who} (harness.json external 에 없음)")
    elif (cli := Path(ext["cmd"][0]).name) == "codex":
        out_file = tempfile.mktemp(suffix=".txt")
        cmd = list(ext["cmd"]) + ["-o", out_file]
        for im in images:
            cmd += ["-i", im]
        cmd.append(prompt)
    elif cli == "grok":
        cmd = list(ext["cmd"]) + (["-m", ext["model"]] if ext.get("model") else []) + [prompt]
    elif cli == "agy":  # gemini·second·search 등 — agy 는 모델만 바꿔 부른다
        cmd = list(ext["cmd"]) + (["--model", ext["model"]] if ext.get("model") else [])
        for d in {str(Path(im).resolve().parent) for im in images}:
            cmd += ["--add-dir", d]
        cmd += ["-p", prompt]
    else:
        raise SystemExit(f"모르는 CLI: {cli}")
    return cmd, env, out_file


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(2)
    who, rest = args[0], args[1:]
    images, component, prompt, model = [], "", "", ""
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--image":
            images.append(rest[i + 1]); i += 2
        elif a == "--model":
            model = rest[i + 1]; i += 2
        elif a == "--component":
            component = rest[i + 1]; i += 2
        elif a == "-f":
            prompt = Path(rest[i + 1]).read_text(encoding="utf-8"); i += 2
        else:
            prompt = (prompt + " " + a).strip(); i += 1
    cfg = config()
    ext = cfg.get("external", {}).get(who) or {}
    use = model or ext.get("model", "")
    if any(b in (use + " " + " ".join(ext.get("cmd", []))) for b in cfg.get("banned_models", [])):
        record("ask", who=who, model=use, component=component, ok=False, seconds=0, reason="banned")
        print(f"(unavailable: {use} 는 harness.json banned_models — 다른 모델로 바꿔 부르지 말고 이 목소리 없이 진행)")
        sys.exit(1)
    if ext and Path(ext["cmd"][0]).name == "agy":  # agy 몫이 바닥이면 부르지 않는다(실패까지 몇 분씩 걸린다)
        from run import over_cap
        if over_cap("agy:" + use, "main"):
            record("ask", who=who, model=use, component=component, ok=False, seconds=0, reason="agy-quota")
            print(f"(unavailable: agy {use} 몫이 바닥 — 다른 모델로 바꿔 부르지 말고 이 목소리 없이 진행)")
            sys.exit(1)
    cap = cfg.get("budget", {}).get("second_weekly_max")
    if who == "second" and cap and "second" not in config().get("external", {}):
        from run import claude_usage
        u = claude_usage("second")
        if u.get("weekly", 0) >= cap or u.get("session", 0) >= cfg.get("budget", {}).get("second_session_max", 98):  # 두 번째 계정 몫을 다 쓰면 빠진다(심사는 3표로도 된다)
            record("ask", who=who, model=model, component=component, ok=False, seconds=0, reason="budget")
            print(f"(unavailable: second 사용량 상한 weekly {u.get('weekly')}% session {u.get('session')}%)")
            sys.exit(1)
    # 모델이 계정에서 빠지면(한도·요금제 변경) external.<who>.fallback_models 를 차례로 쓴다
    tries = [model] + ([] if model else list(config().get("external", {}).get(who, {}).get("fallback_models", [])))
    for m in tries:
        cmd, env, out_file = build(who, prompt + READ_ONLY, images, m)
        t0 = time.time()
        try:
            r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
            text = Path(out_file).read_text(encoding="utf-8") if out_file and Path(out_file).exists() else r.stdout
            ok = r.returncode == 0 and text.strip() != ""
            if not ok:
                text = f"(unavailable: rc={r.returncode} {(r.stderr or r.stdout).strip()[-300:]})"
        except (OSError, subprocess.TimeoutExpired) as e:
            ok, text = False, f"(unavailable: {type(e).__name__} {e})"[:400]
        record("ask", who=who, model=m, component=component, ok=ok, seconds=round(time.time() - t0))
        if ok or not re.search(r"not supported|not found|unknown model|invalid model", text, re.I):
            break
    print(text.strip())


if __name__ == "__main__":
    main()
