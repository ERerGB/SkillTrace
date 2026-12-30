# 管理多个工作区和环境

请参阅 [Grok Build 集成](grok-environments.md) 了解显式选择加入以及 Cursor 中的 Grok 模型、Grok Build CLI 和 Grok Bot 共享云计算机之间的区别。

`skills-audit workspace` 管理跨本地项目或现有 SSH 连接的已审核集合。它独立于 Potology。Codex、Cursor CLI、Claude Code 和 Grok Build 使用它们本地的项目技能目录。现有集成和生命周期 v1 命令仍然可用；不会自动采用旧安装。

## 重用范围：三原则

将项目特定的技能保存在其所属项目的版本化源代码中。第二个项目的具体需求是检查并显式调整或交付固定版本的理由；它本身并不构成提取通用技能或添加集中目录的正当理由。每个项目保留自己的标准操作程序（SOP）和授权范围。

只有在至少三个独立且观察到的需求暴露出稳定的公共部分后，才考虑共享抽象。重复调用同一技能不算作独立需求。第三个需求触发设计评审，而非自动晋升：仅提取已证明的公共行为，保持项目差异显式。将示例记录在普通规划证据中；无需重用计数器或遥测服务。

对于 `container-workspace-operations`，Magpie 是现有实现，Potology 是第二个请求用例。通用提取和新的中央目录被推迟。现有的工作区绑定、固定版本交付和已审核安装工作流仍在范围内；它们不要求将技能创作转移到中央服务。

远程托管 Catalog 默认关闭；[认证工作区目录](workspace-catalog.md) 保留为历史／显式启用参考。本地副本管理不依赖托管。

## 身份和存储

| 身份 | 绑定 |
| --- | --- |
| 环境 | 操作员 ID、显式实例生成和目标本地运行时指纹 |
| 工作区 | 环境、工作区 ID、具体路径和目录设备/索引节点 |
| 代理平台 | `codex`, `cursor`, `claude-code`，或显式选择的 `grok` |
| 安装 | 工作区/平台/技能映射到生命周期安装 ID |
| 发布 | Git 提交或显式标记的本地快照，内容/权限哈希和相对入口点 |

两个环境中的相同路径绝不属于同一安装。指纹用于检测意外的运行时替换；它们不是远程加密证明。替换实例需要使用新的状态目录和生成进行显式注册。旧授权不会传递给替换实例。已注册的本地技能根必须保持其在工作区内注册的规范解析；后续重定向会阻止规划、应用、核验和恢复。支持内部别名，前提是它们解析到设置时注册的物理根。

为每个项目提交一个 [工作区声明](../../config/skills-auditor.workspace.example.json)。其 `sources` 记录包含源类型、固定提交、无凭证仓库 URL、包选择、必需文件、相对技能入口点和支持的平台。 `baseline` 选择源 ID；`overrides` 选择显式替代条目或 `null` 排除某个技能。不同版本应使用不同源 ID。两个定义相同别名的基线会阻塞，除非有覆盖解决。

源 `root`、SSH 别名、解释器路径、Potology 工具/状态路径、环境绑定和工作区路径存储在私有控制器注册表中。源声明优先于对应的源绑定元数据。支持旧的仅绑定配置，但应将可移植源元数据迁入仓库。共享声明或发布来源中不应包含凭证材料。

控制器默认为 `$XDG_STATE_HOME/skills-auditor/workspaces`（否则为 `~/.local/state/skills-auditor/workspaces`）。每个目标都有其专用的状态目录，与工作区和源代码树分离。控制器计划、保留的版本和每个目标的结果保持私有。目标候选项、不可变快照、本地生命周期授权、日志和注册保持目标本地。在该环境内跨安装重复使用相同内容。

## 准备本地绑定

这些显式的设置命令保存私有绑定并准备空的本地目录。它们不会激活技能。示例路径必须替换为现有目录；请使用专用的持久状态位置。

```bash
skills-audit workspace environment add laptop --provider local \
  --generation laptop-v1 --state-dir /private/state/skills-auditor-node
skills-audit workspace source add baseline --root /sources/skills \
  --kind git --commit FULL_40_CHARACTER_COMMIT \
  --include skills --include scripts --include templates \
  --require-file scripts/check.py --require-file templates/report.md \
  --entry review=skills/review
skills-audit workspace register project-a --environment laptop \
  --path /work/project-a --declaration /work/project-a/skills-auditor.workspace.json
skills-audit workspace status
```

