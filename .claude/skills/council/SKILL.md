---
name: council
description: 여러 회사 모델이 따로 의견을 내고 Claude 가 종합하는 회의. 세 경우에만 쓴다 — 게임 한 장 확정·변경, 되돌리기 어려운 큰 갈림길, 위험한 결정(저장 데이터·로벅스·서버 권한·공개 배포). 코드 리뷰·사실 확인·쉬운 결정에는 쓰지 않는다.
---

# council

한 대화 안의 목소리끼리는 서로 닮는다(앵커링). 그래서 **다른 회사 모델**에게, **질문과 필요한 맥락만** 따로 준다.

## 1. 질문을 한 줄로
무엇을 정하나 · 지켜야 할 조건 · 성공의 모습. `.harness/scratch/council-<주제>.md` 에 질문+맥락(짧게)을 쓴다.

## 2. 내 입장을 먼저 적는다
다른 의견을 보기 전에: 입장 1~2문장, 이유 3개, 가장 큰 위험 1개. (종합이 남의 말을 따라가지 않게)

## 3. 세 목소리를 동시에 (각자 다른 렌즈)
```bash
F=.harness/scratch/council-<주제>.md
python3 harness/ask.py codex  --component council -f <(cat $F; echo; echo "역할: 회의론자 — 전제를 의심하고 가장 단순한 대안을 내라") > .harness/scratch/c-codex.txt &
python3 harness/ask.py grok   --component council -f <(cat $F; echo; echo "역할: 실용가 — 1인 로블록스 개발자가 빨리 출시하고 플레이어가 바로 느끼는 쪽") > .harness/scratch/c-grok.txt &
python3 harness/ask.py gemini --model gemini-4-carbon-high --component council -f <(cat $F; echo; echo "역할: 비평가 — 실패 방식·예외·숨은 비용") > .harness/scratch/c-gemini.txt &
wait
```
각 목소리에 요구하는 답 모양: 입장(1~2문장) · 이유 3개 · 가장 큰 위험 · 남들이 놓칠 한 가지 — 300단어 이내.
한 목소리가 `(unavailable…)` 이면 그 목소리 없이 계속한다(두 개 이상 빠지면 `ask.py second` 에 그 렌즈를 맡긴다).

## 4. 종합 (치우침 막기)
- 다른 의견을 버릴 땐 이유를 적는다. 다른 의견 때문에 내 추천이 바뀌었으면 그렇다고 적는다.
- 결과: 추천 1개 · 반대 의견 요약 · 남은 위험 · 되돌리는 방법.
- 위험한 결정이면 추천값으로 진행하되 결정 카드에 회의 요약을 붙여 사람이 뒤집을 수 있게 한다.

## 5. 마지막 공격 (선택, 아주 위험할 때만)
종합안을 Codex 에게 "이 결론을 깨 봐라"로 한 번 더 보낸다. 깨졌으면 4로 돌아간다.

출처: affaan-m/ECC(MIT)의 council·council-multi-model 을 여러 회사 모델 버전으로 바꾼 것.
