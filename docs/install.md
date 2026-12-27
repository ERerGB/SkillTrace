# Install SkillTrace

This guide installs stable **0.16.0**. Check the installed version with `skills-audit --version`. See [what changed](releases/0.16.0.md).

The v0.16.0 wheel exposes `skilltrace` and `skills-audit` with the same
operations; existing scripts and integrations keep
working unchanged. This alias is not formally deprecated; no removal version is
scheduled. The package/import names and registered Skill/Plugin IDs stay unchanged.
Do not advertise the new entry point for a wheel that predates it.

Python 3.9 or newer is required. Python 3.9/3.10 installs the declared `tomli`
compatibility dependency for TOML parsing; Python 3.11+ uses the standard library.

## Native Windows compatibility boundary

The already published 0.15.0 wheel can be installed on Windows but its CLI
fails at startup due to the POSIX-only `fcntl` import. Version 0.16.0
fixes that startup failure and introduces a limited native Windows **inspection
mode**: help/version, `audit` without `--with-drift`, `metadata`,
`audit-discovery`, `feature-flags status`, and `skill-trace status/check`.
These inspect local files/settings; they do not establish native hook dispatch,
trust, snapshot integrity or managed-installation health. The separate optional
[Feedback](feedback.md) preview and explicitly consented submission are also
supported in 0.16.0.

Other commands return `platform_unsupported` (exit 3) before changing state.
Management, integration, retention, resource scope, remote workspace
coordination, capture writes, and legacy Skill mutation require the Linux/macOS
backend. Windows filesystem guarantees need their own verified implementation;
a portable lock alone would not provide POSIX no-follow traversal or durability.
For managed upgrades use an existing Linux/macOS environment, or WSL using its
Linux filesystem (not a Windows-mounted project/store). Keep the previous
installation and state intact, re-enroll or use the reviewed migration/upgrade
procedure in that environment, and verify the exact target before activation.
Do not copy a managed POSIX database/snapshot directly onto a Windows drive.

Every candidate's native Windows gate installs the exact wheel in an isolated
virtual environment, exercises these inspection commands and verifies rejection
of unsupported commands without creating a managed store. This does not claim
full Windows support or change the published 0.15.0 artifact.

## Isolated install from GitHub

Install the published wheel with `pipx` for an isolated global CLI:

```bash
pipx install https://github.com/ERerGB/SkillTrace/releases/download/v0.16.0/skills_auditor-0.16.0-py3-none-any.whl
skills-audit --version
```

## Virtual environment

```bash
git clone --branch v0.16.0 --depth 1 https://github.com/ERerGB/SkillTrace.git skills-auditor
cd skills-auditor
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
skills-audit --version
```

Use `python -m pip install -e .` only when developing SkillTrace itself.

## Register the agent skill

Installing the CLI alone is enough for direct terminal use. The chat workflow also requires the
repository's root [`SKILL.md`](../SKILL.md) to be visible in the host's skill directory.

Keep the repository checkout intact and link the whole directory as one skill. For example, to
register it globally in Codex:

```bash
mkdir -p ~/.agents/skills
ln -s /absolute/path/to/skills-auditor ~/.agents/skills/skills-auditor
```

Choose the root that matches the host and desired scope:

| Host | Project scope | Global scope |
| --- | --- | --- |
| Cursor | `.cursor/skills` | `~/.cursor/skills` |
| Claude Code | `.claude/skills` | `~/.claude/skills` |
| Codex | `.agents/skills` | `~/.agents/skills` |

The destination `skills-auditor` entry must not already exist. Inspect an existing entry before
replacing or relinking it. Once registered, start a new chat session if the host only discovers
skills at session startup, then invoke `/skills-auditor` or ask for the equivalent workflow in
natural language.

## No-install entry

From a repository checkout:

```bash
python3 scripts/skills_audit.py --help
```

The module entry is equivalent:

```bash
python3 -m skills_auditor --help
```

## Optional Skill Trace plugin

Use SkillTrace CLI `0.8.0` or later with Skill Trace `0.2.0` or later for these controls.
The auditor works without runtime capture. The separate `skill-trace` plugin adds local hook
events for later inspection. Capture is **off by default**, including when upgrading from 0.1.x;
choose whether to enable it. These steps apply only to this plugin's hooks.

### Install the plugin and its Python core

Keep the checkout used above. Register its local marketplace and install the plugin:

```bash
codex plugin marketplace add /absolute/path/to/skills-auditor
codex plugin add skill-trace@skills-auditor-local
```

