# roblox-auto-harness

할 일만 적으면 로블록스 게임을 계획·구현·플레이테스트·배포까지 혼자 돌리고, 할 일이 떨어지면 다음 일을 스스로 고르는 Claude Code 하네스.

<details>
<summary>English</summary>

An autonomous dev loop for Roblox games on Claude Code. You write tasks; the agent plans, builds, gate-checks, auto-playtests through the official Studio MCP, publishes, then picks its own next task. Lean by design: every skill or agent must prove itself in measured A/B runs (`harness/run.py measure`) to stay.
</details>

## 원칙

- **P1. 완료는 러너가 판정한다.** 에이전트가 "다 했다"고 적어도 린트·빌드·테스트에서 *이 task가 새로 깨뜨린 테스트*가 없어야 인정한다. 원래부터 깨져 있던 테스트 때문에 막히지는 않는다.
- **P2. 모든 task에는 기계가 확인할 수 있는 완료 조건이 1~3개 있다.** "좋아 보인다"는 조건이 아니다. 조건이 없으면 계획 단계에서 반려한다.
- **P3. 느낌도 루프 안에서 잰다.** 공식 Studio MCP로 캐릭터를 걷게 해서 시간·추락·콘솔 오류를 재고, 스크린샷은 다른 회사 모델(Gemini)이 아트 규칙에 맞는지 판정한다.
- **P4. 멈추지 않는다.** 사용량 한도에 걸리면 대체 모델 → 그래도 막히면 풀릴 때까지 대기. 재시도를 다 쓴 task는 미뤄 두고 다음으로 간다. 사람 결정은 추천값으로 먼저 진행한다.
- **P5. 흔한 것을 만들지 않는다.** 판단 기준은 `games/<game>/game.md` 한 장이다(판타지·MDA·기둥/반기둥·아트 규칙·장소 사전). 문서에 없는 걸 흔한 기본값으로 채우지 않는다.
- **P6. 다음 일은 정해진 순서로 고른다.** 회귀 수리 → 사람 inbox → 미룬 task → 지표(D1·세션 시간·온보딩 이탈) → 아직 걸어 볼 수 없는 구역. 문서·리팩터는 스스로 만들지 않는다.
- **P7. 코드는 러너가 부른 빌드 모델만 고친다.** 빌드 모델은 `harness.json` models 에서 고른다(claude CLI, 또는 `agy:` 를 붙이면 Antigravity CLI 로 Gemini·Claude). 다른 모델은 읽기 전용으로 의견만 낸다. 여러 모델 회의는 게임 한 장 확정, 큰 갈림길, 위험한 결정 세 경우에만 연다.
- **P8. 베끼지 않고 분해한다.** 인기 게임의 구조와 판단 이유는 공개 자료로 분해해서 가져온다. 이름·썸네일·그림·코드·소리는 가져오지 않는다.
- **P9. 공식 벤치마크로 살리고 접는다.** 게시 14일 뒤 내 D1·세션 시간을 Roblox 공식 벤치마크(같은 장르 중간값)와 비교한다. 둘 다 넘으면 살리고, 둘 다 못 넘으면 접고, 엇갈리면 한 번 고쳐 다시 본다. 기준 숫자를 손으로 정하지 않는다.
- **P10. 한 레포, 여러 게임.** 게임은 `games/<slug>/`, 공용 코드는 `packages/`. task마다 `game` 필드가 있고, 러너가 그 게임 폴더 밖 수정과 다른 게임 배포를 막는다.
- **P11. 실측으로 살리고 뺀다.** 구성요소를 task마다 A/B로 켜고 꺼서 비교한다. 이득이 확인된 것만 남긴다.

### 사람이 하는 일 — 세 가지

1. **(선택) 살아남은 게임만 인터뷰**: 판정에서 살아남은 게임이 생기면 결정 카드로 묻는다. 답하지 않으면 지표로만 계속 키운다.
2. **결정 카드에 답한다**: 언제든, 비동기로. 답이 없으면 기한이 지난 뒤 추천값으로 확정된다.
3. **구역이 끝나면 걸어 본다**: 그레이박스나 완성 구역을 직접 걸어 보고 카드에 답한다.

