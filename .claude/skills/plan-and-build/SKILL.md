---
name: plan-and-build
description: 목표 하나를 task·phase 파일로 만든다(헤드리스). 러너가 큐가 비었을 때 부르고, 사람이 "이거 해 줘"라고 할 때도 쓴다. 계획만 만들고 phase 실행은 러너에게 맡긴다.
---

# plan-and-build

사람에게 묻지 않는다. 기술 결정은 tech-critic-lead 와, 게임 결정은 creative-director 와 정하고, 사람이 정할 취향·범위는 결정 카드로 뺀다.

## 순서
1. **읽기** — `games/<game>/game.md` 전체(한 장이다), `tasks/index.json` 최근 5개, 목표와 관련된 `games/<game>/src` 만, `docs/refs/teardowns/index.json` 에서 관련 레퍼런스(있으면 그 분해 문서의 "가져올 구조"). 게임 구조를 정하는 task 인데 관련 분해가 없으면 첫 phase 를 `teardown` 으로. 레퍼런스가 필요하면 `docs/refs/` 를 먼저 보고, 없으면 짧게 조사해 `docs/refs/<주제>.md` 로 남긴다(조사는 `python3 harness/ask.py search "<질문>"` 으로 맡겨도 된다).
2. **초안** — 목표 한 문장, 이어지는 기둥, 완료 조건 1~3개(기계 확인 가능), phase 2~6개. 형식은 `prompts/task-create.md`.
3. **CTO 검토** — `python3 harness/ask.py second --component cto -f <(cat .claude/agents/tech-critic-lead.md <초안 파일>)` — 계획한 모델과 다른 회사 모델이 보게 한다(어느 CLI 에서 돌아도 같은 방식). '수정 요구'면 고쳐서 한 번 더. 두 번째도 거부면 task 를 만들지 말고 `tasks/next.json` 이유와 함께 끝낸다.
   검토 목소리가 `(unavailable…)` 이면 다른 모델로 바꿔 부르지 말고 그 검토를 건너뛴 뒤 index.json note 에 적는다.
4. **게임 검토** — `python3 harness/ask.py second --component creative-director -f <초안 파일>` (`.claude/agents/creative-director.md` 의 내용을 프롬프트 앞에 붙인다). 반려면 지목된 것만 고친다. 꺼진 구성요소(러너 안내 참조)면 이 단계를 건너뛴다.
5. **회의가 필요한가** — 되돌리기 어려운 구조·저장 데이터·돈·공개 배포가 걸리면 `council` 스킬. 아니면 건너뛴다.
6. **결정 카드** — 사람이 정할 것이 남았으면 `decisions/{dir}-<주제>.md` (`docs/templates/decision-card.md`), 추천값으로 계획을 완성한다.
7. **파일 만들기** — `tasks/index.json` 항목 + `tasks/{dir}/index.json` + `phase{N}.md`. 마지막은 늘 `check` phase.

## 사전 계산 (자리·크기·거리·시간이 걸린 task)
계획 전에 실제 데이터(지도·좌표·상수)로 조건을 계산하는 짧은 스크립트를 `.harness/scratch/` 에서 돌려 PASS/RISK/FAIL 을 본다. FAIL 이면 조건을 고치고, 수치를 phase 파일에 적는다 — phase 가 막혀 재시도하는 비용을 없앤다.

## 하지 말 것
- phase 실행·커밋(러너 몫), 사람에게 질문, 문서만 쓰는 task(사람이 요청한 경우 제외).
