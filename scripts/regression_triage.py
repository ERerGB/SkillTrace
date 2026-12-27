#!/usr/bin/env python3
"""Local maintainer-only Feedback intake preview; never submits or publishes."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skills_auditor.feedback import validate_feedback, read_feedback, RECEIPT_SCHEMA, _valid_timestamp


def triage(envelope, origin, receipt=None):
    validate_feedback(envelope)
    if origin not in {"operator_reviewed_report", "synthetic_control"}:
        raise ValueError("explicit intake origin required")
    received = "unverified"
    if receipt is not None:
        if (not isinstance(receipt, dict) or set(receipt) != {"schema_version", "report_id", "received_at", "status"}
                or receipt["schema_version"] != RECEIPT_SCHEMA
                or receipt["report_id"] != envelope["report_id"]
                or receipt["status"] not in {"accepted", "already_received"}
                or not _valid_timestamp(receipt["received_at"])):
            raise ValueError("receipt is not an acknowledgement of this report")
        received = "receipt_present_not_resolution"
    report = envelope["report"]
    high = {"preservation_failed", "approval_invalid", "rollback_failed"}
    major = {"startup_failed", "migration_blocked", "version_mismatch", "unrelated_change"}
    potential = report["code"] in high | major or report["outcome"] in {"blocked", "failed", "partial"}
    priority = ("potential_critical" if report["code"] in high else
                "potential_major" if potential else "review")
    return {"schema": "skilltrace-private-regression-intake/v1", "origin": origin,
            "report_id": envelope["report_id"], "receipt_state": received,
            "triage_state": "needs_reproduction", "priority": priority,
            "classification": "suspected_regression" if potential else "unclassified",
            "facts": {k: report[k] for k in ("client_version", "previous_version", "target_version",
                     "platform", "host", "domain", "component", "stage", "outcome", "code")},
            "required_next_evidence": ["comparable old and new exact package identity",
                                       "redacted expected and observed outcome",
                                       "reproducible fixture and affected scope",
                                       "reviewed public-safe issue only with appropriate permission"],
            "privacy": "private intake locator and categorical facts only; no note, no automatic publishing",
            "user_count": "not_measured"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--origin", choices=["operator_reviewed_report", "synthetic_control"], required=True)
    p.add_argument("--private-out", type=Path, required=True)
    a = p.parse_args()
    report = read_feedback(a.report)
    receipt = None
    if a.receipt:
        if a.receipt.is_symlink() or not a.receipt.is_file() or a.receipt.stat().st_size > 4096:
            raise ValueError("receipt must be a bounded regular file")
        receipt = json.loads(a.receipt.read_text(encoding="utf-8"))
    row = triage(report, a.origin, receipt)
    # Explicit output only, do not print private report locator or fields.
    fd = os.open(a.private_out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(row, indent=2, sort_keys=True) + "\n")
    print("Private triage preview created; no report submitted or verified as a regression.")


if __name__ == "__main__":
    main()
