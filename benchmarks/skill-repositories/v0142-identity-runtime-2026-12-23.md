# Released v0.14.2 identity and Runtime readback

The GitHub [v0.14.2 release](https://github.com/ERerGB/SkillTrace/releases/tag/v0.14.2)
was published after PR #84 passed 96/96 local and 96/96 synthetic Cloudflare
identity regression checks and 24/24 CI checks. The downloaded official wheel
SHA-256 is `f2d1f5faeb06ad558e132b702092a151f8258ca62d49518d00a76cf593def149`.
This lane tests the already selected five repository pins after publication.

| Repo | Selected scopes | Local native and digest readback | Existing Cloudflare staging: native reads and local candidate version cycle |
| --- | --- | --- | --- |
| D01 Scenario | scenario-mangaka | pass | pass |
| D06 Education | canonical formative assessment; generated pack with reference split; upper AI-literacy router with embedded leaf reference | 3/3 | 3/3 |
| D09 Trail of Bits | audit-context-building | pass | pass |
| D10 Nexscope | shopify-inventory-management | pass | pass |
| D11 AIPOCH | scientific and medical cover-letter-drafter | 2/2 | 2/2 |

The earlier Nexscope inventory-tracking-software sample has no root-level
`name` (only a vendor-specific nested name). It correctly returns selection
exit 3, `source_identity_selection`; no logical ID or installation is created.
The replacement is in the same inventory-management scenario and is among
the 120 admitted manifests. All 42 unresolved entries remain unassigned.

The official wheel passed 34 pinned identity-admission and 26 real source
lifecycle controls. Eight local admitted samples passed native catalog and
model-triggered digest reads; six cross-sample constraints hold. The exact
eight complete selected public package trees were exported from the pinned
Git objects with reviewed artifact identities and independent full-tree
digest records. Cloudflare ran all eight under GPT-5.4-mini/low, local under
GPT-6.3-astra/low. Each model is fixed within its run. Both environments
observed the exact path and tool-returned manifest digest; Education also
read the generated example and embedded lower-level reference. All eight
Cloudflare cases updated an inert local candidate, verified unchanged
portable and installation identity, rolled back exact original bytes and
version, and reactivated the approved candidate. Six cross-case constraints
passed. Cloudflare test slot cleanup and original staging restore were
independently verified. [Redacted receipt](v0142-identity-runtime-2026-12-23.json).

The App Server catalog and exact model-triggered hash read are evidence of the
correct native location and bytes, **not** evidence of business task quality,
native plugin installation, upstream instruction execution, or automatic
selection in an unmanaged host. No upstream scripts/hooks/plugins ran.
Large-asset transport and hosting remain separate; only the selected scopes
are covered. No Collection behavior is asserted.

## Reproduce with the official package

Use a clean checkout of the released commit for its test helpers and the
downloaded, SHA-verified wheel and installed CLI. The script supports a
materialized, digest-verified fixture bundle for the existing authorized
Cloudflare test slot; source provenance is read-only and established locally.

```sh
python3 benchmarks/skill-repositories/real-identity-runtime.py   --groups "$RELEASE_CHECKOUT/scripts/test_groups" --repos "$PINNED_OBJECT_REPOS"   --wheel "$WHEEL" --cli "$CLI" --sha256 "$VERIFIED_WHEEL_SHA"   --model gpt-6.3-astra --effort low --lifecycle --out real-identity.json
```

Run `--prepare "$PRIVATE_BUNDLE"` instead of the model probe to materialize
the reviewed fixture bundle (provide an unused `--out` path). Use
`--bundle "$PRIVATE_BUNDLE"` instead of `--repos` in the existing staged
executor; configure its fixed staging model and explicit isolated API login
as in the released identity regression. Keep fixture bytes and credentials
outside Git. Use the same artifact SHA, unique test slot, cleanup readback and
original staging restore. Do not execute arbitrary contents of the sources.
