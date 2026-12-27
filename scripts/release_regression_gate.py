#!/usr/bin/env python3
"""Release-only no-regressions gate over reviewed public-safe records and exact CI."""
import argparse
import hashlib
import json
import re
from pathlib import Path

SCHEMA = "skilltrace-regression-review/v1"
REPO = "https://github.com/ERerGB/SkillTrace/issues/"
SHA = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
EXCEPTIONS = {
    "security-private-target": {
        "decision": "security_correction", "baseline": "0.12.0",
        "checks": {
            "scope verify foreign-private-read-denied",
            "scope verify foreign-private-write-denied",
            "scope verify denied-write-preserves-original",
            "scope verify private-a", "scope verify private-b",
        },
    },
    "catalog-legacy": {
        "decision": "reviewed_deferred_capability", "baseline": "0.13.0",
        "checks": {
            "flags verify catalog-default-paused",
            "catalog verify default-off-apply", "catalog verify default-off-plan",
            "catalog verify default-off-no-network", "catalog verify default-off-recover",
            "catalog verify default-off-rollback",
            "catalog verify historical-credential-byte-identical",
            "catalog verify previous-catalog-installed-ids-and-bytes-preserved",
            "catalog verify legacy-catalog-plan-still-incompatible",
            "catalog verify offline-retained-release-apply",
            "catalog verify offline-retained-release-preserves-installation",
        },
    },
}


def fail(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require_checks(report, version, names):
    rows = [r for r in report["rows"] if r.get("version") == version and
            r.get("transition") in {"upgrade", "same-version replay"}]
    fail(len(rows) == 1 and rows[0]["status"] == "PASS", "missing exact historical regression row")
    checks = rows[0]["checks"]
    passed = [c["name"] for c in checks if c.get("status") == "PASS"]
    fail(all(passed.count(name) == 1 for name in names)
         and all(c["status"] == "PASS" for c in checks), "regression check missing/failed/duplicated")
    return rows[0]


def evaluate(ledger, contract, migration_reports, identity):
    fail(set(ledger) == {"schema", "reviewed_exceptions", "reports"} and ledger["schema"] == SCHEMA,
         "invalid public-safe regression ledger")
    fail(len(migration_reports) == 2, "required Linux and macOS migration evidence missing")
    for report in migration_reports:
        fail(report.get("status") == report.get("release_readiness") == "PASS"
             and report.get("candidate_version") == identity["version"]
             and report.get("candidate_commit") == identity["commit"]
             and report.get("candidate_sha256") == identity["wheel_sha256"],
             "regression evidence differs from admitted candidate")
    declared = {x["id"]: x for x in ledger["reviewed_exceptions"]}
    fail(set(declared) == set(EXCEPTIONS) and len(declared) == len(ledger["reviewed_exceptions"]),
         "unreviewed exception or missing known exception")
    for row in declared.values():
        fail(set(row) == {"id", "decision", "baseline"}, "unexpected exception content")
        expected = EXCEPTIONS[row["id"]]
        fail(row["decision"] == expected["decision"] and row["baseline"] == expected["baseline"],
             "exception policy mismatch")
    known = {r["id"]: r for r in contract["entries"]}
    fail(known["security-private-target"]["stability"] == "security_corrected"
         and known["catalog-legacy"]["status"] == "DEFERRED", "published contract boundary differs")
    for report in migration_reports:
        for name, expected in EXCEPTIONS.items():
            row = require_checks(report, expected["baseline"], expected["checks"])
            if name == "catalog-legacy":
                findings = row.get("compatibility_findings", [])
                fail(len(findings) == 1 and findings[0]["id"] == "legacy-catalog-plan"
                     and findings[0]["status"] == "DEFERRED", "Catalog exception lost or incorrectly reopened")
    reports = ledger["reports"]
    fail(isinstance(reports, list), "invalid report list")
    ids, blocked, verified, other = set(), [], [], []
    for row in reports:
        fail(set(row) == {"issue", "classification", "severity", "state", "good_version",
                         "good_wheel_sha256", "bad_version", "bad_wheel_sha256",
                         "host", "verification_checks"}, "report must be public-safe categorical evidence only")
        issue = row["issue"]
        fail(isinstance(issue, str) and re.fullmatch(re.escape(REPO) + r"[1-9][0-9]*", issue)
             and issue not in ids, "invalid or duplicate reviewed public issue")
        ids.add(issue)
        classification, state = row["classification"], row["state"]
        fail(classification in {"suspected", "regression", "non_regression", "semantic_experiment"}
             and row["severity"] in {"critical", "major", "minor", "unknown"}
             and state in {"triage", "reproduced", "fix_pending_verification", "verified", "reviewed"}
             and row["host"] in {"codex", "cursor", "claude-code", "grok", "cli", "other", "unknown"},
             "invalid report classification")
        for key in ("good_version", "bad_version"):
            fail(row[key] == "unknown" or VERSION.fullmatch(row[key]), "invalid historical version")
        for key in ("good_wheel_sha256", "bad_wheel_sha256"):
            fail(row[key] == "unknown" or SHA.fullmatch(row[key]), "invalid historical wheel identity")
        checks = row["verification_checks"]
        fail(isinstance(checks, list) and all(isinstance(c, str) and c for c in checks)
             and len(checks) == len(set(checks)), "invalid check list")
        if classification in {"suspected", "regression"}:
            if classification == "regression" and state == "verified":
                fail(len(checks) > 0 and all(c.startswith("regression " + issue.rsplit("/",1)[1] + " ") for c in checks)
                     and all(row[k] != "unknown" for k in
                     ("good_version", "good_wheel_sha256", "bad_version", "bad_wheel_sha256")),
                     "verified regression lacks exact good/bad evidence")
                for migration in migration_reports:
                    old = require_checks(migration, row["good_version"], set(checks))
                    fail(old["sha256"] == row["good_wheel_sha256"], "verified regression old-wheel identity mismatch")
                verified.append(issue)
            else:
                blocked.append(issue)
        else:
            fail(state == "reviewed" and not checks, "non-regression classification needs explicit review")
            other.append(issue)
    return {"schema": SCHEMA, "candidate": identity,
            "status": "BLOCKED" if blocked else "PASS_BOUNDED",
            "reviewed_exceptions": sorted(declared), "open_blockers": sorted(blocked),
            "verified_regressions": sorted(verified), "reviewed_other": sorted(other),
            "tracked_public_cases": len(reports),
            "scope": "reviewed public-safe ledger only; private inbox review remains a required maintainer decision; no user count or live model claim"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--summary", type=Path, required=True)
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--contract", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    summary = read(a.summary)
    identity = {k: summary[k] for k in ("version", "commit", "wheel_sha256")}
    fail(summary["status"] == "PASS", "candidate engineering evidence not admitted")
    paths = [a.evidence / f"release-migration-{os}-latest/migration.json" for os in ("ubuntu", "macos")]
    result = evaluate(read(a.ledger), read(a.contract), [read(x) for x in paths], identity)
    result["source_sha256"] = {"ledger": digest(a.ledger), "contract": digest(a.contract),
                               "linux_migration": digest(paths[0]), "macos_migration": digest(paths[1])}
    a.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS_BOUNDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
