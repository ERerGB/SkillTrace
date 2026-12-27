# 组件与宿主支持矩阵

这是 [#111](https://github.com/ERerGB/SkillTrace/issues/111) 的支持契约，不承诺所有操作系统、宿主或模型组合。
[机器可读历史矩阵](../../compatibility/historical-support-v1.json) 记录准确源码提交、固定 wheel 摘要、Python 下限、独立 Skill 及插件 Skill 源码摘要、插件 Wrapper SHA-256、Registry 源码标识。独立 Skill 没有独立声明的语义版本，因此以源码提交与摘要标识，不借用 CLI 或插件版本。

| 历史 CLI | Python 下限 | 插件版本 | Registry 源码 | 当前 Wrapper + 旧 CLI |
|---|---|---|---|---|
| 0.12.0 | >=3.9 | 0.4.0 | 源码不存在 | 不支持采集 |
| 0.12.1 | >=3.9 | 0.4.1 | 源码不存在 | 不支持采集 |
| 0.13.0 | >=3.9 | 0.4.1 | 仅 release v1 | 不支持采集 |
| 0.14.0 | >=3.9 | 0.4.1 | 仅 release v1 | 不支持采集 |
| 0.14.1 | >=3.9 | 0.4.1 | 仅 release v1 | 不支持采集 |
| 0.14.2 | >=3.9 | 0.4.1 | 仅 release v1 | 不支持采集 |
| 0.14.3 | >=3.9 | 0.4.1 | 仅 release v1 | 不支持采集 |
| 0.14.4 | >=3.9 | 0.4.2 | 仅 release v1 | 有限采集已验证 |
| 0.15.0 | >=3.9 | 0.4.2 | 仅 release v1 | 有限采集已验证 |

历史行基于正式发布或固定 0.12 源码构建的实包标识；旧核心组合列来自 PR #116
候选 wheel 的 [57 项混合组件合成验收](../../compatibility/observed-mixed-plugin-candidate.json)，
不是生产部署。旧 Hook + 候选核心在产品和用户均 ON 时会记录一条合成事件，
任一 OFF 都不记录。新版 Hook 需要 0.14.4 起的 feature 模块：搭配 0.12.0–0.14.3
核心时返回成功以免影响宿主任务，但不采集且报告缺模块。**安装插件或零退出码不等于采集启用。**
先升级 CLI/核心，再替换插件并审查变更后的宿主 hooks；不得绕过产品 OFF 或用户同意。
0.13–0.15.0 Registry 源码的 release-only v1 Schema 一致；不含新版 directory 端点，托管 Catalog
仍暂停，不宣称普遍兼容。

## 实际随包命令的解析路径（合成验收）

[额外 9 项隔离控制](../../compatibility/observed-shipped-launch-candidate.json) 通过受控 PATH
及缓存插件结构执行随包的裸 Python 命令。私下记录真实解释器和核心来源路径，公开收据仅保留身份、
字节匹配及合成事件结果。终端 CLI 已更新不代表 Hook 实际加载相同核心。
Marketplace 源码可能优先于安装 wheel：旧 0.14.4 checkout 可使新版 Wrapper 仍用旧核心采集；
旧 0.12.0 checkout 不会产生新版 Wrapper 事件。双旧组合，即 0.12 缓存 Hook 和 0.12 核心，
尚不认识新版产品开关：产品 OFF、用户采集 ON 时仍可能写入合成事件。用户采集 OFF 仍受尊重。
这是不受支持的旧组合，不是线上实际采集问题。真实宿主升级时要在授权下以合成验收核对 Hook
实际解释器、源码标识及两道采集开关；关闭或修复旧 Hook 源码后才能确认产品 OFF 已真实生效。
不记录或暴露用户提示、真实路径；shell 启动测试不代表原生宿主实际触发。

## 候选与宿主证据

每次候选 CI 生成 `release-support-matrix.json` 和 EN/ZH Markdown，
绑定准确 wheel、commit、各系统运行架构及原生传输/不支持能力拒绝收据。
纳入原有发版证据。状态须分别标记：注明范围内已验证、有说明但候选未验证、有限支持、
实验、已弃用、不支持、暂停、未知。旧 wheel 实测不得提升另一 wheel 的状态，即使版本号相同。

- Linux/macOS：实包 POSIX 合成状态安装及升级；Python 3.9–3.14 单测不代表所有系统/架构组合。
- Codex：候选固定原生确定性传输测试，非模型提供方推理、语义质量或原生 Hook 信任。
  [以往 Codex/Claude 本机](../../test-group-cross-ai-local.example.json) 和
  [staging](../../test-group-cross-ai-staging.example.json) 收据绑定旧 wheel。
  [Cursor/Grok staging](../../test-group-cursor-staging.example.json) 是另一候选；
  DSH、Grok、Claude、Cursor、远程环境仍应提供匹配当前构建的宿主证据。
  参阅 [测试组](../../test-groups.md)。
- Windows：已发布 0.15.0 因 POSIX 依赖原生启动失败。
  独立尚未发布的 [#109 Windows 证据](../../compatibility/unreleased-windows-reference.json)
  绑定自身准确 wheel，包含只读检查、离线 Feedback 预览/拒绝以及受管写入拒绝。
  不可转用于本候选或其他同版本制品。不承诺 Windows 原生受管事务、快照、
  写入、回滚或采集。WSL 使用 Linux CLI 及 Linux 文件系统；Windows 挂载项目/存储的等价性、
  WSL 专项实测未知。
- 宿主采集、发现、信任/授权、工具传输与模型行为相互独立。历史源码名称稳定或合成 Wrapper
  验收不等于原生宿主执行。

Linux 历史迁移作业重跑混合组件验收；发布总结从真实候选制品生成支持矩阵，
不得手工改状态冒充验证。

Claude 专用项目盘点入口（Issue #63）有独立的实包冒烟控制：随附钩子命令绑定
宿主提供的当前目录，对合成子项目进行盘点，不扫描父项目。此证据只证明有限
命令及范围行为，不证明真实 Claude 钩子触发、信任、模型回答或受管写入；
当前候选的 Claude 原生行仍未验证。
