# CI 与自动化

持续集成应验证源代码，创建机器可读的计划，并核验回执。应用于持久化开发者主目录是一种操作行为，而非测试。

## 测试层级

每个层级跨越不同的边界。通过较窄的层级并不代表通过更广泛的层级。

### 单元测试与协议检查

```bash
python3 -m coverage run -m unittest discover -s tests -v
python3 -m coverage report
```

该源套件涵盖模块行为、命令调度、验证、回滚、损坏证据和失败回执。分支感知覆盖率必须保持在90%及以上。持续集成（CI）在Python 3.9至3.14版本上运行此门控测试。

### 在干净环境中测试 wheel

```bash
python3 -m build
python3 scripts/run_artifact_tests.py smoke dist
```

运行器创建一个一次性虚拟环境，安装 wheel 及其在当前 Python 版本下声明的依赖， 将冒烟测试套件复制到检出目录之外，移除 `PYTHONPATH` 和 `PYTHONHOME`，然后核验已安装的导入、版本、帮助文本、模块入口点和 `skills-audit` 控制台脚本。目录参数必须恰好包含一个 `skills_auditor-*.whl`；当本地 `dist/` 包含旧版本构建时，传入精确的 wheel 路径。

### 已安装 CLI 的端到端测试

```bash
python3 scripts/run_artifact_tests.py e2e dist
```

E2E 套件仅调用从 wheel 安装的控制台脚本。它在 Cursor、Claude Code 和 Codex 项目及全局根目录中执行 `integrate → apply → verify → noop`，以及过期计划拒绝、归档行为和源漂移核验。CI 在 Linux 和 macOS 上运行它。这确立了文件系统集成契约；它不会启动下游宿主应用程序，也不声称模型级行为一致性。

分发任务分别构建两种包格式，检查 Markdown 链接，并运行 `scripts/check_distribution.py`.

## 检查源文件

```bash
skills-audit audit \
  --skills-dir .agents/skills \
  --fail-on-duplicate-names \
  --metadata-platform codex
```

## 检查集成计划

```bash
skills-audit integrate \
  --config skills-auditor.json \
  --format json \
  --plan-out .skills-auditor-local/ci-plan.json \
  > .skills-auditor-local/ci-plan-output.json
```

`integrate` 对于变更和 `noop` 都返回 `0`；如果策略需要区分它们，请检查 JSON 对象中的 `summary.changes`。退出 `2` 表示输入无效。退出 `3` 表示合约冲突。

## 核验回执

当受控应用作业生成回执时，在相同环境中核验它：

```bash
skills-audit verify \
  .skills-auditor-local/receipts/<receipt-id>.json \
  --format json
```

当链接或源代码树哈希值与回执不再匹配时，核验退出 `3`。

## 首先不要自动化的事项

在以下条件满足之前，不要安排应用操作：

- 仓库拥有一个已审核的 `skills-auditor.json`；
- 源根和目标根已备份或可丢弃；
- 归档行为已被理解；
- 任务保留计划和回执工件；
- 失败的回执有明确的交接负责人。

有关事务和部分失败边界，请参见 [integration-contract.md](integration-contract.md) 。

## 发布证据门禁

[发布流程](../releasing.md#logs-and-version-bound-documentation-gate)要求扫描隔离的测试和构建日志、与源提交绑定的双语文档制品，以及实际预览与正式站点回读。CI 在不依赖生产端点的前提下验证候选文档制品。成功的版本信号或一次正确的模型语义回答都不是发布回执。

影响原生 Runtime 的功能应验证选中安装 ID、实际版本及制品字节、宿主可观测的证据和实际报告的模型及推理强度。宿主无法提供确定性观察时记录 UNVERIFIED。模型回答的质量需要独立统计评估。

对真实宿主集成变更，若宿主支持，使用固定版本的真实宿主和本地可控的模型/API 替身。核验真实出站请求及工具结果中的内容，包括即使替身给出看似正确的答案，但缺少正确 Skill 字节也必须失败的反例。宿主读文件证明读取；捕获出站内容证明投递，而不证明理解。真实供应商的冒烟检查独立运行，质量结果不参与确定性门禁。


固定版本的 Codex App Server 检查使用合成原始/路由副本、本地替身和确定性的 shell 读取。核验已批准的安装与版本集合、原生发现、真实出站请求的完整 Skill 内容以及关联工具结果中的准确参考文件字节。即使替身最后给出正确答案，错误或缺失字节仍然失败。无需访问真实模型或用户凭证。始终执行的 **Required release contract summary** 检查每条必要 CI 管线，缺失或跳过都不算通过。经所有者审核后应将该检查设为 main 的必需状态。

### 云端测试基础设施 CI/CD

[云端测试索引](../cloud-test-index.json)记录在私有 staging 执行的测试契约，
其测试组标识同时关联私有 Ops 的资源生命周期索引。修改 staging 执行器需要
独立审阅、制品核验、鉴权健康与清理检查、明确的回滚目标，以及单独的模型
调用授权。详见[维护测试组](../test-groups.md#cloud-staging-lifecycle-and-coverage-index)。
