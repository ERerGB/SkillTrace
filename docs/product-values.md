# SkillTrace product values

Product decision context, 2026-12-29. This is the source of truth for value
alignment, not a feature inventory, experiment result, release promise or
final public-facing copy. See [简体中文](zh-CN/product-values.md).

## 1. Purpose and ownership of value

SkillTrace helps people maintain control over the critical production steps
that contribute to the value of what they are trying to express or deliver.
It should help preserve and evolve the Agent behavior they have already found
satisfactory, especially when the underlying model changes.

Production resources (source material, time, attention, budget and opportunities
to revise) may be scarce. Their scarcity is a reason to focus, not a reason for
SkillTrace to decide what matters. The product user or creator defines their
expression goals, the elements that carry value, and the critical production
steps they want to control. The product may help them elicit or map those choices,
but must not invent a universal value scale, rank their content on their behalf,
or silently select the important steps for them.

The ultimate measure of content value is the actual recipient/end user's
evaluation of the delivered result, in the context and against the criteria
chosen by the creator. The creator retains authority over the production process
and whether a changed Agent behavior should be adopted. A recipient's approval
of the result and a creator's approval of a Skill revision are different events.
Where no real recipient evaluation or explicit creator acceptance exists, report
the evidence as missing, not as satisfaction.

## 2. Current public value scope and internal planning directions

The current public value scope is **user control over critical production
steps, including continuity of accepted behavior when the underlying model
changes**. This is a working scope, not an approved product slogan or a
promise that the full capability is already shipped. Final public wording is
still under review. Do not choose a short label merely to fit a roadmap
taxonomy or imply recursive self-improvement, autonomous Skill rewriting,
or a universally better Agent.

Separate the intended value from the historical planning labels:

- **FIND — Discovery and matching (发现与匹配).** An existing long-term
  exploration direction: help users discover externally available,
  scenario-oriented Skill templates and content for their chosen work.
  Its independent public value remains a hypothesis; internal Collection is
  not discovery, and an owned marketplace is not implied.
- **GET — Hosting and distribution (托管与分发).** An existing planning
  direction: help users obtain, verify and use the selected Skill/package and
  required resources through appropriate native distribution paths.
  Currently a supporting capability, not an equal public value commitment.
  Respect upstream ownership and do not build a second hosting service
  merely to complete a demonstration.
- **EVOLVE — Iteration and evolution (迭代与演进).** The historical roadmap
  label for work now focused on preserving user control and accepted
  behavior across change. Keep the label for historical traceability, not
  as public positioning. Adaptation, comparison, repair and revalidation
  are methods to serve that value, not autonomous improvement as a goal.

The labels remain useful for tracing earlier decisions and exploring future
opportunities. Do not replace them silently, promote them to equal public
value claims, or let them dictate the current product definition. Identity,
Collection, Package, Evolution, Delivery and Exit are business domains
([contract](business-domain-contract.md)), not six competing value directions.

## 3. Evidence chain and evolution priorities

Use the smallest meaningful real case to demonstrate the current value:

1. The creator states the intended expression, audience, valued elements and
   critical production steps; they choose which steps need assistance.
2. Map only those chosen steps to a bounded Skill and required resources.
3. Identify and verify the exact source, selected version, installed bytes and
   configuration using applicable native mechanisms.
4. Observe actual Agent execution on the selected task and the resulting work.
5. Obtain the real recipient/end user's evaluation of the delivered outcome and
   record what the creator explicitly accepts as satisfactory.
6. On a model/Skill change, compare against that accepted behavior, revalidate
   any proposed correction, and let the creator approve, reject or roll back.

A satisfactory-behavior baseline is a real task or task type, the relevant inputs,
observed execution, accepted output and criteria, plus the exact Skill/version and
model/configuration as far as observable, with consent and minimal necessary
evidence. It is not an exact-text mandate, a lack of complaints, a high benchmark
score, or an evaluator's substitute for the user's judgment.

For current behavior-preservation planning prioritize three connected capabilities: capture
that accepted baseline; compare the old model with old Skill against the new
model with the same Skill on matched tasks; propose a minimal revision and
revalidate it against the same criteria before explicit approval. Use a no-Skill
control when isolating the Skill's contribution is relevant. Compare quality,
stability, instruction following, preference preservation and the cost of
recovering satisfactory behavior, without hiding tradeoffs. Record unknown
effective model/effort, missing observations and sample limits. A candidate may
be proposed without audience acceptance, but do not claim the value loop closed.

## 4. Distinguish value, capability and proof

Collection, dependency scheduling, incremental reuse, packaging, identity,
routing and host compatibility are supporting product capabilities, not new
value axes. They are useful insofar as they enable the user's chosen work.
Research hypotheses and benchmarks are evidence for decisions, not Features;
CI/CD, release gates and feature flags are delivery/exposure governance, not
content value. Keep these distinctions visible in the Roadmap and Issue scope.

Exact source/installation/resource identity, actual observed native reads,
semantic quality under controlled runs, and real recipient/creator acceptance
are separate evidence levels. Do not infer one from another. A representative
upstream PR/demo may prove a narrow real workflow without exhaustive catalog
coverage or a universal model/effort recommendation. A broad compatibility
claim or default recommendation needs evidence appropriate to that broader
scope. Respect upstream licenses, contribution rules and distribution trust.

Never weaken deterministic safety, authorization, privacy, compatibility or
recovery guarantees to obtain a better semantic score. Research feedback should
be consented and bounded; do not silently collect private content or change
default configuration, capture preferences or approved installations.

## 5. Apply before planning, research and execution

For each new or materially changed plan, Feature, Issue, benchmark, integration
or release scope, establish the following in the existing working record, in
proportion to the change (no separate ceremony is needed for a routine fix):

- Whose goal is being served? Which critical step did that user actually choose,
  or what is still a hypothesis needing confirmation?
- How does the work support current public value, investigate a longer-term
  opportunity, or preserve a supporting capability or mandatory engineering
  guarantee?
- What observable change will help the user or recipient, and what evidence can
  establish it? Design evaluation from the user's context and criteria.
- What is the smallest reversible implementation or representative case? What
  could be deferred or removed without weakening the value or safety contract?
- What remains unknown, what is the stopping condition, and what requires the
  creator's explicit decision before adoption?

Review actual results against the intended value before expanding scope or
declaring completion. A successful infrastructure test closes only its own
contract; a passing benchmark is not proof of end-user satisfaction. When
required product evidence is unavailable, record the limitation, keep the
hypothesis distinct, and seek a real case rather than increasing engineering
scope by default.

For example, if a creator identifies character continuity as the critical
step in a visual story, help preserve the specific Agent workflow they approve
for that step and test the resulting work after a model upgrade. Do not decide
that continuity is more valuable than pacing or composition for other creators;
do not claim the audience liked the story merely because a package installed or
a rubric passed.
