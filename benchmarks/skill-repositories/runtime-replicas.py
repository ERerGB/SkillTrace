"""Replay pinned real repository layouts with the released CLI in disposable local roots.

No upstream code, hooks, tools, or instructions are executed. Git objects must be
pre-fetched at the exact reviewed commit. Native hosting is deliberately out of scope.
"""
import argparse
from collections import Counter
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile

from released import check, check_metadata, sample

PINS = [
    ("D01", "scenario-labs/skills", "ba5474f9524b504f77834029e88bc6eac863325d"),
    ("D06", "GarethManning/education-agent-skills", "17b648edd3aeab085f3cae80c5c0d769b71cf7c1"),
    ("D09", "trailofbits/skills", "c8b882174a4a67ef0ff56ea9eb1f02fd62e764e5"),
    ("D10", "nexscope-ai/eCommerce-Skills", "55c38c0fcc487d68041199cbd6a6c70fdd3d1f8a"),
    ("D11", "aipoch/medical-research-skills", "e12621d6a3bdc8ef2def65d467bcf0590cbf761a"),
]
WHEEL_SHA = "91532c4f5739e37e7638714bd42e822952383d079ed745f1956eaa390e3ad88f"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=180)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive(root, revision, scope, dest):
    # Read only the selected scope, including missing partial-clone objects on
    # demand. git archive may prefetch unrelated large blobs in a partial clone.
    dest.mkdir(parents=True)
    files = []
    for record in git(root, "ls-tree", "-r", "-z", revision, "--", scope).split(b"\0"):
        if not record:
            continue
        meta, raw_path = record.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        rel = PurePosixPath(raw_path.decode())
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("unsafe Git tree path")
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError("non-regular file in selected scope")
        sub = rel.relative_to(PurePosixPath(scope))
        target = dest / sub
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            subprocess.run(["git", "-C", str(root), "cat-file", "blob", oid],
                           stdout=out, check=True, timeout=900)
        if git(root, "hash-object", str(target)).decode().strip() != oid:
            raise ValueError("materialized blob identity mismatch")
        target.chmod(int(mode[-3:], 8) & 0o666)
        files.append(str(sub))
    return files


def cli_json(cli, project, *args):
    result = subprocess.run([cli, "lifecycle", "--project-root", str(project),
                             "--format", "json", *map(str, args)],
                            capture_output=True, text=True, timeout=180)
    try:
        doc = json.loads(result.stdout)
    except ValueError:
        doc = {}
    return result.returncode, doc


