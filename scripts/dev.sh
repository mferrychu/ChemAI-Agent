#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
source scripts/python.sh

"$PY" -m uvicorn backend.app.main:app --port 8000 --reload-dir backend --reload &
backend=$!
npm --prefix frontend run dev &
frontend=$!

cleanup() {
  if [ "${OS:-}" = Windows_NT ]; then
    taskkill //T //F //PID "$backend" >/dev/null 2>&1 || true
    taskkill //T //F //PID "$frontend" >/dev/null 2>&1 || true
  else
    kill "$backend" "$frontend" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
wait -n "$backend" "$frontend"
