# SkillTrace product values

Product decision context, 2026-12-29. This is the source of truth for value
alignment, not a feature inventory, experiment result, release promise or
final public-facing copy. See [简体中文](zh-CN/product-values.md).

## 1. Purpose and ownership of value

SkillTrace helps people maintain control over the critical production steps
that contribute to the value of what they are trying to express or deliver.
It should help preserve and adapt Agent behavior they have already found
satisfactory, when their production conditions change. The user's own expression, enjoyment
of making work, and the value perceived by its actual audience matter more than
model changes or the number of technical operations completed.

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

## 2. Current product scope

The current scope centers on users' control of the critical production steps
they choose. For the initial audience of professional creators already fluent
in AI-assisted production, model turnover can outpace the time needed to
refine personally meaningful work. Creators face a real tradeoff: risk the
experience accumulated around scarce material, or miss the chance to explore
new material and forms of expression with a better model. Either choice can
consume valuable creative opportunities. The goal is continuity without
foreclosing improvement: help creators take what works forward and explore
possibilities they could not previously reach, on their own terms. This is
the working product scope, not a claim that the full capability has shipped.
The overall public wording is still under review.

A Skill, model, installation, or workflow is a means to support the user's
purpose, not the value itself. Do not make autonomous Skill rewriting,
recursive self-improvement or a universally better Agent the product goal.
The user decides whether a changed method is worth adopting; unchanged
behavior is a valid outcome. Do not expand the scope unless a real user
need and appropriate evidence justify it.

## 3. Evidence chain and first product priority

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

For initial planning, prioritize three connected capabilities: capture
that accepted baseline; compare the old model with old Skill against the new
model with the same Skill on matched tasks; propose a minimal revision and
revalidate it against the same criteria before explicit approval. Use a no-Skill
control when isolating the Skill's contribution is relevant. Compare quality,
stability, instruction following, preference preservation and the cost of
recovering satisfactory behavior, without hiding tradeoffs. Record unknown
effective model/effort, missing observations and sample limits. A candidate may
be proposed without audience acceptance, but do not claim the value loop closed.

## 4. Potential creator-facing feature: Rollout Comparison Canvas

**Status: candidate for exploration, not shipped or approved for implementation.**
See [candidate tracking and horizontal product review (#135)](https://github.com/ERerGB/SkillTrace/issues/135).
The proposed cold-start expression is **just rollout**. Keep the first
experience simple: let creators see actual work produced under different
conditions and decide what matters, without requiring them to understand the
supporting technical system. A rollout here is an actual bounded run of the
creator's chosen production step, with visible output and enough context to
understand the method; a plan, score, or synthetic log alone is not a rollout
of the work. This expression is not authorization to run a model, consume
material or publish a result.

The candidate canvas puts the work, not the internals, at the center:

- Preserve an existing accepted result and its associated material and
  production method as a visible reference, rather than replacing it.
- Offer a matched comparison using the same material and relevant method on
  a new model when possible, and an optional candidate method. Show actual
  output side by side, including what changed and meaningful limits.
- Allow a separate exploratory branch with new material or changed creative
  choices. Make changed inputs and resource use visible; this is exploration,
  not an isolated claim that a model alone caused an improvement.
- Let creators directly compare the outputs, select or reject individual
  results, retain the useful parts, or decide to investigate another path.
  Never require repeated generation, choose a winner on their behalf, or
  overwrite their accepted work or original material.

Start with one creator-selected critical step in a representative workflow and
the smallest usable canvas that makes the difference intelligible. Evaluate
whether it helps that creator make a better-informed choice, preserves scarce
material and reduces avoidable rework, and whether the work they choose is
actually valued by its intended recipients. Human evaluation of the resulting
work remains distinct from acceptance of the workflow. Unknown provenance,
unavailable artifacts and resource cost stay visible. Do not claim semantic
improvement from a split-screen display alone, or interpret the candidate as
authorization to build a general creative suite.

## 5. Distinguish value, capability and proof

Collection, dependency scheduling, incremental reuse, packaging, identity,
routing and host compatibility are supporting product capabilities, not new
value axes. They are useful insofar as they enable the user's chosen work. Use existing
upstream sources and native distribution where appropriate; respect ownership
and do not build infrastructure merely to complete a demo. Research hypotheses and benchmarks are evidence for decisions, not Features;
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

## 6. Apply before planning, research and execution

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
