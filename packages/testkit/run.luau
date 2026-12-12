--!strict
-- Lune 테스트 러너(모든 게임 공용). 저장소 맨 위에서:
--   lune run packages/testkit/run.luau <폴더> [<폴더> ...] [--only <부분 이름>]
--   예) lune run packages/testkit/run.luau games/example/tests packages
-- spec 모양: return function(t) t.test("이름", function() t.expect(a).toBe(b) end) end
-- 실행한 테스트가 0개면 실패(exit 1) — 빈 통과를 막는다.
local fs = require("@lune/fs")
local process = require("@lune/process")
local expect = require("./expect")

export type T = {
	test: (name: string, fn: () -> ()) -> (),
	skip: (name: string, reason: string) -> (),
	expect: typeof(expect),
}

local only: string? = nil
local dirs: { string } = {}
local skipNext = false
for i, arg in process.args do
	if skipNext then
		skipNext = false
	elseif arg == "--only" then
		only = process.args[i + 1]
		skipNext = true
	else
		table.insert(dirs, (string.gsub(arg, "/$", "")))
	end
end
assert(#dirs > 0, "테스트 폴더를 하나 이상 넘겨라")

local function findSpecs(dir: string, out: { string })
	local names = fs.readDir(dir)
	table.sort(names)
	for _, name in names do
		local path = `{dir}/{name}`
		if fs.isDir(path) then
			findSpecs(path, out)
		elseif string.sub(name, -10) == ".spec.luau" then
			table.insert(out, path)
		end
	end
end

local specs: { string } = {}
for _, dir in dirs do
	if fs.isDir(dir) then
		findSpecs(dir, specs)
	end
end

local passed, skipped = 0, 0
local failures: { string } = {}

for _, path in specs do
	-- 저장소 기준 "games/x/tests/a.spec.luau" → 이 파일(packages/testkit) 기준 "../../games/x/tests/a.spec"
	local rel = "../../" .. string.sub(path, 1, -#".luau" - 1)
	local label = path
	local t: T = {
		expect = expect,
		test = function(name: string, fn: () -> ())
			local full = `{label} › {name}`
			if only ~= nil and not string.find(full, only, 1, true) then
				return
			end
			local ok, err = xpcall(fn, function(e)
				return debug.traceback(tostring(e), 2)
			end)
			if ok then
				passed += 1
			else
				table.insert(failures, `FAIL {full}\n    {tostring(err)}`)
			end
		end,
		skip = function(name: string, reason: string)
			skipped += 1
			print(`SKIP {label} › {name} — {reason}`)
		end,
	}
	local ok, err = pcall(function()
		local spec = (require :: any)(rel)
		assert(type(spec) == "function", "spec 은 function(t) 를 돌려줘야 한다")
		spec(t)
	end)
	if not ok then
		table.insert(failures, `FAIL {label} (불러오기 실패)\n    {tostring(err)}`)
	end
end

for _, line in failures do
	print(line)
end
print(`{passed} passed, {#failures} failed` .. (if skipped > 0 then `, {skipped} skipped` else ""))
if #failures > 0 then
	process.exit(1)
end
if passed == 0 then
	print("실행한 테스트가 0개 — 실패로 처리")
	process.exit(1)
end
