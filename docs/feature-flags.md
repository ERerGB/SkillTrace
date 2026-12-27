# Product Feature Flags

These are local product capability controls in the current repository source,
not remote rollout configuration, a user preference, or authorization. An
already-published older client or old cached source that has not been upgraded
does not automatically understand them.

## Registry

Run `skills-audit feature-flags status` to inspect the effective capability
values, defaults, and reason (default/environment/invalid). Values are read
locally on every operation. Only `0` (off) or `1` (on) are accepted; malformed
present values fail closed and are not echoed.

| Key | Environment | Default | OFF behavior |
| --- | --- | --- | --- |
| hosted-catalog | `SKILLTRACE_HOSTED_CATALOG` | OFF | No remote enrollment, discovery, subscription, observation, catalog planning/transaction mutation. Historical credentials and pinned packages retained; offline UUID/lint and reviewed local operations remain. |
| handbook-pilot | `SKILLTRACE_HANDBOOK_PILOT` | OFF | No new trial initialization or automatic observations. Status, explicit pause, and explicit completion of already admitted and correlated task reports remain available; existing private SQLite state is preserved. |
| legacy-route-dedup-writes | `SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES` | ON (compatibility) | `route --apply` / `dedup --apply` denied before any filesystem effect; direct write APIs also denied. Preview remains read-only and a disabled route preview does not write a trace. Do not change default to OFF until historical usage/migration is audited. |
| skill-trace-plugin | `SKILLTRACE_PLUGIN` | ON (compatibility) | Updated hook returns before reading its input or writing a capture event. Existing user consent and history retained. Resource scope safeguards, ordinary audit and explicit historical access remain independent. |
| feedback-submit | `SKILLTRACE_FEEDBACK_SUBMIT` | OFF | No network submission; local explicit redacted preview remains available. Requires independently verified service readiness and exact report review; no automatic upload. See [Feedback](feedback.md). |

Example: locally disable the plugin capability for a process without editing
the user settings file:

```sh
SKILLTRACE_PLUGIN=0 skills-audit skill-trace status --format json
skills-audit feature-flags status
```

The status distinguishes `user_capture_enabled` (user preference or explicit
user environment override), `product_feature_enabled` and effective
`enabled`. An environment override is process-scoped; the actual Hook process
must inherit it or use the corresponding reviewed configuration. It does not
uninstall a plugin, change native host trust, disable the user's other hooks,
or remotely stop a process with older code. Upgrade the paired source/CLI
and repo-local Hook (Skill Trace 0.4.2); recheck the native host's authorized
Hook entrypoint. An older hook importing the updated module's
`read_settings()["enabled"]` also receives the effective gate, not a modified
preference file. A cached older module remains outside this guarantee.
Re-enabling a capability never creates user consent.

The Handbook pilot additionally requires both the plugin capability and the
user's active capture consent for automatic observations, and requires its
own explicit bounded local configuration. A previously admitted task can be
explicitly recorded for historical completion, but nothing is admitted in
the background when off.

## Maintenance boundary

Do not toggle a managed Runtime route, change a user preference, approve a
plan or override the resource-scope/lease/lock contract by setting a product
flag. The old name/hash-only mutation path is a separate legacy capability
from current identity-based Runtime routing. Audit its historical use before
changing legacy compatibility.

Stable keys and typed evaluation are isolated behind a small local registry,
so a future provider can implement the same decisions without changing every
caller. [OpenFeature](https://openfeature.dev/docs/reference/concepts/provider/)
is a candidate future provider boundary; its current
[Python SDK](https://github.com/open-feature/python-sdk) requires Python 3.10+
while this product still supports 3.9. No extra SDK or remote service is
required for these local flags, and no remote evaluation is implied.

Every release adds the relevant off/on/invalid/upgrade tests and verifies
existing state and consent; see [release migration gate](releasing.md#historical-data-and-installation-migration-gate).
