#!/usr/bin/env bash
# 章节验收：bash scripts/check.sh 05
# 只查行为，不查文件位置——文件放在哪由 AI 决定。
set -u
cd "$(dirname "$0")/.." || exit 1
source scripts/python.sh || exit 1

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
  local label="$1" output
  shift
  if output=$("$@" 2>&1); then
    ok "$label"
  else
    bad "$label"
    printf '%s\n' "$output"
  fi
}

run_eval() {
  if bash scripts/eval.sh --report "$1"; then
    ok "正式 Agent 评测通过"
  else
    bad "正式 Agent 评测未通过"
  fi
}

echo "== 第 $N 章验收 =="

case "$N" in
  02|03)
    run "后端测试" "$PY" -m pytest backend/tests -q
    run "浏览器测试" npm run test:e2e
    run "后端健康检查" curl -fsS http://127.0.0.1:8000/api/health
    ;;
  04|05|06|07|08|09|10|11|12|13)
    run "后端测试" "$PY" -m pytest backend/tests -q
    ;;
  14)
    run "后端测试" "$PY" -m pytest backend/tests -q
    run_eval eval/results/ch14.json
    ;;
  15)
    run "后端测试" "$PY" -m pytest backend/tests -q
    run "版本标签和候选评测证据" bash scripts/eval.sh --verify-release "${2:-eval/results/candidate.json}"
    if [ "$fail" -eq 0 ]; then run_eval eval/results/release.json; fi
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
