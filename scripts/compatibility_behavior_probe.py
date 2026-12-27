#!/usr/bin/env python3
"""Execute bounded legacy read-only CLI cases against an exact installed wheel."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from compatibility_parser_probe import exact_installation


def fixture(root, name, text):
    directory = root / name
    directory.mkdir()
    (directory / "SKILL.md").write_text(text)


def snapshot(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file()}


def run(cli, root, command):
    result = subprocess.run([str(cli), *command], cwd=root, check=False,
                            capture_output=True, text=True, timeout=20)
    return result.returncode, result.stdout, result.stderr


def first_json(out):
    marker = "\njson:\n"
    if marker not in out:
        raise ValueError("missing documented JSON block")
    return json.JSONDecoder().raw_decode(out.split(marker, 1)[1])[0]


def exercise(cli):
    with tempfile.TemporaryDirectory(prefix="compatibility-legacy-") as temporary:
        root = Path(temporary)
        fixture(root, "alpha", "---\nname: shared-review\ndescription: First fixture.\n---\n# First\n")
        fixture(root, "beta", "---\nname: shared-review\ndescription: Second fixture.\n---\n# Second\n")
        fixture(root, "invalid", "---\nname: invalid\n---\n# Invalid\n")
        fixture(root, "unique", "---\nname: unique\ndescription: Unique fixture.\n---\n# Unique\n")
        before = snapshot(root)
        rows = {}
        exitcode, out, err = run(cli, root, ["metadata", "--skills-dir", str(root), "--fail-on-invalid"])
        metadata = first_json(out)
        rows["metadata_invalid"] = {
            "exit": exitcode,
            "findings": [[x["severity"], x["code"], str(Path(x["skill_md_path"]).relative_to(root))]
                         for x in metadata["findings"]],
        }
        exitcode, out, err = run(cli, root, ["audit", "--skills-dir", str(root), "--fail-on-duplicate-names",
                                           "--allow-invalid-metadata"])
        rows["audit_duplicate"] = {"exit": exitcode, "same_name_reported": "shared-review" in out,
                                    "fixture_paths_reported": all(str(root / n) in out for n in ("alpha","beta"))}
        exitcode, out, err = run(cli, root, ["audit-discovery", "--source", str(root), "--summary-only", "--fail-on-conflict"])
        rows["discovery_conflict"] = {"exit": exitcode, "summary": first_json(out)}
        exitcode, out, err = run(cli, root, ["audit", "--this-option-does-not-exist"])
        rows["invalid_flag"] = {"exit": exitcode, "rejected": "unrecognized arguments" in err}
        rows["fixture_unchanged"] = before == snapshot(root)
        return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wheel", type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    version = exact_installation(args.wheel, args.sha256)
    rows = exercise(Path(sys.executable).parent / "skills-audit")
    report = {"schema_version": 1, "scope": "bounded-read-only-cli-behavior", "version": version,
              "wheel_sha256": args.sha256, "observations": rows}
    args.out.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(f"Observed {len(rows)} synthetic controls for {version}")


if __name__ == "__main__":
    main()
