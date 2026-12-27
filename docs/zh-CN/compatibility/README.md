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

Linux 历史迁移作业以真实候选 wheel 重跑有限用例。意外变化会阻断有限门禁，
但不代表尚未测试的 API、原生宿主、受管写入或完整降级兼容。

```bash
python scripts/compatibility_matrix.py --baselines "$BASELINES" --candidate "$WHEEL" --candidate-sha256 "$SHA256" --out /tmp/compatibility-matrix --require-bounded-pass
```

## 下一阶段证据

记录实包命令参数、已公开 Python 入口、JSON 结果，在隔离用例测试历史消费者和状态，并根据文档与使用方审查确定接口稳定性。不能恢复 0.12.0 不安全的跨项目私有访问。0.13 旧 Catalog 服务规划已暂停，主动启用后仍有 404 缺口；本地保留证据不能证明此云端操作兼容。参阅[历史迁移审查](../../release-audits/0.12-to-0.14.3-review.md)。
