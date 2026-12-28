"""Actions step shell. Keep raw Git events out of logs, artifacts and the checkout."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import threading

PREFIX = "ST_GIT_TRACE_V1 "
TARGET = re.compile(r"ERerGB/(?:SkillTrace|skills-auditor)(?:\.git)?/?", re.I)


def endpoint(event):
    """Use the actual child transport, never a URL in a command or origin config."""
    kind = event["child_class"]
    argv = event.get("argv", [])
    if kind == "transport/file":
        return "local"
    if kind in ("remote-https", "remote-http") and argv:
        match = re.fullmatch(r"https?://(?:[^/@]+@)?github\.com/(.+)", argv[-1], re.I)
        return kind if match and TARGET.fullmatch(match[1]) else "other"
    if kind == "transport/ssh" and len(argv) >= 2:
        command = shlex.split(argv[-1])
        if (argv[-2].lower() in ("git@github.com", "github.com") and len(command) == 2
                and command[0] == "git-upload-pack" and TARGET.fullmatch(command[1].lstrip("/"))):
            return kind
        return "other"
    return "unknown"


class Trace:
    def __init__(self):
        self.sessions = {}
        self.invalid = False

    def consume(self, line):
        try:
            obj = json.loads(line)
            sid, event = obj["sid"], obj["event"]
            if not isinstance(sid, str) or not sid or len(self.sessions) > 50000:
                self.invalid = True
                return
            state = self.sessions.setdefault(sid, {})
            if event == "start":
                state["time"] = obj["time"]
                for probe in ("child", "isolated"):
                    if obj.get("argv", [])[1:] == ["-c", "skilltrace.probe=" + probe, "version"]:
                        state["probe"] = probe
            elif event == "cmd_name":
                state["cmd"] = obj["name"]
            elif event == "child_start" and obj.get("child_class", "").startswith(("remote-", "transport/")):
                state.setdefault("targets", set()).add(endpoint(obj))
            elif event == "exit":
                state["code"] = obj["code"]
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            self.invalid = True  # Never echo malformed raw events.

    def summary(self):
        counts = dict(fetch=0, local=0, other=0, failed=0, unknown=0)
        clones, probes = [], set()
        for sid, state in self.sessions.items():
            cmd = state.get("cmd")
            if cmd == "version" and state.get("probe") and state.get("code") == 0:
                probes.add(state["probe"])
            if cmd not in ("clone", "fetch"):
                continue
            targets = state.get("targets", set())
            target = next(iter(targets)) if len(targets) == 1 else "unknown"
            if "code" not in state or not state.get("time"):
                counts["unknown"] += 1
            elif state["code"] != 0:
                counts["failed"] += 1
            elif target in ("remote-https", "remote-http", "transport/ssh"):
                if cmd == "clone":
                    clones.append(dict(id=hashlib.sha256(sid.encode()).hexdigest(),
                                       start=state["time"], transport=target))
                else:
                    counts["fetch"] += 1
            elif cmd == "clone":
                counts[target] += 1
        return dict(ok="child" in probes and not self.invalid and len(clones) <= 32,
                    probe="child" in probes, isolated="isolated" in probes,
                    clones=clones[:32], **counts)


def drain(stream, trace):
    with stream:
        for line in stream:
            trace.consume(line)


def execute(script, env, folder):
    # A real Git command in a grandchild checks propagation without network traffic.
    subprocess.run([sys.executable, "-I", "-c",
                    "import subprocess; subprocess.run(['git','-c','skilltrace.probe=child','version'],"
                    "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"], env=env, check=False)
    if os.name == "nt":
        # Match the Actions pwsh custom-shell prologue and exit semantics.
        ps = folder / "step.ps1"
        ps.write_text("$ErrorActionPreference = 'stop'\n" + script.read_text(encoding="utf-8-sig") +
                      "\nif ((Test-Path -LiteralPath variable:\\LASTEXITCODE)) { exit $LASTEXITCODE }\n",
                      encoding="utf-8")
        command = ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(ps)]
    else:
        command = ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", str(script)]
    return subprocess.run(command, env=env).returncode


def run(scope, script):
    trace = Trace()
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as directory:
        folder = Path(directory).resolve()
        path = folder / "events"
        env = dict(os.environ, GIT_TRACE2_EVENT=path.as_posix())
        if os.name == "nt":
            # No POSIX FIFO on Windows. Use the isolated ephemeral runner temp
            # directory only. Remove it before emitting any receipt.
            path.touch(mode=0o600)
            code = execute(script, env, folder)
            drain(path.open("rb"), trace)
        else:
            os.mkfifo(path, 0o600)
            # Keep an independent writer open between Git processes.
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            with path.open("wb") as keepalive:
                os.set_blocking(fd, True)
                reader = threading.Thread(target=drain, args=(os.fdopen(fd, "rb"), trace), daemon=True)
                reader.start()
                code = execute(script, env, folder)
            reader.join(timeout=5)
            if reader.is_alive():
                trace.invalid = True
    receipt = dict(run=os.getenv("GITHUB_RUN_ID"), attempt=os.getenv("GITHUB_RUN_ATTEMPT"),
                   job=os.getenv("GITHUB_JOB"), scope=scope, **trace.summary())
    print(PREFIX + json.dumps(receipt, separators=(",", ":")), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], Path(sys.argv[2])))
