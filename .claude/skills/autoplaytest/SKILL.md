---
name: autoplaytest
description: 공식 Roblox Studio MCP 로 플레이테스트를 자동으로 돌려 체감·배치를 루프 안에서 확인한다 — 캐릭터를 걷게 하고, 위치·시간·추락·콘솔 오류를 재고, 스크린샷을 찍어 다른 모델(Gemini)이 아트 규칙으로 판정한다. 화면이 바뀌는 task 의 check phase 에서 쓴다.
---

# autoplaytest

이 하네스의 차별점: "느낌"을 사람만 보는 대신, 걸어 보고·재고·찍고·판정하는 것까지 루프 안에서 한다. 사람은 구역이 끝날 때만 걷는다.

## 준비
- Studio 가 열려 있고 MCP 가 켜져 있어야 한다(`.mcp.json` 의 `roblox-studio`). 도구 목록에서 플레이 시작/정지(`start_stop_play`), 플레이 중 스크립트 실행(`run_script_in_play_mode` — 로그·오류를 돌려줌), 콘솔(`get_console_output`), 스크린샷·입력 흉내 도구를 찾는다.
- 연결이 안 되면: task index 에 `"playtest": "skipped"`, `decisions/{task}-walk.md` 에 "걸어 보기" 카드를 남기고 이 skill 을 끝낸다(실패로 만들지 않는다).
- 최신 코드를 Studio 에 반영: Rojo serve·Script Sync 중 프로젝트가 쓰는 쪽. 반영 확인(버전 문자열 하나를 콘솔에 찍기)을 먼저 한다.

## 시나리오 (`playtests/<이름>.md`, task 가 만든다)
```
시작: 스폰
걷기: 정문 → 광장 (경유점 좌표 목록 또는 Humanoid:MoveTo 경로)
기대: 도착 40~90초 · 추락(Y < -50) 0 · 콘솔 Error 0 · 도착 지점 반경 12 stud 안
찍기: 스폰, 중간, 도착 (카메라 방향 포함)
```

## 순서
1. 플레이 시작.
2. `run_script_in_play_mode` 로 측정 스크립트를 돌린다: 경유점마다 `Humanoid:MoveTo` → `MoveToFinished` 대기(경유점마다 시간 상한), 시작·도착 시각, 최저 Y, 막힌 경유점을 JSON 한 줄로 `print`.
3. 스크린샷을 `.harness/playtest/<task>/` 에 저장.
4. 콘솔 오류 수집 → 플레이 정지.
5. 숫자 판정(기대와 비교)은 직접 한다.
6. 화면 판정은 다른 회사 모델에게: `python3 harness/ask.py gemini --component gemini-judge --image <png...> "games/<game>/game.md 의 아트 규칙·장소 사전과 비교해 위반·어색함(떠 있는 물체, 크기 안 맞음, 흔한 에셋 느낌)을 장마다 1~3줄. 마지막 줄에 판정: 통과|위반"`. 꺼진 구성요소면 건너뛴다. 사용 불가면 Claude 가 직접 보고 판정하되 `"judge": "self"` 로 적는다.
7. 결과를 `.harness/playtest/<task>/result.json` 에 남기고 task index 의 `playtest` 를 `pass|fail|skipped` 로.

## 판정 원칙
- 숫자 기대를 하나라도 못 맞추면 fail(재시도 대상). 화면 판정 '위반'은 고칠 목록으로 phase 를 error 로.
- 측정 스크립트를 느슨하게 바꿔 통과시키지 않는다(기대 범위 변경은 결정 카드).
