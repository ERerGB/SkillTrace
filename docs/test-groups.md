# 维护者如何单独验收一个测试组

从仓库根目录选一条命令运行。每次自动分配新的运行编号，启动时打印 JSON 收据路径，随后逐步写入观察值。默认目录为 `.skills-auditor-local/test-groups/`。在运行目录的 `receipt.json` 中按顺序查看 `scenario`、`step`、`expected`、`observed` 与 `status`。

| 组 | 固定输入 | 本次改变什么 |
| --- | --- | --- |
| single-entry | 一个临时项目、候选 wheel、员工报销审核合成包 | 移除必需模板或发票子 Skill，删除新版模板，恢复旧版时移除当前项目的制度文件 |
| cross-ai | 同一测试账号与订阅、同一 wheel、同一报销包、两份干净项目副本 | 分别通过 Codex 和 Claude Code 的原生目录发现入口，读取模板字段 |
| source-identity | 固定候选 wheel、合成身份及版本关系 | 原生入口、版本、隔离和 Runtime 读回；无模型时只验证离线约束 |
| cross-environment | 同一 staging 账号、登记版本、Codex 与 wheel | 在 A 勾选、应用、取消勾选和维护项目稿，每步同时检查 B 和相应兄弟项目 |

## 产品仓库的历史兼容验收入口

