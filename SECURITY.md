# Security policy

SkillTrace's maintainers review vulnerabilities privately before coordinated
disclosure. See the [security and dependency guide](docs/security.md) and the
[Chinese guide](docs/zh-CN/security.md).

## Reporting

Use GitHub's [private vulnerability reporting page](https://github.com/ERerGB/SkillTrace/security/advisories/new)
**when enabled**. If unavailable, open a public Issue asking maintainers for a
private security contact without disclosing the vulnerability. Never put an
exploit, proof of concept, tokens, credentials, prompt contents, private paths,
or customer data in a public Issue or ordinary Feedback report.

In the private report include only the minimum safe reproduction, affected
version and environment (redacted), expected and observed behavior, impact,
and a way to communicate. Do not test another user's environment without
authorization. Repository maintainers own triage, fix planning and coordinated
disclosure; no vulnerability-response SLA is promised. Maintainers must separately confirm
queue ownership and an appropriate delivery path; an enabled setting alone
does not establish personal notification delivery. Do not publish sensitive
details before mutual review where possible.

Ordinary installation, upgrade, and compatibility feedback is not a security
advisory. The private reporting channel may be separately verified by release
CI; an unavailable channel blocks release security approval. The tool never
automatically submits security reports.

## Supported releases

Start with the latest published stable release and the release-specific
support matrix. Historical migration evidence is not a guarantee of ongoing
security patch support for every old version. Report affected versions so
maintainers can assess backport feasibility. A public dependency advisory
scan is limited to the exact observed CI versions and is not proof of absence
of vulnerabilities.
