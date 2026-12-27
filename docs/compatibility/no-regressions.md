# No-regressions and Feedback-to-fix policy

SkillTrace protects a previously working **supported external workflow** under
comparable conditions. Compare actual old and new package identities, host,
configuration, permissions, input and expected/observed result. A changed
internal method, an experimental model's different answer, or an unsafe
operation that was deliberately corrected is not automatically a regression.
This policy is inspired by the [Linux kernel regression process](https://docs.kernel.org/process/handling-regressions.html):
track the affected version range, prioritize defects that break users, and
link a fix to its reports. Do not copy public mailing-list handling for private
SkillTrace data.

## Intake and triage

1. The user/Agent may opt in to the [Feedback workflow](../feedback.md) and
   review the exact payload before submission. Or use a public, redacted
   [regression Issue](https://github.com/ERerGB/SkillTrace/issues/new?template=regression.yml).
   Security vulnerabilities use the [private security policy](../../SECURITY.md),
   not that public form or ordinary Feedback. A receipt only acknowledges
   delivery; it does not establish reproduction or resolution.
2. Maintainers review the minimal authorized report in the private inbox.
   For a selected local Feedback envelope, the maintainer-only helper can
   generate a private triage preview, without uploading, counting users,
   printing the optional note, or asserting that the report is confirmed:

   ```bash
   python scripts/regression_triage.py --report reviewed-feedback.json \
     --origin operator_reviewed_report --private-out private-triage.json
   ```

   Use a protected local directory outside the repository. If a matching
   accepted receipt exists, add `--receipt <file>`. A synthetic fixture
   uses `--origin synthetic_control`; it must never become a user count.
3. Record the last known working and failing version and, when available,
   exact CLI wheel/package and plugin source identity or commit. Capture
   the specific host/OS, affected capability, minimally redacted reproduction,
   expected versus actual outcome and modification/approval state. Missing
   facts remain unknown. Do not include secrets, home paths, prompts, user
   content or raw private report identifiers in a public issue. Publish
   sanitized details only with appropriate authorization.
4. Classify the case: suspected regression, confirmed supported regression,
   reviewed non-regression, or semantic/experimental evaluation. Triage
   potential data loss, authorization bypass, broken rollback, blocked
   upgrade/startup or unavailable required workflow ahead of new features.
   A potential critical report must be investigated, not assumed true.
   Retain the original private intake locator only in the authorized inbox.

## Fix, release decision and resolution

- Reproduce against the exact old and failing version with a minimal fixture.
  Fix the smallest causal change and test the failure first, then the repaired
  candidate and unchanged sibling workflows. Add both platform cases where
  supported and relevant. For historical migration regressions, record
  named checks beginning `regression <issue number> ` in each exact
  OS receipt. Other regression types require a corresponding actual
  candidate-bound fixture and an explicit extension of the gate.
- For user-facing failures, consider revert, safe hotfix, or backport of
  the smallest verified repair. Never advise destructive downgrade or grant
  replay; validate migration/recovery and weigh the security risk of an
  older binary. Do not restore an unsafe historical behavior to make a test pass.
- Maintain the [public-safe reviewed ledger](regression-ledger-v1.json).
  Only link public or explicitly approved sanitized Issues. Do not carry
  a private Feedback ID, payload, or synthetic report into it. An open
  suspected or confirmed regression blocks candidate admission; a
  verified regression needs exact prior/failing version identity and an
  actual candidate-bound recorded check. An empty ledger is not evidence
  that no user reported a regression.
- The existing release summary independently checks the exact Linux/macOS
  old-to-new receipts, including the 0.12 private target security correction
  and bounded 0.13 Catalog deferral. The latter remains incompatible if
  reactivated; preserve historical state and offline retained-release
  recovery, do not describe the opt-in service as fixed.
- Before tagging, a maintainer must additionally compare authorized private
  Feedback/advisory intake and public Issues to the reviewed ledger, record
  the decision in the release review, and confirm there is an owner for
  private triage. A repository setting being enabled is not proof that the
  maintainer receives notifications. Do not rely on a silent inbox.
- Link each verified fix and test receipt to its issue and the bilingual
  release note; only report resolved after independent evidence is complete.
  Semantic quality remains a separate repeated evaluation. Native host
  evidence and synthetic transport are not interchangeable.
- Ops retains aggregate-only counts and trend categories; no automated
  submission, raw payload export or claim of live user resolution.

The bound CI artifact `release-regression-review.json` records the reviewed
ledger/contract and each exact migration receipt digest. It is a bounded
hard gate for enumerated reports and known exceptions, not a substitute for
the private intake review or release approval.