对于未提交的快照，使用`--kind local`而非`--commit`。计划将其标记为`uncommitted_snapshot: true`并固定其内容哈希。编辑原始内容不会修改活动快照。Git 源代码直接从固定对象读取；脏的工作树文件、检出钩子和过滤器不会进入其中。Git 对象必须已在本地可用；此命令不会获取或提供连接。Git 子模块必须已物化并显式选择。

选择完整的依赖布局。对于条目`skills/review`，保留整个选定的软件包，本地链接指向其快照内部。因此`../../scripts/check.py`保持其含义。使用`required_files`/`--require-file`声明外部辅助和模板文件；每个文件必须存在于选定的固定软件包中。这是显式的依赖接受，而非对任意代码依赖的自动分析。转义、绝对路径、悬挂和循环链接、格式错误的元数据及插件包会阻止捕获。可执行位是内容契约的一部分。包的解码有效载荷限制为64 MiB，传输请求单独限制；将大型集合拆分为更小的源和工作区计划。

## 审核、应用与核验

```bash
skills-audit workspace plan project-a project-b --plan-out reviewed.json
skills-audit workspace apply reviewed.json --approve-plan-id REVIEWED_PLAN_ID
skills-audit workspace verify project-a project-b
```

已保存的计划包含每个目标的环境/工作区生成、有效选择、项目例外、源哈希、生命周期版本的前后状态、迁移范围以及保留的先前版本。规划阶段可能会暂存候选项并持久化核验证据，但不会授予批准或更改活动链接。任何被阻止的目标都会阻止应用该汇总计划。如果需要单独审核，请明确选择一个独立且健康的子集。

应用阶段会重新核验控制器绑定、声明、源内容、目标目录身份、环境生成、未更改的安装、生命周期前置条件和本地发现冲突。它执行已保存的子计划，而不重新发现选择。每个目标在候选暂存前和激活前都会检查可用空间，预留快照和证据空间。容量估算对共享快照负载按验证内容身份计数一次，同时为每个安装预留文件系统和事务证据空间。容量不足会在该目标安装变更前停止。其他目标可能已完成；不保证跨环境的原子性。

用户级、项目级、父仓库和兼容技能根目录会检查同名条目，包括嵌套包和损坏的影子。指向相同内容的独立指针仍是独立寻址的安装，需要明确的迁移决策。本地优先级不会在不同副本间默默选择。不支持的源/平台组合会阻塞。选中且当前拥有的包内发现的条目，只有当它们都解析到完全相同的不可变目录时，才与其选中的扁平别名相同。独立的用户或项目指针即使解析到相同快照，仍需迁移。此区别同样适用于部分工作区事务的显式恢复。
`status` 包含未管理的本地条目，标记为 `legacy_installations`，明确标记为未核验且需要迁移审核；清单永远不会采用它们。

`verify` 核验管理哈希、授权、有效安装视图、本地根冲突和实际文件可读性。其 `native_discovery` 字段保持 `unverified`，除非请求显式本地检查。Grok Build 支持 `verify --native grok` 用于本地目录和实际技能读取；仅文件系统检查不足以证明运行客户端已重新加载其目录。完全接受需新建目标 CLI 会话：

1. 通过本地目录或斜杠调用发现选中的技能。
2. 客户端实际读取其 `SKILL.md` 和选中的依赖文件。解析入口点的物理路径，优先于解释外部相对包引用：本地客户端可能显示逻辑安装链接。
3. 执行声明的有界只读操作并保留成功输出。

记录客户端版本和环境与结果。光标接受适用于 Cursor CLI，不适用于桌面 GUI。缺失或旧版本客户端保持未接受状态；工作区应用不会自动安装、升级或登录它们。现有钩子、插件信任和授权仍由其本地所有者管理。

## 现有 SSH 和可选 Potology

在目标上安装相同的已审核技能审计包，或配置 `--python-path` 为完整的固定副本。注册时不隐藏任何引导、凭据或 VPN 设置：

```bash
skills-audit workspace environment add buildbox --provider ssh \
  --connection existing-ssh-alias --generation buildbox-v1 \
  --state-dir /home/coder/.local/state/skills-auditor-node \
  --python python3 --python-path /opt/reviewed/skills-auditor
skills-audit workspace register remote-project --environment buildbox \
  --path /workspace/project --declaration /work/declarations/remote.workspace.json
```

一个源也可以属于已注册的执行环境。在上述`buildbox`处注册工作区后，在控制器上绑定其包而不解析其路径：

```bash
skills-audit workspace source add remote-baseline --environment buildbox \
  --root /workspace/skills-package --kind local \
  --include skills --include templates --require-file templates/report.md \
  --entry review=skills/review
```

