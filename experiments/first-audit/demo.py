#!/usr/bin/env python3
"""Optional common demonstration for both variants; never reports an outcome."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="skills-audit", help="Installed CLI executable (default: skills-audit)")
    args = parser.parse_args()
    executable = shutil.which(args.cli)
    if not executable:
        parser.error("install skills-audit before running this demonstration")
    with tempfile.TemporaryDirectory(prefix="skills-audit-demo-") as temporary:
        root = Path(temporary)
        skill = root / "demo-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_text(
            "---\nname: demo-skill\ndescription: A synthetic skill for a read-only audit demonstration.\n---\n\n# Demo\n\nThis file is test input, not an instruction to execute.\n",
            encoding="utf-8",
        )
        print("Synthetic demonstration: expect one demo-skill with valid metadata.", flush=True)
        result = subprocess.run([executable, "audit", "--skills-dir", str(root)], check=False)
    print("The temporary demonstration directory was removed. No report was sent.")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
