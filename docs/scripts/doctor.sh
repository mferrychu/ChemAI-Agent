#!/usr/bin/env bash
# 开工体检：每章开始前跑一次，全绿才开工。
# 用法：bash scripts/doctor.sh
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)

GREEN='\033[32m'; RED='\033[31m'; YELLOW='\033[33m'; NC='\033[0m'
fail=0
ok()   { printf "${GREEN}[OK]${NC}   %s\n" "$1"; }
bad()  { printf "${RED}[FAIL]${NC} %s\n" "$1"; fail=1; }
warn() { printf "${YELLOW}[WARN]${NC} %s\n" "$1"; }

# 优先用项目里的虚拟环境，不依赖是否激活
if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  PY=python
fi

echo "== 环境 =="
if command -v node >/dev/null 2>&1; then
  v=$(node -v | tr -d 'v')
  lowest=$(printf '%s\n20.19\n' "$v" | sort -V | head -1)
  if [ "$lowest" = "20.19" ]; then ok "Node $v"; else bad "Node $v（需要 ≥ 20.19）"; fi
else
  bad "Node 未安装"
fi

if [ -x "$PY" ] || command -v "$PY" >/dev/null 2>&1; then
  py=$("$PY" -V 2>&1 | awk '{print $2}')
  case "$py" in 3.12*|3.13*) ok "Python $py" ;; *) bad "Python $py（需要 3.12）" ;; esac
  [ "$PY" = "python" ] && warn "没有 .venv，正在用系统 Python（第 02 章会建）"
else
  bad "Python 未安装"
fi

if command -v git >/dev/null 2>&1; then ok "Git $(git --version | awk '{print $3}')"; else bad "Git 未安装"; fi

echo
echo "== 依赖 =="
if [ -f backend/requirements.txt ]; then
  installed=$("$PY" -m pip list --format=freeze 2>/dev/null | cut -d= -f1 | tr 'A-Z' 'a-z' | tr '-' '_')
  missing=""
  while IFS= read -r line; do
    case "$line" in ""|\#*|-*) continue ;; esac
    name=$(printf '%s' "$line" | sed 's/[^A-Za-z0-9_.-].*//' | tr 'A-Z' 'a-z' | tr '-' '_')
    [ -z "$name" ] && continue
    if ! printf '%s\n' "$installed" | grep -qx "$name"; then missing="$missing $name"; fi
  done < backend/requirements.txt
  if [ -z "$missing" ]; then
    ok "requirements.txt 里的依赖已安装"
  else
    bad "缺少依赖:$missing（$PY -m pip install -r backend/requirements.txt）"
  fi
elif [ -d backend ]; then
  warn "还没有 backend/requirements.txt（第 02 章会建）"
else
  warn "还没有 backend/（第 02 章会建）"
fi

if [ -d frontend/node_modules ]; then ok "前端依赖已安装"; else warn "frontend/node_modules 不存在（第 01 章会建）"; fi

echo
echo "== 数据 =="
if [ -f chemai.db ]; then ok "数据库文件存在"; else warn "chemai.db 不存在（第 02 章会建）"; fi

echo
echo "== 测试 =="
if [ -d backend/tests ] && [ -n "$(ls -A backend/tests 2>/dev/null)" ]; then
  if (cd backend && "$PY" -m pytest -q >/tmp/chemai_doctor_pytest.log 2>&1); then
    ok "pytest 全绿"
  else
    bad "pytest 有失败，日志见 /tmp/chemai_doctor_pytest.log"
  fi
else
  warn "还没有测试（第 02 章会建）"
fi

echo
echo "== 后端健康 =="
if [ -d backend ]; then
  ( cd backend && exec "$PY" -m uvicorn app.main:app --port 8000 >/tmp/chemai_doctor_uvicorn.log 2>&1 ) &
  pid=$!
  health=0
  for _ in $(seq 1 20); do
    sleep 0.5
    if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then health=1; break; fi
  done
  if [ "${OS:-}" = "Windows_NT" ]; then
    taskkill //T //F //PID "$pid" >/dev/null 2>&1
  else
    kill "$pid" 2>/dev/null
  fi
  wait 2>/dev/null
  if [ "$health" = "1" ]; then ok "GET /api/health 正常"; else bad "后端起不来或 /api/health 非 200，日志见 /tmp/chemai_doctor_uvicorn.log"; fi
else
  warn "跳过（后端还不存在）"
fi

echo
if [ "$fail" -ne 0 ]; then
  printf "${RED}体检未通过，先修再开工。${NC}\n"
  exit 1
fi
printf "${GREEN}体检通过，可以开工。${NC}\n"