The hook runs `python3` from the Codex host environment. With this local marketplace, the wrapper
finds `skills_auditor` in the registered checkout; keep that checkout in place. Alternatively,
install the package into that interpreter with `python3 -m pip install /absolute/path/to/skills-auditor`
in a virtual environment used to launch Codex. A `pipx` CLI installation alone does not make the
package importable by an unrelated `python3`. `SKILLS_AUDITOR_REPO` can explicitly name the checkout
if needed; Codex must inherit it. Hook commands resolve scripts from `PLUGIN_ROOT`, so they work
in other projects and paths containing spaces.

### Review and trust this plugin's hooks

Open the interactive **Codex CLI** with the same OS user and `CODEX_HOME` used by the desktop app:

```bash
codex
```

Inside that CLI, enter `/hooks` (it is an interactive slash command, not `codex hooks`). Select
the source **`skill-trace@skills-auditor-local`**, inspect its installed `hooks/hooks.json` and
script, and review/trust its `SessionStart`, `PreToolUse`, `PostToolUse`, and `Stop` handlers.
Enable any of those handlers that you previously disabled.

Installing/enabling a plugin and trusting its hooks are separate steps. Codex persists trust
for the current hook definition hash in its user configuration. New or changed definitions
require review again and are skipped until trusted. Project trust alone does not grant plugin
hook trust. Do not copy trusted hashes between machines or set Codex's global hook switch as
part of this plugin's setup. See the official [hook trust instructions](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)
and [plugin hook behavior](https://learn.chatgpt.com/docs/hooks#plugin-bundled-hooks).

### Claude Code project inventory

The new Claude-specific Skill Trace plugin (0.5.4) is separate from Codex's
capture plugin. It requires the 0.16.0 Python package installed into the
`python3` interpreter inherited by Claude Code; an old published wheel or an
unrelated pipx interpreter cannot run the new module. Inspect the existing
marketplace/plugin identity before replacing an older installation. Only after
the operator reviews and authorizes the new plugin and its hook, register the
0.16.0 checkout in Claude Code:

```bash
claude plugin marketplace add /absolute/path/to/skills-auditor
claude plugin install skill-trace@skills-auditor-local
```

Review the installed `UserPromptSubmit` handler and start a fresh session in the
actual project directory, including when it is a Git subproject. A standalone
“看看这个项目里有没有同名技能” routes to a bound read-only command; the explicit
`/skill-trace:skill-trace` manual provides the same scoped operation:

```bash
python3 -I -B -m skills_auditor.claude_project_prompt --audit-project .
```

Use only the current project's `.claude/skills` installation entries. A link
escaping the project is incomplete rather than a grant to search other
directories. No capture preference, trust, Skill files or global state is
changed. `SKILLTRACE_PLUGIN=0` disables the automatic prompt hook;
explicit read-only inventory remains available. Hook matching is deliberately
bounded, so other phrasings may need the explicit manual. See the
[Claude Code hook reference](https://code.claude.com/docs/en/hooks). Installed
wheel tests verify the hook command and parent/child scope in a synthetic
fixture. The preceding development artifact passed bounded native dispatch and actual inference; use the version-specific release review for exact 0.16.0 native evidence. Do not infer broad Claude host support or arbitrary model behavior from it.

### Choose capture and verify it in a task

```bash
skills-audit skill-trace enable
```

This saves only the plugin's preference to `$CODEX_HOME/skill-trace.json` (normally
`~/.codex/skill-trace.json`). It does not grant Codex hook trust. Start a fresh desktop task after
installation or a hook update. Ask the agent to read a local `SKILL.md` in a separate tool call,
then run this **inside that task**:

```bash
skills-audit skill-trace check
skills-audit audit-sensor-logs
```

`healthy` requires this plugin's recent `PreToolUse` and `PostToolUse` writes from the same task
and working directory. A first call may report `unverified` until its post-tool hook finishes;
check again in the next tool call. A successful manual invocation of the script is only a smoke
test and does not verify Codex dispatch or trust. From a terminal outside the task, pass
`--session-id <task-id>` and run from its working directory.

### Turn only Skill Trace capture off or back on

```bash
skills-audit skill-trace disable
skills-audit skill-trace status
skills-audit skill-trace enable
```

Disabling skips payload reading and sensor writes on subsequent hook invocations; a write already
in flight can finish. Existing logs remain readable. The tiny hook process can still launch; to
stop those launches too, disable only this plugin's handlers in CLI `/hooks` or disable the
Skill Trace plugin in Codex. Re-enable the same handlers/plugin when restoring capture.

For a temporary process-level override, set `SKILLS_AUDITOR_SKILL_TRACE=0` or `1` **before launching
Codex**. A shell export inside an agent tool does not change the desktop hook runner's environment.
The override takes precedence over the saved preference; `status` reports its source. Prefer the
persistent commands for desktop use. `SKILLS_AUDITOR_SKILL_TRACE_CONFIG` overrides the plugin's
settings-file location when both the CLI and hook runner inherit it.

`SKILLS_AUDITOR_LOG_DIR` overrides the log root; relative paths resolve against the task working
directory. Configure it in the host environment so the writer and checker use the same root.

### Upgrade existing installations

Review the [component and host support matrix](compatibility/support-matrix.md). A newer Skill Trace plugin requires a compatible CLI core; 0.12–0.14.3 cores do not capture with the newer hook. Upgrade the core first and then review changed hook trust. Do not treat a zero hook exit as capture evidence. Verify the hook-side interpreter and resolved core source; a stale marketplace checkout can override the upgraded terminal CLI.

Update the checkout and reinstall/upgrade the Python CLI, then refresh the local marketplace
and install the updated plugin through Codex. Verify its installed version is `0.2.0` or later;
editing the source checkout does not replace an already cached plugin. Review the updated
definitions in `/hooks` again: this version changes commands to use `PLUGIN_ROOT`.
Preserve the existing capture preference. If capture is wanted, explicitly enable
it, restart the task, and repeat the live check above. Otherwise verify `disabled`
and continue ordinary auditing without granting hook trust or enabling capture.

See [design, evidence limits, and health states](skill-trace.md) for troubleshooting details.

## Upgrade

Before changing installations, follow the [safe upgrade and recovery guide](compatibility/upgrade-recovery.md). A restored copy of an old workspace is not automatically the registered original, and an older wheel must not be installed over newer active state without reviewed compatibility. Preserve the exact prior wheel, reviewed release and current state; do not restore copied grants.

```bash
pipx install --force https://github.com/ERerGB/SkillTrace/releases/download/v0.16.0/skills_auditor-0.16.0-py3-none-any.whl
```

For a Git URL install, reinstall from the desired tag or commit when the environment does not
resolve upgrades automatically.

## Verify package contents

The release version has one source of truth in `skills_auditor/_version.py`. Distribution builds
include the project [`LICENSE`](../LICENSE), documentation, configuration examples, and versioned JSON
Schemas. Maintainers can run the complete [release gate](releasing.md).

### Review a coordinated upgrade

Installing a new CLI wheel alone does not replace the standalone Skill
checkout, independently registered Plugin, old executable wrappers, or a
remote registry's pinned Python runtime. Obtain the matching reviewed release
source tree and inspect the actual paths:

```bash
skilltrace upgrade inspect --release-root /path/to/reviewed-release \
  --entrypoint ~/.local/bin/skills-audit \
  --skill-entry /path/to/standalone/skills-auditor \
  --plugin-root /path/to/installed/skill-trace \
  --workspace-runtime remote-environment
```

Only explicitly requested registered worker probes contact a remote. The
inventory is read-only; it never executes arbitrary wrappers, changes hook
trust, updates marketplace registrations, or overwrites user Skills.
An unrecognized entrypoint is **unverified**, not compatible. Same package
version labels with different package bytes are mismatches. Plugin and
standalone checks compare identified files to the reviewed release. Omitted
native surfaces have not been inspected; native Agent reads and hook
execution remain unverified.

If a registered workspace already owns the Skill, do not create another
global copy. Use a focused version-only workspace upgrade, selecting each
intended alias (including exposed standalone subskills):

```bash
skilltrace workspace plan PROJECT --focus-skill ALIAS --plan-out reviewed.json
skilltrace workspace apply reviewed.json --approve-plan-id REVIEWED_PLAN_ID
skilltrace workspace verify PROJECT
```

The plan uses the reviewed current version and authorization for every other
registered installation, even when its declaration points at different bytes.
It reports these separately as `preserve` actions and exposes declaration
divergence; it does not silently rewrite the declaration. Unknown aliases,
inactive or missing selected installations, mismatched native layout,
duplicate global/project pointers and partial nested pack activation block the
focused plan. It does not install, migrate, remove or activate additional
Skills. Explicitly select all active platforms for the selected aliases.
Changes outside the reviewed scope invalidate the plan. A prior completed
focused plan may be rolled back using a fresh exact inverse plan; that inverse
does not revert unrelated versions. Ordinary unscoped workspace deployment
still reconciles all selected declarations; review its effects separately.
