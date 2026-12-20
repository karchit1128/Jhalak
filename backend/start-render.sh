#!/usr/bin/env bash
set -e

python -m alembic upgrade head

python -m app.worker &
worker_pid=$!
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:?Render must set PORT}" &
api_pid=$!

cleanup() {
  kill "$worker_pid" "$api_pid" 2>/dev/null || true
  wait "$worker_pid" "$api_pid" 2>/dev/null || true
}

trap cleanup EXIT
trap 'exit 0' TERM INT
wait -n "$worker_pid" "$api_pid"
# One process exiting successfully still leaves the service unhealthy.
exit 1
