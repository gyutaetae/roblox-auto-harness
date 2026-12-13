# task 만들기 형식

계획이 정해지면 아래 파일을 만든다. 러너(`harness/run.py`)가 이 형식만 읽는다.

## 1. `tasks/index.json` 에 한 줄 추가
```json
{ "tasks": [ { "id": 3, "name": "gate-greybox", "dir": "3-gate-greybox", "status": "pending", "created_at": "2026-12-10T10:00:00+09:00", "source": "inbox|auto|repair" } ] }
```
- id 는 마지막 id + 1, name 은 kebab-case 한두 단어, dir 은 `{id}-{name}`.
- 순서 = 실행 순서. 회귀 수리(repair)는 맨 앞에 끼운다.

## 2. `tasks/{dir}/index.json`
```json
{
  "project": "<harness.json project>",
  "task": "gate-greybox",
  "game": "<games/ 의 slug | packages | refs>",
  "goal": "한 문장 — 플레이어가 무엇을 느끼게 되나",
  "pillar": "games/<game>/game.md 의 어느 기둥",
  "done_when": [
    "lune 테스트 gate_path.spec 통과",
    "autoplaytest: 정문→광장 걷기 40~90초, 추락 0, 콘솔 오류 0",
    "스크린샷 3장 Gemini 판정 '아트 규칙 위반 없음'"
  ],
  "components_off": [],
  "phases": [
    { "phase": 0, "name": "data", "status": "pending" },
    { "phase": 1, "name": "build", "status": "pending" },
    { "phase": 2, "name": "check", "status": "pending", "model": "check" }
  ]
}
```
- `game` 은 필수. 러너가 이 값으로 고칠 수 있는 폴더·검사할 게임·배포 대상을 정한다(없으면 task 를 돌리지 않는다).
- `done_when` 은 **기계가 확인할 수 있는 말 1~3개**(BDD 의 알맹이). 상태가 복잡할 때만 Given/When/Then 문장으로 쓴다.
- phase 별 `model`·`account`(main|second)·`timeout_sec` 는 필요할 때만. `model` 은 **역할 이름**(build·check·plan·scout — harness.json `models` 가 실제 모델로 바꾼다)으로 적는다. 기본은 build.
- `components_off` 는 비워 두면 러너가 실측 A/B 규칙으로 정한다. 손으로 정할 때만 적는다.

## 3. `tasks/{dir}/phase{N}.md` — 처음 보는 세션이 이것만 읽고 일할 수 있게
```markdown
# phase N: <이름>
## 목표
한두 문장.
## 먼저 읽을 것 (절까지)
- games/<game>/game.md §기둥, §아트 규칙
- games/<game>/src/server/Zones.luau (전체)
## 모듈 지도
- 새 파일: … (서버|클라이언트|공유), 공개 함수: `function Zones.spawnAt(name: string): Vector3`
- 고칠 파일: … (이유)
## 할 일
1. …
## 완료 조건 (확인 명령과 함께)
- `lune run packages/testkit/run.luau games/<game>/tests --only gate_path` 통과
- (화면) autoplaytest 시나리오 `playtests/gate.md` 통과 — Studio 가 꺼져 있으면 건너뜀 + 결정 카드 "걸어 보기"
## 하지 말 것
- phase 범위 밖 파일 수정, 테스트 완화
```

## 4. 마지막 phase 는 늘 `check` (Opus)
task 의 `done_when` 을 하나씩 확인하고, 화면이 바뀌는 task 면 `autoplaytest` 스킬을 돈다. 통과하면 task index 에 `"playtest": "pass"`, 건너뛰었으면 `"skipped"`, 실패면 phase 를 error 로.
서버 권위·저장·돈을 건드린 task 는 `check` 앞에 `review` phase(tech-critic-lead 코드 리뷰 + 필요하면 Codex 교차 검증)를 둔다. 화면만 바꾸는 task 에는 넣지 않는다.
