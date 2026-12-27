"""Bounded, reviewed feedback. No discovery, telemetry or automatic submission."""
import argparse
from datetime import datetime
import hashlib
import hmac
import json
import platform
import re
import ssl
import stat
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Optional

from ._version import __version__
from .features import FEEDBACK_SUBMIT, require_enabled

DESTINATION = "https://feedback.skilltrace.workers.dev/v1/reports"
MAX_BODY = 4096
MAX_NOTE_BYTES = 512
RECEIPT_SCHEMA = "skilltrace-feedback-receipt/v1"
REPORT_SCHEMA = "skilltrace-feedback/v1"
DOMAINS = ("identity", "collection", "package", "evolution", "delivery", "exit", "general")
HOSTS = ("codex", "cursor", "claude-code", "grok", "other", "none")
PLATFORMS = ("windows", "macos", "linux", "other")
COMPONENTS = ("cli", "plugin", "skill", "workspace", "package", "host", "other")
STAGES = ("install", "upgrade", "migration", "verify", "rollback", "runtime", "other")
OUTCOMES = ("blocked", "failed", "partial", "recovered", "question", "other")
CODES = (
    "unsupported_platform", "missing_dependency", "startup_failed",
    "version_mismatch", "stale_entrypoint", "migration_blocked",
    "unrelated_change", "duplicate_installation", "approval_invalid",
    "preservation_failed", "hook_unverified", "network_unavailable",
    "permissions", "rollback_failed", "other",
)
_VERSION = re.compile(r"(?:[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:a[0-9]{1,4}|b[0-9]{1,4}|rc[0-9]{1,4}|\.post[0-9]{1,4}|\.dev[0-9]{1,4})?|unknown)\Z", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_NONCE = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z", re.ASCII)
# This is a conservative structured-report guard, not a general PII detector.
_UNSAFE_NOTE = re.compile(
    r"[\\/@\x00-\x1f\x7f-\x9f]|[\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff\ud800-\udfff]"
    r"|(?:https?|file|ftp|ssh):|(?:password|secret|api[_ -]?key|token|authorization)\s*[:=]"
    r"|(?:bearer\s+|sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{8,})"
    r"|-----BEGIN|(?<![0-9A-Za-z_])[0-9A-Za-z_+=-]{32,}(?![0-9A-Za-z_])"
    r"|(?<![0-9A-Za-z_])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9A-Za-z_])",
    re.IGNORECASE,
)


class FeedbackError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code, message):
    raise FeedbackError(code, message)


def _canonical(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        _fail("invalid_report", "Feedback must contain valid bounded JSON values.")


def _duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail("invalid_report", "Duplicate JSON keys are not allowed.")
        result[key] = value
    return result


def _parse_json(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_BODY:
        _fail("invalid_report", "Feedback JSON exceeds the bounded size.")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_duplicates,
                          parse_constant=lambda unused: _fail(
                              "invalid_report", "Non-finite JSON is not allowed."))
    except (ValueError, UnicodeError, RecursionError) as error:
        if isinstance(error, FeedbackError):
            raise
        _fail("invalid_report", "Feedback is not valid bounded JSON.")


def _version(value):
    return isinstance(value, str) and _VERSION.fullmatch(value) is not None


def _valid_timestamp(value):
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return True
    except ValueError:
        return False


def _categorical(value, allowed):
    return isinstance(value, str) and value in allowed


def _validate_note(note):
    if (not isinstance(note, str) or not note.strip() or note != note.strip()
            or _UNSAFE_NOTE.search(note)):
        _fail("unsafe_note", "Optional note is not permitted; use categorical fields or a redacted short sentence.")
    try:
        valid = len(note.encode("utf-8")) <= MAX_NOTE_BYTES
    except UnicodeError:
        valid = False
    if not valid:
        _fail("unsafe_note", "Optional note exceeds the permitted text size.")


def _validate_payload(report):
    required = {"schema_version", "nonce", "client_version", "previous_version",
                "target_version", "platform", "host", "domain", "component", "stage",
                "outcome", "code"}
    if (not isinstance(report, dict) or not required <= set(report)
            or set(report) - required - {"note"}):
        _fail("invalid_report", "Unexpected or missing feedback fields.")
    if (report["schema_version"] != REPORT_SCHEMA
            or not isinstance(report["nonce"], str) or not _NONCE.fullmatch(report["nonce"])
            or not all(_version(report[key]) for key in ("client_version", "previous_version", "target_version"))):
        _fail("invalid_report", "Feedback schema, nonce or version is invalid.")
    for key, allowed in (("platform", PLATFORMS), ("host", HOSTS), ("domain", DOMAINS), ("component", COMPONENTS),
                         ("stage", STAGES), ("outcome", OUTCOMES), ("code", CODES)):
        if not _categorical(report[key], allowed):
            _fail("invalid_report", "Unsupported categorical feedback field.")
    if "note" in report:
        _validate_note(report["note"])


def _id(report):
    return hashlib.sha256(_canonical({"destination": DESTINATION, "report": report})).hexdigest()


def prepare_feedback(*, stage: str, code: str, outcome: str,
                     component: str = "cli", host: str = "none", domain: str = "general",
                     platform_name: Optional[str] = None, previous_version: str = "unknown",
                     target_version: Optional[str] = None, note: Optional[str] = None):
    """Prepare a local, reviewable report, without reading or changing project state.

    `note` is optional text explicitly provided by the user, not extracted logs,
    paths, prompts or environment variables. The caller must show it verbatim
    for authorization. The guard cannot recognize all personal information.
    """
    if platform_name is None:
        platform_name = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(
            platform.system(), "other")
    report = {"schema_version": REPORT_SCHEMA, "nonce": uuid.uuid4().hex,
              "client_version": __version__, "previous_version": previous_version,
              "target_version": __version__ if target_version is None else target_version,
              "platform": platform_name, "host": host, "domain": domain, "component": component,
              "stage": stage, "outcome": outcome, "code": code}
    if note is not None:
        report["note"] = note
    _validate_payload(report)
    return {"destination": DESTINATION, "report": report, "report_id": _id(report)}


def validate_feedback(envelope):
    if not isinstance(envelope, dict) or set(envelope) != {"destination", "report", "report_id"}:
        _fail("invalid_report", "Unexpected or missing feedback envelope fields.")
    if envelope["destination"] != DESTINATION:
        _fail("invalid_report", "Feedback destination is not the pinned inbox.")
    _validate_payload(envelope["report"])
    report_id = envelope["report_id"]
    if (not isinstance(report_id, str) or not _SHA.fullmatch(report_id)
            or not hmac.compare_digest(_id(envelope["report"]), report_id)):
        _fail("invalid_report", "Feedback content or destination no longer matches its review ID.")
    body = _canonical(envelope)
    if len(body) > MAX_BODY:
        _fail("invalid_report", "Feedback exceeds the bounded size.")
    return body


def read_feedback(path):
    try:
        if not stat.S_ISREG(Path(path).stat().st_mode):
            _fail("invalid_report", "Feedback input must be a regular file.")
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BODY + 1)
    except OSError:
        _fail("invalid_report", "Cannot read the selected feedback report.")
    value = _parse_json(raw)
    validate_feedback(value)
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(body):
    # No environment proxy, redirection, credentials, cookies, logs or retries.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(),
                                         urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(DESTINATION, data=body, method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "SkillTrace-Feedback/1",
    })
    try:
        with opener.open(request, timeout=10) as response:
            if response.status not in (200, 201):
                _fail("submission_failed", "The inbox did not acknowledge this report.")
            return response.read(MAX_BODY + 1)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 429:
            _fail("rate_limited", "The inbox rate limit was reached. Keep the report and retry only on request.")
        _fail("submission_failed", "The inbox did not acknowledge this report.")
    except (OSError, ValueError, urllib.error.URLError) as error:
        if isinstance(error, FeedbackError):
            raise
        _fail("submission_unknown", "Delivery is unconfirmed. Keep this exact report; do not create a second report.")


