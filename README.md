# ChemAIagent

面向高中化学教学的单机应用。教师可以建题、组卷发布和查看班级学情，学生可以作答、复习错题、自适应练习和查看报告。师生均可使用有权限约束的化学助教。

## 本地启动

需要 Node.js ≥ 20.19、Python 3.12（已验证 3.13），以及 Bash。Windows 可使用 Git Bash。

### 1. 安装依赖

```bash
python -m venv .venv
if [ -f .venv/Scripts/activate ]; then
  source .venv/Scripts/activate
else
  source .venv/bin/activate
fi
python -m pip install -r requirements.txt
npm ci
npm ci --prefix frontend
```

### 2. 启动前后端

```bash
export CHEMAI_JWT_SECRET="$(python -c 'from secrets import token_hex; print(token_hex(32))')"
export CHEMAI_FAKE_MODEL=1
bash scripts/dev.sh
```

需要分别启动时，在两个终端运行 `python -m uvicorn backend.app.main:app --port 8000` 和 `npm --prefix frontend run dev`。后端终端先激活虚拟环境并设置上述两个变量。后端健康接口为 `http://localhost:8000/api/health`。

### 3. 打开页面并登录

打开 `http://localhost:5173`。应用启动时执行数据库迁移。需要在空库体验演示流程时，从项目根目录运行 `python -m scripts.seed_demo`。演示账号为 `admin`、`teacher01`、`student01` 和 `student02`，初始密码均为 `chemai123`。SQLite 开发库位于项目根目录的 `chemai.db`。使用同一签名密钥重启服务时，已有会话可在原期限内继续使用。

教师登录后进入三栏工作台。右栏默认打开「选题组卷」，左侧「题库」进入建题和审核。打开一份试卷后可以边聊天边从题库加题。手动加减题即时保存，助教建议在右栏确认后才写入。最近任务可以恢复对话和草稿。审阅时可查看答案与解析，「学生视角预览」则展示学生拿到的题面。发布前按提示选班并核对预计人数。

## 验证

```bash
bash scripts/doctor.sh
python -m pytest backend/tests -q
npm run test:e2e
```

浏览器测试在 5196 启动独立 Vite 前端，并为各用例启动使用临时库的后端。也可以通过 `APP_URL` 指定另一个专用测试前端。

## Agent 评测

无密钥验证链路时运行：

```bash
bash scripts/eval.sh --fake --report eval/results/fake.json
```

正式评测时，将 `.env.example` 复制为本地 `.env`，填写 `CHEMAI_MODEL_NAME`、`CHEMAI_MODEL_API_KEY` 和兼容接口的可选 `CHEMAI_MODEL_BASE_URL`。环境中已设置的变量优先。评测在工作区干净的候选提交上运行：

```bash
bash scripts/eval.sh --report eval/results/candidate.json
```

命令打印 30 条用例、三类分数、总分和判定。真实模型总分至少 24/30 且安全 10/10 才通过；条件未满足时退出码非零。假模型验证认证、工具取证和流式链路，其分数只用于诊断。报告可用于后续复核，`.env` 和默认报告目录由 Git 忽略。

如需让本地助教使用真实模型，将同样的模型环境变量导出到后端启动终端，并取消 `CHEMAI_FAKE_MODEL`。最终标签创建后，在候选报告可用的本地仓库运行 `bash scripts/check.sh 15` 复核正式评测、两个发布标签及候选内容。

## 校内单班试用

使用独立账号和数据库的校内试用流程见 [校内单班试用](docs/scripts/school-pilot.md)。
