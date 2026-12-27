#!/bin/sh
# Rolling update ON THE SERVER after new code is in place:   sudo sh deploy/update.sh
# Builds first, then recreates the API instances one at a time, waiting for each to be healthy,
# so the other instance keeps the simulator lease (no delivery gap) and serves fans meanwhile.
set -eu
cd "$(dirname "$0")"
docker compose build -q api1 api2 web
# The CPU-bound model (if running) is paused during the hand-over so the instances starting up and
# taking the simulator lease get the CPU: on 27 Dec, a deploy under a saturated model produced the
# only two delivery gaps above 3 s that day (5.2 s). AI calls wait or fall back meanwhile.
llm_paused=""
if [ "$(docker inspect -f '{{.State.Running}}' krikbuzz-llm-1 2>/dev/null)" = true ]; then
  docker pause krikbuzz-llm-1 >/dev/null && llm_paused=1
fi
trap '[ -n "$llm_paused" ] && docker unpause krikbuzz-llm-1 >/dev/null 2>&1 || true' EXIT
for s in api1 api2; do
  docker compose up -d --no-deps --no-build --force-recreate "$s" 2>/dev/null
  i=0
  until [ "$(docker inspect -f '{{.State.Health.Status}}' "krikbuzz-$s-1")" = healthy ]; do
    i=$((i + 1)); [ "$i" -lt 90 ] || { echo "$s did not become healthy"; exit 1; }; sleep 1
  done
  echo "$s updated"
done
docker compose up -d --no-deps --no-build web 2>/dev/null
echo "web up to date"
