# SkillTrace · 下一版本（草稿）

此候选基于 0.15.0，尚未确定正式版本号与发布时间。已发布的
0.15.0 wheel 和历史发布说明保持不变。

## 弃用与迁移

### 弃用或移除

- **新增弃用：** 无；本候选未移除任何公开命令或方法。
  `skills-audit` 是受支持的兼容命令，未来的新脚本推荐使用
  `skilltrace`，未设定移除日期。Python 安装包 `skills-auditor`、
  导入名 `skills_auditor`、Skill ID、插件 ID 和市场注册名不改。
- **旧方法仍受支持：** v1 的 `integrate/apply/verify` 及已有计划和
  回执继续兼容。`route --apply`、`dedup --apply` 在历史使用与迁移
  审查前继续默认启用；此功能开关不等于授权。新建需要不可变快照和
  授权的安装时，建议使用受管生命周期。暂无已批准的淘汰日期。
- **平台限制：** Windows 原生新增只读检查，不支持受管写入；
  不支持的命令会在写入前拒绝。这不是 Linux/macOS 能力的弃用。

### 兼容性与迁移步骤

- 等新版本正式发布后，使用其准确 wheel 原地升级现有 Python 安装；
  保留安装状态、本地文件、授权和 Trace 偏好。使用 `skills-audit`
  的现有自动化无需改动。如采用新名字，只替换第一段命令为
  `skilltrace`，旧命令和导入继续可用。无需全局重装或转换 Skill ID。
- 仅升级 CLI 不会同步独立 Skill、原生插件或已注册远程环境。
  参照[安装指南](../install.md)用 `skilltrace upgrade inspect`
  检查真实副本，不覆盖无关项目/全局 Skill，不复制 Hook 信任。
  对指定已启用别名使用 `workspace plan --focus-skill` 生成计划，
  审查并批准准确计划 ID 后应用。
- 若已有 v1 实时链接安装需要受管快照，按
  [受管生命周期迁移](../managed-lifecycle.md)使用已验证旧回执显式迁移；
  不把 v1 回执当作受管授权，也不静默转换已有安装。
- Windows 原生受管写入请继续使用 Linux/macOS 或 WSL 的 Linux 文件系统。
  保留原 POSIX 状态，不把受管存储直接复制到 Windows 驱动器。

### 验证与回滚

在同一已安装环境运行新旧命令；检查入口、来源版本、插件和所选工作区，
再验证实际选择的文件内容。聚焦升级完成后保留原计划，使用
`workspace rollback reviewed.json --plan-out inverse.json` 生成逆向计划，
重新审查并批准后再应用，保证无关版本和授权不变。降级前完成新版 CLI
的未结束事务，不要直接覆盖安装旧 wheel。诊断及自愿反馈见
[Feedback 指南](../feedback.md)。

## 新能力

品牌命令别名、聚焦版本升级、Windows 有限原生检查、可选 Agent Feedback。
Feedback 默认关闭，需要审批准确的报告内容。它不是自动遥测、完整 Windows
受管生命周期实现，也不是模型行为质量改进的证据。

发版维护新增[无回归与 Feedback 到修复闭环](../compatibility/no-regressions.md)。这是有限候选门禁，不代表所有历史工作流或模型表现均已验证，也不能凭收件回执认定修复。

Issue #63：Claude Code 可选项目盘点入口，将明确的独立同名 Skill 问句绑定到
宿主提供的当前目录，不回退至 Git 根或全局目录。候选实包冒烟验证父子项目
范围及显式盘点命令；该候选真实 Claude 原生触发和模型回答仍未验证。启用
前审核新插件及准确的 Python 核心。

- [旧路由根链接修正（#4）](https://github.com/ERerGB/SkillTrace/issues/4)：归档或删除前预览实际受影响的直接根目录符号链接，仅将关系明确、属于同一 Skill 包的链接切到获选版本，再移除旧文件。跨包、状态变化、间接链接、路径重叠或受管权限冲突时拒绝修改，不隐式动其他 Skill。已失效入口仅报告、不自动修复；原有路由动作序列化字段维持不变。
