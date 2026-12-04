#!/usr/bin/env bash
set -euo pipefail

cd /app

echo "[hf-space] Running Alembic migrations..."
python backend/scripts/migrate.py upgrade

WORKER_PID=""
API_PID=""

cleanup() {
    echo "[hf-space] Shutting down processes..."
    if [ -n "${API_PID}" ] && kill -0 "${API_PID}" 2>/dev/null; then
        kill -TERM "${API_PID}" 2>/dev/null || true
    fi
    if [ -n "${WORKER_PID}" ] && kill -0 "${WORKER_PID}" 2>/dev/null; then
        kill -TERM "${WORKER_PID}" 2>/dev/null || true
    fi
    wait || true
}

trap cleanup SIGTERM SIGINT

echo "[hf-space] Starting Celery worker (concurrency=${CELERY_CONCURRENCY:-2})..."
celery -A celery_app worker --loglevel=info --concurrency="${CELERY_CONCURRENCY:-2}" &
WORKER_PID=$!

echo "[hf-space] Starting FastAPI server on 0.0.0.0:${PORT:-7860}..."
uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-7860}" &
API_PID=$!

while true; do
    if ! kill -0 "${WORKER_PID}" 2>/dev/null; then
        wait "${WORKER_PID}" || EXIT_CODE=$?
        EXIT_CODE="${EXIT_CODE:-1}"
        echo "[hf-space] Celery worker exited unexpectedly (code=${EXIT_CODE}); stopping API..." >&2
        cleanup
        exit "${EXIT_CODE}"
    fi
    if ! kill -0 "${API_PID}" 2>/dev/null; then
        wait "${API_PID}" || EXIT_CODE=$?
        EXIT_CODE="${EXIT_CODE:-1}"
        echo "[hf-space] FastAPI server exited unexpectedly (code=${EXIT_CODE}); stopping worker..." >&2
        cleanup
        exit "${EXIT_CODE}"
    fi
    sleep 2
done
