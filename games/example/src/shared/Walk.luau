--!strict
-- 예시 순수 로직: 실제 거리(m)를 Roblox 걸음 시간(초)으로. 그레이박스 사전 계산·테스트가 같은 상수를 쓴다.
local Walk = {}

Walk.METERS_PER_STUD = 0.28
Walk.WALK_SPEED = 16 -- studs/초 (Roblox 기본)

function Walk.seconds(meters: number, walkSpeed: number?): number
	assert(meters >= 0, "meters 는 0 이상")
	local speed = walkSpeed or Walk.WALK_SPEED
	return (meters / Walk.METERS_PER_STUD) / speed
end

return Walk