`--environment` 选择源宿主；`--root` 是该处的绝对路径。已注册的提供者捕获包并检查该环境的运行时生成。计划保留私有宿主绑定和源哈希；在任何目标更改之前再次应用捕获。更改或无法访问的源会阻止应用。没有 `--environment` 的源保留控制器本地行为。可移植发布导出包含选定的字节和来源信息，不包含宿主地址、机器路径或授权，因此在原始源不可用后仍可进行恢复。

SSH 使用本地别名及其宿主本地凭证引用，严格的宿主核验、批处理模式且无代理/端口转发。受限的 JSON 工作器仅接受工作区协议操作，不接受任意 shell 指令。认证提示或缺失依赖会被报告，而非替换为其他身份。

`--provider potology` 还要求 `--potology-tools`、`--potology-state`、`--potology-target` 和 `--pairing`。适配器向现有 `potology-env.py` 请求状态、SSH 路由和已验证的连接向量。目标生成必须匹配；所选配对必须属于指向该目标的宿主可执行直接路由。委托路由要求由其宿主执行，且不会成为隐式 ProxyJump 路由。核心模块不导入 Potology 也不读取其凭证。

## 失败、回滚与替换恢复

```bash
skills-audit workspace recover reviewed.json
skills-audit workspace recover reviewed.json --mode resume \
  --approve-plan-id REVIEWED_PLAN_ID
skills-audit workspace rollback reviewed.json --plan-out inverse.json
skills-audit workspace apply inverse.json --approve-plan-id INVERSE_PLAN_ID
```

控制器和目标在效果之前记录意图。丢失的响应是不确定的，既不是明确失败，也不是自动重试。`recover` 在显式恢复之前检查目标日志和稳定的子事务 ID。已完成的子项会被检查，但不会重复指针变更。缺失目标日志且存在子效果时需要调查。恢复部分操作是一个显式动作；普通的 `apply` 会拒绝它。恢复时会再次检查本地发现冲突，然后待处理的子项才会推进，同时保留已完成的兄弟项和任何外部条目。离线目标保持未知状态，而已完成的目标结果仍被记录。部分补偿可以使用现有的每安装生命周期恢复；整体回滚需要已完成部署的证据。

回滚会生成一个新的逆向计划，选择保留的版本或禁用新的安装。它需要新的批准。回滚不会删除有效负载或恢复旧的授权，且被取代的旧应用不能覆盖当前状态。重新启用版本也发生变化的被排除技能是被故意阻止的：先审核保留版本的重新启用，然后再规划更新。

对于重建恢复，单独保留所选的源字节：

```bash
skills-audit workspace export-release reviewed.json --out portable.release.json
skills-audit workspace plan replacement-project --release portable.release.json \
  --plan-out replacement.json
skills-audit workspace apply replacement.json --approve-plan-id NEW_PLAN_ID
```

请先重新注册替换环境/工作区。导出的发布信封包含固定的软件包文件和来源信息，不包含机器路径、目标链接或授权。即使原始源路径消失，它们仍然有效。新的目标规划会验证哈希值和依赖关系，并且仅在应用时发出新的本地批准。重复规划在成功激活后应报告零变更。

导出时使用对应于确切已审核版本、包含源发布的计划，而非后来用于切换 Runtime 的路由计划（后者不携带源发布）。定向升级可能保留独立认可的本地 Skill、排除的 Skill 或不同历史版本；其捕获的实时源包不等于混合版本的生产环境。若保留项未与声明对齐或非 active，导出将拒绝（`workspace_release_selection`）；所有保留项仍 active 且与声明对齐时可以导出。不要从私有注册表绕过该限制。应保留原物理对象和审核过的发布，再明确审核包含本地认可版本的完整源声明后重建新环境。目前不支持任意混合活动版本的一键便携导出。


## 传统迁移和延迟插件

在新条目通过验收之前，保持可读的传统安装。被占用的非托管条目会阻止正常部署。可以提供一个干净的、相同目标的传统集成回执，使用`plan --legacy-receipt ENVIRONMENT=CONTROLLER_RECEIPT_FILE`表示显式生命周期迁移。它仍必须针对实际目标和完整的软件包布局进行核验；它是证据，绝非传输的授权。布局不匹配的旧版本需要单独审核的迁移，而不是复制孤立的`SKILL.md`。

一个原始的传统回执可以覆盖多个选定条目。规划会验证完整的回执；每个迁移子项保留该原始证据，并在自身生效前重新核验其精确的旧指针、源哈希和公共依赖。已完成的兄弟项不会使剩余子项失效。无关或已更改的选定条目仍会阻塞；恢复时使用记录的子事务，而非伪造替代回执。

