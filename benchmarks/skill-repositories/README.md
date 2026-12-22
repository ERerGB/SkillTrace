# Reference repositories for SkillTrace benchmarks

The [weekly discovery workflow](https://github.com/ERerGB/SkillTrace/actions/workflows/skill-benchmark-discovery.yml) searches public GitHub repositories every Wednesday at 22:05 UTC (Thursday 06:05 in Shanghai). Use **Run workflow** to refresh on demand. The job summary links to the observed revisions. The `skill-benchmark-candidates` artifact keeps the discovery table, per-repository CLI results, and detailed JSON reports for 90 days.

## How discovery works

Each run takes ten results from each of three searches. Two rank established skill collections by stars; one sorts repositories describing themselves as agent skills by recent updates. The JSON records the exact queries, search order and GitHub's incomplete-result flag. Sampling is bounded, so absence from a report does not imply that a repository lacks relevant skills.

The collector drops forks, archived and private repositories, deduplicates the results, and applies an explicit allowlist of open-source license identifiers from GitHub metadata. For each remaining project it resolves the default branch to a commit and inspects that Git tree. A candidate needs at least two regular files named `SKILL.md`, plus either a recognized catalog descriptor or a resource directory under a skill entry. Exclusions and unavailable trees are recorded separately. The collector reads GitHub metadata; it does not install candidates or run their code.

A resource-bearing entry contains tracked files in its own `references/`, `scripts/`, `assets/`, or `templates/` directory. Descriptor paths indicate packaging conventions. These observations do not establish a dependency edge, redistribution rights for every file, or model behavior.

## Reviewed references

| Pinned repository | Skill files | With resources | Test use |
| --- | ---: | ---: | --- |
| [Scenario skills](https://github.com/scenario-labs/skills/tree/ba5474f9524b504f77834029e88bc6eac863325d) | 207 | 143 | Large grouped release with a separate published manifest. The existing [manga handoff](../../experiments/scenario-release-pilot/README.md) checks the 200 published entries; this tree count also includes seven maintainer skills. |
| [Marketing Skills](https://github.com/coreyhaines31/marketingskills/tree/52e78c716af775e50b80f72025413872aa0b09b5) | 53 | 50 | A resource-heavy collection with marketplace and plugin descriptors for multiple hosts. |
| [Obsidian Skills](https://github.com/obsidianmd/obsidian-skills/tree/43d0e1faa2c671b07264cfd5e2406d6f5745eba5) | 7 | 3 | A smaller collection with both Claude and Codex marketplace descriptors. |
| [Scientific Agent Skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/e4e38c16181e688f379e7fbe287a9fae882b447d) | 177 | 176 | Sample includes declared requirements and allowed tools alongside file references. |

## Released CLI compatibility

Every pull request and push runs **Public skill compatibility · released v0.14.0** against the four [pinned revisions](fixtures.json). CI installs the checksum-verified official release wheel in an isolated environment, verifies whole-tree counts and replays the [expected CLI results](release-baseline.json). Weekly discovery runs the same CLI on the pins plus each qualifying revision it finds. A newly discovered revision first appears as an observation. To promote it, review the upstream license and layout, identify the distinct case it adds, and submit both the reviewed pin and its expected CLI results.

For each revision, the runner sorts regular `SKILL.md` paths and selects up to five evenly spaced entries, including the first and last. It fetches those documents by blob ID and tests their exact bytes with `protocol --kind skill`, `protocol --kind claude-skill`, and `metadata --platform codex --fail-on-invalid`. If the root Claude plugin descriptor exists, it also checks `protocol --kind claude-plugin`. Files above 1 MiB are reported as skipped. No upstream code is executed. The results measure static parsing, declared relationships, and frontmatter validation. Runtime dependency resolution, model selection and workspace restoration are outside this benchmark.

The detailed report records commits, sampled paths, content hashes, relationship counts, and metadata finding codes. Expected input rejections and metadata findings remain visible in weekly reports. A failed fetch, unexpected CLI failure, invalid result, or change to a reviewed baseline fails the job.

The initial run covered 14 repositories with 1,137 regular Skill entries, sampling 67 Skill documents and seven plugin manifests. All 208 CLI checks succeeded. In the scientific collection the generic reader extracted five requirement declarations and two allowed-tool declarations from five documents. Results describe the selected files at their recorded commits.

## Reproduce locally

Use Linux with Python 3, sha256sum and an authenticated GitHub CLI. From the SkillTrace checkout:

```sh
python3 -B benchmarks/skill-repositories/collect.py discover --out /tmp/skill-benchmark-candidates
bash benchmarks/skill-repositories/install-release.sh /tmp/skilltrace-release-venv
python3 -B benchmarks/skill-repositories/released.py --cli /tmp/skilltrace-release-venv/bin/skills-audit --candidates /tmp/skill-benchmark-candidates/candidates.json --out /tmp/skill-benchmark-candidates/released-0.14.0.json
python3 -B benchmarks/skill-repositories/collect.py verify
python3 -B -m unittest discover -s benchmarks/skill-repositories -v
```
