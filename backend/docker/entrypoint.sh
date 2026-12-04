#!/bin/sh
set -eu

case "${1:-api}" in
  api)
    alembic upgrade head
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${API_WORKERS:-2}" --no-access-log
    ;;
  intelligence)
    exec uvicorn app.intelligence.service:app --host 0.0.0.0 --port 8001 --no-access-log
    ;;
  *)
    exec "$@"
    ;;
esac
