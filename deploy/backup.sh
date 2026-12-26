#!/bin/sh
# Nightly database backup on the server (cron, installed by setup.sh: 15 3 * * * <repo>/deploy/backup.sh).
# Keeps 7 days of compressed dumps in deploy/backups (git-ignored).
set -eu
cd "$(dirname "$0")"
mkdir -p backups
docker compose exec -T postgres pg_dump -U krikbuzz -d krikbuzz --no-owner | gzip > "backups/krikbuzz-$(date +%F).sql.gz"
find backups -name 'krikbuzz-*.sql.gz' -mtime +7 -delete
