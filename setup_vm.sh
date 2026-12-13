#!/usr/bin/env bash
# Oracle Cloud(춘천/서울) Ubuntu VM 에서 한 번만 실행한다.
#   bash setup_vm.sh
# 하는 일: git·python3 확인 → GitHub 전용 SSH 키 생성 → (키 등록 후) 레포 clone → KOFIA 접속 확인 → cron 등록
set -euo pipefail
REPO="git@github.com:sejeans/kofia-jobs.git"
DIR="$HOME/kofia-jobs"
KEY="$HOME/.ssh/kofia_jobs_deploy"

sudo apt-get update -qq && sudo apt-get install -y -qq git python3 >/dev/null
sudo timedatectl set-timezone Asia/Seoul || true

# 1) 이 레포에만 쓰는 배포 키
if [ ! -f "$KEY" ]; then
  mkdir -p ~/.ssh && chmod 700 ~/.ssh
  ssh-keygen -t ed25519 -N "" -C "kofia-jobs-vm" -f "$KEY" >/dev/null
  cat >> ~/.ssh/config <<EOF
Host github.com
  IdentityFile $KEY
  IdentitiesOnly yes
EOF
  ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
  echo
  echo "아래 공개키를 GitHub > sejeans/kofia-jobs > Settings > Deploy keys > Add deploy key 에"
  echo "붙여넣고 'Allow write access' 를 체크한 뒤, 이 스크립트를 다시 실행하세요."
  echo "----------------------------------------------------------------"
  cat "$KEY.pub"
  echo "----------------------------------------------------------------"
  exit 0
fi

# 2) clone
if [ ! -d "$DIR/.git" ]; then
  git clone -q "$REPO" "$DIR"
fi
chmod +x "$DIR/run.sh"

# 3) KOFIA 접속 확인 (국내 IP 여야 열린다)
code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 20 \
  -A "Mozilla/5.0" "https://www.kofia.or.kr/brd/m_96/list.do?page=1" || true)
echo "KOFIA 응답: $code"
if [ "$code" != "200" ]; then
  echo "[중단] KOFIA 에 접속되지 않습니다. VM 리전이 춘천/서울인지 확인하세요."
  exit 1
fi

# 4) cron: 매일 06:30, 18:30 (KST). 아침 Claude 작업보다 먼저 돌게 한다.
LINE="30 6,18 * * * $DIR/run.sh"
( crontab -l 2>/dev/null | grep -v "kofia-jobs/run.sh" ; echo "$LINE" ) | crontab -
echo "cron 등록: $LINE"

# 5) 첫 실행
"$DIR/run.sh" && echo "첫 실행 완료. 로그: $DIR/logs/" || echo "첫 실행 실패. 로그: $DIR/logs/"
tail -5 "$DIR"/logs/*.log
