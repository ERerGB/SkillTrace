# Weekly ecosystem radar

The [GitHub Actions workflow](https://github.com/ERerGB/SkillTrace/actions/workflows/ecosystem-radar.yml) publishes a job summary every Wednesday at 22:05 UTC (Thursday at 06:05 in Shanghai). Each successful run retains its Markdown report and JSON snapshot as the `ecosystem-radar` artifact for up to 90 days. Manual runs compare against the previous successful scheduled run or, before the first scheduled run, the initial successful observation.

Linux CLI download growth is the sum of changes in GitHub release asset counters across stable SkillCatalog releases. The collector tracks archive IDs and CPU architectures. An archive created during the interval contributes its full count. A missing archive, a counter decrease or an archive without a comparable baseline makes the affected total unknown. The first snapshot establishes the baseline. Downloads can include repeat requests from the same client.

The capability check compares paragraphs in the official documentation and stable release notes with the previous snapshot. A match opens a review question. Verify whether a shipped command restores one installed Skill while preserving other Skills, or resumes or compensates for a failed deployment across workspaces. Record the version and the operator guide or release note that demonstrates the behavior. Catalog-wide revision selection and recovery of unpublished edits have different scopes. See the [baseline comparison](skillcatalog-comparison.md).

A failed source check retains its previous successful observation. The report displays the actual interval for download growth, including gaps after missed observations.
