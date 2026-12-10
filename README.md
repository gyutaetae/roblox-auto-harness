# roblox-auto-harness

**로블록스 개발 특화 자율주행 하네스.** 사람은 할 일을 적고, AI는 계획 → 구현 → 검사 → 플레이테스트 → 배포를 반복하다가, 큐가 비면 다음 할 일을 스스로 고른다. 여러 하네스·스킬 모음에서 좋은 것만 남기고 나머지는 뺐다. 새로 넣는 것도 실측으로 이득이 확인돼야 남긴다.

> *An autonomous dev loop for Roblox games on Claude Code. You write tasks; the agent plans, builds, gate-checks, auto-playtests through the official Studio MCP, publishes, then picks its own next task. Lean by design: every skill or agent has to prove itself in measured A/B runs (`harness/run.py measure`) to stay.*

## 무엇이 다른가

| | |
|---|---|
| **러너가 완료를 판정** | 에이전트가 "다 했다"고 적어도, 린트·빌드·테스트에서 *이 task가 새로 깨뜨린 테스트*가 없어야 인정한다. 원래부터 깨져 있던 테스트 때문에 막히지는 않는다. |
| **자동 플레이테스트** | 공식 Roblox Studio MCP로 캐릭터를 걷게 해서 시간·추락·콘솔 오류를 재고, 스크린샷은 다른 회사 모델(Gemini)이 아트 규칙에 맞는지 판정한다. "느낌" 확인까지 루프 안에서 돈다. |
| **멈추지 않음** | 사용량 한도에 걸리면 대체 모델로 바꾸고, 그래도 막히면 한도가 풀릴 때까지 기다린다. 재시도를 다 쓴 task는 미뤄 두고 `ATTENTION.md`에 적은 뒤 다음 task로 넘어간다. 사람 결정은 추천값으로 먼저 진행하고 결정 카드로 남긴다. |
| **다음 할 일을 스스로** | 고르는 순서: 회귀 수리 → 사람 inbox → 미룬 task → 지표(D1·세션 시간·온보딩 이탈) → 게임 한 장의 아직 못 걷는 구역. 문서·리팩터 같은 일은 스스로 만들지 않는다. |
| **흔한 것 금지** | 판단 기준은 `docs/game.md` 한 장이다(판타지·MDA·기둥/반기둥·아트 규칙·장소 사전). 문서에 없는 걸 흔한 기본값으로 채우지 않는다. |
| **실측으로 살리고 빼기** | 구성요소(회의, 크리에이티브 디렉터, Codex 리뷰, Gemini 판정 등)를 task마다 A/B로 켜고 꺼서 완료율·재시도·비용·결정 카드 수를 비교한다. |

## 흐름

```
[사람] 체험 스토리텔링 인터뷰 ──▶ docs/game.md 초안
[자동+회의] 판타지·기둥·반기둥·아트 규칙 확정안 ──▶ [사람] 결정 카드로 확인
[자동] 첫 구역 그레이박스 ──▶ [사람] 걸어 보고 답(비동기)
────────────── 자율 루프 (harness/loop.sh) ──────────────
 다음 할 일 고르기 → 계획(완료 조건 1~3, CTO·크리에이티브 디렉터 검토)
 → 구현(phase별 새 세션) → 러너 게이트 → (위험한 변경이면) 교차 리뷰
 → 자동 플레이테스트 + 화면 판정 → Saved 배포 → 반복
[사람, 비동기] 결정 카드 답 · 구역이 끝나면 걸어 보기
```

## 구성 (이것만)

| 종류 | 파일 | 역할 |
|---|---|---|
| 러너 | `harness/run.py`, `harness/loop.sh` | 큐, phase 실행, 게이트, 한도 대기, 미루기, 다음 할 일, 실측 |
| 다른 모델 | `harness/ask.py` | Codex·Grok·Gemini·두 번째 Claude 계정에 **읽기 전용**으로 묻기(실패해도 막지 않음) |
| 배포 | `harness/publish.py` | rojo build → Open Cloud Saved/Published |
| 에이전트 | `tech-critic-lead` | 계획 검토 + 위험 diff 코드 리뷰(로블록스 기준 체크리스트) |
| | `creative-director` | 게임 한 장 지킴이(두 번째 계정 Opus로 사용량 분산) |
| 스킬 | `plan-and-build`, `next-task` | 계획 만들기, 다음 할 일 고르기(헤드리스) |
| | `experience-storytelling` | 사람 인터뷰 → 게임 한 장 |
| | `council` | 여러 회사 모델 회의 — 게임 한 장 확정, 큰 갈림길, 위험한 결정일 때만 |
| | `greybox`, `autoplaytest`, `roblox-testing` | 회색 블록 시험, Studio MCP 자동 플레이테스트, Lune 테스트 규칙 |
| 문서 틀 | `docs/templates/game.md`, `decision-card.md` | 게임 한 장, 결정 카드 |
| 게임 | `roblox/` | Rojo 프로젝트 + Lune 테스트 러너 |

## 시작하기

```bash
# 1) 도구 (Rokit → Rojo·Lune·selene·StyLua)
cd roblox && rokit install && cd ..
# 2) Claude Code, (선택) codex · grok · agy(Antigravity) CLI 로그인
# 3) harness.json 에서 project·모델·계정·배포 키 위치 수정
# 4) Studio MCP: .mcp.json.example → .mcp.json, Studio 에서 MCP 켜기
# 5) 게임 한 장: Claude Code 에서 "체험 스토리텔링 해 줘"
# 6) 할 일 적고 루프 켜기
echo "- 정문에서 광장까지 그레이박스" >> tasks/inbox.md
nohup harness/loop.sh >/dev/null 2>&1 &
python3 harness/run.py status        # 큐·미룬 task·열린 결정 카드
python3 harness/run.py measure       # 구성요소별 실측 비교
touch tasks/STOP                     # 멈추기 (지우면 다시 돈다)
```

러너 시험: `python3 -m unittest discover -s tests` (가짜 claude로 정상 진행, 게이트 거부 후 미루기, 원래부터 깨진 테스트 통과, 한도 대체, A/B 켜고 끄기를 확인한다).

## 실측 규칙

- `harness.json`의 `components`: `trial`(시험 중) · `kept`(남김) · `removed`(뺌). `ab: true`면 task 번호 홀짝으로 켜고 끈다.
- 켠 쪽과 끈 쪽이 각각 task 3개 이상 모이면 `measure`가 비교한다. 켠 쪽이 완료율·재시도·결정 카드에서 나빠지지 않고, 늘어난 비용보다 얻는 게 클 때만 `kept`로 바꾼다.
- [VMC 하네스](https://vibemafiaclub.com)가 깔려 있으면 phase마다 착수 선언 가드가 자동으로 켜진다(선택, 상용).

## 출처

greatSumini/cc-system(러너·CTO 판정 틀·도메인 스토리텔링 규칙), garrytan/gstack(계획·리뷰 체크리스트), affaan-m/ECC(council)에서 가져와 다시 썼다. 모두 MIT이며 자세한 내용은 `THIRD_PARTY_NOTICES.md`에 있다. 방법론 근거는 Hofer·Schwentner *Domain Storytelling*, Roblox 공식 문서(analytics·onboarding·Studio MCP·coding harness), 1인 로블록스 개발 사례다.

MIT License.
