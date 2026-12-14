#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
source scripts/python.sh

node -e 'const [major, minor] = process.versions.node.split(".").map(Number); if (major < 20 || (major === 20 && minor < 19)) throw Error("需要 Node.js ≥ 20.19")'
"$PY" -c 'import sys; assert sys.version_info >= (3, 12), "需要 Python ≥ 3.12"'
git --version
"$PY" - <<'PYTHON'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

missing = []
for line in Path("requirements.txt").read_text(encoding="utf-8").splitlines():
    requirement = line.strip()
    if not requirement or requirement.startswith("#"):
        continue
    package = requirement.split("==", 1)[0].split("[", 1)[0]
    try:
        version(package)
    except PackageNotFoundError:
        missing.append(package)
if missing:
    raise SystemExit("缺少依赖: " + ", ".join(missing))
PYTHON
npm --prefix frontend ls --depth=0
"$PY" -m pytest backend/tests -q
npm run test:e2e
"$PY" - <<'PYTHON'
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from secrets import token_hex

from fastapi.testclient import TestClient

from backend.app.main import create_app

os.environ['CHEMAI_JWT_SECRET'] = token_hex(32)
with TemporaryDirectory() as directory:
    with TestClient(create_app(Path(directory) / "doctor.db")) as client:
        response = client.get("/api/health")
        response.raise_for_status()
        assert response.json()["success"]
print("临时数据库初始化与 GET /api/health 正常")
PYTHON