def lifecycle(cli, root, rev, relative, project, label, tamper=True):
    source = project / "source" / label
    native = project / "runtime" / label
    native.parent.mkdir(exist_ok=True)
    plan_path = project / (label + ".json")
    try:
        files = archive(root, rev, str(PurePosixPath(relative).parent), source)
    except (ValueError, subprocess.SubprocessError) as e:
        return {"path": relative, "status": "unverified", "reason": str(e)}
    initial = sha(source / "SKILL.md")
    large = [{"path": p, "bytes": (source / p).stat().st_size, "sha256": sha(source / p)}
             for p in files if (source / p).stat().st_size > 64 * 1024 * 1024]
    result = {"path": relative, "files": len(files), "large_resources": large,
              "source_sha256": initial, "steps": []}

    def call(step, *args, expect=0):
        rc, data = cli_json(cli, project, *args)
        result["steps"].append({"step": step, "exit": rc, "expected_exit": expect,
                                "code": data.get("code"), "valid": data.get("valid"),
                                "version_id": data.get("version_id"),
                                "status": "passed" if rc == expect else "failed"})
        if rc != expect:
            raise RuntimeError(step)
        return data

    def assert_step(step, value):
        result["steps"].append({"step": step, "status": "passed" if value else "failed"})
        if not value:
            raise RuntimeError(step)

    def plan_apply(op, step, *opts):
        plan = call(step + "-plan", "plan", op, *opts, "--plan-out", plan_path)
        return call(step + "-apply", "apply", plan_path, "--approve-plan-id", plan["plan_id"])

    try:
        receipt = plan_apply("install", "initial", "--source", source, "--target", native)
        identity = receipt["installation_id"]
        result["installation_id"] = identity
        assert_step("initial-bytes", sha(native / "SKILL.md") == initial)
        assert_step("initial-verify", call("verify-v1", "verify", identity)["valid"])
        # One explicitly synthetic local candidate revision, not a claimed upstream release.
        marker = "\n<!-- SkillTrace synthetic local candidate revision -->\n"
        with (source / "SKILL.md").open("ab") as f:
            f.write(marker.encode())
        candidate = sha(source / "SKILL.md")
        assert_step("candidate-does-not-change-active", sha(native / "SKILL.md") == initial)
        plan = call("update-plan", "plan", "update", "--source", source,
                    "--installation-id", identity, "--plan-out", plan_path)
        assert_step("plan-does-not-change-active", sha(native / "SKILL.md") == initial)
        call("unapproved-update", "apply", plan_path, expect=3)
        assert_step("rejected-update-keeps-active", sha(native / "SKILL.md") == initial)
        updated = call("approved-update", "apply", plan_path, "--approve-plan-id", plan["plan_id"])
        assert_step("new-version-and-bytes", updated["version_id"] != receipt["version_id"]
                    and sha(native / "SKILL.md") == candidate)
        assert_step("updated-verify", call("verify-v2", "verify", identity)["valid"])
        for item in large:
            assert_step("large-resource-identity", sha(native / item["path"]) == item["sha256"])
        plan_apply("rollback", "rollback", "--installation-id", identity,
                   "--version-id", receipt["version_id"])
        assert_step("rolled-back-bytes", sha(native / "SKILL.md") == initial)
        assert_step("rollback-verify", call("verify-rollback", "verify", identity)["valid"])
        # Deliberate tamper of the disposable managed replica must invalidate
        # its authorization, rather than silently accepting different bytes.
        if tamper:
            active = native / "SKILL.md"
            active.chmod(active.stat().st_mode | 0o200)
            with active.open("ab") as f:
                f.write(b"\n<!-- synthetic unexpected local modification -->\n")
            call("unexpected-local-modification", "verify", identity, expect=3)
        result["status"] = "passed"
    except (RuntimeError, KeyError, OSError, subprocess.SubprocessError) as e:
        result["status"] = "failed"
        result["failure_step"] = str(e)
    return result


