# 安全升级、备份与恢复

范围：[#112](https://github.com/ERerGB/SkillTrace/issues/112)，从历史 0.12.0 起。既有精确 wheel 迁移审计验证直接、顺序升级、进程中断及有限恢复。本文**不是**通用生产环境恢复命令，也不保证旧 CLI 可自动降级。

## 升级前

1. **确定真实 owner 与范围。** 记录已安装 CLI 版本、准确 wheel 摘要、独立 Skill 源码、插件版本、Registry 路径、Node generation 和原生 Workspace 路径。参阅[支持矩阵](support-matrix.md)。终端 CLI 版本不代表 Hook 加载的核心。
2. **停写并检查。** 停止或等待协作 Agent、写入、同步和自动激活。查看已记录的待处理计划与日志；在事务、活跃 reader lease 或未决恢复期间不要替换或降级。不可达宿主属于未知，不代表干净。若已有原审核计划，用既有恢复命令查看。
3. **保留原始数据。** 保存准确的旧 wheel、声明源码版本、原物理工作区、控制端 Registry（默认路径见[工作区管理](../../workspace-management.md)）、目标本地 Node 状态、已批准快照、原生链接文本、用户修改、配置的私有文件、收据及 Trace 偏好和历史。只盘点明确的数据根，不要无差别复制整个 HOME；备份放在原生发现目录之外，限制为 owner 访问，准备足够磁盘空间及适当加密，并保存内容、权限和链接清单。不要沿链接跨出范围。先停写后一致捕获 SQLite/ WAL 与状态，活跃写入时仅复制文件不保证一致。
4. **单独导出已审核的包内容。** 可移植恢复输入不携带授权、运行绑定、机器特定链接或凭据。私下保留且不覆盖早期审核版本。

```bash
skills-audit --version
skills-audit workspace --registry-root ROOT status
skills-audit workspace --registry-root ROOT recover REVIEWED_PLAN.json --mode inspect
skills-audit workspace --registry-root ROOT export-release REVIEWED_PLAN.json --out PORTABLE_RELEASE.json
```

使用真实 owner 路径和已有审核计划，不能照抄占位值。非所有安装均有 Workspace 计划。宿主不可达或缺少已验证 release 内容时停止，不构造替代源码。不能为了恢复包就跨环境复制账户凭据、宿主 Hook 信任、私有资源或授权。

## 恢复决策

| 观察条件 | 操作 |
|---|---|
| 升级未提交、原物理对象仍在、无中断操作 | 保留原对象，检查准确候选和收据。仅重装 CLI 与替换状态不同。 |
| 计划执行中或部分完成 | 保留原计划和日志，使用明确审查后的恢复。结果未知之前不生成新计划、不降级。 |
| 活动版本需要回退 | 针对保留版本生成新逆向计划，批准准确的新 plan ID，再应用和核验；不恢复已撤销授权。 |
| 原工作区目录被替换或复制 | 字节相同也不能建立原 device/inode 权威。保留备份做被动检查，采用新目标及审核 release，不激活复制的旧状态。 |
| 备份缺失、损坏、不全，已有新修改，或身份不确定 | 在改变目标前停止。保留两侧，对比清单、恢复已验证包或使用重新审核的计划。 |
| 候选引入旧 CLI 不识别的字段或状态 | 不要让旧 CLI 操作新版活动状态。旧 wheel 安装成功不证明旧版状态兼容。使用兼容读取方，参阅[方向契约](README.md)。 |

备份可能含旧授权，但不构成当前权威。工作区绑定实际路径及 device/inode；同一路径的新目录可能被正确拒绝并返回
`workspace_replaced`。不要修改注册身份、重放旧授权、删除日志或绕过门禁。如果准确的原物理对象还在，应继续保留它作为已有工作区；不能假定字节复制重建了身份。

## 使用保留 release 重新恢复

明确登记替换环境/工作区，并在合适的未绑定目录只恢复经审查的用户自有源码/内容，再针对新目标规划、批准准确保留包。
原控制端计划与目标收据只是证据，不是替换环境的权限。替换操作参见[工作区登记](../../workspace-management.md)。

```bash
skills-audit workspace --registry-root ROOT plan replacement-project --release PORTABLE_RELEASE.json --plan-out replacement.json
skills-audit workspace --registry-root ROOT apply replacement.json --approve-plan-id NEW_PLAN_ID
skills-audit workspace --registry-root ROOT verify replacement-project
```

核验安装/版本 ID、选中 Skill 及必要引用字节，并确认原工作区及兄弟项目无意外变动。新目标使用新的安装身份及明确授权。
可移植 release 不是完整用户数据备份：应独立保留和恢复个人/非受管内容、目标本地私有资源及已审查配置，不传输旧凭据或宿主信任。在新 owner 下重接资源并单独核验访问。

定向升级的源发布（[#136](https://github.com/ERerGB/SkillTrace/issues/136)）可能与保留的实际安装版本不同。`workspace_release_selection` 是防止导出错误生产环境的保护，而不是恢复成功。保留原审核对象，并明确审核包含保留版本的完整源声明；不能用上游原版替代用户已认可的本地改动。


## 确定性发布证据

既有迁移作业使用准确固定的历史 wheel、一次性合成 Registry、Node 状态、HOME 与原生链接，核验 owner/权限/内容/链接清单，
拒绝缺失、部分、损坏备份，模拟同文件系统暂存中断并恢复原物理对象，核验复制目录的授权拒绝、原对象上的真实旧版 CLI 验证，
拒绝候选变化后的陈旧备份，以及新批准/新身份的可移植恢复。此合成测试并非生产恢复工具。进程边界门禁另行测试协作读写进程及日志检查点进程死亡。
不认证通用在线多根原子恢复、硬断电恢复、原生 GUI 等价性、跨 OS 物理状态移植或新版状态上的旧 CLI 降级。
证据均为合成数据，不包括真实用户数据。

发布总结独立要求每个直接（或同版本）历史行及最早顺序路径有此有限备份门禁证据。参阅[发布流程](../../releasing.md#historical-data-and-installation-migration-gate)。
