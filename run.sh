#!/usr/bin/env bash
# cron 이 부르는 스크립트. 수집 후 바뀐 게 있으면 GitHub 에 올린다.
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p logs
LOG="logs/$(TZ=Asia/Seoul date +%Y-%m).log"
exec >>"$LOG" 2>&1
echo "===== $(TZ=Asia/Seoul date '+%F %T') ====="

git pull -q --rebase origin main || echo "[주의] git pull 실패, 그대로 진행"
python3 crawl.py
rc=$?

if [ -n "$(git status --porcelain data/)" ]; then
  git add data/
  git -c user.name="kofia-jobs-bot" -c user.email="kofia-jobs-bot@users.noreply.github.com" \
      commit -q -m "data: $(TZ=Asia/Seoul date '+%F %H:%M') 수집"
  git push -q origin main && echo "push 완료" || echo "[실패] git push"
else
  echo "변경 없음"
fi
exit $rc
