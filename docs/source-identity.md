# Source identity and entrypoint mapping

A Skill name is not an identity. An identical package is not proof of common
maintainer lineage. A native path is not proof that an Agent actually loaded it.

This read-only observation stage extends [#59](https://github.com/ERerGB/SkillTrace/issues/59)
and reuses the portable Skill UUID and installation/version lifecycle from
[#19](https://github.com/ERerGB/SkillTrace/issues/19). It does not implement
native hosting, distribution, graph Collection, or automatic model selection.

## Three layers

| Layer | Key | Meaning |
| --- | --- | --- |
| Logical Skill | `skill_id` | An existing reviewed portable UUID, or a **candidate** UUID scoped to the asserted repository and canonical source locator. Name or content equality never joins independent paths. |
| Artifact | `artifact_id`, `artifact_revision`, `git_tree_oid` | Package shape and exact pinned Git tree observation, separate for each source location. Identical mirrors can have distinct artifact IDs but the same content tree. A router reference is a different, non-installable artifact. |
| Runtime replica | Existing lifecycle `installation_id`, `version_id` | Actual managed installation and approved snapshot. Two workspaces can use the same portable Skill UUID without sharing a mutable installation. |

The locator-derived UUID is deterministic within the asserted GitHub repository
and path, not a publisher signature, a claim of equivalence across forks, or
proof of lineage across renames. Reuse a previously reviewed UUID explicitly
when migrating an identity; never replace one attached to an existing
workspace merely because a newly proposed ID differs. The existing workspace
planner rejects incompatible UUID bindings. Artifact revision is a digest of
the artifact ID and Git object identity, **not** a separately verified SHA-256
of the installed package. The lifecycle still verifies actual snapshot bytes.

Organizational relationships are not identity. An explicit reviewed generator
relationship may map a modular and complete bundle to the same canonical Skill;
a separate reviewed router-reference edge records how a higher entrypoint
exposes a lower capability. Neither relationship changes the native layout,
search order, visibility, or authorization. Do not infer an edge from a tag,
a matching filename, or similar prose.

## Read-only index

Use a local Git object database and the exact reviewed commit. No checkout,
fetch, package code execution, install, registry/account mutation, or implicit
selection occurs. The repository URL is a caller assertion, not a remote
attestation. Git object identity is recorded, and nonregular, missing, too-large
or nameless manifests are reported without a selectable Skill UUID.

```sh
skills-audit workspace identity index \
  --root /path/to/source-git-objects \
  --repository https://github.com/GarethManning/education-agent-skills \
  --commit 17b648edd3aeab085f3cae80c5c0d769b71cf7c1
```

Provide exact directory paths with `--select` to produce a proposed
`declaration_skill_ids` mapping for the existing workspace declaration.
Selecting two entries with colliding aliases (including case-insensitive
collisions) or the same logical UUID in one workspace is rejected; split the
scopes or choose the intended source explicitly. Do not auto-rename entries.
An index is not approval to deploy, and a plugin-owned path is still subject to
the existing native plugin boundary.

When a known maintainer's build structure establishes a relationship, pass an
explicit review file with `--review`, bound to this repository and exact commit.
The following is a narrow Education example; the generator and catalog were
reviewed at the pinned revision. For a new commit, recheck evidence before
reusing a relation. The index validates paths, manifest names, manifest object
availability, pinned evidence locators, direct relations and UUID conflicts; it does not infer or
authenticate the reviewer's semantic judgment.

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

`skill_ids` can map a canonical directory to a previously approved portable
UUID. `references` may additionally identify the router-relative companion
resources directory (`resources_path`). A reference artifact records that
file and optional resource subtree, but cannot be selected as a standalone
SKILL.md package. `relation` and `reference_edges` preserve evidence blob IDs.
Treat the output as a local inventory with source paths; do not publish a
private inventory.

## First admission of five real repositories

The exact previously approved pinned Deep Batch contains 1,577 SKILL.md paths.
The source index retains every one instead of reducing by name before
identity assignment. Counts include packaged and fixture entries; they do not
represent installed or callable Skills. A reviewed Education fixture uses its
[pack catalog](https://github.com/GarethManning/education-agent-skills/blob/17b648edd3aeab085f3cae80c5c0d769b71cf7c1/plugin-catalog.json),
[generator](https://github.com/GarethManning/education-agent-skills/blob/17b648edd3aeab085f3cae80c5c0d769b71cf7c1/scripts/build-plugins.py)
and actual suite router links without executing any upstream code.

| Repository | Paths | Identity-stage result |
| --- | ---: | --- |
| Scenario | 207 | All observed; choose actual source entry and preserve scenario/plugin structure. |
| Education | 503 | 165 canonical Skills + 8 distinct suite routers; 330 reviewed package memberships and 152 reviewed non-installable reference edges. 165 alias groups must remain visible. |
| Trail of Bits | 100 | All observed; select native plugin entries, not arbitrary test fixtures. |
| Nexscope | 162 | 120 named candidates; 26 missing frontmatter and 16 missing names are explicitly unassigned and excluded from selection. |
| AIPOCH | 605 | Same-name cover-letter-drafter paths remain two distinct identities; use exact path and independent scopes. Large assets remain a separate transport concern. |

The real downstream routes justify preserving this separation:
[Novation Launch](https://github.com/tobyweston/novation-launch/blob/4292f532dd94faa791edf6649c37269d4c03fd1d/skills-lock.json)
selects the canonical formative-assessment Skill directly; the archived
[Agently course example](https://github.com/AgentEra/Agently/blob/5a4cb8ba22548777caaa5f18f19b9bb3a76e5eb3/examples/archived/pre-4.1.3.8-skills-orchestration/skills_executor/06_executable_education_course_pack.py)
selects several canonical paths for its own orchestration. These are published
integration artifacts, not measured end-user Trace frequency. They motivate
future native and downstream tests, not a new automatic lockfile importer.

**Admission is not E2E success.** All five can enter a scoped next testing
round, with Nexscope restricted to reviewed named entries; original plugin
install/discovery, router-to-reference reads and actual downstream execution
are separate gates. The installed candidate test uses exact exported Education
and AIPOCH package trees in disposable local workspaces. It verifies generated
portable IDs, isolated installation IDs, byte versions, switch/rollback and
no cross-workspace mutation; it does not invoke upstream instructions or
native plugins. Existing guards and authorization remain unchanged.

Rerun with the candidate wheel installed in an isolated environment:

```sh
python scripts/test_groups/source_identity_admission.py \
  --git-objects /path/to/pinned-object-databases \
  --cli /path/to/venv/bin/skills-audit --wheel /path/to/candidate.whl \
  --out /path/to/receipt.json
```

The object database parent contains D01, D06, D09, D10, D11; the reader never
fetches missing blobs. See [the receipt](test-group-source-identity-admission.example.json).
