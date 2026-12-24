# 源身份与入口映射

Skill 名称不是身份；完全相同的软件包也不能证明维护者的共同谱系；原生目录路径不能证明 Agent 实际加载了它。

本阶段只读观察扩展 [#59](https://github.com/ERerGB/SkillTrace/issues/59)，沿用 [#19](https://github.com/ERerGB/SkillTrace/issues/19) 的可移植 Skill UUID 以及安装和版本生命周期，不实现原生托管、分发、图 Collection 或自动模型选择。

## 三层身份

| 层级 | 标识 | 含义 |
| --- | --- | --- |
| 逻辑 Skill | `skill_id` | 已审核的可移植 UUID，或按声明的仓库及正式源位置生成的候选 UUID。同名或内容相同不自动合并独立路径。 |
| 制品 Artifact | `artifact_id`、`artifact_revision`、`git_tree_oid` | 软件包形态与固定 Git tree 的观察；各个源位置独立记录。相同的镜像可以有不同制品 ID 和相同内容树。路由器引用是不同且不可独立安装的制品。 |
| Runtime 副本 | 既有 `installation_id`、`version_id` | 实际管理安装及审核过的快照。两个工作区可以使用同一 Skill UUID，但不共享一个可变安装。 |

按声明的 GitHub 仓库及路径生成 UUID 是确定性的，但不是发布者签名、fork 间等价声明或重命名谱系证明。迁移身份时明确复用已审核 UUID，不因新候选 ID 不同而替换已有安装身份。工作区计划会拒绝不兼容的 UUID 绑定。制品 revision 是制品 ID 与 Git 对象身份的摘要，不是已安装包独立核验的 SHA-256；生命周期仍需核验实际快照字节。

组织关系不等于身份。经审查的生成关系可将模块化与完整包映射到同一正式 Skill；单独的路由器引用边表示上层入口暴露的下层能力。两者均不改变原生布局、检索顺序、可见性或授权。不要通过标签、同名文件或相似文字推断关系。

## 只读索引

使用本地 Git 对象数据库及准确审核的 commit。不 checkout、不 fetch、不执行包代码、不安装、不改注册库或账号、不隐式选择。仓库 URL 是调用者的声明，不是远程认证。记录 Git 对象身份；非普通文件、缺失、过大或无名称的 manifest 不提供可选 UUID。

```sh
skills-audit workspace identity index \
  --root /path/to/source-git-objects \
  --repository https://github.com/GarethManning/education-agent-skills \
  --commit 17b648edd3aeab085f3cae80c5c0d769b71cf7c1
```

使用 `--select` 提供准确目录路径，生成现有工作区声明的候选 `declaration_skill_ids` 映射。在同一工作区同时选择冲突别名（含大小写不敏感冲突）或相同逻辑 UUID 会被拒绝；请明确拆分范围或选择预期源，不自动重命名。索引不是部署批准，插件所属路径仍受原生插件边界限制。

当已知维护者的构建结构建立关系时，可以通过 `--review` 传入绑定准确仓库与 commit 的审查文件。Education 实例的生成器和清单证据以固定 revision 为准，对新 commit 重新审核再复用关系。索引核对路径、manifest 名称、对象、证据位置以及直接关系和 UUID 冲突，不推断或认证审核者的语义判断。

以下是完整审查文件示例：

```json
{
  "schema_version": "skills-auditor-workspace-source-identity-review/v1",
  "repository": "https://github.com/GarethManning/education-agent-skills",
  "commit": "17b648edd3aeab085f3cae80c5c0d769b71cf7c1",
  "skill_ids": {},
  "relations": {
    "plugins/edu-ai/skills/formative-assessment-loop-designer": {
      "canonical_path": "skills/ai-learning-science/formative-assessment-loop-designer",
      "evidence_path": "scripts/build-plugins.py",
      "reason": "Reviewed pack domain selection and materialization from canonical source."
    }
  },
  "references": [
    {
      "router_path": "plugins/educator-toolkit/skills/ai-literacy-learning-design",
      "canonical_path": "skills/ai-learning-science/formative-assessment-loop-designer",
      "reference_path": "plugins/educator-toolkit/skills/ai-literacy-learning-design/references/formative-assessment-loop-designer.md",
      "evidence_path": "scripts/build-plugins.py",
      "reason": "Reviewed suite router explicitly links its generated reference."
    }
  ]
}
```

该文件包含 `skill_ids`、`relations` 与 `references`。可将正式目录映射到此前已审核的可移植 UUID；引用可以记录路由器相对资源目录 `resources_path`。引用制品记录文件和可选资源子树，但不可作为独立 SKILL.md 包选取。保留关系的证据 blob ID，输出是含源路径的本地清单，不发布私有清单。

## 首批五个真实仓库准入

既有固定 Deep Batch 有 1,577 个 SKILL.md 路径，索引逐一保留而非按名称去重。计数包含打包条目和测试 fixture，不是已安装或可调用 Skill 数。Education 使用 [包目录](https://github.com/GarethManning/education-agent-skills/blob/17b648edd3aeab085f3cae80c5c0d769b71cf7c1/plugin-catalog.json)、[生成器](https://github.com/GarethManning/education-agent-skills/blob/17b648edd3aeab085f3cae80c5c0d769b71cf7c1/scripts/build-plugins.py) 与实际路由链接，不执行上游代码。

| 仓库 | 路径数 | 身份阶段结果 |
| --- | ---: | --- |
| Scenario | 207 | 全部观察；选择实际源入口并保留场景和插件结构。 |
| Education | 503 | 165 个正式 Skill、8 个独立 suite router；330 个已审核包成员关系、152 个不可独立安装的引用边；保留 165 个别名组。 |
| Trail of Bits | 100 | 全部观察；选择原生插件入口而非任意测试 fixture。 |
| Nexscope | 162 | 120 个具名候选；26 个缺 frontmatter、16 个缺名称，不分配 ID，不参与选择。 |
| AIPOCH | 605 | 两个同名 cover-letter-drafter 保留独立身份，以准确路径和独立范围区分；大资源属于另外的传输问题。 |

公开下游 [Novation Launch](https://github.com/tobyweston/novation-launch/blob/4292f532dd94faa791edf6649c37269d4c03fd1d/skills-lock.json) 直接选取正式 formative-assessment Skill，[Agently 课程示例](https://github.com/AgentEra/Agently/blob/5a4cb8ba22548777caaa5f18f19b9bb3a76e5eb3/examples/archived/pre-4.1.3.8-skills-orchestration/skills_executor/06_executable_education_course_pack.py) 直接编排多个正式路径。它们是已发布集成制品，不是终端用户实际调用频率，也不是自动 lockfile 导入要求。

**准入不是 E2E 成功。** 五个仓库可进入限定测试，Nexscope 仅限具名条目；原生安装和发现、路由器引用读取及下游执行必须另外验证。候选安装测试使用导出的 Education 和 AIPOCH 准确包，验证可移植 ID、独立安装 ID、版本字节、切换及回滚与隔离，不执行上游指令或插件。

在隔离环境安装候选 wheel 后复跑：

```sh
python scripts/test_groups/source_identity_admission.py \
  --git-objects /path/to/pinned-object-databases \
  --cli /path/to/venv/bin/skills-audit --wheel /path/to/candidate.whl \
  --out /path/to/receipt.json
```

对象数据库包含 D01、D06、D09、D10、D11，读取器不 fetch 缺失 blob。参见[回执](../test-group-source-identity-admission.example.json)。
