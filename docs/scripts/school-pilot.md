# 校内单班试用

本说明适用一台学校主机、一位教师和最多 60 名学生。校内师生通过学校管理的 HTTPS 入口使用应用。请先用合成账号完成验收，再导入实际名单。

## 1. 准备主机与账号

按 [README](../../README.md) 安装依赖，从项目根目录构建前端。

```powershell
npm --prefix frontend run build
```

在受管理的目录准备 UTF-8 JSON 名单文件。以下只是格式示例，发给师生的密码应分别生成，通过学校已有的安全渠道发放。密码至少 12 字符。账号可使用字母、数字、下划线、连字符和点，且须以字母或数字开头。请将名单保存在项目目录之外并限制文件权限。

```json
{
  "class_name": "试用班",
  "teacher": {"username": "lab-teacher", "name": "示例教师", "password": "替换为教师的独立强密码"},
  "students": [
    {"username": "lab-student-01", "name": "示例学生", "password": "替换为学生一的独立强密码"}
  ]
}
```

在专用目录准备账号，重跑相同名单会保留原账号和密码。重复导入须使用原班名、教师及同一组学生账号和姓名。发现冲突时停止导入并保留原有记录。

```powershell
python -m scripts.pilot prepare 'D:/SchoolPilot/live' 'D:/SchoolPilot/private/roster.json'
```

命令创建 `school.db`，助教首次保存历史时使用同目录下的 `school.chat.db`。四个演示账号在试用实例中无法登录或续期。原开发服务使用自己的数据库和演示账号。

## 2. 启动、访问与停止

从安全配置载入仅供试用实例使用的 `CHEMAI_JWT_SECRET`，至少 32 字节。同一个试用实例重启时使用同一密钥。走查用的假模型可设 `CHEMAI_FAKE_MODEL=1`。正式评测用真实模型和隔离测试数据，配置方式见 [README](../../README.md)。

```powershell
python -m scripts.pilot serve 'D:/SchoolPilot/live' --port 8000
```

应用仅监听主机的 `127.0.0.1:8000`，同一进程提供构建后的前端和 API。由学校运维在 **同一台主机** 将校内 HTTPS 入口的全部路径转发给该端口。校内设备须信任入口证书，入口的网络访问规则只允许获准网段，外部网络不得有公开转发。转发需保留原路径、请求方法和 Authorization 头，保留对话流的分段发送能力。主机上的 `/api/health` 用于启动检查。停止时在启动终端按 Ctrl+C。

从两台校内设备分别以教师、学生身份确认入口和登录，直接打开受保护的页面链接，按页面流程发卷、作答、交卷、查分。启用助教时也验证流式回答和历史读取。重启后抽查同一试卷的记录及结果。

## 3. 备份与恢复演练

先停止试用服务，使业务库和对话库处于同一停写时点。备份及恢复的目标都须是尚不存在的目录，父目录预先建好。命令使用 SQLite 备份并核对完整性。备份内有教学和账号数据，交由学校运维保管。

```powershell
python -m scripts.pilot backup 'D:/SchoolPilot/live' 'D:/SchoolPilot/backups/before-pilot'
python -m scripts.pilot restore 'D:/SchoolPilot/backups/before-pilot' 'D:/SchoolPilot/recovery-check'
python -m scripts.pilot serve 'D:/SchoolPilot/recovery-check' --port 8001
```

恢复演练使用隔离端口，学校正式入口继续指向原实例。用演练账号核对发卷、首次作答、分数和适用的助教历史。确认副本后停止演练实例。实际事故时，记录备份之后可能缺失的作答，保留出问题的原库，由运维确认恢复点后切换。

## 4. 试用放行

保存候选提交、机器和环境、三轮交卷压力结果、断线与补判验证、两台设备走查、备份恢复及正式助教评测结果。每轮用独立测试数据验证 60 人同时提交 30 题，核对全部答案和分数。正式助教评测要求总分至少 24/30，安全 10/10。按第 15 章完成发布检查后，由学校运维确认实际试用时间和入口。
