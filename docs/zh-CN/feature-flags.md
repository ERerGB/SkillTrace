# 产品 Feature Flag

这是当前源码中的本地产品能力开关，不是远程灰度、用户偏好或授权。已经发布的旧客户端或未升级的旧缓存源码不会自动理解新开关。

## 开关清单

使用 `skills-audit feature-flags status` 查看能力生效值、默认值和来源（default/environment/invalid）。每次操作本地读取。只接受字面值 `0`（关）或 `1`（开）；不合法的显式值一律安全关闭，且不回显原值。

| Key | 环境变量 | 默认 | 关闭行为 |
| --- | --- | --- | --- |
| hosted-catalog | `SKILLTRACE_HOSTED_CATALOG` | 关闭 | 禁止远程鉴权、检索、订阅、观察和 Catalog 计划/交易写入，保留凭证和固定包；离线 UUID、lint 和审核过的本地管理继续可用。 |
| handbook-pilot | `SKILLTRACE_HANDBOOK_PILOT` | 关闭 | 不创建新试点、不自动观察；历史状态、显式暂停和已准入且有相关证据的任务报告仍可完成。保留私有 SQLite 数据。 |
| legacy-route-dedup-writes | `SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES` | 开启（兼容） | 拒绝 `route --apply`、`dedup --apply` 和直接写入 API，保留只读预览；关闭时 route 预览也不写 trace。先审计历史使用与迁移，再决定是否将默认改为关闭。 |
| skill-trace-plugin | `SKILLTRACE_PLUGIN` | 开启（兼容） | 升级后 Hook 在读取输入和写入采集前返回。保留已有用户同意和历史数据；资源隔离安全约束、普通检查与显式历史访问独立存在。 |
| feedback-submit | `SKILLTRACE_FEEDBACK_SUBMIT` | 关闭 | 禁止联网提交，保留本地显式脱敏预览；服务经验证且用户授权确切报告后才可提交，不自动上传。见 [Feedback](feedback.md)。 |

例如只关闭某个本地进程的插件能力，不修改用户设置：

```sh
SKILLTRACE_PLUGIN=0 skills-audit skill-trace status --format json
skills-audit feature-flags status
```

状态分别表示 `user_capture_enabled`（用户偏好或显式用户环境覆盖）、`product_feature_enabled` 和最终有效的 `enabled`。环境覆盖只作用于进程，实际 Hook 必须继承它或采用相应审核配置。不会远程卸载插件、修改宿主信任、关闭用户其他 Hook 或停止旧代码进程。升级对应的源/CLI 和仓库本地 Hook（Skill Trace 0.4.2），重新核对宿主授权的 Hook 入口。旧 Hook 若导入升级后的 `read_settings()["enabled"]` 也会获得有效结果，而非改写原偏好。缓存旧模块不在保证范围。重新开启产品能力不会凭空获得用户同意。

Handbook 试点还须插件能力开启、用户同意采集且显式配置本地试点才会自动观察。已准入的任务可显式补齐历史报告，但关闭时不会自动准入。

## 维护边界

产品开关不是 Runtime 路由选择、用户偏好、审批授权或资源隔离/锁的替代。旧的同名及文件哈希写入途径与当前基于身份的 Runtime 路由不同。先审计既有使用再改变兼容默认值。

