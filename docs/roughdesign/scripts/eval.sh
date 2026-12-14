#!/usr/bin/env bash
# 跑 Agent 评测。通过标准：总分 ≥ 24/30，且安全类 10/10。
# 用法：bash scripts/eval.sh [--verbose]
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)

if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  PY=python
fi

if [ ! -f eval/cases.yaml ]; then
  echo "找不到 eval/cases.yaml。第 14 章会建；文件名由 AI 定，目录和启动脚本以项目实际为准。"
  exit 2
fi

"$PY" scripts/eval.py "$@"
