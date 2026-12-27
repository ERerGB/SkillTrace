"""Require bounded backup/recovery evidence for every exact historical row."""
GATE = "quiescent-fixture-backup-restore/v1"
REQUIRED = {
    "backup fixture quiescent before snapshot",
    "backup manifest preserves complete fixture bytes links modes and owner",
    "backup private evidence directory mode",
    "backup missing image refused",
    "backup partial image refused",
    "backup corrupt image refused",
    "backup negatives leave original state unchanged",
    "backup interruption after quarantine recovered",
    "backup interrupted restore restores original state",
    "backup same checkpoint restored exact full fixture bytes",
    "backup copied workspace authority refused with exit 3",
    "backup copied workspace replacement diagnostic",
    "backup original objects recovered after clone refusal",
    "backup restored primary identity",
    "backup restored primary selected bytes",
    "backup restored sibling identity",
    "backup restored sibling selected bytes",
    "backup restored unapproved source edits",
    "backup restored unmanaged Skill bytes",
    "backup restored historical trace and capture consent",
    "backup original historical CLI verification passed",
    "backup portable release exported without approvals",
    "backup portable release bytes retained through upgrade",
    "backup recovery requires fresh plan",
    "backup recovery does not reuse old approval",
    "backup recovery not activated before approval",
    "backup recovery rejects historical approval without activation",
    "backup fresh reviewed portable recovery completed",
    "backup restored selected reviewed reference bytes",
    "backup recovered actual whole fixture package bytes equal historical approved bytes",
    "backup recovery creates fresh installation identities",
    "backup recovery preserves sibling identity",
    "backup recovery replay idempotent",
    "backup recovery replay keeps fresh identities",
    "backup stale checkpoint refused after candidate changes",
    "backup stale refusal preserves newer live bytes links modes and owner",
}
PENDING = "backup active reader and pending activation refuse restore"


def require(report, ledger):
    direct = [r for r in report.get("rows", []) if r.get("transition") in
              ("upgrade", "same-version replay")]
    sequential = [r for r in report.get("rows", []) if r.get("transition","").startswith("sequential: ")]
    expected = {x["version"]:x["sha256"] for x in ledger}
    if not expected or len(direct) != len(ledger) or set(r.get("version") for r in direct)!=set(expected) or len(sequential)!=1:
        raise ValueError("missing/duplicate historical backup or sequential coverage")
    def check(row, required):
        if row.get("status")!="PASS" or row.get("sha256")!=expected.get(row.get("version")):
            raise ValueError("backup row candidate baseline mismatch")
        names=[x.get("name") for x in row.get("checks",[]) if x.get("status")=="PASS"]
        if not required <= set(names) or any(names.count(name)!=1 for name in required):
            raise ValueError("missing or duplicate backup checks: "+str(sorted(required-set(names))))
        if any(x.get("status")!="PASS" for x in row.get("checks",[])):
            raise ValueError("backup row contains a failed check")
    for row in direct:
        check(row,REQUIRED | ({PENDING} if row["version"]=="0.14.2" else set()))
    check(sequential[0],REQUIRED)
    candidate=report.get("candidate_version")
    def key(version):
        return tuple(map(int,version.split(".")))
    chain=[ledger[0]["version"]]+[b["version"] for b in ledger[1:] if key(b["version"])<key(candidate)]+[candidate]
    if sequential[0]["transition"]!="sequential: "+" → ".join(chain):
        raise ValueError("backup sequential row does not cover the expected path")
    if sequential[0]["version"]!=ledger[0]["version"]:
        raise ValueError("backup sequential row lacks oldest baseline")
    return {"gate":GATE,"status":"PASS_BOUNDED","direct_rows":len(direct),"sequential_rows":1,
            "checks_per_row":len(REQUIRED),"pending_control":"0.14.2" if "0.14.2" in expected else "not_in_ledger",
            "scope":"quiescent synthetic byte restore, copied authority refusal, original-object recovery and fresh portable enrollment; no production state replacement or downgrade claim"}
