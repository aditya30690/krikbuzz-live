#!/bin/sh
# One-time production setup on a fresh Ubuntu 22.04+ or Debian 12 VM (x86-64 or ARM64).
# Run ON THE SERVER from the cloned repository:   sudo sh deploy/setup.sh [domain]
# Secrets are generated here, on the server, and written only to .env (mode 600). Nothing
# secret is printed. Add the AI keys afterwards with:  sudo nano .env
set -eu
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

# 1. Swap: building the images needs more memory than a 1 GB VM has.
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# 2. Docker Engine + Compose plugin (official install script).
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh

# 3. Host firewall: Oracle Ubuntu images reject everything but SSH in iptables.
if iptables -S INPUT 2>/dev/null | grep -q REJECT; then
  for p in 80 443; do
    iptables -C INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport "$p" -j ACCEPT
  done
  iptables -C INPUT -p udp --dport 443 -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p udp --dport 443 -j ACCEPT
  if command -v netfilter-persistent >/dev/null; then netfilter-persistent save >/dev/null; fi
fi

# 4. Environment file with generated secrets (an existing .env is never overwritten).
if [ ! -f .env ]; then
  ip=$(curl -fsS https://api.ipify.org)
  domain=${1:-$(echo "$ip" | tr . -).sslip.io}
  printf 'Admin e-mail (the existing admin account, if you migrate data): '
  read -r admin
  rnd() { openssl rand -base64 96 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
  pg=$(rnd 32)
  rd=$(rnd 32)
  umask 077
  cat > .env <<EOF
APP_ENV=production
DOMAIN=$domain
PUBLIC_URL=https://$domain
CORS_ORIGINS=
POSTGRES_PASSWORD=$pg
DATABASE_URL=postgresql://krikbuzz:$pg@postgres:5432/krikbuzz
DATABASE_SCHEMA=krikbuzz
REDIS_PASSWORD=$rd
REDIS_URL=redis://:$rd@redis:6379/0
SIMULATOR_IDLE_PAUSE_SECONDS=0
JWT_SECRET=$(rnd 64)
JWT_TTL_MINUTES=1440
ADMIN_EMAIL=$admin
ADMIN_PASSWORD=$(rnd 24)
GROQ_API_KEY=
GEMINI_API_KEY=
WEBAUTHN_RP_ID=$domain
WEBAUTHN_RP_NAME=Krikbuzz Live
WEBAUTHN_ORIGINS=https://$domain
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_SSL=false
MAIL_FROM=
EOF
  chmod 600 .env
  echo "Created .env for https://$domain (admin password: grep ADMIN_PASSWORD .env)"
fi
ln -sf ../.env deploy/.env # compose reads variables from deploy/.env

cd deploy
# 5. Web Push keys, generated once inside the API image.
if ! grep -q '^VAPID_PRIVATE_KEY=.' ../.env; then
  docker compose build api1
  docker compose run --rm --no-deps -T api1 python -m app.services.webpush | sed "s#^VAPID_SUBJECT=.*#VAPID_SUBJECT=https://$(grep '^DOMAIN=' ../.env | cut -d= -f2)#" >> ../.env
fi

# 6. Nightly backup at 03:15, kept 7 days.
# (`|| true`: under `set -e` an empty crontab made grep exit 1 and skipped the install.)
{ crontab -l 2>/dev/null | grep -v 'deploy/backup.sh' || true; echo "15 3 * * * $ROOT/deploy/backup.sh"; } | crontab -
crontab -l | grep -q 'deploy/backup.sh' || { echo "Backup cron was not installed."; exit 1; }
echo "Setup done. Next: add GROQ_API_KEY / GEMINI_API_KEY to $ROOT/.env, optionally run"
echo "deploy/migrate-neon.sh, then start:  cd $ROOT/deploy && sudo docker compose up -d --build"
