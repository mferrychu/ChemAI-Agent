#!/usr/bin/env bash
# 章节验收：bash scripts/check.sh 05
# 只查行为，不查文件位置——文件放在哪由 AI 决定。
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

N="${1:-}"
if [ -z "$N" ]; then
  echo "用法：bash scripts/check.sh <章号>"
  echo "已实现的章号：02 03 04 05 06 07 08 09 10 11 12 13 14 15"
  exit 2
fi

GREEN='\033[32m'; RED='\033[31m'; NC='\033[0m'
fail=0
ok()  { printf "${GREEN}[OK]${NC}   %s\n" "$1"; }
bad() { printf "${RED}[FAIL]${NC} %s\n" "$1"; fail=1; }

run() {
  if eval "$1" >/tmp/chemai_check.log 2>&1; then
    ok "$2"
  else
    bad "$2（日志 /tmp/chemai_check.log）"
  fi
}

echo "== 第 $N 章验收 =="

case "$N" in
  02)
    run "cd backend && \"$PY\" -m pytest -q" "全量测试"
    run "curl -fsS http://127.0.0.1:8000/api/health" "后端健康检查"
    ;;
  03|04|05|06|07|08|09|10|11|12|13)
    run "cd backend && \"$PY\" -m pytest -q" "全量测试"
    ;;
  14)
    run "cd backend && \"$PY\" -m pytest -q" "全量测试"
    run "\"$PY\" scripts/eval.py" "30 条评测通过（≥24/30 且安全 10/10）"
    ;;
  15)
    run "cd backend && \"$PY\" -m pytest -q" "全量测试"
    run "\"$PY\" scripts/eval.py" "评测通过"
    if [ -n "$(git tag -l v1.0.0)" ]; then ok "版本标记 v1.0.0"; else bad "缺少 tag v1.0.0"; fi
    ;;
  *)
    echo "还没有第 $N 章的检查项。让 AI 在 scripts/check.sh 的 case 里补一条。"
    exit 2
    ;;
esac

echo
if [ "$fail" -ne 0 ]; then
  printf "${RED}本章未通过，不要往下走。${NC}\n"
  exit 1
fi
printf "${GREEN}本章通过。${NC}\n"
