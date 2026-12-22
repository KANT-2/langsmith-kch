#!/usr/bin/env bash
# 새 Ubuntu 서버에서 한 번 실행한다 (EC2 user data). 키는 넣지 않는다: 끝나면 ttedon-keys로 직접 입력.
set -euo pipefail
WEB_ORIGIN="${WEB_ORIGIN:?화면 주소를 WEB_ORIGIN=https://... 로 넣어 주세요}"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
HOME_DIR=/opt/ttedon
export DEBIAN_FRONTEND=noninteractive

if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
apt-get update -q && apt-get install -yq docker.io docker-compose-v2 docker-buildx openssl
systemctl enable --now docker

T=$(curl -sf -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
IP=$(curl -sf -H "X-aws-ec2-metadata-token: $T" http://169.254.169.254/latest/meta-data/public-ipv4)
install -d -m 700 "$HOME_DIR"
umask 077
[ -f "$HOME_DIR/compose.env" ] || cat > "$HOME_DIR/compose.env" <<E
DB_PASSWORD=$(openssl rand -hex 24)
API_HOST=${IP//./-}.sslip.io
E
[ -f "$HOME_DIR/.env" ] || cat > "$HOME_DIR/.env" <<E
PRODUCTION_MODE=true
APP_BASE_URL=$WEB_ORIGIN
CORS_ORIGINS=["$WEB_ORIGIN"]
AUTH_SUCCESS_REDIRECT=$WEB_ORIGIN/
CONNECTOR_SUCCESS_REDIRECT=$WEB_ORIGIN/settings
SESSION_COOKIE_SECURE=true
SESSION_COOKIE_SAMESITE=lax
SESSION_CREATE_LIMIT=60
ALLOW_INCOMPLETE_APPROVAL=false
AUTH_PROVIDER=google
CONNECTOR_TOKEN_KEY=$(openssl rand -hex 32)
INTERNAL_TICK_TOKEN=$(openssl rand -hex 24)
LANGSMITH_TRACING=false
LANGSMITH_PROJECT=langsmith-kch
SERVICE_DAILY_LLM_TOKENS=600000
E
cat > /usr/local/bin/ttedon <<E
#!/usr/bin/env bash
cd "$REPO_DIR/deploy/aws" && exec docker compose --env-file "$HOME_DIR/compose.env" "\$@"
E
install -m 755 "$REPO_DIR/deploy/aws/keys.sh" /usr/local/bin/ttedon-keys
chmod 755 /usr/local/bin/ttedon
/usr/local/bin/ttedon build backend
/usr/local/bin/ttedon up -d db
touch "$HOME_DIR/ready"
echo "준비 끝. sudo ttedon-keys 로 키를 입력하세요."
