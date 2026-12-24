# SkillTrace Roadmap

This is a maintained decision map, not a release promise or a list of work that
must all be built. The product's three value directions come from the existing
ecosystem/value research; their corresponding hypotheses, user-facing Features,
and engineering capabilities are separate nodes. The current product priority
candidates are **Plug-in onboarding/entry consolidation** and **Collection**.
Native hosting remains deferred; the project does not assume it should replace
the upstream publishing ecosystem.

## View or filter the map

The [registry](docs/roadmap/registry.json) is the single source for the canvas;
the [schema](docs/roadmap/schema.json) is its machine-readable contract. The
[renderer](scripts/roadmap.py) checks graph semantics and generates a standalone
HTML file with no external dependencies or network requests while rendering.
Open the generated file in a browser to pan, zoom, search by Issue, click a node
for its evidence and dependencies, or filter by audience, kind, lifecycle and
priority. Links to public supporting sources open only when clicked.

```sh
python scripts/roadmap.py check
python scripts/roadmap.py render --output /tmp/skilltrace-roadmap.html
python scripts/roadmap.py list --audience product --lifecycle planned
python scripts/roadmap.py list --kind delivery_infrastructure --format json
python scripts/roadmap.py list --priority current_candidate
python scripts/roadmap.py list --issue 79
```

The default view draws only selected structural relationships; reveal all
associations or select a node to inspect its immediate relationships instead of
rendering every link as a hard dependency.

## What a node represents

- **Value** (large ring, product audience): Discovery and matching, Hosting and
  distribution, Iteration and evolution. Each is a user outcome or direction,
  not an implementation milestone. Discovery means external scenario and Skill
  template/content discovery; it is not the Collection implementation.
- **Feature** (square, product audience): a concrete capability users directly
  use, control or verify. Distinguish existing functionality from a proposed
  extension (for example explicit profiles vs automatic model-aware selection).
- **Product infrastructure** (circle, product audience): capabilities shipped
  with or used by the product at runtime, such as identity, Collection, replica
  routing, feature flags and host compatibility. It may support multiple values
  or no immediate value. It is not the team's CI.
- **Research** (diamond, internal audience): discovery, hypotheses, evidence and
  evaluation that inform a decision. Scenario discovery (#78), three-way
  comparison (#74), and automatic selection (#69) remain research, not a shipped
  Feature or a commitment to implement a search service.
- **Delivery infrastructure** (hexagon, internal audience): engineering systems
  that test and deliver the product, including Cloudflare E2E, test groups,
  migration, logs, documentation and release gates. A delivery gate can block
  release, but it is not a runtime dependency in a user's installation.
- **Product risk / strategic reference**: a legacy behavior we must account for
  or a historical decision that is relevant for context but does not constitute
  a Feature development commitment.

`audience` describes who uses the capability (product/user installation vs
our internal research and engineering workflows), not repository visibility.
Internal product research may be linked to an external value without turning
into a product Feature. Only implementation nodes receive a Feature lifecycle.

## Independent dimensions

Every node has a stable ID (not its display name), a kind, audience, evidence,
priority/disposition and a primary association with zero or more Issues. A
node can relate to other values, Features or infrastructure without being
duplicated under every axis.

**Lifecycle**, only for implementation nodes:

- `planned`: a proposed capability; feasibility research or a fixture
  preflight does not constitute implementation.
- `implementing`: work on the specifically named capability is underway,
  including PRs and merged-but-unreleased source. A merged PR is not evidence
  of a published user-facing release.
- `released`: the stated capability is present in an exact published release;
  link the release and evidence. Explicitly bound scope to what was actually
  delivered. `release_scope: scoped_baseline` can coexist with an open issue
  about extensions. `historical_only` denotes a previously released feature
  whose current exposure is deferred; do not imply current availability.
- `withdrawn`: explicitly withdrawn/retired rather than just paused or
  default-off. Record the decision URL and reason; preserve history, do not
  delete the node or its issue associations.

Research uses its own `research_state` (researching, validating, watching,
historical), not one of the four Feature lifecycles. Values themselves have no
delivery state. A risk record may be watched without being a planned Feature.

**Priority/disposition** is independent: current candidate, next candidate,
watch, deferred, historical, baseline, ongoing, or not applicable. The
current candidate is a planning decision, not an invented target version/date.
Feature flags govern exposure, not consent, availability evidence, or
lifecycle. A paused Catalog is not automatically a withdrawn Feature.

**Relationships** are typed directionally. A `dependency` edge goes from a
prerequisite to its dependent (the arrow shows what it unlocks). Only hard
implementation dependencies form a DAG; cycles among non-hard associations
are allowed. `supports` connects an enabling capability or research signal to
a value/outcome, `validates` connects internal delivery evidence to product
work, `affects` records potential impact, and `related` records a relevant
connection without a required ordering. Each edge has a rationale and an
evidence basis (proposed, documented, verified); documented/verified edges
require source evidence. Do not infer a dependency from co-occurrence,
an Issue link, or the position of a node in the canvas.

## Issue intake and maintenance

1. When opening, triaging, closing or materially changing an Issue, reconcile
   its primary roadmap node. An Issue has exactly one primary node; multiple
   edges may express its other relationships. Avoid cloning Issues or counting
   them as Features. A new value hypothesis without a committed implementation
   is a research node.
2. Record evidence, audience, type, lifecycle (or research state), decision
   reason and priority. If no implementation is desired, retain its
   deferred/observational/historical record. A closed Issue does not automatically
   mean a Feature shipped. An open Issue may track unfinished extensions to a
   released baseline. Preserve completed/withdrawn records in the registry,
   updating `issues[].state` instead of removing history.
3. Use the next source snapshot to reconcile all open Issues, not title
   similarity alone. The current snapshot includes the 24 open Issues as of
   2026-12-24; it does not claim an exhaustive backfill of closed history.
   The registry carries the last reviewed stable tag, main commit and review
   date. Check the actual release asset/tag, PR and acceptance evidence before
   changing lifecycle. Link public repository evidence; do not put private
   Notion URLs, meeting data, credentials or personal notes into this repo.
4. Run the deterministic graph check and generate a fresh overview as part of
   roadmap changes. For coverage against a live source, fetch **all** open
   Issues (paginate until complete), save JSON in a temporary location and
   run the optional check. For a small repository:

   ```sh
   gh issue list -R ERerGB/SkillTrace --state open --limit 1000 --json number,title,state,url > /tmp/skilltrace-open-issues.json
   python scripts/roadmap.py check --issues-snapshot /tmp/skilltrace-open-issues.json
   ```

   If the limit was reached, paginate rather than treating a truncated response
   as complete. The checker reports missing and stale-open Issue IDs; it does
   not contact GitHub, infer priorities, or automatically change records.
5. Node layout is optional display data. Preserve reviewed coordinates when
   convenient; the renderer places unpositioned new nodes automatically. Never
   encode semantics by position or color alone. The source is the registry;
   rendered HTML is disposable and regenerates on demand.

The roadmap is planning and evidence infrastructure. It is not a new
runtime feature, telemetry or an automatic release mechanism.