这是正式维护/发版的补充验收，不替代上面的独立测试组，也不要求普通用户执行。
在修改对外接口之前，先检查从 0.12.0 起的[历史契约盘点](compatibility/README.md)。
修改之后按 [发布迁移门禁](releasing.md#historical-data-and-installation-migration-gate) 使用精确 wheel 和隔离历史状态执行对应检查。
盘点文件仅证明历史静态入口及格式的存在与变化，不能代替真实行为验收。
将已验证的规则、执行入口、CI 证据和迁移说明融入既有维护流程；未知和未实现的能力不可标记为通过。

## 输入与命令

单入口组选择同时含 PR #48 依赖预检和四种资源适配器的候选 wheel。准备好该 wheel 的 Python 运行依赖。单入口发布门禁还使用私库 `codex/release-dependency-index` 的 SQLite schema 和发布函数；云端两组使用基于该分支的 #49 私有执行器。将 `WHEEL` 和 `REGISTRY` 指向选定的 wheel 文件和对应私库检出目录。合成的[报销入口](../scripts/test_groups/fixture/expense-review/SKILL.md)及其同级子 Skill 随本仓库提供。

```sh
python3 scripts/run_test_group.py single-entry --wheel "$WHEEL" --registry "$REGISTRY"
python3 scripts/run_test_group.py cross-ai --wheel "$WHEEL" --registry "$REGISTRY"
python3 scripts/run_test_group.py cross-environment --wheel "$WHEEL" --registry "$REGISTRY"
```

跨 AI 组默认运行 Codex 和 Claude Code。以下两条命令分别启动新的 Cloudflare staging 容器，从同一发布摘要安装订阅项到项目的 `.agents/skills`。DSH 用原生 `skill` 工具加载报销指引，再用 `read` 读取模板。Cursor CLI 通过 ACP 查询项目目录和可用模型。如需补查，使用同一账号的 `--list-models`，再显式选择 Grok。收据分别记录请求的型号、会话实际型号、Read 工具结果及 CLI 结束事件。缺少专用凭据或账号没有可选 Grok 时，收据标记对应步骤为 `unverified`。

```sh
python3 scripts/run_test_group.py cross-ai --client dsh --wheel "$WHEEL" --registry "$REGISTRY"
python3 scripts/run_test_group.py cross-ai --client cursor-grok --wheel "$WHEEL" --registry "$REGISTRY"
```

单入口组离线运行，在临时目录中创建项目、候选版本和 SQLite 数据库。用同一组命令可独立重跑。云端控制器使用 Python 3.12。执行器的位置、staging 配置、原始日志和清理命令见私库的 `staging/groups/README.md`。跨环境首先复现既有测试账号的发布项与双容器状态表，收据中的摘要取自该发布项。CI 的 Ubuntu/macOS 安装包回归另见[安装包 E2E](ci.md#installed-cli-e2e-gate)。

单入口组还会用四个宿主的资源规则检查恢复后的报销模板，再在临时副本中模拟缺少模板、限定适用文件、声明工具和关闭调用。DSH 的 URL 和提供方自管资源也各检查一次。29 项期望值与实测值见[单入口资源协议收据](test-group-host-resources.example.json)。[四家官方规则对照](skill-resource-protocols.md)

## 如何读失败

- `passed` 表示这一步实际取得预期观察值。单入口先读回候选节点与边，再按模板反查历史版，最后用当前项目资源重新计划恢复。检查具体失败的发布、安装或恢复步骤。
- `failed` 表示执行错误或实测值不符。跨 AI 分别看客户端版本、目录发现、工具读回字段。跨环境按场景、阶段和 A/B 查账号列表、订阅、原生入口及兄弟项目。最后检查容器与临时身份清理。
- `unverified` 表示缺少运行条件，例如 wheel、依赖分支、staging 服务、CLI 或模型凭据。按收据提示补齐后重新运行。退出码分别为通过 0、失败 1、未验证 2、待实现 3。
- `pending` 表示规则待实现。跨用户与团队预留同团队成员与发布者的可见和使用范围、项目稿编辑权、团队版发布权，以及跨团队的查看、使用、编辑和发布拒绝场景。运行 `python3 scripts/run_test_group.py users-teams` 可生成预留清单。角色和权限语义确定后增加组合用例。

公开分享时只使用收据中的合成值与脱敏事实。原始模型事件、资源地址、环境身份、凭据与请求正文保存在私有侧。

## 一次实测收据

[单入口实测收据](test-group-receipt.example.json)使用合成报销包、PR #48 候选 wheel 和本地临时数据库，15 项检查通过。查找 `reverse-template-lookup` 可看到引用模板的旧发布摘要和合成 Skill 身份。查找 `restore-without-current-policy` 可看到恢复计划被阻止的具体步骤。用相同输入重跑时，比较 wheel、Skill 和两个发布版本的摘要；每次运行编号独立生成。

本机 Codex 0.170.0 和 Claude Code 2.1.332 分别从干净项目中发现报销入口，并通过工具读回同一个合成模板字段 `review_field=EXPENSE-QA-7341`。两次使用同一 wheel 与 Skill 摘要，项目使用本地合成副本。目录发现、工具读回与进程结果见[跨 AI 本机补测收据](test-group-cross-ai-local.example.json)。

### 2026-11-30 staging 实测

| 范围 | 实际观察 |
| --- | --- |
| 跨环境 | Cloudflare Containers 分别运行兄弟项目、订阅和项目来源三个场景。双容器历史检查器重新核对 34 行全部通过。三次清理各销毁 2 个容器，6 个旧凭据全部返回 401，每次临时数据库行数均为 0。 |
| 跨 AI | 两个干净项目安装同一候选 wheel 和发布包，订阅相同的两项 Skill。Codex 0.170.0 和 Claude Code 2.1.332 均从原生目录发现报销入口，分别通过只读 shell 和 Read 工具读到 `review_field=EXPENSE-QA-7341`。13 项通过。临时凭据已撤权，容器已销毁，临时数据库行数为 0。[云端脱敏收据](test-group-cross-ai-staging.example.json) |
| 中断与回收 | 绑定测试身份后注入中断。收据记录 `after-bind: interrupted`，旧凭据请求返回 401，临时数据库行数为 0，1 个容器已销毁。用相同编号重复回收，临时行数仍为 0，容器仍已关闭。 |

Cursor CLI `2026.11.22-e9042b2` 与 DSH `0.2.2-rc.5` 已分别在干净的 staging 容器启动。两个收据各通过 7 项，包括相同的 wheel、发布包、两项订阅及清理。首次执行时两项专用模型凭据均未绑定。

配置专用凭据后，Cursor CLI 在真实项目中请求 `grok-4.7-low`，会话回报 `Grok 4.7 256K Low`，Read 工具读回 `review_field=EXPENSE-QA-7341`，进程正常结束。11 项检查中 10 项通过。未通过的是原生目录发现：安装的 Skill 是指向目录外的符号链接，ACP 没有列出它。在另一干净项目将同一份 Skill 作为普通目录放入同一位置，ACP 成功列出。收据的 `directory` 始终取自候选 wheel 的真实安装。

DSH `0.2.2-rc.5` 在独立容器通过 10/10。原生 `skill` 工具加载了候选客户端实际安装的报销入口，`read` 工具读回合成模板字段，进程正常结束。DSH 与 Cursor 两次最终验收各撤销 1 个临时身份、销毁 1 个容器，清理后的临时数据库行数均为 0。


### Cursor 原生发现修复后复测

使用客户端提交 `4f3905f` 的候选 wheel 和服务端测试执行器提交 `f0626b2`。共享目录的项目声明设置 `cursor_shared_discovery` 为 true。沿用同一报销发布包和两项订阅，Cursor 原生目录列出报销入口，Grok 4.7 256K Low 通过 Read 工具读回模板字段。11 项通过，临时数据库行数归零，测试凭据已撤销，容器已销毁。[脱敏验收收据](test-group-cursor-staging.example.json)

## Runtime routing / App Server group (#81)

Use the new candidate wheel in a disposable installed environment, with local
synthetic Skills, the same native entry and two approved versions (fixed default
and routed). Includes preview, wrong-approval denial, ON → OFF → ON, unchanged
installation IDs and sibling workspace, and source edits that must not affect
either pinned snapshot.

```sh
python3 scripts/run_test_group.py runtime-routing --wheel "$WHEEL"
# Optional real App Server (requires the owner's existing Codex ChatGPT login):
python3 scripts/run_test_group.py runtime-routing --wheel "$WHEEL" \
  --app-model gpt-6.3-astra --thinking-level low
```

The optional test calls the actual Codex App Server `skills/list` and explicit
`turn/start` Skill selector in three fresh, ephemeral read-only sessions, and
checks the observed tool-returned reference marker plus the answer and session
model/effort configuration. This is a synthetic native runtime check, not a
desktop GUI test, production deployment, cross-model improvement claim or a
complete Cloudflare Container staging test. A requested/reported configuration
does not establish actual provider inference if routing is not observable.
Existing cloud test groups require their separately authorized staging executor
and exact candidate wheel. Do not report them as passing based on local tests.

The 2026-12-23 [synthetic App Server receipt](test-group-runtime-routing.example.json) records 46/46 checks on the candidate wheel (21 App Server checks across three fresh sessions).

### Expanded #81 acceptance: within a session and across real packages

Run these opt-in probes against the same installed candidate wheel. All installed
package Python files are verified against the wheel first. The session probe
uses two threads, two Skill identities, one workspace, and a fixed model and
effort. It intentionally compares a client retaining its original selector
with a client refreshing `skills/list` and selecting the current path. Model
answers about the instruction marker are behavioral observations, not a direct
capture of provider input.

```sh
python3 scripts/test_groups/runtime_routing_extended.py --cli "$CLI" --wheel "$WHEEL" \
  --model gpt-6.3-astra --effort low --out session.json
python3 scripts/test_groups/runtime_routing_extended.py --cli "$CLI" --wheel "$WHEEL" \
  --command-inflight --out live-command.json
# Optional, deliberately adversarial: model tool output may not stream before it finishes.
python3 scripts/test_groups/runtime_routing_extended.py --cli "$CLI" --wheel "$WHEEL" \
  --inflight --out live-model-turn.json
python3 scripts/test_groups/runtime_routing_sources.py --cli "$CLI" --wheel "$WHEEL" \
  --git-objects "$PINNED_OBJECT_REPOS" --out real-packages.json
```

`PINNED_OBJECT_REPOS` contains the D06 Education and D11 AIPOCH Git object
repositories at the exact commits recorded in the script. The package test
materializes complete selected package trees, uses explicit test-only UUIDs
and known provenance, and does not execute upstream instructions, scripts, or
plugins. It does not claim automated lineage inference or native distribution.

Local candidate results on 2026-12-23:
- 7/7 precise Reference tool-read observations, 6/7 combined rule/Reference
  answers. The cached-selector OFF observation returned the old instruction
  marker plus the new Reference marker; the original selector no longer
  resolved to the active installed entry. Refresh and reselect in the same
  thread restored the correct combination in the subsequent recheck.
- Both selected Skill replicas retained identities and the sibling workspace
  retained its default across between-turn ON/OFF/ON.
- The model-triggered in-flight barrier could not establish both commands were
  still running before switching; no mutation was attempted. Separately, the
  deterministic App Server `command/exec` streaming experiment verified both
  read-only commands initially read the routed marker, then both read the
  restored default after one workspace switch and before command completion.
  This is an observed unsafe boundary, not a pass claim for hot swapping.
- 26/26 actual package byte/identity checks: Education original vs generated
  Reference layout toggles exactly, identical mirrors do not manufacture a
  version, AIPOCH same-name implementations stay independent, ambiguous
  native selection blocks and foreign bytes remain intact.

[Expanded synthetic and real-package receipts](test-group-runtime-routing-expanded.example.json).

The same session/concurrency observations were independently reproduced in the existing Cloudflare managed Container staging environment with fixed GPT-5.4-mini/low: all seven exact Reference reads, six combined answers, cached OFF selector returned the routed rule and default Reference marker; force reload/reselect restored consistency. The two deterministic command streams each read routed then default within one in-flight command. Both workspace identity/isolation checks were true. This is a reproducible unsafe boundary, not a claim of hot-switch safety or cross-model quality improvement. All temporary test slots were removed.

### Cooperative guard release gate (0.14.1)

Use the exact installed candidate for an opt-in real App Server test:

```sh
python3 scripts/test_groups/runtime_routing_guard.py --cli "$CLI" --wheel "$WHEEL" \
  --model gpt-6.3-astra --effort low --out guard.json
```

The adapter acquires/validates real reader leases before dispatch, then holds two
concurrent read-only App Server streams at a test barrier. It submits OFF
during those active reads. Both commands must finish on their original
Reference, a new reader must wait, and an exact approved resume is only allowed
after both terminal releases. It rejects the cached selector thereafter,
refreshes and confirms the current path, and verifies the next actual model
turn. This test complements the adversarial unguarded 0.14.0 candidate
observations; it is not a guarantee for any Agent that ignores the protocol.

[0.14.1 final candidate guard receipt](test-group-runtime-routing-guard.example.json): 26/26 local App Server and 26/26 Cloudflare managed-container checks against the same wheel SHA; the cloud model is fixed GPT-5.4-mini/low, local GPT-6.3-astra/low. Both concurrent readers remained on ROUTED, OFF waited for terminal releases, a stale selector was rejected, and actual refreshed turns verified DEFAULT then ROUTED. No upstream instructions were executed.

## Source identity admission

See [source identity and entrypoint mapping](source-identity.md) for the pinned five-repository identity stage, exact-path selection, and isolated Education/AIPOCH lifecycle control. This is not native Agent or plugin E2E.

### Foundational source identity regression (0.14.2)

This fixed, self-contained synthetic group captures the known Education-style
reviewed pack/reference topology and AIPOCH-style independent same-name
objects, without executing or changing any upstream Skill. It is a required
offline installed-wheel E2E check on every change; native runtime acceptance
is a separate release gate using this same script in the existing Cloudflare
managed-Container staging group (no new production service).

| Invariant | Evidence |
| --- | --- |
| Identity | Pinned source locators, explicit review, distinct package artifacts and router-reference relation; ambiguous names and reference-only paths stop before installation. |
| Version | Stable logical/artifact ID across a Git revision, distinct content revision, exact prior version recovered and reactivated. |
| Isolation | Separate installation IDs, exact bytes in independent workspaces and no cross-workspace mutation. |
| Runtime | Actual native selector and exact reference tool read tied to verified installation/version before and after the turn; fixed requested model/effort, no reported reroute, no stale selection or mixed references during cooperating concurrent reads. |

```sh
python3 scripts/test_groups/source_identity_regression.py --cli "$CLI" --wheel "$WHEEL"   --out identity-offline.json
python3 scripts/test_groups/source_identity_regression.py --cli "$CLI" --wheel "$WHEEL"   --model gpt-6.3-astra --effort low --out identity-runtime.json
```

The same group is available from the maintenance controller:
```sh
python3 scripts/run_test_group.py source-identity --wheel "$WHEEL" \
  --app-model gpt-6.3-astra --thinking-level low
```
Omitting `--app-model` from the maintenance controller returns unverified
for the native Runtime step; the independent offline E2E gate can still pass.

For Cloudflare staging use the same script and its four imported test helpers
with the exact candidate wheel, the existing authenticated managed test slot,
staging-only model credential and an isolated run ID. Set `SKILLTRACE_STAGING_API_LOGIN=1` only in that private test slot with its existing `OPENAI_API_KEY`; each App Server logs in to an isolated temporary Codex home and removes it on exit. Local runs retain the operator’s existing sign-in and do not pass API credentials. Run with the configured
fixed staging model/effort. Verify the wheel SHA, all assertions, successful
terminal tool reads, and slot cleanup. Retain the sanitized receipt; missing
credentials/selection/read evidence never counts as Runtime success. The
offline run explicitly leaves Runtime unverified. The observed native read
is linked to the installation and current version by its exact path and
verified bytes; it is not a provider-side attestation of model input or
automatic protection for hosts that do not cooperate. No live native
third-party plugin installation or model-quality test is implied.

For a new feature or Agent adapter, repeat the four invariants on the built
wheel before release, not only on the checkout. The pinned five-repository
admission suite remains a separate, broader real-source test.

2026-12-23 acceptance: the exact 0.14.2 candidate wheel passed **96/96**
local and **96/96** existing Cloudflare staging checks. Both used a fixed
requested model and low thinking level, five native identity turns and two
cooperative guard turns. The staging-only explicit login used a temporary
Codex home; the scoped slot cleanup and shared staging restore were verified.
[Sanitized identity regression receipt](test-group-source-identity-regression.example.json).
The installed-wheel offline gate passed 35/35; it does not certify Runtime.

### Named model × thinking-level profiles (0.14.3)

The offline installed E2E gate checks three distinct reviewed version sets
(A/low, A/medium, B/low), exact restoration, explicit default, same-workspace
leases and unaffected sibling workspace. The optional real Codex App Server
group fixes each requested profile, checks the reported settings and refreshed
selector, and verifies actual Rule/Reference markers. It holds two real
read-only command streams in the old Profile while a new Profile switch
queues, then verifies both stay on their original bytes until terminal release.
It does not test provider-side model revision identity, simultaneous
incompatible-profile pointer mutation, third-party Skill execution or
uncooperative agents.

```sh
python3 scripts/test_groups/profile_routing.py --cli "$CLI" --wheel "$WHEEL" --out offline-profile.json
python3 scripts/test_groups/profile_routing.py --cli "$CLI" --wheel "$WHEEL" \
  --model-a gpt-6.3-astra --model-b gpt-6.2-astra \
  --effort-a low --effort-b medium --out runtime-profile.json
```

Run the same script and helper files with the exact approved candidate wheel
in the existing Cloudflare authenticated managed Container test slot, using
its two confirmed available models and two supported efforts, its
staging-only API login, unique slot and cleanup receipt. An unavailable model
or tool read must not count as a passing runtime profile test.

2026-12-23 acceptance: [both receipts](test-group-profile-routing.example.json)
record 76/76 local and 76/76 existing Cloudflare staging assertions against the
same candidate wheel. Both used GPT-6.3-astra/low, GPT-6.3-astra/medium and
GPT-6.2-astra/low, then returned to the first configuration, verified explicit
original fallback for unmatched GPT-6.2-astra/medium, and explicit original
selection for the known first profile. Both actual read streams held their
previous version during a queued incompatible switch. All six actual native
readbacks per environment matched, with no reported model reroute. Cloud
slot cleanup and original staging restore were independently verified.
Offline installed E2E also passed 51/51 profile and 35/35 identity checks;
they do not substitute for native Runtime evidence.

## Cloud staging lifecycle and coverage index

[Cloud test index](cloud-test-index.json) is the machine-readable list of
product test contracts executed in dedicated cloud staging. The public index
identifies test group, owning Issue, local entry or documented contract,
evidence scope and trigger policy. Private Ops owns deployment versions,
run commands, test credentials, resource bindings, receipts and retirement.
The shared group ID joins these two indexes; no private resource locator or
credential belongs in this public index.

Collection #79 has four independent acceptance groups: deterministic pinned-Git
baseline, reviewed graph to native installer handoff, actual native Agent
Skill/resource reads (explicit model authorization), and interrupted-run
recovery in a new environment. Handoff, reads and recovery are staging
prototypes, not installed public product APIs. Collection stays experimental
and default OFF. A staging receipt never proves a different wheel, provider
inference configuration, or a creator's accepted outcome.

When introducing or changing a cloud test, update this index and the matching
private Ops registry, retain exact candidate artifact and version evidence,
exercise resource cleanup and rollback, and record any unavailable or deferred
group explicitly. CI checks index structure and repository-local entries.
The private CI verifies cross-repository coverage and deployment prerequisites;
the authenticated staging CD gate verifies health, isolation, zero residual
instances, and rollback on failure. Do not automatically call paid model
endpoints or deploy from a public PR. A change to the staging runner is
independent of a product Release, and never authorizes a production deployment.
