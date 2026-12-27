#!/usr/bin/env python3
"""Deterministic offline HTTPS + SQLite DO acceptance with installed Wrangler.

No dependency installs, deployment, remote bindings, account credentials or
external requests. Only temporary fixture secrets and local state are used.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time

WRANGLER_VERSION = "4.169.1"
HOST = "feedback.skilltrace.workers.dev"
DESTINATION = "https://" + HOST + "/v1/reports"
ADMIN = "https://" + HOST + "/v1/admin/reports"
RATE_KEY = "1" * 64
ADMIN_KEY = "2" * 64
FIXTURE_SOURCE = "192.0.2.3"
WORKER_COMPONENTS = ("worker.mjs", "worker-core.mjs", "inbox.mjs")
SOURCE_COMPONENTS = (*WORKER_COMPONENTS, "wrangler.example.jsonc", "fixture.json", "workerd_gate.py")
# Prevent accidental external Node sockets (including notifier/metrics). The
# unmodified Worker has only a local DO binding and no external fetch calls.
NODE_LOOPBACK_ONLY = r"""
const net = require("node:net");
const original = net.Socket.prototype.connect;
const local = new Set(["localhost", "127.0.0.1", "::1", "::ffff:127.0.0.1"]);
net.Socket.prototype.connect = function(...outer) {
  const args = Array.isArray(outer[0]) ? outer[0] : outer;
  const first = args[0];
  let host;
  if (first && typeof first === "object") {
    if (first.path) return original.apply(this, outer);
    host = first.host || first.hostname || "localhost";
  } else if (typeof first === "number") {
    host = typeof args[1] === "string" ? args[1] : "localhost";
  } else if (typeof first === "string") {
    if (!/^\d+$/.test(first)) return original.apply(this, outer);
    host = typeof args[1] === "string" ? args[1] : "localhost";
  } else {
    host = "localhost";
  }
  if (!local.has(host)) {
    const error = new Error("offline gate: non-loopback socket refused");
    error.code = "ENETUNREACH";
    throw error;
  }
  return original.apply(this, outer);
};
"""


class GateFailure(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def hashes(source):
    return {name: hashlib.sha256((source / name).read_bytes()).hexdigest()
            for name in SOURCE_COMPONENTS}


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def isolated_environment(root):
    home = root / "home"
    home.mkdir(mode=0o700)
    guard = root / "loopback-only.cjs"
    guard.write_text(NODE_LOOPBACK_ONLY, encoding="utf-8")
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_CACHE_HOME": str(home / "cache"),
        "TMPDIR": str(root),
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "CI": "1",
        "WRANGLER_SEND_METRICS": "false",
        "WRANGLER_NO_SKILLS_UPDATE_PROMPTS": "true",
        "NODE_OPTIONS": "--require=" + str(guard),
        "NO_PROXY": "127.0.0.1,localhost",
    }


def request(curl, env, port, url, *, body=None, key=None, source=None, timeout=5):
    cmd = [
        curl, "--silent", "--show-error", "--insecure", "--noproxy", "*",
        "--connect-to", f"{HOST}:443:127.0.0.1:{port}",
        "--max-time", str(timeout), "--write-out", "\n%{http_code}", url,
    ]
    if body is not None:
        cmd += ["--header", "Content-Type: application/json", "--data-binary", "@-"]
    if source is not None:
        cmd += ["--header", "CF-Connecting-IP: " + source]
    if key is not None:
        cmd += ["--header", "Authorization: Bearer " + key]
    result = subprocess.run(cmd, input=body, capture_output=True, env=env, timeout=timeout + 2)
    if result.returncode:
        raise GateFailure("loopback HTTPS request failed")
    payload, separator, code = result.stdout.rpartition(b"\n")
    if not separator or not code.isdigit():
        raise GateFailure("invalid loopback HTTP status")
    try:
        return int(code), json.loads(payload)
    except (UnicodeError, ValueError):
        raise GateFailure("invalid loopback JSON response") from None


def closed(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return False
    except OSError:
        return True


@contextlib.contextmanager
def runtime(command, env, root, config, *, enabled, gate, boot_id, stop_id):
    local = json.loads(json.dumps(config))
    local["vars"]["FEEDBACK_ENABLED"] = enabled
    config_path = root / "wrangler.jsonc"
    config_path.write_text(json.dumps(local, indent=2), encoding="utf-8")
    port, inspector = free_port(), free_port()
    while port == inspector:
        inspector = free_port()
    log_path = root / ("workerd-" + boot_id + ".log")
    with log_path.open("wb") as log:
        process = subprocess.Popen([
            *command, "dev", "--config", str(config_path), "--local",
            "--local-protocol", "https", "--ip", "127.0.0.1",
            "--port", str(port), "--inspector-port", str(inspector),
            "--persist-to", str(root / "state"), "--show-interactive-dev-session=false",
        ], cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            start_new_session=True)
        try:
            def ready():
                deadline = time.monotonic() + 35
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        status, value = request(gate.curl, env, port, ADMIN, timeout=1)
                        if status == 401 and value == {"code": "unauthorized"}:
                            return True
                    except (GateFailure, subprocess.TimeoutExpired):
                        pass
                    time.sleep(0.2)
                return False
            gate.check(boot_id, ready)
            yield port
        finally:
            # Signal only the new process group, never other Wrangler sessions.
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)
            # Kill any subordinate process even if the Wrangler leader exited
            # first and the listener was already closed.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and (not closed(port) or not closed(inspector)):
                time.sleep(0.1)
            gate.check(stop_id, lambda: closed(port) and closed(inspector))


class Gate:
    def __init__(self, curl):
        self.curl = curl
        self.rows = []

    def check(self, check_id, operation):
        try:
            if not operation():
                raise GateFailure("assertion failed")
        except (GateFailure, subprocess.TimeoutExpired, OSError, ValueError, KeyError, TypeError):
            self.rows.append({"id": check_id, "status": "fail"})
            raise GateFailure(check_id) from None
        self.rows.append({"id": check_id, "status": "pass"})


def run(source, command, gate):
    original = hashes(source)
    config = json.loads((source / "wrangler.example.jsonc").read_text(encoding="utf-8"))
    fixture = json.loads((source / "fixture.json").read_bytes())
    raw = (source / "fixture.json").read_bytes()
    gate.check("reviewed_local_configuration", lambda:
               set(config) == {"name", "main", "compatibility_date", "workers_dev", "preview_urls",
                               "observability", "vars", "triggers", "durable_objects", "migrations"}
               and config["name"] == "feedback" and config["main"] == "worker.mjs"
               and config["compatibility_date"] == "2026-12-04" and config["workers_dev"] is True
               and config["vars"] == {"FEEDBACK_ENABLED": "0"}
               and config["durable_objects"] == {"bindings": [{"name": "INBOX", "class_name": "FeedbackInbox"}]}
               and config["migrations"] == [{"tag": "v1", "new_sqlite_classes": ["FeedbackInbox"]}]
               and config["triggers"] == {"crons": ["0 3 * * *"]}
               and not config["observability"]["enabled"] and not config["preview_urls"]
               and not any(key in config for key in ("d1_databases", "kv_namespaces", "services", "routes", "route", "account_id")))
    with tempfile.TemporaryDirectory(prefix="skilltrace-feedback-gate-") as folder:
        root = Path(folder)
        for name in WORKER_COMPONENTS:
            shutil.copyfile(source / name, root / name)
        (root / ".dev.vars").write_text(
            f"FEEDBACK_RATE_KEY={RATE_KEY}\nFEEDBACK_ADMIN_KEY={ADMIN_KEY}\n", encoding="utf-8")
        (root / ".dev.vars").chmod(0o600)
        env = isolated_environment(root)
        def wrangler_version():
            value = subprocess.run([*command, "--version"], cwd=root, env=env,
                                   capture_output=True, timeout=15)
            return value.returncode == 0 and value.stdout.strip() == WRANGLER_VERSION.encode("ascii")

        gate.check("pinned_wrangler_version", wrangler_version)
        def socket_guard():
            probe = subprocess.run([command[0], "-e",
                "try { require(\"node:net\").connect(443,\"example.invalid\"); process.exit(1); } catch (e) { process.exit(e.code === \"ENETUNREACH\" ? 0 : 1); }"],
                cwd=root, env=env, capture_output=True, timeout=5)
            return probe.returncode == 0
        gate.check("node_external_socket_guard", socket_guard)
        gate.check("worker_files_byte_identical", lambda: all(
            hashlib.sha256((root / name).read_bytes()).hexdigest() == original[name]
            for name in WORKER_COMPONENTS))

        def post(port, body=raw):
            return request(gate.curl, env, port, DESTINATION, body=body, source=FIXTURE_SOURCE)

        def admin(port, key=ADMIN_KEY):
            return request(gate.curl, env, port, ADMIN, key=key)

        with runtime(command, env, root, config, enabled="0", gate=gate,
                     boot_id="boot_disabled", stop_id="stop_disabled") as port:
            gate.check("disabled_public_admission", lambda: post(port) == (503, {"code": "inbox_unavailable"}))
            gate.check("disabled_admin_readable_empty", lambda: admin(port) == (
                200, {"status": "ok", "reports": [], "next_cursor": None}))
            gate.check("admin_wrong_secret_denied", lambda: admin(port, RATE_KEY) == (
                401, {"code": "unauthorized"}))

        with runtime(command, env, root, config, enabled="1", gate=gate,
                     boot_id="boot_enabled", stop_id="stop_enabled") as port:
            admitted = {}

            def admit():
                code, value = post(port)
                admitted.update(value)
                return (code == 201 and value["report_id"] == fixture["report_id"]
                        and value["status"] == "accepted"
                        and value["schema_version"] == "skilltrace-feedback-receipt/v1"
                        and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",
                                         value["received_at"]) is not None)

            gate.check("canonical_fixture_admitted", admit)
            gate.check("exact_duplicate_same_receipt", lambda: post(port) == (
                200, {**admitted, "status": "already_received"}))
            changed = json.loads(raw)
            changed["report"]["outcome"] = "failed"
            gate.check("tampered_payload_denied", lambda: post(port, canonical(changed)) == (
                400, {"code": "invalid_report"}))
            gate.check("oversize_payload_denied", lambda: post(port, b"x" * 4097) == (
                413, {"code": "payload_too_large"}))
            gate.check("admin_exact_private_report", lambda: admin(port) == (
                200, {"status": "ok", "reports": [{
                    "report_id": fixture["report_id"], "received_at": admitted["received_at"],
                    "report": fixture["report"],
                }], "next_cursor": None}))

            def source_limit():
                for index in range(2, 7):
                    report = {**fixture["report"], "nonce": str(index) * 32}
                    report_id = hashlib.sha256(canonical({"destination": DESTINATION, "report": report})).hexdigest()
                    code, _ = post(port, canonical({"destination": DESTINATION, "report": report, "report_id": report_id}))
                    if code != (201 if index <= 5 else 429):
                        return False
                code, value = admin(port)
                return code == 200 and len(value["reports"]) == 5 and value["next_cursor"] is None

            gate.check("source_admission_limit", source_limit)

        with runtime(command, env, root, config, enabled="1", gate=gate,
                     boot_id="boot_retained", stop_id="stop_retained") as port:
            gate.check("persistent_idempotent_receipt", lambda: post(port) == (
                200, {**admitted, "status": "already_received"}))

            def persisted():
                code, value = admin(port)
                return code == 200 and len(value["reports"]) == 5 and any(
                    row == {"report_id": fixture["report_id"], "received_at": admitted["received_at"],
                            "report": fixture["report"]} for row in value["reports"])

            gate.check("persistent_private_readback", persisted)
        gate.check("original_worker_sources_unchanged", lambda: hashes(source) == original)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wrangler", required=True, type=Path,
                        help="Already installed Wrangler 4.169.1 bin/wrangler.js (a symlink is accepted).")
    parser.add_argument("--node", default="node", help="Node executable (for Wrangler JavaScript entrypoint).")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    source = Path(__file__).resolve().parent
    source_hashes = hashes(source)
    gate = Gate(shutil.which("curl"))
    status = "fail"
    error = None
    try:
        gate.check("local_runner_available", lambda: os.name == "posix" and gate.curl is not None and args.wrangler.is_file())
        wrangler = args.wrangler.resolve()
        # Require the JavaScript entrypoint, not an arbitrary executable.
        node = shutil.which(args.node)
        gate.check("local_node_available", lambda: node is not None and wrangler.suffix in (".js", ".mjs", ".cjs"))
        command = [node, str(wrangler)]
        run(source, command, gate)
        status = "pass"
    except GateFailure as exc:
        error = str(exc)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        error = type(exc).__name__
    receipt = {
        "schema_version": "skilltrace-feedback-workerd-gate/v1",
        "status": status,
        "wrangler_version": WRANGLER_VERSION,
        "source_sha256": source_hashes,
        "checks": gate.rows,
        "error": error,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"Feedback Workerd gate {status.upper()}: "
          f"{sum(row['status'] == 'pass' for row in gate.rows)}/{len(gate.rows)} checks"
          + (f"; blocker={error}" if error else ""))
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
