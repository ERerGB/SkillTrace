# Scenario manga workflow handoff

Can a second workspace restore a Skill release for the same model and reasoning effort, then find the right entry from a normal task? In the recorded run, two independent Codex CLI 0.170.0 processes on one Linux host both selected the manga skill for a four-panel comic brief. The recipient started after the author's process and workspace were removed. [SkillTrace #69](https://github.com/ERerGB/SkillTrace/issues/69) · [Report to Scenario #570](https://github.com/scenario-labs/skills/issues/570#issuecomment-7935206131)

## What traveled

The author exported a self-contained shallow Git repository at Scenario tag `skills-v0.64.0` and a JSON binding from `codex / gpt-6.2-astra / high` to the upstream URL, tag and commit. The recipient consumed those two artifacts locally. It restored the entire release, including the marketplace descriptor, manifest, sibling skills, scripts, and references. This uses an experimental host adapter outside the SkillTrace CLI. SkillTrace 0.14's standalone capture rejects plugin-owned trees. [Pinned Scenario release](https://github.com/scenario-labs/skills/tree/skills-v0.64.0)

| Evidence | Author and recipient |
| --- | --- |
| Snapshot | Commit `ba5474f9524b504f77834029e88bc6eac863325d`. All 2,481 tracked entries checked against Git before and after the task, including executable bits and symlink targets. |
| Discovery | The original 25 plugin groups survived. Codex listed all 200 restored skill entries as enabled. The adapter registers the individual entry directories as extra discovery roots before the task turn. |
| Model and effort | The adapter selected the approved release from each thread's settings. The persisted context of each completed turn confirmed the same model and `high` reasoning effort. |
| Actual reads | The prompt supplied no skill names, paths, or revision. Tool calls on the recipient's randomly located tree and their returned text identified `scenario-mangaka/SKILL.md`, `scenario-comic-creator/SKILL.md`, and `scenario-mangaka/references/four-koma.md`. |
| Task outcome | Both plans specified the right strip first, a minimum phone capital-letter height of 2% of strip width, a proof, and a cold read. |

The [recorded receipt](receipt.json) includes the task, profile, checked file reads and snapshot identity. The live probe grades a few textual indicators and exact file excerpts. For a run that misses an indicator, inspect the task output locally before interpreting the result. A different answer or shell read pattern can miss a check. This exercise covers one profile and two fresh processes. Mid-thread profile switching, native plugin subscriptions, and live image production via Scenario MCP remain separate tests.

## Reproduce

From the SkillTrace repository root, use Python 3 and Git on a Unix filesystem that preserves symlinks and executable bits. Clone the official tag once:

```sh
git clone --depth 1 --branch skills-v0.64.0 https://github.com/scenario-labs/skills.git /tmp/scenario-manga-source
```

The **Profile-bound replica handoff E2E** CI job fetches this public fixture and runs the offline controls on pushes and pull requests. It uses the same profile selection, export and restore functions as the live adapter. After deleting the author workspace, it checks that an unknown model, a different effort, or a missing effort creates no recipient copy. The approved profile must restore the recorded tree and group counts. Altering the four-panel guide must fail verification. You can run the same check locally:

```sh
python3 -B experiments/scenario-release-pilot/manga_e2e.py --offline --source /tmp/scenario-manga-source
```

For a live run, use an authenticated Codex CLI with access to `gpt-6.2-astra` at `high`. The tested CLI is 0.170.0; the adapter uses its experimental App Server protocol. Run with `--live` to make two model requests. The task is plan-only and requires no Scenario account. Point `--out` to a new file for each run to retain earlier results.

```sh
python3 -B experiments/scenario-release-pilot/manga_e2e.py --live \
  --source /tmp/scenario-manga-source --out /tmp/manga-receipt.json
```

The adapter reads only the probe thread's local turn log to check the observed profile and file reads. Its receipt contains the fixed task, checks, and Git identity. A nonzero exit or a receipt with only an author row means the full run has not passed.
