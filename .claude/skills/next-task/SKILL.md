---
name: next-task
description: 큐가 비었을 때 다음 할 일 하나를 고른다(헤드리스). 러너가 부른다. 결과는 tasks/next.json 한 개.
---

# next-task

## 고르는 순서 (위가 이긴다 — 열 줄 규칙)
1. **회귀** — `.harness/failing-tests.txt` 가 비어 있지 않으면 그 수리(source=repair).
2. **사람의 할 일** — `tasks/inbox.md` 의 첫 `- ` 줄(source=inbox). 고른 줄은 `tasks/inbox-done.md` 로 옮긴다.
3. **막힌 것** — `tasks/ATTENTION.md` 의 미룬 task 중 이제 풀 수 있는 것(원인이 사라졌거나 더 작게 쪼갤 수 있음).
4. **데이터** — `docs/metrics.md`(있으면: D1, 평균 세션 시간, 온보딩 퍼널에서 가장 많이 빠지는 단계)의 가장 나쁜 숫자를 고치는 일. 순서: D1·세션 시간 → D7 → 전환.
5. **게임 한 장** — `docs/game.md` 의 구역·기둥 중 아직 걸어 볼 수 없는 것 하나. 새 구역이면 먼저 그레이박스(`greybox` 스킬).
6. 그 밖엔 만들지 않는다: 문서 정리·리팩터·하네스 개선은 사람이 inbox 에 적은 경우만.

## 막는 것
- 결정 카드가 답을 기다리는 일과 겹치면 고르지 않는다(카드의 추천값으로 이미 진행 중이면 괜찮다).
- 돈·공개 범위·학교/브랜드 로고·대량 삭제가 걸리면 task 대신 결정 카드를 만들고 다른 일을 고른다.
- 한 task 는 한 구역·한 시스템. 크면 첫 조각만.

## 결과
`tasks/next.json`:
```json
{ "source": "repair|inbox|attention|metrics|game", "goal": "한 문장", "why": "어느 근거(파일·숫자)", "done_when_hint": ["…"], "risk": "low|high" }
```
고를 것이 없으면 파일을 만들지 말고 이유만 출력한다 — 러너가 쉰다.
