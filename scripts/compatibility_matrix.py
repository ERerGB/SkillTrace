#!/usr/bin/env python3
"""Run bounded installed parser/behavior and strict schema consumer checks.

No real user data, native host state, runtime Agent calls, or managed writes.
The exact candidate wheel is installed in an isolated venv; historical wheels
are then installed one at a time with the same runtime dependency environment.
The JSON reports distinguish input acceptance from older consumer acceptance.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import venv
from zipfile import ZipFile

from compatibility_inventory import LEDGER, ROOT, inventory
from compatibility_parser_probe import compare_parser_reports
from compatibility_declaration_probe import EXTENSIONS, INVALID, fixtures

SCRIPT_DIR = Path(__file__).resolve().parent
DECLARATION = "skills_auditor/schemas/workspace-declaration-v1.schema.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def schema_observation(wheel):
    from jsonschema import Draft202012Validator
    with ZipFile(wheel) as archive:
        schema = json.loads(archive.read(DECLARATION))
    cases = fixtures()
    validator = Draft202012Validator(schema)
    return {"wheel_sha256": sha(wheel), "old_input_valid": validator.is_valid(cases["old_minimal"]),
            "extended_input_valid": validator.is_valid(cases["portable_identity"]),
            "extension_acceptance": {name: validator.is_valid(cases[name]) for name in EXTENSIONS}}


def read(path):
    return json.loads(path.read_text())


def run_command(argv, *, cwd, env):
    result = subprocess.run([str(x) for x in argv], cwd=cwd, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    if result.returncode:
        raise RuntimeError("isolated compatibility command failed: " + Path(str(argv[0])).name +
                           " (exit " + str(result.returncode) + ")")
    return result.stdout


EXPECTED_BEHAVIOR = {
    "metadata_invalid": {"exit": 5, "findings": [["error", "missing_description", "invalid/SKILL.md"]]},
    "audit_duplicate": {"exit": 4, "same_name_reported": True, "fixture_paths_reported": True},
    "discovery_conflict": {"exit": 2, "summary": {
        "total_skills": 3, "raw_candidates": 4, "effective_candidates": 4,
        "duplicate_skills": 1, "hash_conflict_skills": 1, "collapsed_identical_candidates": 0}},
    "invalid_flag": {"exit": 2, "rejected": True},
    "fixture_unchanged": True,
}


def declaration_failures(record):
    receipt = record["declaration_observations"]
    rows = receipt["observations"]
    failures = []
    if set(rows) != set(fixtures()):
        return ["missing-declaration-control"]
    if receipt["wheel_sha256"] != record["wheel_sha256"]:
        failures.append("declaration-wheel-identity")
    for name, row in rows.items():
        expected = name in ("old_minimal", "old_override") or (name in EXTENSIONS and
            record["strict_consumer"]["extension_acceptance"][name])
        if (row["status"] == "accepted") != expected or not row["unchanged"]:
            failures.append(name + ":unexpected-declaration-result")
        if expected and not row.get("result_preserves_content"):
            failures.append(name + ":declaration-content-loss")
        if not expected:
            code = ("workspace_path" if name == "path_escape" and
                    record["strict_consumer"]["extension_acceptance"]["dependency_paths"] else "workspace_input")
            if row.get("exit_code") != 3 or row.get("code") != code:
                failures.append(name + ":unsafe-or-unexpected-denial")
    if record["label"] == "candidate" and not all(record["strict_consumer"]["extension_acceptance"].values()):
        failures.append("candidate-rejects-published-declaration-extension")
    return failures


def bounded_failures(result):
    failures = []
    if result["candidate_behavior"] != EXPECTED_BEHAVIOR:
        failures.append("candidate-common-mode-behavior")
    for record in result["records"]:
        if not record["strict_consumer"]["old_input_valid"]:
            failures.append(record["label"] + ":old-schema-input-rejected")
        failures.extend(record["label"] + ":" + failure for failure in declaration_failures(record))
    for row in result["comparisons"]:
        baseline = row["baseline"]
        if row["parser"]["missing_paths"] or row["parser"]["review_findings"]:
            failures.append(baseline + ":parser-delta-needs-review")
        if set(row["behavior_controls_match"]) != set(EXPECTED_BEHAVIOR) or not all(row["behavior_controls_match"].values()):
            failures.append(baseline + ":behavior-delta-needs-review")
    return failures


def run_matrix(baselines, candidate, candidate_digest, out, wheelhouse=None):
    ledger = read(LEDGER)
    if sha(candidate) != candidate_digest:
        raise ValueError("candidate wheel digest mismatch")
    out.mkdir(parents=True, exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(prefix="skilltrace-compatibility-matrix-") as temporary:
        root = Path(temporary)
        venv.EnvBuilder(with_pip=True).create(root / "venv")
        python = root / "venv" / "bin" / "python"
        if not python.exists():
            raise ValueError("matrix runner requires a POSIX test environment")
        env = {k: v for k, v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TMPDIR","SYSTEMROOT"}}
        if os.environ.get("GITHUB_ACTIONS") == "true" and "GIT_TRACE2_EVENT" in os.environ:
            env["GIT_TRACE2_EVENT"] = os.environ["GIT_TRACE2_EVENT"]
        home = root / "dependency-home"
        home.mkdir()
        env.update(HOME=str(home), XDG_STATE_HOME=str(home / "state"), CODEX_HOME=str(home / "codex"),
                   PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONDONTWRITEBYTECODE="1")
        opts = ["--no-index", "--find-links", str(wheelhouse)] if wheelhouse else []
        run_command([python, "-m", "pip", "install", *opts, candidate], cwd=root, env=env)
        for label, wheel, digest in [("candidate", candidate, candidate_digest)] + [
            (item["version"], baselines / ("skills_auditor-" + item["version"] + "-py3-none-any.whl"), item["sha256"])
            for item in ledger
        ]:
            if label != "candidate":
                # Verify metadata and exact pinned hash before installing historical package.
                inventory(wheel, next(item for item in ledger if item["version"] == label))
                run_command([python, "-m", "pip", "install", "--no-index", "--no-deps", "--force-reinstall", wheel],
                            cwd=root, env=env)
            run_command([python, "-m", "pip", "check"], cwd=root, env=env)
            isolated_home = root / ("home-" + label)
            isolated_home.mkdir()
            child_env = {**env, "HOME": str(isolated_home), "XDG_STATE_HOME": str(isolated_home / "state"),
                         "CODEX_HOME": str(isolated_home / "codex")}
            parser_receipt = out / ("parser-" + label + ".json")
            behavior_receipt = out / ("behavior-" + label + ".json")
            declaration_receipt = out / ("declaration-" + label + ".json")
            for script, receipt in (("compatibility_parser_probe.py", parser_receipt),
                                    ("compatibility_behavior_probe.py", behavior_receipt),
                                    ("compatibility_declaration_probe.py", declaration_receipt)):
                print(run_command([python, "-E", "-s", SCRIPT_DIR / script, "--wheel", wheel, "--sha256", digest,
                                   "--out", receipt], cwd=root, env=child_env).strip(), flush=True)
            records.append({"label": label, "wheel_sha256": digest, "parser_receipt_sha256": sha(parser_receipt),
                            "behavior_receipt_sha256": sha(behavior_receipt), "strict_consumer": schema_observation(wheel),
                            "declaration_receipt_sha256": sha(declaration_receipt),
                            "declaration_observations": read(declaration_receipt)})
    candidate_parser = read(out / "parser-candidate.json")
    candidate_behavior = read(out / "behavior-candidate.json")["observations"]
    comparisons = []
    for record in records[1:]:
        label = record["label"]
        rows = read(out / ("behavior-" + label + ".json"))["observations"]
        parser = compare_parser_reports(read(out / ("parser-" + label + ".json")), candidate_parser)
        compare = {name: value == candidate_behavior.get(name) for name, value in rows.items()}
        comparisons.append({"baseline": label, "parser": parser, "behavior_controls_match": compare})
    result = {"schema_version": 1, "scope": "bounded-parser-read-only-controls-and-schema-consumers-not-full-compatibility",
              "records": records, "comparisons": comparisons, "candidate_behavior": candidate_behavior}
    result["bounded_failures"] = bounded_failures(result)
    result["bounded_status"] = "BLOCKED" if result["bounded_failures"] else "PASS_BOUNDED"
    (out / "matrix.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    # Strict schema extensions are recorded for review; do not invent a
    # backwards-compatible projection that would discard identity/security.
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baselines", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--candidate-sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--wheelhouse", type=Path)
    p.add_argument("--require-bounded-pass", action="store_true")
    args = p.parse_args(argv)
    result = run_matrix(args.baselines.resolve(), args.candidate.resolve(), args.candidate_sha256,
                        args.out.resolve(), args.wheelhouse.resolve() if args.wheelhouse else None)
    print("Checked", len(result["comparisons"]), "exact historical wheels.", result["bounded_status"], "Review matrix.json.")
    return 1 if args.require_bounded_pass and result["bounded_failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