def submit_feedback(envelope, *, approved_report_id: str):
    """Submit only the explicitly reviewed envelope to the pinned destination.

    Successful receipt is not evidence a maintainer resolved the difficulty.
    A timeout or malformed receipt is uncertain; keep the original report ID.
    """
    require_enabled(FEEDBACK_SUBMIT)
    body = validate_feedback(envelope)
    if (not isinstance(approved_report_id, str)
            or not _SHA.fullmatch(approved_report_id)
            or not hmac.compare_digest(envelope["report_id"], approved_report_id)):
        _fail("approval_required", "Submission requires approval of the exact displayed report ID and destination.")
    try:
        receipt = _parse_json(_request(body))
    except FeedbackError as error:
        if error.code == "invalid_report":
            _fail("submission_unknown", "Inbox receipt is invalid; keep the original report ID.")
        raise
    if (not isinstance(receipt, dict)
            or set(receipt) != {"schema_version", "report_id", "received_at", "status"}
            or receipt["schema_version"] != RECEIPT_SCHEMA
            or receipt["report_id"] != envelope["report_id"]
            or not _categorical(receipt["status"], ("accepted", "already_received"))
            or not _valid_timestamp(receipt["received_at"])):
        _fail("submission_unknown", "Inbox receipt is invalid; keep the original report ID.")
    return receipt


def main(argv, prog="skilltrace feedback"):
    parser = argparse.ArgumentParser(prog=prog, description="Prepare local, reviewed feedback or submit an exact approved report.")
    commands = parser.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview", help="Print a bounded local report; no network or file writes.")
    preview.add_argument("--stage", choices=STAGES, required=True)
    preview.add_argument("--code", choices=CODES, required=True)
    preview.add_argument("--outcome", choices=OUTCOMES, required=True)
    preview.add_argument("--domain", choices=DOMAINS, default="general")
    preview.add_argument("--component", choices=COMPONENTS, default="cli")
    preview.add_argument("--host", choices=HOSTS, default="none")
    preview.add_argument("--platform", dest="platform_name", choices=PLATFORMS)
    preview.add_argument("--previous-version", default="unknown")
    preview.add_argument("--target-version")
    preview.add_argument("--note", help="Optional user-authored, redacted short sentence; never paste logs or prompts.")
    send = commands.add_parser("send", help="Submit only a locally reviewed report to the pinned inbox.")
    send.add_argument("report_file", type=Path)
    send.add_argument("--approve-report-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "preview":
            fields = vars(args).copy()
            fields.pop("command")
            result = prepare_feedback(**fields)
        else:
            result = submit_feedback(read_feedback(args.report_file), approved_report_id=args.approve_report_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except FeedbackError as error:
        print(f"error [{error.code}]: {error}", file=sys.stderr)
        return 2
