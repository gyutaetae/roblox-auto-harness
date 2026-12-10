#!/usr/bin/env bash
# 상시 루프. 재부팅 뒤 자동 시작하려면 이 스크립트를 시작 프로그램(Windows 시작 폴더 vbs, systemd, cron @reboot 등)에 건다.
# 멈추기: touch tasks/STOP  (지우면 다시 돈다)
# 로그: tasks/run.log
cd "$(dirname "$0")/.." || exit 1
LOCK="${TMPDIR:-/tmp}/roblox-auto-harness-$(pwd | md5sum | cut -c1-8).lock"
exec 9>"$LOCK"
flock -n 9 || { echo "이미 다른 루프가 돌고 있음"; exit 0; }
while true; do
  python3 harness/run.py loop >> tasks/run.log 2>&1
  sleep 60   # 러너가 죽으면 1분 뒤 다시 띄운다
done
