# 历史兼容契约：证据盘点

这是 [#110](https://github.com/ERerGB/SkillTrace/issues/110) 的第一阶段静态盘点，不代表所有历史接口都稳定，也不代表行为已经兼容。兼容基线从 **0.12.0** 开始。0.12.0 与 0.12.1 的 wheel 是固定版本提交的可复现构建；0.13.0 起使用正式发布的 wheel。[历史基线清单](../../release-migration-baselines.json) 记录准确 SHA-256。

[盘点结果](../../compatibility/pinned-wheel-inventory.json) 来自九个真实固定 wheel，无需执行其代码，记录命令入口、按模块归集的字面量 argparse 注册、Schema 文件及其摘要、Python 要求、许可和声明依赖。静态注册只是候选证据：同名指令可能出现在不同分支，动态指令可能未计入，名字未移除并不能证明参数、退出码、JSON 结果或行为兼容。

| 历史版本 | 字面量命令注册（模块 + 名称） | Schema 文件 |
| --- | ---: | ---: |
| 0.12.0 | 51 | 16 |
| 0.12.1 | 51 | 16 |
| 0.13.0 | 57 | 16 |
| 0.14.0 | 62 | 19 |
| 0.14.1 | 68 | 19 |
| 0.14.2 | 70 | 19 |
| 0.14.3 | 72 | 19 |
| 0.14.4 | 73 | 19 |
| 0.15.0 | 73 | 19 |

0.12.0 的字面量注册和 Schema 路径在 0.15.0 中均未缺失。两个既有 Schema 有变化：生命周期 core v1 新增操作及原生快照信息，工作区声明 v1 添加可选依赖、身份、发现信息。旧工作区 Schema 会拒绝新增字段，因此兼容有方向：新版本读取旧输入，不等于旧严格客户端读取新输出。每个方向均须独立测试、使用明确的格式版本，或提供安全迁移路径。

## 复现静态盘点

准备[发布迁移流程](../../releasing.md#historical-data-and-installation-migration-gate)要求的精确历史 wheel 后，在仓库目录运行：

```bash
python scripts/compatibility_inventory.py --baselines "$BASELINES" --out /tmp/compatibility-inventory.json
cmp docs/compatibility/pinned-wheel-inventory.json /tmp/compatibility-inventory.json
```

## 实包历史矩阵

[有限验收收据](../../compatibility/observed-0.12-to-0.15-candidate.json) 对比九个固定历史 wheel
与 [#109](https://github.com/ERerGB/SkillTrace/pull/109) 尚未发布的 0.15.0 候选，
提交 `e7e9819`，wheel 摘要
`d66147f51306910601922b97caa81392b0426261221dfe1cfcde21b547380c82`。
在 Python 3.12 / Linux 隔离状态中，全部历史命令路径均保留，未发现非增量参数变化。
0.12.0 与 0.12.1 各有 76 个实际解析路径，候选为 112 个。实际解析在业务代码
执行之前拦截，不代表各命令行为已经验证。五项真实只读控制（metadata 错误、
重复检查、发现 JSON、未知参数、用例文件不变）乘九个版本，45/45 与候选一致，
同时验证独立的固定预期值，避免共同失效导致误判。
全部历史版本和候选均接受旧工作区声明；0.14.0 前的三个严格校验器拒绝新增
`skill_ids` 的声明。不会自动丢弃字段来制造兼容。

[历史 CLI 契约盘点](../../compatibility/historical-cli-contract-v1.json) 保存九个版本中 107 个实际解析路径的首次观测，
及逐版本的参数、默认值、选择、类型、必填属性变体。对 nargs 为 '*' 和 '?' 的可选位置参数，
统一记录其语义为可选：CPython 补丁版本中的 argparse 私有 required 属性有所差异。
这一项归一化已通过本机与 GitHub Linux 独立收据的字节一致验证。其他参数默认值不变，
盘点不代表完整行为或 Python SDK 支持。

Linux 历史迁移作业以真实候选 wheel 重跑有限用例。意外变化会阻断有限门禁，
但不代表尚未测试的 API、原生宿主、受管写入或完整降级兼容。

```bash
python scripts/compatibility_matrix.py --baselines "$BASELINES" --candidate "$WHEEL" --candidate-sha256 "$SHA256" --out /tmp/compatibility-matrix --require-bounded-pass
python scripts/compatibility_cli_contract.py --receipts /tmp/compatibility-matrix --out /tmp/historical-cli-contract-v1.json
cmp docs/compatibility/historical-cli-contract-v1.json /tmp/historical-cli-contract-v1.json
```

## 兼容承诺及方向

[机器可读契约](../../compatibility/public-contract-v1.json) 区分稳定身份、受兼容审查的接口、
实验和内部能力、安全修正及暂停能力。契约类别不等于验收结果，状态与边界分别记录实际证据。
历史首次观测版本不代表该功能最初引入时间。[源码身份盘点](../../compatibility/native-identity-source-history.json)
记录准确的历史 release/source commits 和稳定 Skill/插件名称，并不证明原生宿主运行。

[实包声明消费者收据](../../compatibility/declaration-consumer-0.12-to-candidate.json) 在每个固定实包及候选
运行九项用例，同时核验公开版本 import。检查旧最小声明/override、0.14.0 起新增的三个字段，以及拒绝未知字段、
越界路径、重复 baseline 或 Skill ID。接受后原内容不变。这里直接证明 0.12/0.13 的**实际运行解析器**
会拒绝新版扩展字段，不只是在 JSON Schema 上排斥。该方向边界不等于新版读取旧输入发生回归。

**升级路径：** 保留旧声明与已批准计划的原字节副本；在使用 `skill_ids`、`dependency_files`、
`cursor_shared_discovery` 前先升级消费侧 CLI。按消费版本校验，并为同一 owner 审批新的计划。
不可为了兼容而删除这些字段，否则可能丢弃身份、依赖检查或发现意图。如果不能升级消费者，
不得将扩展声明交给旧版，也不可直接重放新版计划。新版能读旧输入不代表活动状态可以降级。
完整降级另由 #112 跟踪。

**0.13 hosted Catalog：** 保持 `SKILLTRACE_HOSTED_CATALOG` 关闭。已测试的替代路径是本地保留 release，
而非新远程订阅：从历史已批准计划导出已经审查过的保留 release，然后为同一 workspace 生成新的本地计划。
历史验收证明零变化回放、安装/版本 ID 及字节不变、无网络请求。
参阅[保留 release 恢复](../../workspace-management.md)和[历史迁移审查](../../release-audits/0.12-to-0.14.3-review.md)。
缺少历史计划或已验证 release 字节时停止；不要构造替换内容、迁移凭据或为了绕过 404 重新打开远程功能。
旧远程规划仍为 DEFERRED，不宣称兼容。

## 下一阶段证据

继续扩大实际输出和 API 消费者测试，并分别核验证明原生组件支持、恢复和制品来源。
内部领域 facade 不是新的公开 SDK。不能恢复 0.12.0 不安全的跨项目私有访问。
