--!strict
-- Lune 테스트 러너: tests/**/*.spec.luau 를 찾아 돌린다. roblox/ 폴더에서 `lune run tests/run.luau [--only <부분 이름>]`.
-- spec 모양: return function(t) t.test("이름", function() t.expect(a).toBe(b) end) end
-- 실행한 테스트가 0개면 실패(exit 1) — 빈 통과를 막는다.
local fs = require("@lune/fs")
local process = require("@lune/process")
local expect = require("./lib/expect")

export type T = {
	test: (name: string, fn: () -> ()) -> (),
	skip: (name: string, reason: string) -> (),
	expect: typeof(expect),
}

local only: string? = nil
for i, arg in process.args do
	if arg == "--only" then
		only = process.args[i + 1]
	end
end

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
findSpecs("tests", specs)

local passed, skipped = 0, 0
local failures: { string } = {}

for _, path in specs do
	-- "tests/a/b.spec.luau" → "./a/b.spec" (이 파일 기준 상대 경로)
	local rel = "./" .. string.sub(path, #"tests/" + 1, -#".luau" - 1)
	local label = string.sub(path, #"tests/" + 1)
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
