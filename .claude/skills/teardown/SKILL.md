---
name: teardown
description: 인기 로블록스 게임을 합법적으로 분해해서 레퍼런스로 남긴다 — 핵심 반복, 첫 5분, 재방문 장치, 소셜, 과금, 업데이트 주기, 기술 선택(근거 있는 것만). 새 게임·새 기능 계획 전, mashup-scout 후보를 고를 때 쓴다. 결과는 docs/refs/teardowns/<slug>.md + index.json.
---

# teardown

목적: "흔한 것"을 피하려면 잘된 게임이 **왜** 잘됐는지 구조로 알아야 한다. 베끼려는 게 아니라 **구조와 판단 이유**를 가져온다.

## 넘지 않는 선 (어기면 task 반려)
- 하지 않는다: `saveinstance` 같은 익스플로잇·클라이언트 덤프, 남의 스크립트·모델·이미지·소리 가져오기, 이름·썸네일·제목 모양 따라 하기(클론 노출 감점 + 저작권).
- 한다: 공개 숫자(`harness/roblox_api.py`), 게임 설명·패스 가격, 플레이 영상·위키·패치 노트·개발자 인터뷰·DevForum 글, 직접 플레이 관찰. 아이디어와 규칙은 저작권 대상이 아니다. 표현(그림·코드·소리·문구)이 대상이다.

## 순서
1. **숫자** — `python3 harness/roblox_api.py snapshot <placeId>` (동접·방문·좋아요율·나이·하루 방문·패스 가격). 같은 게임은 주 1회 다시 찍어 추세를 본다.
2. **자료 모으기** — 웹 조사는 다른 모델에게 맡겨 Claude 사용량을 아낀다:
   `python3 harness/ask.py search --component teardown "<게임> 로블록스: 핵심 반복·첫 5분·업데이트 이력·개발자 인터뷰·사용 라이브러리. 항목마다 출처 URL"`
   긴 영상 자막·위키를 대량으로 읽을 땐 `ask.py gemini --model gemini-4-hydrogen-high`.
3. **분해** — `docs/templates/teardown.md` 를 채운다. 문장마다 `[확인: URL]` 또는 `[추정: 근거]`. 근거 없는 칸은 비워 둔다(지어내지 않는다).
4. **가져올 것 / 버릴 것** — 우리 게임 한 장의 기둥과 비교해 구조 3개 이하만 "가져올 것"으로. 표현·테마·이름은 늘 "버릴 것".
5. **기계용 요약** — `docs/refs/teardowns/index.json` 에 한 항목: `{slug, universeId, loops:[30s,5m,session], hooks:[...], social:[...], monetization:[...], tech:[...], tags:[...], updated}`. mashup-scout·plan-and-build 가 이것을 읽는다.

## 기술 선택을 추정하는 법 (근거 있을 때만)
- 개발자가 밝힌 것: DevForum 글, 인터뷰, 채용 공고(Talent Hub), 크레딧에 적힌 라이브러리.
- 관찰에서 나온 것은 `[추정]`: 서버 크기(`maxPlayers`), 모든 서버 공통 상점 재입고 → 서버 간 동기화(MessagingService/MemoryStore) 필요, 오프라인 성장 → 마지막 접속 시각 저장 후 계산 등. "우리가 같은 걸 만든다면" 쓸 방식을 옆에 적는다.

## 쓰는 곳
- plan-and-build 1단계: 관련 teardown 을 먼저 읽는다. CTO 는 레퍼런스 근거 없는 자체 발명 설계를 되묻는다.
- creative-director: teardown 과 너무 닮은 계획(테마·이름·첫 화면)을 반려한다.
