# Run from the project root.
if [ -x .venv/Scripts/python.exe ]; then
  PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then
  PY=.venv/bin/python
else
  printf '%s\n' '缺少项目虚拟环境，请先运行 python -m venv .venv' >&2
  return 1
fi
