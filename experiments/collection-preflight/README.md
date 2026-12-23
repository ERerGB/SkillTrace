# Collection relationship preflight (#79)

This is a research-only acceptance experiment, not a Collection implementation.
It uses the official [0.14.2 release](https://github.com/ERerGB/SkillTrace/releases/tag/v0.14.2)
wheel and two previously approved pinned source repositories. No upstream
instructions, scripts, plugins, or hosting mechanisms are executed.

The released source index correctly produces stable identity/artifact/version
observations, but that neither determines required downstream Skills nor
supplies route activation rules. The test manually reviews bounded relations
from [Scenario comic creator](https://github.com/scenario-labs/skills/blob/ba5474f9524b504f77834029e88bc6eac863325d/skills/scenario-comic-creator/SKILL.md)
and [Mangaka](https://github.com/scenario-labs/skills/blob/ba5474f9524b504f77834029e88bc6eac863325d/skills/scenario-mangaka/SKILL.md),
and the [Education AI literacy router](https://github.com/GarethManning/education-agent-skills/blob/17b648edd3aeab085f3cae80c5c0d769b71cf7c1/plugins/educator-toolkit/skills/ai-literacy-learning-design/SKILL.md#explicit-only-skills-do-not-auto-invoke).

| Control | What the experiment establishes |
| --- | --- |
| Scenario selection vs parent protocol | Mangaka uses comic creator; comic creator's reverse manga extension is a selection hint, not a required reverse wrapping edge. Both refer to text overlay; a bounded lettering-route projection processes that shared artifact once. Do not claim the rest of either Skill's dependencies are enumerated. |
| Education activated reference | Routine formative-assessment and explicitly requested tutoring activate different references. A removed tutoring reference fails full package integrity, but the routine selected route still has its required reference. The explicit tutoring path is blocked, not unrelated leaves. A partial route is not a valid complete artifact. |
| Same identity vs same exact artifact/version | Different packaging or versions remain separate; two discovery labels for the same resolved artifact/version reuse completion with both parent edges retained. |
| Failure isolation | Real released CLI admits two valid manifest-only copies despite a synthetic malformed root. The bounded queue oracle drains independent work around an actual cycle, unknown target, incomplete scan, late edge and injected wrap failure. The synthetic broken root is not evidence of an upstream formatter bug. |

48/48 assertions passed in [the receipt](receipt-2026-12-23.json).
This is a deterministic bounded reference oracle (not a parallel or durable
scheduler). It does not prove automatic edge classification, atomic claims,
performance, arbitrary Skill support, or actual Collection wrapping. The
[Python graphlib implementation contract](https://docs.python.org/3.13/library/graphlib.html#graphlib.TopologicalSorter.add)
also explains why an unknown predecessor cannot be added as a presumed ready
leaf.

Re-run with the tested wheel installed and the exact D01/D06 pinned object
repositories already present and verified:

```sh
python experiments/collection-preflight/preflight.py \
  --groups "$RELEASE_CHECKOUT/scripts/test_groups" \
  --repos "$PINNED_OBJECT_REPOS" --wheel "$WHEEL" --cli "$CLI" \
  --out receipt.json
```

Next: implement/compare the detection and dependency-ready mechanisms and
reuse these acceptance cases, including completion receipts, concurrency and
crash/restart. Use the already established Cloudflare regression environment
when testing actual product behavior. No new deployment or release is required
for this static preflight.
