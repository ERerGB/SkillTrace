# 安装指南服务的权限范围

这份文件定义项目允许做什么，以及每项操作由谁授权。
[机器可读示例](../services/install-guide/permissions.example.json)只是范围说明，
**不是可执行 IAM 策略，也不会修改 Cloudflare 或连接器权限**。文件中不保存凭据。

## 项目边界

- 仓库：`ERerGB/skills-auditor`。指南、采集、统计接口与测试由本项目维护。
- Cloudflare：仅 `SkillTrace`，账户 `80420dde6c4becefcd8dc4f7503cbce6`。
- Worker：`skills-auditor-guide-staging`、`skills-auditor-guide`。
- D1：分别使用同名数据库，数据库 ID 待创建后核实记录；测试与生产不共用数据。
- 入口：使用 `workers.dev`。本项目不需要修改 DNS、Zone 或自定义路由。
- OSS Traffic Ops：仅消费统计接口，不直接连接 D1，不持有 Cloudflare 管理凭据。

## 容器授权与操作范围

专属容器通过 Wrangler 设备登录管理 SkillTrace。授权回执包含 `account:read`、
`user:read`、`workers_scripts:write`、`d1:write` 和 `offline_access`。
访问令牌可刷新。项目在 Git 外保存仅属主可读写的登录状态。控制端沿用只读连接。

初始化、发布及迁移共用此账户授权。Worker 与 D1 写权限覆盖账户内同类资源，
包括盘点时已有的非项目 Worker。执行方须核对项目资源名、环境和 D1 UUID。
运行时各自使用同环境的 DB binding。OSS Traffic Ops 仅领取应用级 `STATS_TOKEN`。

统计服务的内容与数据契约见[指南说明](install-guide.md)和[接口说明](install-guide-api.md)。

部署顺序及证据要求见[部署与验收步骤](install-guide-deployment.md)。
