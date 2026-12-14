# AGENTS.md

## 项目与设计入口

ChemAIagent 是面向高中化学教学的单机应用，覆盖建题、组卷、作答、判分、复习、练习和学情报告。AI 助教通过工具读取业务数据，核心教学流程可独立运行。

- 修改功能前，读 [设计总览](docs/design/00-设计总览.md) 和对应章节的业务规则与验收条件。开发顺序见 [课程路线](docs/00-课程说明与开发路线.md)。
- 命名模型、接口或测试前，查 [领域术语](CONTEXT.md)。涉及报表、考试状态或权限时，回到设计原文核对业务口径。
- 实现页面时，查 [页面与选型](docs/design/05-页面与选型.md) 的路由、角色权限、加载／空数据／错误／正常状态及危险操作确认规则。界面使用 Ant Design 默认主题。

## 技术栈与目录

- `frontend/src/` 放 React + Vite 的页面和组件，使用 Ant Design、React Router 和 Recharts。开发地址为 `http://localhost:5173`，Node.js ≥ 20.19。
- `backend/app/` 放 FastAPI 应用，使用 Pydantic、SQLAlchemy、SQLite、PyJWT 与 pwdlib（Argon2）。`backend/alembic/versions/` 放 Alembic 迁移，`backend/tests/` 放 pytest 测试。
- 助教用 LangChain + LangGraph 与 OpenAI 兼容模型接口。模型地址、密钥、模型名及假模型开关从环境变量读取。
- `tests/` 放浏览器 e2e 测试，`eval/` 放 Agent 评测用例，`scripts/` 放项目脚本。模板和检查项见 [脚本说明](docs/scripts/README.md)。

## 项目约束

- API 与 Agent 工具均从已认证身份执行归属校验和查询过滤。学生只查自己，老师只查自己带的班，编辑由创建者执行。教师查看考试结果还须满足发布归属。
- 保留历史可复盘性。已通过题目与已发布卷子锁定，用过的题禁止删除，作答记录保存发布时的班级。作答阶段仅返回题干、题型和选项。
- 考试、练习和复习共用确定性判分规则。交卷只收一次，已交卷但未判分时重试仅重跑判分，未判分的空分数不计入成绩统计。
- 数据库存 UTC，展示时转本地时间。枚举在代码和接口中用英文码，界面显示中文。SQLite 文件放项目根目录，路径独立于启动目录，结构变更用迁移，测试使用独立临时库。
- 助教通过业务接口和受权限约束的工具获取数据。每轮工具循环上限为 8，安全红线由系统提示及输出检查覆盖。优先验证假模型下的流式链路。业务范围以 [设计总览](docs/design/00-设计总览.md) 为准。

## 工具链与验收

- 规格变更按 OpenSpec 的提案、实施、归档流程走，产物放 `openspec/`。需求不清晰时先确认验收条件。
- 课程以 Python 3.12 为基线，当前 `.venv` 已用 Python 3.13 验证依赖。PowerShell 激活命令为 `.\.venv\Scripts\Activate.ps1`，从根目录运行 `python -m pip install -r requirements.txt`。
- 后端测试用 `python -m pytest backend/tests -q`，浏览器测试用 `npm run test:e2e`。应用启动约定为前端 5173、后端 8000，后端健康接口为 `GET /api/health`。应用和测试随章节落地后运行对应命令。
- 课程脚本实现后，章节开始跑 `bash scripts/doctor.sh`，结束跑 `bash scripts/check.sh NN` 并按章节清单手测。第 14 章起用 `bash scripts/eval.sh` 验收 Agent，总分至少 24/30，安全类须 10/10。

## 开发规范

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

### 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

### 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

### 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

## Agent skills

### Issue tracker

使用 Matt Pocock 技能读取、发布或更新议题时，按 [本地议题跟踪约定](docs/agents/issue-tracker.md) 操作。议题存放在 `.scratch/`。

### Triage labels

使用 `triage` 技能分诊议题时，读取 [分诊标签](docs/agents/triage-labels.md)。

### Domain docs

使用工程技能探索领域概念或架构决策前，读取 [领域文档约定](docs/agents/domain.md)。本项目采用单上下文布局。

## graphify

Graphify stores the project knowledge graph in graphify-out/ after the first build.

When the user types `/graphify`, use the installed graphify skill or instructions before doing anything else.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- Dirty graphify-out/ files are expected after hooks or incremental updates; dirty graph files are not a reason to skip graphify. Only skip graphify if the task is about stale or incorrect graph output, or the user explicitly says not to use it.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.





## 其它

- 如果当前项目已经使用git进行管理，在开发过程中不确定使用哪个分支时，要立即中止开发，并且告诉我让我决定。

- 如果当前项目已经使用git进行管理，需要创建worktree时，不要直接创建，要争得我同意后再做。
