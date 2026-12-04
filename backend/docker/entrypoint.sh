#!/bin/sh
set -eu

case "${1:-api}" in
  api)
    alembic upgrade head
    python -m app.cli seed-users
    python -m app.cli prepare-reporting
    python -m app.cli load-samples --if-empty
    # One process: Prometheus counters are per process, so several workers would split them.
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
    ;;
  intelligence)
    exec uvicorn app.intelligence.service:app --host 0.0.0.0 --port 8001 --no-access-log
    ;;
  *)
    exec "$@"
    ;;
esac
