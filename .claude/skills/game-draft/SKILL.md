---
name: game-draft
description: 사람 인터뷰 없이 게임 한 장(games/<slug>/game.md)을 자동으로 쓴다 — 후보 풀의 몸통+부품, 원작 분해(teardown), 공개 자료에서만 채운다. MVP 를 시작할 때(source=batch) 첫 phase 로 쓴다.
---

# game-draft

자율로 많이 만들려면 사람 인터뷰를 기다릴 수 없다. 대신 **근거 있는 것만 쓰고, 없는 것은 가설로 남긴다** — 흔한 기본값으로 빈칸을 채우는 것이 막으려는 실패다.

## 재료 (이것만)
1. 후보: `docs/refs/candidates.jsonl` 의 그 후보(갈고리·몸통·부품·관문 근거·점수·예측).
2. 분해: 몸통·부품 원작의 `docs/refs/teardowns/*.md` (핵심 반복·첫 5분·재방문·소셜·과금).
3. 실제 장소·문화를 옮기는 게임이면 공개 자료(지도·OSM·공식 사이트·사진·위키)를 `ask.py grok`/`gemini --model gemini-4-hydrogen-high` 로 조사해 `docs/refs/<slug>-sources.md` 에 출처와 함께.

## 쓰는 법
- `docs/templates/game.md` 를 채운다. 문장마다 근거(후보 id·teardown 절·출처 URL). 근거가 없으면 `가설:` + `확인 방법:`(보통 "판정 지표" 또는 "플레이테스트").
- 핵심 판타지·MDA·기둥은 **후보의 갈고리에서** 나온다. 반기둥에는 "원작과 헷갈리는 제목·썸네일·첫 화면"을 늘 넣는다.
- 첫 5분은 G2(30초 첫 재미) 근거를 그대로 옮긴다.
- 아트 규칙은 원작과 **다르게** — 같은 장르의 흔한 모양을 반기둥에 적는다.
- 끝나면 `council` 은 쓰지 않는다(MVP 는 싸게). creative-director 검토 한 번이면 된다.

## 사람이 깊게 만들 때
judge 가 keep 을 낸 게임만 결정 카드 `decisions/<slug>-interview.md`("이 게임 인터뷰로 깊게 만들까? 추천: 아니오")를 남긴다. 사람이 원하면 `experience-storytelling` 으로 가설을 사실로 바꾼다. 답이 없으면 그냥 지표 기반 주간 업데이트를 계속한다.
