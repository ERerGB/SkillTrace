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

## Native standalone production selection: switch and recovery

A second bounded case uses Scenario's public `scenario-playable-ads` at
[`e179d186`](https://github.com/scenario-labs/skills/tree/e179d186aefa3ea463ab2a36f6dea373b73c01d3/skills/scenario-playable-ads)
and [`5506d88`](https://github.com/scenario-labs/skills/tree/5506d8812f52de8b4f4e40b81800d1aa1512cfe8/skills/scenario-playable-ads).
Both have 67 regular files and the same `SKILL.md` bytes, but eight supporting
files differ. Use the upstream-supported standalone native installer, not
the plugin tree as a standalone SkillTrace source.

The recorded candidate run checked the entire file set, switched from the
new profile back to the original and then new/original again, confirmed
native Codex discovery for all three selections, and restored the original
portable release on a fresh enrollment after removing both live source
copies. The sibling workspace stayed unchanged. Each switch/restore uses
a new exact plan approval. The model/effort labels are test selections, not
a recommendation or proof of the provider's actual model revision. This
test launches native discovery but does not invoke a model, run upstream
scripts, or establish creator/end-user acceptance or time savings.

To repeat, prepare a full or cached upstream Git checkout containing both
commits and install the two explicit standalone packages into separate
disposable projects. The recorded run used Vercel Skills CLI 1.7.4 with
telemetry disabled, on the locally extracted exact pinned packages:

```sh
git archive e179d186aefa3ea463ab2a36f6dea373b73c01d3 skills/scenario-playable-ads |
  tar -xf - -C /tmp/scenario-old-packet --strip-components=1
git archive 5506d8812f52de8b4f4e40b81800d1aa1512cfe8 skills/scenario-playable-ads |
  tar -xf - -C /tmp/scenario-new-packet --strip-components=1
# In each separate disposable project, using isolated HOME:
DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 npx skills@1.7.4 add /tmp/scenario-old-packet \
  --skill scenario-playable-ads --agent codex --copy --yes
# Repeat in the other project with /tmp/scenario-new-packet.
```

Create the packet destinations first. Do not use a real user's project for
this fixture. With the exact candidate wheel installed in a disposable
virtual environment and Codex CLI on PATH, run from the SkillTrace root:

```sh
python3 -B experiments/scenario-release-pilot/production_switch.py \
  --git /path/to/pinned-scenario-checkout \
  --old-skill /tmp/old-project/.agents/skills/scenario-playable-ads \
  --new-skill /tmp/new-project/.agents/skills/scenario-playable-ads \
  --wheel /path/to/candidate.whl --cli /path/to/venv/bin/skilltrace \
  --out /tmp/production-switch-proof.json
```

The runner verifies the candidate wheel, exact Git file contents and native
installation before using the source. A missing native catalog selection or
incorrect restored byte fails the gate rather than substituting a filesystem
lookup. No model calls are made. A mixed focused update that preserves an
independent local version needs a separately reviewed complete source
declaration before portable export; see the
[recovery guide](../../docs/compatibility/upgrade-recovery.md).

## Collection Preview: Scenario native package handoff (#79)

The installed CLI's separate native handoff is validated against the fixed
Scenario v0.67.0 commit `e179d186aefa3ea463ab2a36f6dea373b73c01d3`.
The representative manga graph selects four Skills and 36 regular files.
The runner uses an already available pinned Git object and already installed
upstream-supported native `skills` CLI. It reconstructs the four selected
directories into an isolated **test fixture**, installs them in a temporary
project using native copy mode, compares files using the candidate
`collection native-handoff`, tests rejection of standalone marketplace
conversion, and deliberately changes one copied Skill to verify mismatch
refusal. It does not install a plugin, publish a mirror, invoke models,
or modify a real user workspace.

```sh
python experiments/scenario-release-pilot/collection_native_preview.py \
  --source /path/to/pinned-scenario-git \
  --cli /path/to/installed-candidate/bin/skilltrace \
  --installer /path/to/skills
```

This is evidence of exact native copied contents, not actual Agent Skill
selection/reading or generation quality. The deterministic installed E2E
release gate also verifies the separate managed standalone approval/rollback
path and native copy mismatch on a small inert fixture.
