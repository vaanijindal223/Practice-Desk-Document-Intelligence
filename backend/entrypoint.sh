#!/bin/sh
set -eu

python -m backend.worker &
WORKER_PID=$!

terminate() {
  kill "$WORKER_PID" 2>/dev/null || true
  wait "$WORKER_PID" 2>/dev/null || true
}
trap terminate TERM INT

exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"
