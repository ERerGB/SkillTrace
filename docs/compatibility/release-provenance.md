# Release artifacts and provenance

A release is not the result of a second local build. CI must retain the exact
tested payload, and the public release must contain those same bytes.

## Admission and publication

1. The required CI release-contract summary verifies the candidate wheel,
   distribution, historical migration, backup and recovery, native transport,
   and log receipts. It creates the support matrix and the complete immutable
   `release-payload-<run_attempt>` artifact in the same CI run.
2. The artifact contains wheel, sdist, versioned docs ZIP, docs manifest,
   release summary, CI readiness receipt, exact dependency/security inventory, regression ledger receipt, support matrix JSON and both
   Markdown locales, plus `release-artifacts-manifest.json`. The manifest
   records every other file name, length and SHA-256, exact commit,
   repository, workflow, ref, event, run ID and attempt.
3. An independent signing job runs only on a successful main push after the
   summary, with short-lived job-scoped GitHub OIDC attestation permission.
   A branch or PR build can prove the hash contract, never main signing.
   No user or maintainer token scope is enlarged.
4. Before tagging, obtain the specific successful main run, verify its
   manifest and GitHub attestation, and pass the existing exact candidate
   staging, documentation preview, branding, migration and owner review.
   The CI readiness receipt is not that release decision. A dependency/security BLOCKED receipt cannot be signed or published. Record the
   operator's decision and evidence in the release review/notes, not by
   rewriting the admitted payload. The preview workflow now accepts the
   originating CI run ID and attempt and never rebuilds the distribution.
5. Only after authorization, publish the exact contents of the retained
   artifact (including the manifest), not a rebuilt or hand-edited copy.
   The published workflow downloads **all** actual release assets, verifies
   strict membership and hashes, the manifest attestation, the original
   successful main CI attempt and retained bytes, then existing public
   documentation and branding readback. A missing asset, extra asset,
   missing signature or expired CI artifact blocks initial publication
   verification rather than silently trusting a self-issued manifest.

## Verify before releasing

Use a clean checkout of the intended main commit and a current GitHub CLI
supporting the attestation verification options below. The example is
read-only and does not tag or upload anything.

```bash
REPO=ERerGB/SkillTrace
RUN=<successful-main-run-id>
ATTEMPT=<exact-run-attempt>
COMMIT="$(git rev-parse HEAD)"
VERSION="$(python3 -c 'from skills_auditor._version import __version__; print(__version__)')"
PAYLOAD="$(mktemp -d)"
gh api "repos/$REPO/actions/runs/$RUN/attempts/$ATTEMPT" > "$PAYLOAD-origin.json"
gh run download "$RUN" --repo "$REPO" --name "release-payload-$ATTEMPT" --dir "$PAYLOAD"
python3 scripts/release_artifact_provenance.py verify --payload "$PAYLOAD" \
  --repository "$REPO" --commit "$COMMIT" --version "$VERSION" \
  --main --run "$PAYLOAD-origin.json"
gh api "repos/$REPO/private-vulnerability-reporting" --jq '{enabled}' > "$PAYLOAD-security-status.json"
python3 scripts/release_dependency_inventory.py require-security \
  --inventory "$PAYLOAD/release-dependency-security.json" --private-report-status "$PAYLOAD-security-status.json"
gh attestation verify "$PAYLOAD/release-artifacts-manifest.json" \
  --repo "$REPO" --signer-workflow "$REPO/.github/workflows/ci.yml" \
  --source-ref refs/heads/main --source-digest "$COMMIT" --deny-self-hosted-runners
```

If a partial rerun does not create the exact attempt artifact, rerun the
full required CI workflow; do not substitute a bundle from another attempt.
The initial publication gate requires retained CI bytes. Later signature
verification can establish cryptographic manifest identity but is not a
fresh replay of an expired CI artifact. No SLSA level is claimed.

## Historical releases

[Retrospective inventory](release-artifact-history.json) records all 22
actual public assets for 0.13.0–0.15.0, seven matching pinned wheels, and
the 0.14.4/0.15.0 internal manifest/summary and ZIP readback. Versions
0.12.0 and 0.12.1 exist as pinned source builds, not public assets.
These are observed hashes, not retrospective signed CI attestations.
Do not rewrite historical tags or assets to satisfy a new release gate.