## 흐름

```
[자동] 차트 → 원작 분해 → 섞기 후보 풀(100개, 관문 6개) → 묶음 3~4개
[자동] 게임마다 경험 생성(Aside) → 게임 한 장 자동 작성(game-draft) → MVP
[자동] 14일 뒤 공식 벤치마크 판정 → 살림·보류·접음 ──▶ [사람·선택] 살린 게임 인터뷰
──────────── 자율 루프 harness/loop.sh ────────────
 다음 할 일 고르기 → 계획(완료 조건, CTO·크리에이티브 디렉터 검토)
 → 구현(phase마다 새 세션) → 러너 게이트 → (위험하면) 교차 리뷰
 → 자동 플레이테스트 + 화면 판정 → Saved 배포 → 반복
```

## 필요한 것

- Claude Code (로그인) · Roblox Studio (MCP 켜기) · [Rokit](https://github.com/rojo-rbx/rokit) · Python 3.10+
- 선택: [Codex CLI](https://github.com/openai/codex) · Grok CLI · [Antigravity CLI](https://antigravity.google) (`agy`) · Claude 두 번째 계정

## 설치 (10분)

<details open>
<summary><b>템플릿으로 시작 (권장)</b></summary>

```bash
gh repo create my-game --template gyutaetae/roblox-auto-harness --private --clone
cd my-game && rokit install
cp .mcp.json.example .mcp.json          # Studio MCP
python3 -m unittest discover -s tests   # 러너 시험(가짜 claude)
```
`harness.json`에서 `project`, 모델, 계정, 배포 키 파일 위치를 고친다. 새 게임은 `games/example/`을 복사하고 `game.json`에 universeId·placeId를 적는다. 키는 저장소 밖(`~/.config/...`)에 둔다.
</details>

<details>
<summary>기존 Rojo 프로젝트에 붙이기</summary>

`harness/`, `.claude/`, `prompts/`, `docs/templates/`, `CLAUDE.md`, `harness.json`을 복사하고, `harness.json`의 `gate` 명령을 그 프로젝트의 린트·빌드·테스트로 바꾼다. 테스트 러너는 실패할 때 `FAIL <이름>` 줄을 찍어야 한다.
</details>

그다음 루프를 켜면 후보 풀부터 스스로 채운다. 사람 인터뷰는 필요 없다.

## 매일 쓰는 명령

```bash
echo "- 정문에서 광장까지 그레이박스" >> tasks/inbox.md   # 할 일 주기
nohup harness/loop.sh >/dev/null 2>&1 &                   # 루프 켜기(재부팅 자동 시작에 걸어 두면 좋다)
python3 harness/run.py status     # 큐 · 미룬 task · 열린 결정 카드
python3 harness/run.py measure    # 구성요소별 실측 비교
touch tasks/STOP                  # 멈추기(지우면 다시 돈다)
```

## 구성

| | | |
|---|---|---|
| 러너 | [`harness/run.py`](harness/run.py) · [`loop.sh`](harness/loop.sh) | 큐, phase 실행, 게이트, 한도 대기, 미루기, 다음 일, 실측 |
| 다른 모델 | [`harness/ask.py`](harness/ask.py) | external 에 등록한 CLI(Codex·Grok·agy)와 두 번째 Claude 에 읽기 전용으로 묻기 — 이름은 역할(search 등)로도(실패해도 안 막음) |
| 새 게임 | [`harness/new_game.py`](harness/new_game.py) | 게임 폴더 + 브라우저 에이전트(예: Aside)로 비공개 경험 생성·배포 키 권한 추가 |
| 배포 | [`harness/publish.py`](harness/publish.py) | rojo build → Open Cloud Saved/Published |
| 후보 | [`harness/candidates.py`](harness/candidates.py) | 섞기 후보 풀 — 관문·IP·중복·묶음 다양성을 코드로 검사 |
| 지표 | [`harness/judge.py`](harness/judge.py) · [`roblox_api.py`](harness/roblox_api.py) | 내 게임 살림/접음(공식 분석·벤치마크 API) · 남의 게임 공개 숫자(동접·방문·좋아요율·패스 가격) |
| 에이전트 | [**tech-critic-lead**](.claude/agents/tech-critic-lead.md) | 계획 검토 + 위험한 diff 리뷰(서버 권위·저장·로벅스·게이트 무결성) |
| | [**creative-director**](.claude/agents/creative-director.md) | 게임 한 장 지킴이. 두 번째 계정의 Opus로 돌려 사용량을 나눈다 |
| 스킬 | [**plan-and-build**](.claude/skills/plan-and-build/SKILL.md) | 목표 → task·phase 파일(헤드리스) |
| | [**next-task**](.claude/skills/next-task/SKILL.md) | 큐가 비면 다음 일 하나 고르기 |
| | [**game-draft**](.claude/skills/game-draft/SKILL.md) | 근거만으로 게임 한 장 자동 작성(가설 표시) |
| | [**experience-storytelling**](.claude/skills/experience-storytelling/SKILL.md) | (선택) 살아남은 게임만 사람 인터뷰 |
| | [**council**](.claude/skills/council/SKILL.md) | 여러 회사 모델 회의(세 경우에만) |
| | [**greybox**](.claude/skills/greybox/SKILL.md) | 회색 블록으로 크기·동선·랜드마크 먼저 걸어 보기 |
| | [**autoplaytest**](.claude/skills/autoplaytest/SKILL.md) | Studio MCP 자동 플레이테스트 + 화면 판정 |
| | [**roblox-testing**](.claude/skills/roblox-testing/SKILL.md) | Lune 테스트 규칙 |
| | [**teardown**](.claude/skills/teardown/SKILL.md) | 인기 게임 합법 분해 → `docs/refs/teardowns/` |
| | [**mashup-scout**](.claude/skills/mashup-scout/SKILL.md) | 유행 게임 두 개 섞기 후보 점수 → AI 4개 교차 심사(여럿이 구리면 버림) → MVP 묶음 3~5개 |
| 문서 틀 | [`game.md`](docs/templates/game.md) · [`decision-card.md`](docs/templates/decision-card.md) · [`teardown.md`](docs/templates/teardown.md) | 게임 한 장, 결정 카드, 분해 |

## 실측 규칙

- `harness.json`의 `components`: `trial`(시험 중) → `kept`(남김) 또는 `removed`(뺌). `ab: true`면 task 번호 홀짝으로 켜고 끈다.
- 켠 쪽과 끈 쪽이 각각 3개 이상 모이면 `measure`로 완료율·재시도·비용·시간·결정 카드 수를 비교한다. 켠 쪽이 나빠지지 않고, 늘어난 비용보다 얻는 게 클 때만 남긴다.
- 실제로 돌린 결과는 이 README에 그대로 붙인다(지어낸 숫자 없음).
- [VMC 하네스](https://vibemafiaclub.com)가 깔려 있으면 phase마다 **착수 선언 가드**가 켜진다. 에이전트가 첫 편집 전에 목표와 고칠 범위를 선언해야 편집이 열린다. 선택 사항이고 상용이다.

## 출처

러너·CTO 판정 틀·도메인 스토리텔링 규칙은 [greatSumini/cc-system](https://github.com/greatSumini/skills/tree/17179bd0fff9ef3d5cec51322b11411f48051760)(현재 `greatSumini/skills`, 러너가 있던 시점의 커밋), 계획·리뷰 체크리스트는 [garrytan/gstack](https://github.com/garrytan/gstack), 회의 절차는 [affaan-m/ECC](https://github.com/affaan-m/ECC)를 바탕으로 다시 썼다. 모두 MIT이며 자세한 내용은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있다.
방법론 근거는 Hofer·Schwentner *Domain Storytelling*, Roblox 공식 문서([analytics](https://create.roblox.com/docs/production/analytics) · [onboarding funnel](https://create.roblox.com/docs/production/analytics/funnel-events) · [coding harness](https://create.roblox.com/docs/ai/coding-harness))다.

MIT License.