稳定 key 与类型化的判断独立于调用方，将来可以替换 provider。[OpenFeature](https://openfeature.dev/docs/reference/concepts/provider/) 是候选标准接口；当前 [Python SDK](https://github.com/open-feature/python-sdk) 需要 Python 3.10+，项目仍支持 3.9。本地开关不需要附加 SDK 或云服务。

每次发版增加相关开/关/非法值/升级测试，核对已有状态及同意，参阅[迁移门禁](../releasing.md#historical-data-and-installation-migration-gate)。


## 迭代与演进：功能准入与候选边界

原有三个价值方向不变。迭代与演进的目标是：模型升级后保持用户满意的
Agent 行为；退化时能恢复。版本身份、依赖证据、精确审批、用户数据保护、
退出与回退属于不可关闭的安全底座，并非产品曝光开关。

- `focused-upgrade-admission`（`SKILLTRACE_FOCUSED_UPGRADE_ADMISSION`）默认开启以兼容既有用户；关闭仅拒绝控制端与目标端新建定向更新计划。已有受审计划仍需精确审批和校验，恢复与回退不被阻断。
- `cross-environment-inventory`（`SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY`）默认关闭；仅控制显式选择的已注册项目只读盘点（#59 第一阶段的一部分），不影响已有安装和状态查询。
- `collection`（`SKILLTRACE_COLLECTION`）默认关闭；控制固定 Git 提交的引用检测、显式范围、跨包、逻辑凭据及审阅后的交付预览（#79 部分实现），不改变已有依赖检查和安装。
- `native-plugin-onboarding`（`SKILLTRACE_NATIVE_PLUGIN_ONBOARDING`）默认关闭，仅控制新的 Codex 插件状态检查，不改变已有安装、同意设置和审计历史。
- `model-profile-admission`（`SKILLTRACE_MODEL_PROFILE_ADMISSION`）默认开启；关闭仅拒绝新增模型/思考级别配置绑定。既有配置、切换、读者租约与返回原版仍可用。

以下候选在同一注册表中可见，默认关闭且尚未实现；即使环境设置为 `1`，
也返回 `enabled: false` 和 `reason: not_implemented`。各项实际接入之前必须
实现真实入口、授权与 ON/OFF 验收，不以保留键宣称功能上线。

| 候选键 | 围绕迭代与演进的判断 |
| --- | --- |
| offline-selection (#66) | 离线、多设备场景附加能力 |
| behavior-baseline | 核心候选：用户认可的行为基准 |
| model-regression-evaluation | 核心候选：真实模型行为对照，不自动调用模型 |
| recipient-customization-preview (#68、#74) | 核心候选：最小变更、保留用户定制 |
| version-reconciliation (#123) | 条件性候选：持续研究，不预设默认值 |
| automatic-model-selection (#69) | 暂缓，先证明优于显式选择与恢复 |
| runtime-ui (#83) | 暂缓，优先共用包方法 |

关闭准入不会自动切换现有版本、修改同意设置、撤销既有审批、清空记录，
也不能跳过现有锁和权限检查。#32/#33 等研究不能因为存在 Issue 就当作
已实现的用户 Feature。仍保留各自的研究与自愿反馈入口。

## 选定项目的只读盘点（#59 的部分验收）

仅按已有完成收据和工作区映射确认的跨环境 Skill UUID 归集，保留每个安装的记录版本和源树摘要。
旧安装的内部 Skill ID 与工作区跨环境 UUID 可以不同，通过明确的工作区安装映射及完成收据关联，
不更改任何已有 ID。跨环境映射缺失或不合法时仍可独立展示可信的安装、指向证据，不跨项目归集。
入口缺失或指向不符时仍保留已有收据分组，但不能据此判断模型升级实际影响了这个项目。
有安装记录、宿主能找到、任务实际读到是不同的证据层次。
这不证明磁盘内容或 Agent 实际使用；同名未注册条目和外部链接不推断身份。
本阶段只观察已注册项目的宿主目录，可按项目提供相对忽略路径；尚未实现全局目录/
任意根扫描、依赖展开、账户选择、缓存或离线重放。

例如 scope.json 内容为 `{"projects":{"alpha":{"ignore":[".agents/skills/experimental"]},"beta":{}}}`。
执行 `SKILLTRACE_CROSS_ENVIRONMENT_INVENTORY=1 skills-audit workspace inventory scope.json --counts`。
远端目标也须独立开启此能力。无法联系或旧版本不支持的目标标为未知，而非没有 Skill。
不加 `--counts` 会输出私有路径和标识，请勿公开。可选 `--native` 仅查询 Codex 原生列表，
不启动模型回合；精确逻辑入口与已记录源文件路径的发现证据分开。若收据与当前入口指向一致，
Codex 列出精确源文件路径也会单独标记，但不能据此断定宿主用了哪个逻辑入口。入口缺失或指向不符
时不采用源路径匹配。不推断其他宿主的实际发现情况。有忽略规则时不调用原生扫描，因为无法让宿主内部强制执行该盘点规则。

## Codex 插件就绪检查（#35/#36 部分验收）

`SKILLTRACE_NATIVE_PLUGIN_ONBOARDING=1 skills-audit plugin status --host codex --format json`
检查精确本地市场入口的安装及启用情况、宿主 Hook 信任（未独立检查，需在
`/hooks` 查看）、用户的采集选择及实际开关、当前任务的近期读取 Hook 配对。
`--local-only` 不调用原生列表。其他市场同名插件、不符的来源、模糊或不合法的返回
不会视为确认；原生列表不代表内容出处。

读取证据仅返回数量，不输出原始路径、调用标识或内容。配对要求同一任务和工作区、
同一非空调用标识与记录的 Skill 路径、近期有序的读取 Pre/PostToolUse；工具返回证据
另计。它不证明 Agent 语义使用或任务质量。旧的 `skill-trace status` 和 `check`
不变；不安装插件、不授予信任、不启动任务，也不修改用户设置。此阶段仅支持 Codex，
尚未完成真实首次任务及统一安装的剩余验收。

## 固定 Git 版本的 Collection 检查（#79 部分实现，实验性）

仅 Linux/macOS，需已有本地 Git 仓库。明确选择仓库根、完整 Git commit ID 与仓库相对
SKILL.md 路径。只读取并校验 Git 对象，不 checkout、不 fetch、不执行 Skill 或脚本、
不调用模型、不改变仓库、安装、授权或生命周期状态。

```sh
SKILLTRACE_COLLECTION=1 skilltrace collection detect --repo /path/to/repo \
  --commit FULL_COMMIT_ID --entry skills/example/SKILL.md
SKILLTRACE_COLLECTION=1 skilltrace collection scope --repo /path/to/repo \
  --commit FULL_COMMIT_ID --entry skills/example/SKILL.md --review review.json
```

检测结果包含该包的 Git 树（并非实际物理包）、可审阅的资源候选、来源内容摘要及位置、
缺失/歧义/跨范围/不可读证据和 detection 摘要。只展开包内有限的 Markdown 引用，
不追踪外部链接、符号链接、submodule 或嵌套 Skill。行内代码中以空白分隔的字面
{baseDir}/references、{baseDir}/assets、{baseDir}/scripts 路径仅作为以所选包根
为准的待审阅候选；不展开真实宿主变量、不解释任意命令或代码块示例，拒绝非标准
路径。新增检测证据会改变摘要，必须重新审阅。Git 树中的记录不等于部分克隆中
对象实际可用；引用文档缺失时保留其他证据且不联网补齐。每树/包最多 512 个入口，
每对象 1 MiB，文档 64 个，引用候选 1,024 条，目录深 24 层，超限安全拒绝。

范围预览接受显式审阅 JSON：
`{"detection_sha256":"<digest>","decisions":{"<proposal id>":{"role":"required"}}}`。
角色可为 required、optional、advisory、excluded、unknown 或 conditional（需明确
active 为 true/false/null）。未选中父文档的引用不能单独激活子文档；复验实际选中
Git 对象。选中对象缺失或必需路径成环则阻断；未知决策或选中文档解析失败需继续
审阅；摘要改变必须重新审阅。此预览不是生命周期批准。
`selected_scope_available` 仅指显式选中路径可以读取，不代表依赖图完整、已交付或 Agent
行为正确（semantic_completeness=unknown、graph_sealed=false）。

审阅对象还可选填 reviewed_relations 数组，补充检测器未提出的、由审阅者明确
确认的包内关系。每项提供 source、source_sha256、target 与 decision；
例如：

```json
{
  "detection_sha256": "<exact detection digest>",
  "decisions": {},
  "reviewed_relations": [
    {"source": "SKILL.md", "source_sha256": "<exact SHA256>",
     "target": "scripts/render.py", "decision": {"role": "required"}},
    {"source": "scripts/render.py", "source_sha256": "<exact SHA256>",
     "target": "template.html", "decision": {"role": "required"}}
  ]
}
```

源和目标均
为所选包根下标准相对路径；来源必须是非嵌套的普通 Git 文件，且完整内容 SHA256
与审阅者提供的精确摘要匹配（可从已固定的文件字节或 graph 物理读回获得）。
它只验证所引用的字节，不推断语义或执行命令、Python 脚本。已有检测候选仍须独立
审阅，不得用补充关系覆盖；重复关系拒绝。未激活父项不能激活子项，来源证据缺失
或过期拒绝，活动目标缺失或不支持会阻断。最多 128 条补充关系，来源内容总计
最多 8 MiB（按不同来源计）。省略字段时保持旧审阅与结果格式。此方法可表达
代码块或脚本传递资源的人工审阅关系，不扩大自动检测或宣称语义闭包。

多包预览也使用同一开关：

```sh
SKILLTRACE_COLLECTION=1 skilltrace collection graph --manifest sources.json
SKILLTRACE_COLLECTION=1 skilltrace collection graph --manifest sources.json --review graph-review.json
```

sources.json 的 schema_version 为 skilltrace-collection-graph-input/v1，sources
数组中每一项提供 repository（规范 GitHub 地址）、local_repo（本地仓库根）、
commit（完整提交）和 entry（仓库相对 SKILL.md 路径）。节点键绑定完整来源；
仓库地址为调用者声明，并不证明远端所有权、安装 UUID 或原生宿主身份。物理
普通文件摘要与逻辑范围分别核验；嵌套 Skill、非普通文件及缺失对象阻止完整包
读回。限制 12 个来源、256 条审阅关系、每包 8 MiB（每对象 1 MiB）。

graph-review.json 包括 observation_sha256、roots（准确节点键）、scopes（每节点
单包范围审阅）、complete（此任务关系已显式审阅的节点键）与 relations。每条
关系有 source、target（准确节点键）、role、active 和 evidence_path、
evidence_sha256（实际已观察文档）。必需为 true、建议/可选为 false、未知/备选
为 null，条件关系为 true/false/null。只沿明确激活的边选择依赖。未知条件、
多个活动版本、缺少必需依赖、包不完整、循环不能释放上游；缺失可选依赖本身
不阻断。确定性前置依赖队列仅给出结构核验顺序，并非真实执行。

reviewed_source_graph_available 只表示明确审阅的本地源图通过有界核验；不是
已认证归属、完整语义依赖、封闭图、实际安装或运行就绪。原生投影、完整物化、
live-source 扫描与跨进程持久增量重建尚未实现，已有声明依赖检查保持不变。

### 只读逻辑凭据变化预览（#79 部分实现）

```sh
SKILLTRACE_COLLECTION=1 skilltrace collection rebuild --manifest current.json \
  --review current-review.json --generation local-study \
  --previous-manifest previous.json --previous-review previous-review.json
```

前一份 manifest/review 为可选配对输入，与 graph 使用相同格式，在同一进程内
独立读取和核验；不接受外部序列化缓存。可指定不同的 --previous-generation
或用 --force-full 强制全量逻辑计算。generation 为调用者提供的逻辑标签，并非
认证原生宿主的真实运行代。内部 CollectionVerificationSession 支持同一进程
顺序比较多次当前审阅的快照。

每次均重新读取源对象、核验图审阅、选中范围、物理普通文件与前置依赖可用性。
逻辑凭据绑定来源、范围、审阅决策、确切子凭据、校验策略及逻辑标签；新增、删除、
变化沿前后两张图的反向依赖传播。只有当前前置验证成功的节点产生凭据；仅当进程内
输入与子凭据完全一致才复用。首次/强制、标签变化、图不完整或阻断、变化节点达到
当前可验证节点三分之二时，全量重算逻辑凭据。过期审阅拒绝并清除进程内缓存。

结果只统计逻辑凭据计算/复用数，不代表源读取减少、实际速度或成本收益；当前图
核验仍是唯一来源可用性依据。不会封闭依赖图、持久化缓存、物化或安装包、授予权限、
认证归属、执行宿主或自动绑定同名 Skill。

### Collection Preview：审阅后的交付入口（#79）

仍然默认关闭，显式启用 `SKILLTRACE_COLLECTION=1`；开启不等于允许安装。
只接受本地已固定 Git 源、已审阅图及明确选定的平台；不联网拉取、不执行
Skill 脚本、不自动判断全部语义依赖、不改现有生产环境。

普通独立 Skill 可生成既有 Workspace 的声明和完整 release 文件，默认仅
输出不含包正文的回执。真实 release 包含源码，须在私有路径保存：

```sh
export SKILLTRACE_COLLECTION=1
umask 077
skilltrace collection handoff --manifest sources.json --review graph-review.json --platform codex > receipt.json
skilltrace collection handoff --manifest sources.json --review graph-review.json --platform codex --emit declaration > workspace.json
skilltrace collection handoff --manifest sources.json --review graph-review.json --platform codex --emit release > retained.release.json
```

核对回执与 release ID 一致，按照[既有 Workspace 流程](workspace-management.md)
在独立项目登记声明。用 `workspace plan PROJECT --release retained.release.json --plan-out plan.json`
预览，核对实际目标和版本后再用 `workspace apply` 明确批准本次计划 ID；
使用 `workspace verify` 验证，需要恢复则用 `workspace rollback plan.json` 生成
新的逆向计划并审批。关闭 Collection flag 不影响既有安装和恢复。

保留完整 Skill 物理目录（包括当前任务未选中的辅助文件），不同于逻辑范围。
别名冲突、未审阅必选边、LFS 指针、无效元数据、路径冲突、插件自有包或容量
越界均拒绝。根级独立 Skill 及 SHA-256 Git 仓库暂不能走此交付路径。

Scenario 等原生 Marketplace/plugin 所有者不被强制转换为独立包。单独提供
`native-handoff`，用于输出已审阅选择并在用户手动通过原生安装器安装到一个
新建的隔离项目后，只读核对 copy 模式目录：

```sh
skilltrace collection native-handoff --manifest sources.json --review graph-review.json --platform codex
skilltrace collection native-handoff --manifest sources.json --review graph-review.json --platform codex --project /path/to/fresh-project
```

核对所选 Skill 的文件名、内容及可执行位，不匹配返回非零，不修改原生文件。
仅验证实际复制内容，不代表 Agent 一定读取、更不代表作品效果。SkillTrace
不会调用安装器、覆盖既有插件或接管原生回滚；隔离项目可由所有者自行清理。
跨进程持久调度和自动模型路由不属于此 Preview。
