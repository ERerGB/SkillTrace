# Weekly ecosystem radar

The [GitHub Actions workflow](https://github.com/ERerGB/SkillTrace/actions/workflows/ecosystem-radar.yml) publishes a job summary every Wednesday at 22:05 UTC (Thursday at 06:05 in Shanghai). Each successful run retains its Markdown report and JSON snapshot as the `ecosystem-radar` artifact for up to 90 days. Manual runs compare against the previous successful scheduled run or, before the first scheduled run, the initial successful observation.

Linux CLI download growth is the sum of changes in GitHub release asset counters across stable SkillCatalog releases. The collector tracks archive IDs and CPU architectures. An archive created during the interval contributes its full count. A missing archive, a counter decrease or an archive without a comparable baseline makes the affected total unknown. The first snapshot establishes the baseline. Downloads can include repeat requests from the same client.

The capability check compares paragraphs in the official documentation and stable release notes with the previous snapshot. A match opens a review question. Verify whether a shipped command restores one installed Skill while preserving other Skills, or resumes or compensates for a failed deployment across workspaces. Record the version and the operator guide or release note that demonstrates the behavior. Catalog-wide revision selection and recovery of unpublished edits have different scopes. See the [baseline comparison](skillcatalog-comparison.md).

A failed source check retains its previous successful observation. The report displays the actual interval for download growth, including gaps after missed observations.

The weekly comparison also covers Skillshare, Skills Manager, Sentry dotagents and Skills Playground. For the three public repositories, the report shows net Star and Fork changes since the reference snapshot, default-branch commits and stable GitHub releases. The first activity counts cover the preceding seven days. The dotagents download comparison uses two adjacent seven-day npm reporting windows. For Skills Playground, the collector checks the text and command examples in the public CLI reference. Changes prompt a review of the documentation. Hosted usage and team counts remain unknown.

The [December discovery list](competitor-discovery.md) records 20 additional candidates and the documented workflow that qualifies each one. The four projects above have recurring observations.

## Provider watch

The same weekly job loads [the source manifest](../../config/ecosystem-provider-watch.json).
It checks Notion's setup changelog, Agent Skills API and native download guide; Claude's
organization library, Claude Code account sync and exact-version API download (separate
authority and version semantics); ClawHub's
official repository and stable releases; SkillHub's registry docs; and Cloudsmith's AI
Skills format. The skr documentation is an OCI-format reference and Grimoire is a bridge
comparator, not another hosted service. SkillCatalog remains in its existing release and
capability collectors.

Sources have separate baselines. A change in the normalized official text signals a review
of scope, publication/version, native delivery/dependencies, or recipient review/recovery.
It does not prove a feature shipped, an installed copy changed, or anyone adopted it.
A failed source check retains its previous successful baseline. The job reads public
documentation and release metadata only; it does not connect a provider account, download
private Skills, install packages, or change the schedule.
