#!/usr/bin/env python3
"""Native Windows installed-wheel boundary: real inspection and fail-closed writes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from email.parser import BytesParser


def version_in_wheel(wheel):
    with zipfile.ZipFile(wheel) as archive:
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(names) != 1:
            raise ValueError("wheel requires exactly one distribution metadata file")
        metadata = BytesParser().parsebytes(archive.read(names[0]))
        if metadata["Name"] != "skills-auditor":
            raise ValueError("not the SkillTrace compatibility distribution")
        return metadata["Version"]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def evaluate(wheel, verify, require_brand_alias=False):
    if sys.platform != "win32":
        raise RuntimeError("Gate requires real native Windows, not POSIX or WSL")
    version = version_in_wheel(wheel)
    with tempfile.TemporaryDirectory(prefix="skilltrace-windows-") as directory:
        root = Path(directory)
        cwd = root / "workspace with spaces"
        source = cwd / "skills"
        skill = source / "fixture" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: fixture\ndescription: Local read-only test.\n---\n\n# Fixture\n", encoding="utf-8")
        original = skill.read_bytes()
        invalid = source / "invalid" / "SKILL.md"
        invalid.parent.mkdir()
        invalid.write_text("# Invalid, missing frontmatter\n", encoding="utf-8")
        invalid_original = invalid.read_bytes()

        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(("SKILLS_AUDITOR_", "SKILLTRACE_", "CODEX_", "PYTHON"))}
        env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", CODEX_HOME=str(root / "codex"),
                   PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
        venv = root / "venv"
        command = [sys.executable, "-m", "venv", str(venv)]
        process = subprocess.run(command, env=env, cwd=cwd, capture_output=True, text=True, timeout=90)
        verify("isolated-venv", process.returncode == 0, process)
        if process.returncode:
            return
        python = venv / "Scripts" / "python.exe"
        cli = venv / "Scripts" / "skills-audit.exe"
        process = subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", str(wheel)],
                                 cwd=cwd, env=env, capture_output=True, text=True, timeout=220)
        verify("candidate-wheel-install", process.returncode == 0, process)
        if process.returncode:
            return

        def run(args, executable=cli, extra_env=None):
            return subprocess.run([str(executable), *args], cwd=cwd, env={**env, **(extra_env or {})}, capture_output=True, encoding="utf-8",
                                  errors="replace", timeout=30)

        def successful(name, args, contains=None, executable=cli, expected_code=0):
            result = run(args, executable=executable)
            verify(name, result.returncode == expected_code and not has_traceback(result)
                   and (contains is None or contains in result.stdout), result)
            return result

        def denied(name, args):
            result = run(args)
            verify(name, result.returncode == 3 and "platform_unsupported" in result.stdout + result.stderr
                   and not has_traceback(result), result)

        successful("pip-check", ["-m", "pip", "check"], executable=python)
        successful("console-script-version", ["--version"], "skills-audit " + version)
        successful("module-version", ["-m", "skills_auditor", "--version"], version, executable=python)
        if require_brand_alias:
            alias = venv / "Scripts" / "skilltrace.exe"
            successful("brand-alias-version", ["--version"], "skilltrace " + version, executable=alias)
            successful("brand-alias-audit", ["audit", "--skills-dir", str(source), "--allow-invalid-metadata"],
                       "fixture", executable=alias)
            result = run(["skill-trace", "enable"], executable=alias)
            verify("brand-alias-no-privilege-bypass", result.returncode == 3 and
                   "platform_unsupported" in result.stdout + result.stderr and not has_traceback(result), result)
        successful("help", ["--help"], "usage:")
        successful("managed-help", ["lifecycle", "--help"], "usage:")
        successful("workspace-help", ["workspace", "--help"], "usage:")
        successful("metadata", ["metadata", "--skills-dir", str(source), "--fail-on-invalid"], expected_code=5)
        successful("audit", ["audit", "--skills-dir", str(source), "--allow-invalid-metadata"], "fixture")
        successful("discovery", ["audit-discovery", "--source", str(skill.parent)], "fixture")
        successful("feature-flags", ["feature-flags", "status"], '"features"')
        successful("capture-status", ["skill-trace", "status", "--format", "json"], '"status": "disabled"')
        successful("capture-check", ["skill-trace", "check", "--format", "json"], '"status": "disabled"')
        # Feedback is a local/explicit network capability independent of the
        # managed filesystem backend: failures on this platform must be reportable.
        feedback_cmd = venv / "Scripts" / "skilltrace.exe" if require_brand_alias else cli
        feedback = run(["feedback", "preview", "--stage", "upgrade", "--domain", "delivery",
                        "--code", "unsupported_platform", "--outcome", "blocked"],
                       executable=feedback_cmd)
        report_path = cwd / "feedback.json"
        try:
            envelope = json.loads(feedback.stdout)
            report_ok = (feedback.returncode == 0 and not has_traceback(feedback)
                         and envelope["report"]["platform"] == "windows"
                         and envelope["report"]["domain"] == "delivery")
        except (ValueError, KeyError, TypeError):
            report_ok, envelope = False, {}
        verify("feedback-offline-preview", report_ok, feedback)
        if not report_ok:
            return
        report_path.write_text(feedback.stdout, encoding="utf-8")
        result = run(["feedback", "send", str(report_path), "--approve-report-id", envelope["report_id"]],
                     executable=feedback_cmd, extra_env={"SKILLTRACE_FEEDBACK_SUBMIT": "0"})
        verify("feedback-disabled-send-refusal", result.returncode == 3 and not has_traceback(result), result)
        result = run(["feedback", "send", str(report_path), "--approve-report-id", "a" * 64],
                     executable=feedback_cmd, extra_env={"SKILLTRACE_FEEDBACK_SUBMIT": "1"})
        verify("feedback-unapproved-send-refusal", result.returncode == 2 and "approval_required" in result.stderr
               and not has_traceback(result) and report_path.read_text(encoding="utf-8") == feedback.stdout, result)
        target = cwd / "target"
        plan = cwd / "plan.json"
        registry = cwd / "registry"
        # Valid invocations: parser errors are not considered safety evidence.
        denied("managed-plan-refusal", ["lifecycle", "--project-root", str(cwd), "--format", "json", "plan",
                                       "install", "--source", str(skill.parent), "--target", str(target),
                                       "--plan-out", str(plan)])
        denied("workspace-registry-refusal", ["workspace", "--registry-root", str(registry), "environment", "add",
                                             "win", "--provider", "local", "--generation", "g1", "--state-dir",
                                             str(cwd / "state")])
        denied("workspace-status-refusal", ["workspace", "--registry-root", str(registry), "status"])
        denied("retention-refusal", ["lifecycle", "--project-root", str(cwd), "--format", "json", "retention", "plan", "collect"])
        denied("metadata-write-refusal", ["metadata-repair", "--skills-dir", str(source), "--apply"])
        denied("capture-enable-refusal", ["skill-trace", "enable", "--format", "json"])
        denied("drift-fetch-refusal", ["audit", "--skills-dir", str(source), "--with-drift"])
        denied("protocol-refusal", ["protocol", str(skill)])
        scope = ["skill-trace", "scope", "resolve", "--project-root", str(cwd), "--state-dir", str(cwd / "scope"),
                 "--environment", "win", "--generation", "g1", "--workspace", "w", "--skill", "fixture"]
        denied("resource-scope-refusal", scope)
        verify("no-managed-effects", not any(path.exists() for path in
               [target, plan, registry, cwd / ".skills-auditor-local", cwd / "state", cwd / "scope", root / "codex"])
               and skill.read_bytes() == original and invalid.read_bytes() == invalid_original)


def has_traceback(process):
    return "Traceback (most recent call last)" in process.stdout + process.stderr


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--require-brand-alias", action="store_true")
    args = parser.parse_args(argv)
    wheel = args.wheel.resolve(strict=True)
    checks = []

    def verify(name, ok, process=None):
        row = {"name": name, "passed": bool(ok)}
        if process is not None:
            row["exit_code"] = process.returncode
            if not ok:
                row["detail"] = (process.stdout + process.stderr)[-1000:]
        checks.append(row)
        print("{} {}".format("PASS" if ok else "FAIL", name))

    try:
        evaluate(wheel, verify, args.require_brand_alias)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        checks.append({"name": "gate-execution", "passed": False, "detail": str(error)[:1000]})
        print("FAIL gate-execution:", error)
    finally:
        passed = sum(row["passed"] for row in checks)
        failures = len(checks) - passed
        # Abort after installation failed is a failed gate, never a partial pass.
        status = "passed" if checks and failures == 0 and checks[-1]["name"] == "no-managed-effects" else "failed"
        receipt = {"schema_version": "skilltrace-windows-native-gate/v1", "status": status,
                   "wheel": {"name": wheel.name, "sha256": sha256(wheel)},
                   "platform": sys.platform, "python": sys.version.split()[0],
                   "checks": checks, "summary": {"passed": passed, "failed": failures, "total": len(checks)}}
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return 0 if status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
