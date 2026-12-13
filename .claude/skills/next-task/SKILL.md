---
name: next-task
description: 큐가 비었을 때 다음 할 일 하나를 고른다(헤드리스). 러너가 부른다. 결과는 tasks/next.json 한 개.
---

# next-task

## 고르는 순서 (위가 이긴다 — 열 줄 규칙)
1. **회귀** — `.harness/failing-tests.txt` 가 비어 있지 않으면 그 수리(source=repair).
2. **사람의 할 일** — `tasks/inbox.md` 의 첫 `- ` 줄(source=inbox). 고른 줄은 `tasks/inbox-done.md` 로 옮긴다.
3. **막힌 것** — `tasks/ATTENTION.md` 의 미룬 task 중 이제 풀 수 있는 것(원인이 사라졌거나 더 작게 쪼갤 수 있음).
4. **살린 게임의 주간 업데이트** — `game.json` 의 judge 가 keep 인 게임 중 마지막 업데이트가 7일 넘은 것(작게 하나). 게시 14일이 지났는데 판정이 없거나 7일 지난 게임은 먼저 `python3 harness/judge.py <slug>`(공식 벤치마크 비교). hold 면 가장 처지는 지표 하나를 고치는 task, kill 이면 그 게임을 `archive/` 로 옮기는 task. keep 이 처음 나오면 `game-draft` §사람이 깊게 만들 때의 결정 카드를 남긴다.
5. **데이터** — `docs/metrics.md`(있으면: D1, 평균 세션 시간, 온보딩 퍼널에서 가장 많이 빠지는 단계)의 가장 나쁜 숫자를 고치는 일. 순서: D1·세션 시간 → D7 → 전환.
6. **새 묶음** — 진행 중인 MVP 가 없고 묶음 판정이 끝났으면 `python3 harness/candidates.py pick` 으로 후보 풀에서 묶음을 골라 게임마다 MVP task(source=batch). pick 은 심사를 통과(pass)한 후보만 낸다. 비거나 모자라면 억지로 채우지 않고 6-1 을 한다. exit 4(`사전부검 먼저: <id>…`)면 6-2 를 한다.
6-1. **후보 경쟁 돌리기** — 고칠 차례(`revise`) 후보가 있거나, 통과(pass) 후보가 다음 묶음 수보다 적거나, `python3 harness/candidates.py status` 가 목표(harness.json scout.pool_target)보다 적으면 `mashup-scout` §후보 풀 task 하나(source=scout, game "refs", model = harness.json models.scout, 한 번에 scout.per_task 개).
6-2. **사전부검** — pick 이 찍은 id 마다 `mashup-scout` §6 사전부검(premortem → 갈림길 조합 판 → variants) task 하나(source=scout, game "refs", model = harness.json models.scout). 끝나면 다음 task 에서 pick 을 다시 부른다.
7. **게임 한 장** — `games/<game>/game.md` 의 구역·기둥 중 아직 걸어 볼 수 없는 것 하나. 새 구역이면 먼저 그레이박스(`greybox` 스킬).
8. 그 밖엔 만들지 않는다: 문서 정리·리팩터·하네스 개선은 사람이 inbox 에 적은 경우만.

## 막는 것
- 결정 카드가 답을 기다리는 일과 겹치면 고르지 않는다(카드의 추천값으로 이미 진행 중이면 괜찮다).
- 돈·공개 범위·학교/브랜드 로고·대량 삭제가 걸리면 task 대신 결정 카드를 만들고 다른 일을 고른다.
- 한 task 는 한 구역·한 시스템. 크면 첫 조각만.

## 결과
`tasks/next.json`:
```json
{ "source": "repair|inbox|attention|weekly|metrics|batch|scout|game", "goal": "한 문장", "why": "어느 근거(파일·숫자)", "done_when_hint": ["…"], "risk": "low|high" }
```
고를 것이 없으면 파일을 만들지 말고 이유만 출력한다 — 러너가 쉰다.
