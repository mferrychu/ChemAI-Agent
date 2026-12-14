# Spec Delta

## Purpose

为单机教学应用提供可复现的本地运行和验收环境，使阶段性功能能够在浏览器里独立验证，并使自动测试与教学开发数据相互隔离。

## ADDED Requirements

### Requirement: 本地启动与健康检查

本地应用 SHALL 在约定地址提供前端和后端服务。后端 SHALL 提供无需认证的 `GET /api/health` 健康检查。

#### Scenario: 在本机运行前后端

- **WHEN** 开发者按项目的本地启动方式运行前后端
- **THEN** 浏览器可访问 `http://localhost:5173`，无需凭证访问 `http://localhost:8000/api/health` 返回 HTTP 200 和表示成功的响应

### Requirement: 数据库与测试隔离

本地开发数据库 SHALL 位于项目根目录，数据库定位 SHALL 独立于服务的启动目录。自动化测试 SHALL 为每个测试使用独立的临时数据库。

#### Scenario: 从不同目录重启服务

- **WHEN** 开发者在题库中建题后，从另一个受支持的启动目录重启后端
- **THEN** 服务仍使用同一个开发数据库，已创建的题目仍可读取

#### Scenario: 运行自动化测试

- **WHEN** 在已有开发题库的环境中运行测试
- **THEN** 各测试使用各自的临时数据库，开发数据库的题目数据保持原样

### Requirement: 本地检查与回归

从第 02 章起，项目 SHALL 提供开发前体检与按章验收。体检覆盖运行环境、根目录 requirements.txt 中的依赖、数据库、测试及后端健康，按章验收运行全量测试和适用的健康检查。任一适用检查失败时，命令 SHALL 以非零状态退出。

#### Scenario: 后端健康检查失败

- **WHEN** 运行第 02 章验收且后端健康检查失败
- **THEN** 命令报告失败项并以非零状态退出

#### Scenario: 项目依赖缺失

- **WHEN** 当前 Python 环境缺少根目录 requirements.txt 声明的依赖
- **THEN** 体检报告缺失依赖并以非零状态退出
