# Public skill benchmarks for SkillTrace v0.14.0

The [weekly workflow](https://github.com/ERerGB/SkillTrace/actions/workflows/skill-benchmark-discovery.yml) runs Wednesday at 22:05 UTC (Thursday 06:05 in Shanghai) or on manual dispatch. Discovery produces a shortlist for review. Only the five [reviewed revisions](fixtures.json) enter the released CLI tests. Reports and per-document hashes are available for 90 days in the `skill-benchmark-candidates` artifact.

## Ecosystem-map distribution comparison SOP

See [quarterly ecosystem intake, native hosting/distribution associations, and comparison test SOP](ecosystem-test-sop.md). The proposed distribution-comparison cohort is reviewed separately; the existing pinned release regression below remains unchanged until explicit approval.

## Phase one

The [original run](https://github.com/ERerGB/SkillTrace/actions/runs/50969169565) supplied 17 candidates. We also scored the Scenario reference. The [December 22 snapshot](initial-ranking.json) preserves the input evidence and scores for replay. The five highest eligible scores cover these distinct cases.

- Claude Skills has deeply nested groups and duplicated entry bodies across hosts.
- Scenario combines a separate published manifest with 200 published and seven maintainer entries.
- Marketing Skills provides a Claude plugin descriptor alongside Codex and marketplace metadata.
- Archify supplies a small standalone pair, including the core Skill required by archify-pr.
- Scientific Agent Skills supplies resource-heavy standalone packages with explicit required files in the benchmark.

### Initial scores

| Repository at reviewed commit | Unique entries | Tree | Resources | Hosts | Versions | Distinct | Community | Total | Decision or failed gates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [alirezarezvani/claude-skills](https://github.com/alirezarezvani/claude-skills/tree/40b19f35dbeb989f87fae219f700cbc7af635a61) | 407 | 25 | 20 | 10 | 15 | 10 | 8 | 88 | Pinned |
| [scenario-labs/skills](https://github.com/scenario-labs/skills/tree/ba5474f9524b504f77834029e88bc6eac863325d) | 207 | 25 | 17 | 15 | 15 | 10 | 4 | 86 | Pinned |
| [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills/tree/52e78c716af775e50b80f72025413872aa0b09b5) | 53 | 10 | 17 | 15 | 15 | 10 | 10 | 77 | Pinned |
| [tt-a1i/archify](https://github.com/tt-a1i/archify/tree/35b223035dc0f99287838ed3d51f9ac373877ffe) | 6 | 15 | 17 | 5 | 15 | 15 | 10 | 77 | Pinned |
| [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/e4e38c16181e688f379e7fbe287a9fae882b447d) | 177 | 15 | 20 | 5 | 11 | 15 | 10 | 76 | Pinned |
| [paperclipai/paperclip](https://github.com/paperclipai/paperclip/tree/ca238ab680a94b1fa90ea20fe98cf8b3627ad45a) | 84 | 20 | 13 | 15 | 11 | 5 | 10 | 74 | Reserve |
| [thedotmack/claude-mem](https://github.com/thedotmack/claude-mem/tree/5fbbec0b5d33da7b40b35cba4c414f54ccee2e75) | 45 | 20 | 13 | 15 | 11 | 5 | 10 | 74 | Reserve |
| [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills/tree/6d9652ef3c1d10676d2bd61284e66c86cd3c6b41) | 26 | 10 | 14 | 15 | 11 | 10 | 10 | 70 | Reserve |
| [itamaker/skills](https://github.com/itamaker/skills/tree/d38832384cfa72e66fccfb06b0946a2b0a441368) | 11 | 15 | 17 | 15 | 11 | 5 | 0 | 63 | stars, score |
| [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills/tree/43d0e1faa2c671b07264cfd5e2406d6f5745eba5) | 7 | 10 | 7 | 15 | 11 | 10 | 10 | 63 | score |
| [zlxmygit/brand-protection-skills](https://github.com/zlxmygit/brand-protection-skills/tree/2bacace3873947b48e4dd1433ba79cc2619c67fa) | 2 | 10 | 17 | 10 | 15 | 10 | 0 | 62 | stars, skills, score |
| [dapih/visualkan](https://github.com/dapih/visualkan/tree/d129d14fca7c6ea08e31cb2968289aaeee54551d) | 6 | 5 | 14 | 10 | 15 | 15 | 0 | 59 | stars, score |
| [justcarlson/jstack](https://github.com/justcarlson/jstack/tree/f70ea0f9c9f48673fec468bcf3862d2d8f09ed2f) | 28 | 10 | 17 | 15 | 11 | 5 | 0 | 58 | stars, score |
| [KnowifyLab/Understand-Anything](https://github.com/KnowifyLab/Understand-Anything/tree/3fcd42f741650d8851f74d4b83cf9962a8d50e67) | 10 | 10 | 0 | 10 | 11 | 10 | 10 | 51 | score |
| [NVIDIA/SkillSpector](https://github.com/NVIDIA/SkillSpector/tree/c41a67a6e4a1832d0af964e4880f3f930863f602) | 1 | 0 | 0 | 5 | 15 | 15 | 8 | 43 | skills, score |
| [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd/tree/658a9d0ff51e087300d864d8fa3569426337f997) | 1 | 0 | 0 | 15 | 11 | 5 | 10 | 41 | skills, score |
| [jasonstubblefield/bugbbq](https://github.com/jasonstubblefield/bugbbq/tree/51c766601f391ea825ba9ca614e168903eb2b76b) | 6 | 5 | 7 | 5 | 7 | 15 | 0 | 39 | stars, score |
| [emilkowalski/skills](https://github.com/emilkowalski/skills/tree/82d613b20ae1ef6e8c1951232d8f8edabf784f95) | 23 | 5 | 0 | 10 | 0 | 5 | 10 | 30 | score |

## Discovery and scoring

Each search takes ten public, non-fork, unarchived results. Two rank `topic:agent-skills skills in:name` and `topic:claude-skills` by stars. The third ranks `"agent skills" in:description` by update time. All require 1,000 stars and a push within 90 days. After deduplication check the [license allowlist](collect.py), full SHA, latest default-branch commit within 90 days and at least five distinct entries. Exclude symlinks, empty files and common test, fixture, example, sample, template and placeholder directories. Deduplicate identical Git blobs within a repository, preferring visible, shallower paths. This counts distinct file contents, including maintainer skills. The historical snapshot uses each tested commit's timestamp.

The [rubric](rubric.py) uses observable proxies. Repository layout indicates potential host coverage. Actual host execution, contributor counts and install counts are outside the score.

| Dimension | Points |
| --- | --- |
| Tree (25) | Five each for reaching 5, 25 and 100 entries, depth at least three directories, and at least two parent groups. |
| Resources (20) | Three per type under an entry (references, scripts, assets, templates), four for any coverage and four more for at least half. |
| Hosts (15) | Five per layout up to three. Standard skills directory, Claude, Codex/shared agents and Cursor each count once. |
| Versions (15) | Three for a tag and four each for a GitHub release, root change history and a workflow. |
| Distinct (15) | Group gate-qualified repositories by size (up to 10, 11–99, 100+), plugin markers and resource coverage (at least half). Award 15 for a singleton, 10 for a pair, five otherwise. Excluded rows are scored as if individually added. |
| Community (10) | Two each for reaching 1k, 5k, 10k, 25k and 50k stars. |

Keep up to ten qualifying scores of 70 or more, breaking ties by repository name. Review at most one replacement per month for a new test case. A change requires a reviewed commit, recorded evidence, package expectations and both baselines. The discovery artifact records scores, exclusions, incomplete searches and unavailable observations. Cohort-dependent scores can change between runs.

## Release checks

Every push and PR installs the checksum-verified official wheel. It verifies all five tree inventories and selects five distinct entries per repository, rotating among path depth, resource presence and hidden top-level paths. Both protocol readers and the Codex metadata validator inspect each entry. The root Claude plugin descriptor is checked where present. Compare observed paths, hashes, findings and relationship counts with the [sample baseline](release-baseline.json).

Weekly runs check every eligible entry using the same commands, then audit the collection for duplicate names and metadata issues. Compare the complete ordered document results and workspace outcomes with the [deep baseline](deep-baseline.json). The 850 entries and one plugin manifest yield 2,551 checks. Scenario's maintainer entry `.agents/skills/skill-development/SKILL.md` declares `Skill Development`, which triggers the expected Codex `invalid_name` finding. Changes to this result require review.

For each of the three plugin-owned repositories, planning the selected Git package must fail with `workspace_plugin_excluded`. For Archify and Scientific Agent Skills, each test selects two complete Skill directories and requires two real reference files. It applies and verifies the first plan, exports the release, hides the source and rejects a modified packet. A fresh workspace must restore the same Git provenance under a new plan, verify the installed bytes, report zero changes on replan and roll back independently. The two packages contain 793 and 18 files respectively. No upstream scripts run. Only reports are uploaded.

## Reproduce locally

Use Linux, Python 3.10+, Git, sha256sum and an authenticated GitHub CLI. Run from the repository root.

```sh
python3 -B -m unittest discover -s benchmarks/skill-repositories -v
python3 -B benchmarks/skill-repositories/collect.py discover --out /tmp/skill-benchmark-candidates
bash benchmarks/skill-repositories/install-release.sh /tmp/skilltrace-release-venv
python3 -B benchmarks/skill-repositories/released.py --cli /tmp/skilltrace-release-venv/bin/skills-audit --out /tmp/skill-benchmark-candidates/sample.json
python3 -B benchmarks/skill-repositories/released.py --deep --cli /tmp/skilltrace-release-venv/bin/skills-audit --out /tmp/skill-benchmark-candidates/deep.json
```