受跟踪的链接，包括现有的 Magpie 修复，要求仓库迁移提交/合并请求，明确受影响路径并记录本地接受，方可使旧条目退役。工作区应用不会提交、更改无关根目录或删除外部影子条目。请保留之前的交付及其回滚证据，直到该迁移被审核。容量或连接阻塞不授权清理无关容器数据。

插件转换、跨环境安装/激活、本地登录/钩子信任、上下文同步和遥测聚合不包含在内。未来设计在[问题 #23](https://github.com/ERerGB/SkillTrace/issues/23)中跟踪。
技能追踪访问证据、重用计数和结果评估保持独立；此功能不集中收集任何这些数据。

### Cursor 项目发现

在 Cursor 工作区安装技能时，系统会将已核验的只读软件包快照保存在
`.cursor/skills/.skills-auditor-local/snapshots/` 下。选定的技能名称会链接到该目录中的入口，
以保留软件包内的相对资源路径，并让 Cursor 能列出该技能。已有安装会在下一次审核并应用
安装计划时采用此布局，即使软件包内容没有变化。

如果项目在 Cursor 中使用与 Codex 共享的 `.agents/skills` 目录，请在工作区声明中设置
`"cursor_shared_discovery": true`，然后按常规流程规划和应用。禁用技能会移除可见链接，
本地忽略的缓存仍保留软件包版本以供重用。版本历史和批准仍由环境的注册表管理。核验时，
系统会检查保留的原始软件包和当前启用的项目副本。

## 可逆的工作区 Runtime 路由（#81）

对于已有审核过的默认配置和路由版本的工作区，可以暂时恢复上一套配置，而不用退出管理、修改采集同意或删除 Skill。开关的范围是单个工作区，不是整台机器。两套配置必须包含相同的有效安装 ID、目标路径及原生目录布局；首次安装、启用、禁用、移动、订阅变更及混合部署不能作为路由基线。

先在工作区完成并批准一次**仅版本更新**，再明确绑定其完成的计划。核验过的更新前状态为 OFF，批准后的状态为 ON；不会自动选择新模型。

```sh
skills-audit workspace routing bind project-a routed.json --approve-plan-id ROUTED_PLAN_ID
skills-audit workspace routing status project-a
skills-audit workspace routing plan project-a off --plan-out off.json
skills-audit workspace apply off.json --approve-plan-id OFF_PLAN_ID
skills-audit workspace routing status project-a
skills-audit workspace routing plan project-a on --plan-out on.json
skills-audit workspace apply on.json --approve-plan-id ON_PLAN_ID
```

界面可以提供一个由预览和审批支持的开关。每次切换选择准确的历史版本，不是当前源文件或最新版；使用既有的生命周期核验、批准和可恢复事务，不保证跨条目整体原子性。目标宿主正在使用工作区时不要切换，应重新打开会话。CLI 无法撤回已经进入运行中模型上下文的指令，也不控制宿主缓存。

状态来自实际核验的安装条目，而非仅记录开关的偏好；未识别的配置报告为 unknown。新的批准更新可能替代现有配置，需要重新绑定。不能悄悄替换缺失、损坏或不允许使用的历史快照。

此阶段不修改采集、不提供每个 Skill 的单独开关、不切换模型、不接管原生插件分发，也不退出管理（#67）。它与 #69 的模型专属优化独立。

### Runtime 选择器刷新及安全切换边界

扩展测试发现：磁盘上的配置与 Agent 实际选中的配置并不总是相同。已有 App Server 客户端可能缓存前一个不可变快照的绝对解析路径。安装指针切换后，如果下一轮仍采用旧路径，选中的指令与从原生路径读取的参考文件可能不一致。同一线程的测试中，强制刷新（`skills/list forceReload`）并重新选择当前路径，可以得到正确的组合标记；这仅证明该宿主及测试配置，不保证所有客户端都支持刷新，也不意味着旧上下文被清除。

未来 App 的开关应明确区分 pending、effective、unknown：找到当前 Agent、工作区和任务边界；等待相关运行结束；应用已审核的配置；刷新并重选原生目录；核验实际选中项后再显示已生效。无法刷新或判断空闲状态时，应要求新会话，不能宣称热切换安全。CLI 本身不能自动拦截宿主任务；绕过安全边界时的确定性测试显示混合读取。#81 的初始版本不包含自动等待刷新、单项选择器或小角色 UI。

### 合作式读者租约（0.14.1）

可选的宿主适配器在 Skill 解析之前建立目标本地的持久读者记录。它保护**遵循协议的 Runtime 任务与 Workspace 写入者**，不是所有桌面进程。时间流逝、Agent 断连或控制器重启都不能证明工具已经停止，因此不会据此自动让租约过期。路由状态显示租约 ID 和排队计划，以便操作员明确恢复。

宿主集成按此顺序执行：

1. 在原生发现前执行 `workspace routing turn-begin WORKSPACE --platform codex --turn-id UNIQUE_TURN_ID`。如果结果是 pending，不要启动任务。已获取的租约记录此平台预期的安装 ID、版本和实际解析路径。
2. 刷新宿主目录并选择当前条目。使用 `workspace routing turn-confirm WORKSPACE --lease-id LEASE_ID --selected ID=PATH`（每项重复）核对该租约要求的完整安装 ID 和绝对 SKILL.md 路径；拒绝过期、缺失、含糊或不一致的路径。这是宿主报告的原生发现证据，不等同于截获模型上下文。
3. 开始运行，只在任务和所有工具都已结束时使用 `workspace routing turn-end WORKSPACE --lease-id LEASE_ID` 释放。新任务必须获取新租约。无法证实结束边界时，保留租约并显式恢复，而不是自动过期。

当仍有读者时，已批准的路由计划返回 pending，而不是修改原生指针。等待期间禁止新合作读者和无关写入操作。最后一个读者释放后，恢复同一计划：

```sh
skills-audit workspace recover off.json --mode resume --approve-plan-id OFF_PLAN_ID
skills-audit workspace routing status project-a
```

尚未产生目标日志及效果的排队计划，可使用 `skills-audit workspace routing cancel project-a PENDING_NODE_PLAN_ID` 取消；ID 从状态中获取。已取消的批准不能悄悄重放。切换已经开始时，应沿用审核后的事务恢复；部分执行的切换在恢复前继续维持守卫。

报告宿主切换已生效之前，重新解析当前原生目录并确认新租约。CLI 状态描述核验过的安装内容，并独立报告读者和排队情况。空闲的控制器无法判断不参与协议的客户端是否仍在执行任务或缓存了 prompt；这些客户端必须先空闲，再开启新会话。此版本提供合作协议及 App Server 参考测试，不自动拦截正在运行的任意 Codex Desktop，不支持跨根继承租约或者角色 UI。确认 pending 或失败后不得启动生成。

### 明确的模型 × Thinking Level 副本配置（0.14.3，#69）

对于已登记的 Codex-only 工作区，保留原有逻辑 Skill 与安装身份，把独立审核过的历史版本集绑定到宿主报告的准确模型和推理强度。完成批准的仅版本更新是审批来源；第一次更新的前置版本集为保留的原始配置。后续绑定只扩充历史，不替换原配置。可以将同一快照绑定给多个配置；不同配置的历史不互相覆盖，同一配置的新版追加历史。

```sh
# After reviewing and applying the existing workspace update:
skills-audit workspace routing bind-profile project-a update-a.json \
  --approve-plan-id UPDATE_A --model MODEL_A --effort low
# After separately reviewing/applying the second update:
skills-audit workspace routing bind-profile project-a update-b.json \
  --approve-plan-id UPDATE_B --model MODEL_A --effort medium
skills-audit workspace routing profile-plan project-a --model MODEL_A --effort low \
  --plan-out selection.json
skills-audit workspace apply selection.json --approve-plan-id SELECTION_PLAN_ID
skills-audit workspace routing status project-a
```

在 profile-plan 和 turn-begin 时，使用 `--revision COMPLETED_UPDATE_PLAN_ID` 选择此前审核过的精确绑定。未知或缺失的模型及强度不能任意继承其他模型的副本。对于非空但未匹配的准确配置，显式使用 `--allow-default` 允许返回原始配置；`--use-default` 则即使已有匹配也明确关闭路由。原有 routing plan off 恢复原始配置；对于具名配置集合，普通 routing plan on 拒绝含糊选择。不推断别名、供应商最新版本或缺失的推理强度。

合作宿主在发现前使用报告的配置获取租约，刷新原生目录，再次确认实际模型和强度以及所选准确路径，才启动任务，并在任务及工具终止后释放租约。

```sh
skills-audit workspace routing turn-begin project-a --platform codex --turn-id TURN \
  --model MODEL_A --effort low
skills-audit workspace routing turn-confirm project-a --lease-id LEASE \
  --model MODEL_A --effort low --selected INSTALL_ID=ABSOLUTE_SKILL_MD
skills-audit workspace routing turn-end project-a --lease-id LEASE
```

如果当前安装集不匹配，拒绝新管理任务，直到精确批准的切换完成。共享工作区原生指针的两个不兼容配置不能同时修改：写入者等待活跃租约，新读者也等待；最后一个读者结束后恢复已批准计划。兼容配置可以共同运行，独立工作区保持隔离。同一任务 ID 不能重复用于不同配置。此合作守卫并非全局拦截或自动桌面接线，也不能证明供应商的模型别名对应不可变权重版本。配置是宿主报告的证据，而非供应商认证。独立的每会话原生根目录、不兼容配置并行、优化及模型选择均暂缓。

0.14.1 的无标签双版本配置仍受支持。迁移时先绑定此前完成的准确审批更新，而不是替换基线。初始具名配置适配器拒绝混合平台声明及过期、外部、损坏或改变的安装集。保留已有的显式审批和恢复流程；没有引入原生托管或 Collection。

## 退出单个工作区管理并保留原生 Skill

首个支持的场景是仅登记了 Codex 的本地工作区，其中只有一个由管理工具首次安装、仍处于活动状态的独立 Skill，支持经工作区更新并核验过的版本。退出只保留当前已批准的安装版本。旧版本留在历史中，即使来源已有新内容，也不能替代本次审核的包。控制器和执行环境的状态目录都应位于项目之外。全过程使用同一个私有登记目录。示例使用默认目录，请将审批文件保存在私有位置。

```sh
skills-audit workspace status
skills-audit workspace leave example --keep-native --plan-out leave.json
# Inspect the host, workspace, Skill ID, version, actual links and package path.
skills-audit workspace apply leave.json --approve-plan-id FULL_LEAVE_PLAN_ID
skills-audit workspace status
```

预览不会更改登记状态或原生路径。保存预览时请指定新文件。核对宿主、工作区、Skill ID、版本、链接和包路径后，使用顶层计划的完整 ID 批准本次退出。内嵌的生命周期步骤仅属于这次交接，不能单独执行。

原有入口仍在 `.agents/skills/NAME`，链接将指向该项目下 `.agents/native-INSTALLATION_ID` 中经过验证的完整只读包。它保留可执行权限和包内相对路径资源。请连同入口一起保留这个目录，并在提交项目更改前检查其中的文件。绝对链接仅适用于当前本地路径。即使控制器、托管存储和来源不可用，新进程仍能读取这些文件。真实 Agent 的加载行为和钩子信任需要另行验证。

退出后登记状态为 `left`。保留的地址和安装历史可供显式重新登记。既有同步或重连计划无法重新激活旧安装。同源的其他项目保留各自的入口。用户文件、已有原生 Skill、配置和 Trace 偏好保持不变。如需停止采集，请另行使用 `skills-audit skill-trace disable`。

### 显式重新登记和中断恢复

```sh
skills-audit workspace re-enroll example --plan-out return.json
skills-audit workspace apply return.json --approve-plan-id FULL_RETURN_PLAN_ID
skills-audit workspace recover return.json
skills-audit workspace recover return.json --mode resume --approve-plan-id FULL_RETURN_PLAN_ID
```

重新登记要求原生指针和完整包未被修改，且托管版本仍可用。系统会为同一 Skill 和版本创建新的安装身份和授权，并保留独立副本。后续更新需要另行审核新的工作区计划。若原生副本已被编辑，命令会保留修改并停止，请先核对差异。

若操作中断，请使用 `workspace recover` 检查原始计划，并以原审批恢复同一计划。事务日志会记录指针切换进度。如果提交后回复丢失，在该操作仍为当前有效操作时重试会返回同一张收据。归属不明确或由他人创建的暂存目录会保留以供检查。

无需批量迁移即可继续读取 v1 登记和历史记录。旧版无法执行新交接计划。请使用新版完成交接、恢复和重新登记，先完成恢复再降级。旧版可能记录失败的尝试，或仍显示入口处于活动状态，但无法完成退出。

新版退出预览会显示 `grant_transition: revoke-before-switch`。批准后，系统在核验原生副本后、切换链接前永久撤销旧安装的授权。两处 v1 授权状态和撤销检查点在同一事务中保存。若此时中断，原链接可能仍在，但授权已撤销。请用新版恢复原事务。只有明确重新登记才能获得新授权。

旧草稿版中尚未执行的退出计划需要重新预览。已经开始的旧事务保留原来的执行顺序，恢复期间不要运行旧客户端，以免在提交前导致旧授权失效。授权已改变或失效时恢复会停止。旧版登记操作或旧的活动集摘要无法重新获得管理权。

远程或混合安装、无法核验的激活历史、带依赖声明的包、目录订阅、未支持的平台布局、路由、活动租约、归属不明、路径重叠和发现冲突都会阻止交接。关闭采集、退出管理和移除文件是独立操作。

### 对比并交还迁移过的原生 Skill

若项目中只有一个由 Codex 集成创建链接、后来明确迁入管理的本地 Skill，先对比原件与**当前安装的完整包**。更新源可能已有第三版，它不会决定交还的版本。先运行第一条命令，再从后两条中选择一条。

```sh
skills-audit workspace leave example --compare
skills-audit workspace leave example --restore-original --plan-out restore.json
skills-audit workspace leave example --keep-current --plan-out current.json
```

对比不会选择版本或生成审批 ID。结果列出宿主、环境、工作区、目标与发现路径、集成与迁移收据、版本、目录身份、权限和文件哈希。`changed_paths` 对比两份保留的只读版本，原件实测清单另列实际写权限。历史摘要覆盖包内条目的权限和字节。包根目录的权限和 inode 在本次预览中读取并绑定到计划。

- `--restore-original` 在原发现路径重新链接已核验的原件，保留原文件和权限。请保留原目录，之后修改原件也会影响宿主读到的内容。
- `--keep-current` 将当前安装的完整版本复制到项目，保留原件不变。交接完成后，原生副本不再依赖原件或更新源。

检查所选计划，仅对该文件运行 `skills-audit workspace apply FILE --approve-plan-id FULL_PLAN_ID`。安装收据记录退出管理时的版本，结果另列实际选择、原生入口和内容哈希。中断恢复和撤销授权规则同上。请把计划私密保存在发现目录和包目录之外。

收据、位置、实体文件或权限无法核验时，两种操作都会停止。请保留编辑并另行处理差异。系统不会用标准化的快照重建原件。归档过的原件、混合选择和远程工作区需要单独审核，当前不支持。独立新增的 Skill 仍使用 `--keep-native`。

### 重新登记退出时选定的版本

请私密保留批准过的退出计划。迁移过的 Skill 需要用该文件单独预览重新登记。下例中的 `restore.json` 是当时恢复原版的退出计划。若当时选择保留安装版，则使用对应的 `current.json`。

```sh
skills-audit workspace re-enroll example --exit-plan restore.json --plan-out return.json
skills-audit workspace apply return.json --approve-plan-id FULL_RETURN_PLAN_ID
skills-audit workspace status
```

请核对 `migration_choice`、`native_entry`、`managed_entry` 和 `version_id`。如果原版是 S1、退出前安装的是 S2、来源已更新到 S3，恢复原版后登记的是 S1，保留安装版后登记的是 S2。计划中的 `exit_version_id` 记录退出管理时的版本，可能与本次选择不同。更新到来源中的版本需要另行审批。

系统使用已核验的保留版本，保留原生文件和 Skill ID，创建新的安装身份与授权。原件、两份保留版本、原生链接、发现目录和选定的完整包都必须可核验。计划缺失、替换、编辑、权限变化或同名冲突会阻止登记。请保留编辑并另行解决差异。退出审批不能用于重新登记。独立新增的 Skill 沿用原来不带 `--exit-plan` 的命令。

中断后请用新版 CLI 检查并恢复保存的**重新登记计划**。其中包含退出证据。归属不明的暂存链接会保留以供检查。已完成操作的历史收据不能重新激活已被替代的安装。

### 检查中断的退出或重新登记

暂停其他写入操作。使用支持交接检查的新版 CLI、原注册表和原先保存的退出或重新登记计划。
原件、保留的包、事务日志、目标和暂存项都要留在原处。

```sh
skills-audit workspace status
skills-audit workspace verify example
skills-audit workspace recover return.json
```

交接未完成时，状态和验证会报告 `incomplete` 并返回退出码 3。请查看
`environments.<environment>.handoffs` 及各验证目标的 `results`，逐项核对当前安装、
版本和授权。重新登记尚未完成时，新安装还没有获得授权。普通规划会在采集来源之前停止，
不会写出新计划。请核对事务 ID、目标和暂存路径。`needs_plan` 表示还需检查原计划。

`recover FILE` 只读取日志并核对计划与磁盘。`status` 表示日志进度，下一步取决于
`recovery.resolution` 的值。

- `inspection_required` 表示暂存位置被占用、无法证明归属，或链接已被替换。
  链接文字相同也不能证明归属。保留现场，请项目所有者核查。不要凭名称执行、移动或删除未知项。
- `blocked` 表示现有证据不足以恢复。请查看 `reason` 和随附的 `message`、`details`。
  保留用户对原件的修改。这两种异常均不允许重新授权或重新生成计划。
- `resumable` 表示原审批依据仍一致。只有在核对完整计划 ID 和版本选择后，才可执行下方命令。
  恢复时会加锁复核。退出时请使用该次退出自己的文件和 ID。
- `historical_receipt` 只说明过去完成过，需要另行核对当前归属和授权。`not_started` 没有可恢复的事务。

```sh
skills-audit workspace recover return.json --mode resume --approve-plan-id FULL_RETURN_PLAN_ID
```

请先升级 CLI。已发布的 v0.14.4 在重新登记中断时可能报告总体 `valid: true`，
同时单项已卸载且验证无效。旧版无法证明本次操作已完成，也不能续办。请用新版逐项核对安装与授权。
完成交接或解决中断、验证归属后再降级。退出时已撤销的授权不会因降级恢复，重新登记仍需另行批准。

### 检查含多个 Skill 的项目

在已登记的本地 Codex 项目中，可以先只读核对每项归属、版本和原生路径。

```sh
skills-audit workspace --format text leave example --eligibility
```

命令先显示摘要，再列出 JSON 证据。省略 `--format text` 可只取 JSON。
请按 `entries` 中的 `native_path` 和作用域区分同名项。一个项目可能同时包含下列三项。

| 项目内容 | 单项选择 | 核对依据 |
| --- | --- | --- |
| A 从原版 V1 迁移，已更新到 V2 | 保留当前 V2（`keep-current`）或恢复原版 V1（`restore-original`） | 当前版本、原始入口、原件状态和两份收据。不会自动选取更新的上游版本。 |
| B 独立新增并受管 | 保留当前版（`keep-current`） | 当前安装、授权状态和完整保留包。现有单 Skill 命令对应 `--keep-native`。 |
| C 未受管或归属不明 | 保留不碰（`leave-untouched`） | 原生路径由用户掌握。同名或链接一致都不足以认领。 |

选择为空时，请查看 `reasons`。原件丢失或被编辑时，A 的两个选择都会被阻止。
副本目的地被占用时，不能再向该处保留副本。项目内、父项目和用户目录的同名项可构成冲突，
不会因此被选中。发现目录被重定向、项目范围重叠或已有交接未完成时需另行核查。
不跟随未知链接，也不接管原生插件。

`shared_with` 列出同一本地环境中引用相同保留包的其他安装。
`combination.dependencies` 列出明确声明的 Skill 依赖，`combination.constraints`
列出共享路径、共享包、归属不明等限制。检查不能推断未声明的运行时依赖，也不会锁定现场。

**当前不支持组合退出。** 单项选择不构成授权，也不能保证组合执行安全。
这条命令不会生成计划、授权、收据或恢复日志。它拒绝 `--plan-out`，报告也不能交给
`apply` 或 `recover`。如显示 `incomplete`，请使用原交接文件运行
`workspace recover FILE`。保留用户修改、共享副本和 Trace 历史，不要串联单项退出模拟批量事务。

### 为什么单项可选，放到一起却可能冲突

v1 依赖清单可要求某个 Skill UUID。只要入口可读，同一 UUID 的 B1 和 B2
都能满足这项检查。清单会拒绝 `version` 和 `active` 字段。遇到已声明的
依赖时，资格报告会要求核查两端，无法据此确认两个版本能否配合使用。

在仓库根目录运行 `python -m unittest tests.test_workspace_exit_selection`
可复跑[组合选择测试](../../tests/test_workspace_exit_selection.py)。测试先迁移
A1 和 B1，再升级两项，另一项目仍用 B1。两个 B 版本的 `SKILL.md` 相同。
只有测试夹具用完整冻结包的摘要来限定版本。

| 测试中的选择 | 必需依赖的判断 |
| --- | --- |
| A2 和 B2 | 满足 A2 的要求。可选和未启用的依赖不阻止该组合。 |
| A2 和 B1，或只留 A2 | A2 需要 B2。另一项目保留的 B1 也无法满足此要求。 |
| A1 和 B1 | 按保留的 A1 声明核对，满足要求。 |
| A1 和 B2 | 即使当前受管的是 A2，选回 A1 时仍需要 B1。 |

起点和终点都符合要求。如果逐个切换指针，新启动的宿主仍可能在中途读到
不兼容的组合。在能核验依赖契约、切换和恢复期间宿主可见的状态之前，
继续关闭组合执行。
