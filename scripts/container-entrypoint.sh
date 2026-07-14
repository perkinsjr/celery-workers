#!/bin/sh
set -eu

role="${BURBOT_ROLE:-${1:-api}}"
case "$role" in
  api)
    exec uvicorn burbot_api.production:app --host 0.0.0.0 --port "${PORT:-8080}" ;;
  ingest|enrichment|maintenance)
    exec celery -A burbot_workers.app:celery_app worker \
      --loglevel="${BURBOT_LOG_LEVEL:-INFO}" --queues="$role" \
      --concurrency="${BURBOT_WORKER_CONCURRENCY:-2}" ;;
  scheduler)
    exec celery -A burbot_workers.app:celery_app beat \
      --loglevel="${BURBOT_LOG_LEVEL:-INFO}" \
      --schedule="${BURBOT_BEAT_SCHEDULE_PATH:-/var/run/burbot/celerybeat-schedule}" ;;
  migrate)
    exec alembic upgrade head ;;
  *)
    echo "unknown BURBOT_ROLE: $role" >&2
    exit 64 ;;
esac
