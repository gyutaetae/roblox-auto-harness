--!strict
-- 테스트용 비교 도구. 실패하면 error 를 던지고 러너(tests/run.luau)가 잡아 센다.

export type Expectation = {
	toBe: (expected: any) -> (),
	toEqual: (expected: any) -> (),
	toBeNear: (expected: number, eps: number?) -> (),
	toThrow: (part: string?) -> (),
}

local function show(v: any): string
	if type(v) == "string" then
		return string.format("%q", v)
	end
	if type(v) ~= "table" then
		return tostring(v)
	end
	local keys = {}
	for k in v do
		table.insert(keys, k)
	end
	table.sort(keys, function(a, b)
		return tostring(a) < tostring(b)
	end)
	local parts = {}
	for _, k in keys do
		table.insert(parts, `{tostring(k)}={show(v[k])}`)
	end
	return "{" .. table.concat(parts, ", ") .. "}"
end

local function deepEqual(a: any, b: any): boolean
	if a == b then
		return true
	end
	if type(a) ~= "table" or type(b) ~= "table" then
		return false
	end
	for k, v in a do
		if not deepEqual(v, b[k]) then
			return false
		end
	end
	for k in b do
		if a[k] == nil then
			return false
		end
	end
	return true
end

local function expect(actual: any): Expectation
	return {
		toBe = function(expected: any)
			if actual ~= expected then
				error(`기대 {show(expected)}, 실제 {show(actual)}`, 2)
			end
		end,
		toEqual = function(expected: any)
			if not deepEqual(actual, expected) then
				error(`기대 {show(expected)}, 실제 {show(actual)}`, 2)
			end
		end,
		toBeNear = function(expected: number, eps: number?)
			local e = eps or 1e-6
			-- NaN 은 어떤 비교도 거짓이라 `not (<=)` 꼴로 써야 실패로 잡힌다
			if type(actual) ~= "number" or not (math.abs(actual - expected) <= e) then
				error(`기대 {expected} ± {e}, 실제 {show(actual)}`, 2)
			end
		end,
		toThrow = function(part: string?)
			local ok, err = pcall(actual)
			if ok then
				error("오류를 기대했지만 나지 않음", 2)
			end
			if part ~= nil and not string.find(tostring(err), part, 1, true) then
				error(`오류 글에 {show(part)} 기대, 실제 {show(tostring(err))}`, 2)
			end
		end,
	}
end

return expect
