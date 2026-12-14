#!/usr/bin/env bash
# 同时启动前后端。Ctrl+C 一起停。
# 用法：bash scripts/dev.sh
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)

if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  PY=python
  echo "提示：没有找到 .venv，正在用系统 Python。第 02 章会建虚拟环境。"
fi

echo "后端  http://127.0.0.1:8000"
echo "前端  http://localhost:5173"
echo

( cd backend && exec "$PY" -m uvicorn app.main:app --reload --port 8000 ) &
BACK=$!

( cd frontend && npm run dev ) &
FRONT=$!

cleanup() {
  if [ "${OS:-}" = "Windows_NT" ]; then
    taskkill //T //F //PID "$BACK" >/dev/null 2>&1
    taskkill //T //F //PID "$FRONT" >/dev/null 2>&1
  else
    kill "$BACK" "$FRONT" 2>/dev/null
  fi
  wait 2>/dev/null
}
trap cleanup INT TERM

wait
