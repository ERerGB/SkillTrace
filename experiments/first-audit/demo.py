#!/usr/bin/env python3
"""Optional common demonstration for both variants; never reports an outcome."""

import argparse
import shutil
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="skills-audit", help="Installed CLI executable (default: skills-audit)")
    args = parser.parse_args()
    executable = shutil.which(args.cli)
    if not executable:
        parser.error("install skills-audit before running this demonstration")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from skills_auditor.demo import run_demo
    return run_demo([executable])


if __name__ == "__main__":
    raise SystemExit(main())
