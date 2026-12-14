# Proposal

## Why

登录页目前使用 Ant Design 默认样式，教师、学生和管理员页面则共用工作台主题及 ChemAIagent 标识。统一登录入口的外观，让用户在登录前后看到一致的产品标识和交互样式。

## What Changes

- 登录页复用工作台的配色、字体、控件和 ChemAIagent 标识。
- 桌面和窄屏使用单栏表单，统一账号、密码、提交按钮以及校验和错误提示的布局。

## Capabilities

### New Capabilities

### Modified Capabilities

- `identity-access`：补充登录页与工作台的视觉一致性和窄屏可用性要求。

## Impact

涉及前端登录页面及其样式，以及登录相关浏览器验收。认证接口、会话续期、角色权限和登录回跳沿用现有规则。
