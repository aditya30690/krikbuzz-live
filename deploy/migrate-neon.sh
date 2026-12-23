#!/bin/sh
# Copy the existing data (users, match, balls, commentary, predictions, chat) from the Neon
# development database into the server's Postgres. Run ON THE SERVER, once, BEFORE the first
# `docker compose up` of the API. The Neon URL is read from the terminal, never stored.
#   sudo sh deploy/migrate-neon.sh
set -eu
cd "$(dirname "$0")"
printf 'Neon connection string (postgresql://...): '
stty -echo 2>/dev/null || true
read -r NEON_URL
stty echo 2>/dev/null || true
echo
docker compose up -d postgres
until docker compose exec -T postgres pg_isready -U krikbuzz -d krikbuzz >/dev/null 2>&1; do sleep 1; done
# Same major version as the server's Postgres; schema "krikbuzz" holds every table.
docker run --rm -e NEON_URL="$NEON_URL" postgres:18-alpine sh -c 'pg_dump "$NEON_URL" --schema=krikbuzz --no-owner --no-privileges' \
  | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -q -U krikbuzz -d krikbuzz
docker compose exec -T postgres psql -U krikbuzz -d krikbuzz -tAc \
  "select 'users '||(select count(*) from krikbuzz.users)||', balls '||(select count(*) from krikbuzz.balls)||', last seq '||(select coalesce(max(seq),0) from krikbuzz.balls)"
