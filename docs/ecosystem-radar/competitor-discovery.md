# Skill lifecycle tools discovered on December 10, 2026

These 20 additional upstream repositories were identified by searches for agent skill distribution, registries, package managers and synchronization tools. Each link leads to the project's own description of a concrete workflow. All 20 were public, unarchived and not marked as forks when checked. The comparisons describe documented behavior. Cross-workspace recovery after a partial deployment would require a separate test.

| Project | Documented overlap with Skill Trace |
| --- | --- |
| [Microsoft APM](https://github.com/microsoft/apm) | A project manifest declares dependencies. The lockfile records the source commit and written-file hashes so teammates and CI can reproduce an installation. |
| [skillfile](https://github.com/eljulians/skillfile) | Commit a shared Skillfile, lock upstream revisions and retain local edits during updates. Each recipient can select their own agent targets. |
| [Quiver](https://github.com/try-agora/qvr) | Reproduce a Git-sourced Skill installation from a lockfile and switch installed versions by repointing a symlink. |
| [Grimoire](https://github.com/grimoire-rs/grimoire) | Publish Skills via an OCI registry and install bundles into different agent environments using a digest-pinned lockfile. |
| [OpenPackage](https://github.com/enulus/OpenPackage) | Package and install Skills alongside agent configuration across codebases, tracking file sources and dependencies. |
| [eden-skills](https://github.com/AI-Eden/eden-skills) | Pin each Skill's commit and target path, apply on another machine, diagnose installation drift and repair recoverable cases. |
| [Kitter](https://github.com/what1f/kitter) | Select a different set of Skills for each project, link them to a shared library and inspect which projects use a Skill. |
| [skillfish](https://github.com/knoxgraeme/skillfish) | Install, update and sync Skills across Claude Code, Cursor, Copilot and other agent environments. |
| [iFLYTEK SkillHub](https://github.com/iflytek/skillhub) | Self-host an enterprise registry for versioned Skill packages, with access control, audit logs and CLI installation. |
| [Skillcrew](https://github.com/yoanbernabeu/skillcrew) | Deliver the team's registry across agents, back up local edits before restoring the team version and propose edits upstream via a pull request. |
| [SkillUse](https://github.com/skilluse/skilluse) | Use a public or private GitHub repository as the team registry to publish and install Skills across agents. |
| [SkillsGist](https://github.com/Qsnh/skillsgist) | Publish private team Skills in a self-hosted registry and install them in CI with a project-specific key. |
| [Tank](https://github.com/tankpkg/tank) | Install a specific Skill or reproduce the complete lockfile, with content integrity and install-time permission checks. |
| [skillpm](https://github.com/sbroenne/skillpm) | Distribute and version Skills through npm, using package manifests, semver and lockfiles. |
| [ClawHub](https://github.com/openclaw/clawhub) | Publish versioned Skills to the OpenClaw registry and pin a local installation so subsequent updates preserve it. |
| [Skills Hub](https://github.com/qufei1993/skills-hub) | Import Skills from Git or a local folder and select the receiving tools and the global or project scope. |
| [agents](https://github.com/amtiYo/agents) | Commit a canonical project Skill directory and recreate agent-specific links or copies from it. |
| [skills-link](https://github.com/shanliuling/skills-link) | Link multiple agents' Skill directories to one local source and install a selected Skill from a GitHub repository. |
| [claude-brain](https://github.com/toroleapinc/claude-brain) | Sync Skills alongside Claude configuration between machines via Git and back up local state before each import. |
| [skills-admin](https://github.com/fatwang2/skills-admin) | Install into a canonical local store, link selected agents, then audit or deduplicate installed copies. |

For the next head-to-head test, start with APM for installation provenance, skillfile for recipient-specific updates, and eden-skills for drift repair. Use two workspaces and one deliberately interrupted update to see which tools can verify the outcome at each destination.