def run_repo(cli, root, case, defer_large=False):
    i, repo, rev = case
    row = {"id": i, "repository": repo, "commit": rev, "status": "in_progress"}
    raw = git(root, "ls-tree", "-r", "-z", rev) if defer_large else git(root, "ls-tree", "-r", "-l", "-z", rev)
    items = {}
    for record in raw.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, typ, oid, *sizes = meta.decode().split()
        if typ == "blob":
            items[path.decode()] = (mode, oid, int(sizes[0]) if sizes else None)
    entries = {p: set() for p, (mode, _, size) in items.items()
               if p.endswith("/SKILL.md") and mode in ("100644", "100755") and size != 0}
    if "SKILL.md" in items:
        entries["SKILL.md"] = set()
    row["raw_entry_paths"] = len(entries)
    row["distinct_entry_blobs"] = len({items[p][1] for p in entries})
    row["path_counts"] = dict(Counter(p.split("/")[0] for p in entries))
    for p in entries:
        folder = str(PurePosixPath(p).parent)
        entries[p] = {k for k in ("references", "assets", "scripts", "templates")
                      if any(q.startswith(folder + "/" + k + "/") for q in items)}
    # Explicit boundary cases in addition to the stable stratified sampler.
    needles = {
        "D01": ["skills/scenario-mangaka/SKILL.md"],
        "D06": [p for p in entries if p.endswith("/adaptive-hint-sequence-designer/SKILL.md")],
        "D09": ["plugins/audit-context-building/skills/audit-context-building/SKILL.md"],
        "D10": [next((p for p in sorted(entries) if "inventory" in p.lower()), "")],
        "D11": ["awesome-med-research-skills/Data Analysis/ppi-network-analysis/SKILL.md"] + [p for p in sorted(entries) if p.endswith("/cover-letter-drafter/SKILL.md")],
    }[i]
    if i == "D11" and defer_large:
        row["large_resource_case"] = "unverified: large blob download not completed"
        needles = [p for p in entries if p.endswith("/cover-letter-drafter/SKILL.md")]
    chosen = list(dict.fromkeys([p for p in needles if p in entries] + sample(entries, 5)))
    row["sample_checks"] = []
    with tempfile.TemporaryDirectory(prefix="st-replica-") as tmp:
        project = Path(tmp)
        inventory = project / "inventory"
        inventory.mkdir()
        for p in sorted(entries):
            rel = PurePosixPath(p)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError("unsafe Git tree path")
            path = inventory / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(git(root, "cat-file", "blob", items[p][1]))
        # The local CLI observes the recursive layout without applying sync.
        discovery = subprocess.run([cli, "sync-discover", "--source", str(inventory),
                                    "--skills-dir", str(project / "dry-run-target")],
                                   capture_output=True, text=True, timeout=90)
        match = re.search(r"discovered: (\d+) sync entr", discovery.stdout)
        row["recursive_discovery_dry_run"] = {
            "exit_code": discovery.returncode,
            "discovered_aliases": int(match.group(1)) if match else None,
            "target_created": (project / "dry-run-target").exists(),
            "scope": "manifest-only copies, no native installation",
            "diagnostic_class": "alias_conflict" if "conflict" in discovery.stderr.lower() else ("unclassified_error" if not match else None),
        }
        for p in chosen:
            with tempfile.TemporaryDirectory() as t:
                path = Path(t) / PurePosixPath(p).parent.name / "SKILL.md"
                path.parent.mkdir()
                path.write_bytes(git(root, "cat-file", "blob", items[p][1]))
                digest = sha(path)
                try:
                    checks = {"protocol": check(cli, path, "skill", digest),
                              "metadata": check_metadata(cli, path)}
                except (ValueError, subprocess.SubprocessError) as e:
                    checks = {"error": type(e).__name__}
                row["sample_checks"].append({"path": p, "sha256": digest, "checks": checks})
        selected = [p for p in needles if p in entries] or [chosen[0]]
        row["replicas"] = [lifecycle(cli, root, rev, p, project, f"{i}-{n}", tamper=i != "D06")
                           for n,p in enumerate(selected)]
        if i == "D06" and len(row["replicas"]) > 1:
            ids = [r.get("installation_id") for r in row["replicas"]]
            row["scope_identity_distinct"] = all(ids) and len(set(ids)) == len(ids)
            if row["scope_identity_distinct"]:
                targets = [project / "runtime" / f"{i}-{n}" for n in range(len(ids))]
                row["same_snapshot_path"] = len({str(t.resolve()) for t in targets}) == 1
                active = targets[0] / "SKILL.md"
                active.chmod(active.stat().st_mode | 0o200)
                with active.open("ab") as f:
                    f.write(b"\n<!-- synthetic shared-snapshot fault -->\n")
                row["cross_scope_fault"] = [
                    {"path": selected[n], "exit": rc, "valid": doc.get("valid")}
                    for n, identity in enumerate(ids)
                    for rc, doc in [cli_json(cli, project, "verify", identity)]
                ]
    row["status"] = "observed"
    row["agent_read"] = "unverified: lifecycle and filesystem evidence do not prove agent read"
    return row


def result_exit(report):
    """Return non-zero for incomplete or failing scoped lifecycle coverage.

    Parser findings and expected dry-run alias conflicts remain observations,
    not lifecycle failures. A caller must inspect these separately.
    """
    rows = report["repositories"]
    cases = [replica for row in rows for replica in row.get("replicas", [])]
    if any(case["status"] == "failed" for case in cases):
        return 1
    if (not rows or any(row["status"] != "observed" or not row.get("replicas")
                        or row.get("large_resource_case") for row in rows)
            or any(case["status"] != "passed" for case in cases)):
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git-objects", required=True, type=Path)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--only", nargs="+", choices=[case[0] for case in PINS])
    parser.add_argument("--defer-large", action="store_true", help="For D11 partial clone: test smaller scopes; explicitly leave large resource case unverified")
    args = parser.parse_args()
    if sha(args.wheel) != WHEEL_SHA or subprocess.check_output([args.cli, "--version"], text=True).strip() != "skills-audit 0.14.0":
        parser.error("expected exact published wheel and released CLI")
    report = {"wheel_sha256": WHEEL_SHA, "release": "0.14.0", "repositories": [],
              "native_hosting": "out_of_scope", "cloudflare": "unverified"}
    for case in PINS:
        if args.only and case[0] not in args.only:
            continue
        try:
            row = run_repo(args.cli, args.git_objects / case[0], case, defer_large=args.defer_large and case[0] == "D11")
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            row = {"id": case[0], "repository": case[1], "commit": case[2],
                   "status": "unverified", "reason": type(e).__name__}
        report["repositories"].append(row)
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        print(case[0], row["status"], [r["status"] for r in row.get("replicas", [])], flush=True)
    return result_exit(report)


if __name__ == "__main__":
    sys.exit(main())
