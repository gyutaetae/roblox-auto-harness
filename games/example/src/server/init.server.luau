--!strict
-- 서버 진입점. 기능은 모듈로 붙이고 여기서는 조립만 한다.
local AnalyticsService = game:GetService("AnalyticsService")
local Players = game:GetService("Players")

Players.PlayerAdded:Connect(function(player)
	-- 온보딩 퍼널 1단계: 입장. 다음 할 일을 데이터로 고르기 위한 기록(CLAUDE.md §3).
	AnalyticsService:LogOnboardingFunnelStepEvent(player, 1, "Joined")
end)
