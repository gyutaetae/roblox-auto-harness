local Walk = require("../src/shared/Walk")

return function(t)
	t.test("280m 는 기본 속도로 62.5초", function()
		t.expect(Walk.seconds(280)).toBeNear(62.5, 1e-6)
	end)
	t.test("음수 거리는 거부", function()
		t.expect(function()
			Walk.seconds(-1)
		end).toThrow("meters")
	end)
end
