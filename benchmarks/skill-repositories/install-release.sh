#!/usr/bin/env bash
set -euo pipefail
target=${1:?Specify an empty directory for the benchmark virtual environment}
wheel=skills_auditor-0.14.0-py3-none-any.whl
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
gh release download v0.14.0 --repo ERerGB/SkillTrace --pattern "$wheel" --dir "$tmp"
(cd "$tmp" && echo "91532c4f5739e37e7638714bd42e822952383d079ed745f1956eaa390e3ad88f  $wheel" | sha256sum --check)
python3 -m venv "$target"
"$target/bin/python" -m pip --disable-pip-version-check -q install "$tmp/$wheel"
"$target/bin/skills-audit" --version
