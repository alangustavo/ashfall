#!/bin/bash
# Keep the paper trader running (cron: @reboot and */5 * * * *). flock = one copy only.
cd "$(dirname "$0")" || exit 1
exec 9>/tmp/ashfall_paper.lock
flock -n 9 || exit 0
[ -f .env ] && { set -a; . ./.env; set +a; }
PY=${PYTHON:-python3}
exec "$PY" -u -m ashfall.paper >> data/paper.out 2>&1
