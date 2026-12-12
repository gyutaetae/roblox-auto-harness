---
name: roblox-testing
description: Roblox 게임 코드를 Studio 없이 Lune 으로 테스트하는 규칙. 새 로직을 만들거나 고치는 모든 phase 에서 테스트를 쓸 때 본다.
---

# roblox-testing

## 구조
- 순수 로직(계산·규칙·데이터 변환·상태 전이)은 `games/<game>/src/shared/` 에 Roblox 인스턴스 없이 쓴다 → Lune 으로 바로 테스트.
- Roblox API 가 필요한 부분은 얇은 껍데기(서비스 접근)만 두고, 로직은 인자로 받는다(예: 시간·난수·저장소를 함수 인자로).
- 테스트: `games/<game>/tests/<이름>.spec.luau`
```lua
local Zones = require("../src/shared/Zones")
return function(t)
	t.test("정문에서 광장까지 경로가 끊기지 않는다", function()
		t.expect(Zones.pathOk("gate", "plaza")).toBe(true)
	end)
end
```
- 실행: `lune run packages/testkit/run.luau games/<game>/tests packages [--only 이름]`. 실패하면 `FAIL <파일> › <이름>` 줄이 나온다 — 러너가 이 줄로 '새로 깨진 테스트'를 센다. 테스트가 0개면 실패다.

## 규칙
- 동작 하나에 그 동작이 깨지면 실패하는 테스트 하나. 구현을 그대로 베낀 테스트·항상 통과하는 테스트 금지.
- 버그를 고치면 그 버그를 다시 잡는 테스트를 먼저 쓴다.
- 데이터에서 나온 숫자(크기·거리·시간)는 상수 파일 하나에 두고 테스트도 그걸 읽는다.
- 체감·배치·화면은 Lune 으로 흉내 내지 말고 `autoplaytest` 로.
- 린트·포맷: `selene games/<game> packages`, `stylua --check games/<game> packages` (게이트가 돌린다).
