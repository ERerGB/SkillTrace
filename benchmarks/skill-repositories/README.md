# Reference repositories for SkillTrace benchmarks

The [weekly discovery workflow](https://github.com/ERerGB/SkillTrace/actions/workflows/skill-benchmark-discovery.yml) searches public GitHub repositories every Wednesday at 22:05 UTC (Thursday 06:05 in Shanghai). Use **Run workflow** to refresh on demand. The job summary links to the observed revisions. The `skill-benchmark-candidates` artifact keeps the Markdown table and machine-readable observations for 90 days.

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

CI's **Profile-bound replica handoff E2E** job replays the [fixed revisions](fixtures.json) on pushes and pull requests and compares the observed counts and descriptor paths. The two new references are structural tests. Scenario additionally has its portable-copy E2E and opt-in live model test.

To promote a candidate, inspect its upstream license and layout at the linked commit, identify which test case it adds, then submit its full commit and observed structure in `fixtures.json` and update the table. Weekly discovery never changes the pins. Review an upstream update the same way as a new fixture.

## Reproduce locally

Use Python 3 and an authenticated GitHub CLI. From the SkillTrace checkout:

```sh
python3 -B benchmarks/skill-repositories/collect.py discover --out /tmp/skill-benchmark-candidates
python3 -B benchmarks/skill-repositories/collect.py verify
python3 -B -m unittest discover -s benchmarks/skill-repositories -v
```
