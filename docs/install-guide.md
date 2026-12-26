# Optional installation guide and journey measurement

The optional web guide helps you install Skills Auditor and report progress through
three different audit tasks. The guide, its collection service, storage contract,
statistics API and tests are maintained in this repository. OSS Traffic Ops is a
read-only consumer of the statistics API; it does not own the guide or its data
definitions.

You can always use the [direct installation instructions](install.md),
[examples](examples.md), and [GitHub repository](https://github.com/ERerGB/skills-auditor)
without visiting the guide. The Python package does not automatically report an
installation, command, audit result, or local file to the guide service. Optional
[Skill Trace](skill-trace.md) is a separate local observation mechanism.

## What the probes mean

| Probe | Evidence | Meaning |
| --- | --- | --- |
| Guide request | HTTP request and response prepared | The service handled a request; it does not establish reading or understanding |
| Next step | Request to the guide's next-hop endpoint | The service prepared a redirect; it does not establish arrival at GitHub or installation |
| Installation | Voluntary self-report | The user reports that the CLI is installed and its version check works |
| Demonstration audit | Voluntary self-report | The user reports running the demonstration and understanding its expected output |
| Actual audit | Voluntary self-report | The user reports auditing their own skill directory and understanding the findings or lack of findings |
| Repair loop | Voluntary self-report | The user reports reviewing, approving and applying a change, then verifying it |

All user reports are **self-reported and not independently verified**. Finding
metadata errors or duplicates can be a useful completed audit. A command's
nonzero exit status for findings is not, by itself, evidence that the audit failed
to run. A repair that is unnecessary, a skipped demonstration, an execution
failure and a missing report are distinct outcomes. Missing feedback is unknown.

The probes do not impose a required sequence. Someone can go directly to their
own skill directory, or stop after learning that no repair is needed. The repair
instructions retain review and explicit approval; the web guide cannot authorize
changes to local skills. Follow source ownership rules when choosing any repair.

## Voluntary workflow association

Reading the guide does not opt you into a workflow identifier. After explicit
consent, the service creates a random credential for this project's workflow with
an absolute 24-hour expiry. It does not renew that deadline on refresh, associate
earlier requests retrospectively, or join the workflow to a GitHub account.

The browser sends the credential only to the guide's own origin. Tools can use
the equivalent documented request header. It never belongs in a URL, query
string, external link, issue, or uploaded log. Reporting requires a deliberate
form submission or API request. Installation and audit commands never report on
your behalf.

Each HTTP request is a separate observation, including refreshes and retries.
Storage retries reuse the event identifier. Report retries reuse the report
identifier; a conflicting retry is rejected. A new attempt at a stage uses a new
report identifier. Statistics distinguish the number of reports from the number
of consenting workflows that have reported completing a stage.

## Data boundaries and interpretation

The service keeps known route and content identifiers, request method and status,
coarse client hints, stage, result, package version, timestamps and the minimal
identifiers needed for idempotency and consented association. It does not store
raw IP addresses, complete user-agent strings, arbitrary query strings, local
skill paths, audit contents, or GitHub identities.

Client headers can be forged. Browser-like, automation and prefetch hints do not
prove a human visitor or an AI's attention. Test traffic is labeled separately
from ordinary traffic. Guide requests are not visitor counts. Without voluntary
workflow association, a next-hop/request ratio is a request-volume ratio, not a
user conversion rate.

Raw events and reports are retained for 30 full UTC days plus the current partial
day; daily aggregates for 13 months.
Expired workflow credentials are removed within the next 24 hours. Aggregates
can outlive the records used to build them. Credential expiry alone is not a
claim that database cleanup has run; cleanup health is part of service health.

## Health, verification and evidence

An empty healthy observation window and an unavailable data source are different
results. The service reports its collection checks, aggregation watermark and
freshness. An hourly check that has not succeeded for two consecutive cycles
makes the observation stale. The timestamp of the last ordinary visitor event
alone cannot establish freshness: a quiet guide can still be healthy.

When event storage fails, the guide remains readable and capture failure is
reported separately. A completion report is acknowledged only after storage is
confirmed; retry an uncertain response with the same report identifier. Failure
diagnostics must not depend solely on the database that failed. No claim of
lossless capture is made for failures before the Worker receives a request.

Local runtime tests, isolated deployed tests, production reachability and real
user observations are separate evidence. Passing a test does not establish
production coverage. A coverage report must state the environment, deployment
and content revisions, observation window, watermarks, counts, known gaps and
whether each input is synthetic or naturally observed.

The [statistics API](install-guide-api.md) is the consumer contract.
[First-audit experiment preparation](first-audit-experiment.md) uses these
observations to decide whether a randomized comparison is feasible. The primary
candidate is an actual-audit completion report among eligible consenting
workflows; installation, demonstration and repair reports remain separate
supporting measures. The guide does not launch an experiment automatically.

See the [initial deployment coverage report](install-guide-coverage.md).
