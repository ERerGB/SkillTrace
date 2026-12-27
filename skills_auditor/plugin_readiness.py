"""Read-only onboarding evidence. A plugin listing is not hook trust or task use."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .features import NATIVE_PLUGIN_ONBOARDING, require_enabled
from .skill_trace import MAX_AGE_SECONDS, _tail_events, check_health, parse_time

MARKETPLACE = "skills-auditor-local"
PLUGIN = "skill-trace"
MAX_NATIVE_BYTES = 1024 * 1024
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")


def parse_native_status(value):
    """Interpret only the independently observed native installed/available lists."""
    if not isinstance(value, dict) or any(not isinstance(value.get(key), list)
                                         for key in ("installed", "available")):
        return {"status": "unknown", "reason": "unrecognized_native_response"}
    matches = []
    for bucket in ("installed", "available"):
        for row in value[bucket]:
            if (not isinstance(row, dict) or not isinstance(row.get("name"), str)
                    or not isinstance(row.get("marketplaceName"), str)):
                return {"status": "unknown", "reason": "unrecognized_native_response"}
            if row["name"] == PLUGIN and row["marketplaceName"] == MARKETPLACE:
                matches.append((bucket, row))
    if not matches:
        return {"status": "not_listed", "reason": "exact_marketplace_plugin_not_listed"}
    if len(matches) != 1:
        return {"status": "unknown", "reason": "ambiguous_native_response"}
    bucket, row = matches[0]
    version = row.get("version")
    if (type(row.get("installed")) is not bool or type(row.get("enabled")) is not bool
            or row["installed"] != (bucket == "installed")
            or (bucket == "available" and row["enabled"])
            or not isinstance(version, str) or not VERSION.fullmatch(version)):
        return {"status": "unknown", "reason": "unrecognized_native_response"}
    if not isinstance(row.get("source"), dict) or row["source"].get("source") != "local":
        return {"status": "unexpected_source", "reason": "expected_local_marketplace_source"}
    state = "available" if not row["installed"] else "installed_enabled" if row["enabled"] else "installed_disabled"
    return {"status": state, "version": version, "identity_basis": "native_marketplace_listing"}


def native_status():
    executable = shutil.which("codex")
    if not executable:
        return {"status": "unknown", "reason": "codex_unavailable"}
    try:
        result = subprocess.run([executable, "plugin", "list", "--marketplace", MARKETPLACE, "--available", "--json"],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
        if result.returncode or len(result.stdout) > MAX_NATIVE_BYTES:
            return {"status": "unknown", "reason": "native_listing_unavailable"}
        return parse_native_status(json.loads(result.stdout))
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"status": "unknown", "reason": "native_listing_unavailable"}


def task_read_evidence(health):
    """Count same-task read-hook pairs, not semantic use or successful output."""
    if health.get("enabled") is not True:
        return {"status": "not_checked", "reason": "capture_disabled_or_unknown"}
    session, root = health.get("session_id"), health.get("log_dir")
    if not session or not root:
        return {"status": "not_checked", "reason": "task_id_required"}
    try:
        cwd = Path.cwd().resolve()
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=MAX_AGE_SECONDS)
        updated = parse_time(health.get("updated_at", ""))
        if updated:
            cutoff = max(cutoff, updated)
        calls = {}
        for day in (now - timedelta(days=1), now):
            for event in _tail_events(Path(root) / "sensors" / day.date().isoformat() / "codex.jsonl"):
                metadata = event.get("metadata")
                if (not isinstance(metadata, dict) or metadata.get("skill_trace") != 1
                        or event.get("provider") != "codex" or event.get("source") != "hook"
                        or event.get("session_id") != session or event.get("operation") != "read"):
                    continue
                event_cwd, path = event.get("cwd"), event.get("path")
                call, stamp = event.get("call_id"), parse_time(event.get("timestamp", ""))
                hook = metadata.get("hook_event_name")
                if (not isinstance(event_cwd, str) or not event_cwd or Path(event_cwd).resolve() != cwd
                        or not isinstance(path, str) or not path or Path(path).name != "SKILL.md"
                        or not isinstance(call, str) or not call or not stamp or not cutoff <= stamp <= now
                        or hook not in ("PreToolUse", "PostToolUse")):
                    continue
                # A lexical normalized path is only a recorded tool argument;
                # do not reopen the Skill or resolve external links.
                path_key = os.path.normpath(str(cwd / path))
                row = calls.setdefault(call, {"paths": set(), "pre": [], "post": []})
                row["paths"].add(path_key)
                if hook == "PreToolUse":
                    row["pre"].append(stamp)
                elif str(event.get("status", "")).lower() not in {"error", "failed", "failure", "denied", "cancelled", "canceled"}:
                    row["post"].append((stamp, metadata.get("has_tool_response") is True))
        pairs = responses = 0
        for row in calls.values():
            if len(row["paths"]) != 1 or not row["pre"] or not row["post"]:
                continue
            after_pre = [response for stamp, response in row["post"] if stamp >= min(row["pre"])]
            if after_pre:
                pairs += 1
                responses += int(any(after_pre))
        return {"status": "paired_read_hooks" if pairs else "not_observed",
                "matched_read_calls": pairs, "response_observed_calls": responses}
    except (OSError, ValueError, RuntimeError):
        return {"status": "unknown", "reason": "read_evidence_unavailable"}


def readiness(*, host="codex", local_only=False, log_dir=None, session_id=None):
    require_enabled(NATIVE_PLUGIN_ONBOARDING)
    if host != "codex":
        raise ValueError("Only the verified Codex readiness surface is supported.")
    installation = {"status": "not_checked", "reason": "local_only"} if local_only else native_status()
    health = check_health(log_dir, session_id)
    capture = {"user_preference": health.get("user_capture_enabled"),
               "product_enabled": health.get("product_feature_enabled"),
               "effective": health.get("enabled")}
    evidence = task_read_evidence(health)
    # Do not infer current trust from plugin enablement, saved configuration, or
    # a previous task's hook events. The native review UI remains authoritative.
    if installation["status"] in {"available", "not_listed", "unexpected_source"}:
        next_step = "Review the intended local marketplace and install using the documented native flow."
    elif installation["status"] == "installed_disabled":
        next_step = "Review and enable this plugin in the native host if wanted."
    elif installation["status"] in {"unknown", "not_checked"}:
        next_step = "Check the intended Codex host and local marketplace; native plugin state is not verified."
    elif capture["effective"] is not True:
        next_step = "Review the host hooks in /hooks; choose whether to enable capture. Ordinary audit is independent."
    elif evidence["status"] != "paired_read_hooks":
        next_step = "Review the intended hooks in /hooks, read a Skill in this task, then recheck."
    else:
        next_step = "A recent same-task read-hook pair is observed. This is not proof of current hook trust or Agent behavior."
    return {"schema_version": "skilltrace-plugin-readiness/v1", "host": host, "plugin": PLUGIN,
            "marketplace": MARKETPLACE, "installation": installation,
            "hook_trust": {"status": "not_inspected", "review": "Codex /hooks"},
            "capture": capture, "hook_health": health["status"], "task_read_evidence": evidence,
            "next_step": next_step}


def run_status(args):
    result = readiness(host=args.host, local_only=args.local_only, log_dir=args.log_dir, session_id=args.session_id)
    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("Plugin: " + result["installation"]["status"])
        print("Hook trust: " + result["hook_trust"]["status"])
        print("Capture: " + str(result["capture"]["effective"]))
        print("Task evidence: " + result["task_read_evidence"]["status"])
        print(result["next_step"])
    return 0
