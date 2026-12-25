"""Evidence contract for the required process-boundary row in migration audit."""
GATE = "upgrade-process-boundaries/v1"
REQUIRED_CHECKS = {
    "mixed-version old installed variants differ",
    "mixed-version stable reader observed old instructions",
    "mixed-version candidate waits for stable reader",
    "mixed-version old writer fenced by pending route",
    "mixed-version neither writer commits while old reader holds lease",
    "mixed-version existing active identities remain routed",
    "mixed-version stable reader observed old references",
    "mixed-version approved candidate activation completes",
    "mixed-version exactly one new receipt per approved Skill",
    "mixed-version receipt identities unchanged on replay",
    "mixed-version resulting default identities exact",
    "mixed-version sibling identity unchanged",
    "mixed-version old unmanaged/user source changes preserved",
    "mixed-version fresh candidate reader sees new active instructions",
    "mixed-version fresh candidate reader sees new active references",
    "mixed-version no remaining reader or queued activation",
} | {
    phase + " " + name
    for phase in ("pre-activation", "post-commit")
    for name in (
        "old wheel installed and bound",
        "actual candidate SIGKILL at durable boundary",
        "coherent version at crash boundary",
        "durable receipt count before restart",
        "durable transaction receipt agrees with boundary",
        "durable registry version matches public activation boundary",
        "restart recovery completed",
        "correct installation identity retained",
        "approved new whole Skill active",
        "restarted candidate independently verifies binding",
        "replay exactly same receipt",
        "exactly one new durable receipt",
        "durable state and recovered receipt agree",
        "no collateral mutation",
    )
}


def require(report, ledger):
    latest = report.get("latest_stable_tag")
    stable = [b for b in ledger if "v"+b["version"] == latest]
    rows = [r for r in report.get("rows", []) if r.get("gate") == GATE]
    if len(stable) != 1 or len(rows) != 1:
        raise ValueError("missing or duplicate required upgrade process-boundary evidence")
    row = rows[0]
    if (row.get("status") != "PASS" or row.get("version") != stable[0]["version"]
            or row.get("sha256") != stable[0]["sha256"]):
        raise ValueError("required upgrade process-boundary stable identity or status mismatch")
    checks = row.get("checks", [])
    names = {c.get("name") for c in checks if c.get("status") == "PASS"}
    if not REQUIRED_CHECKS <= names or any(c.get("status") != "PASS" for c in checks):
        raise ValueError("required upgrade process-boundary checks incomplete or failed")
