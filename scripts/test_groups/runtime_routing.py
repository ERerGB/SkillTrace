"""Fixed-model synthetic routing acceptance through the candidate installed CLI.

Optional App Server probes use an explicit structured native Skill selection,
fresh ephemeral threads and read-only tools. No upstream Skill is executed.
"""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import tempfile
import shutil
import venv


NAME = "routing-receipt-fixture"
MARKERS = {"default": "RECIPE-QA-DEFAULT-741", "routed": "RECIPE-QA-ROUTED-982"}


class App:
    def __init__(self, project, model, effort):
        self.project, self.model, self.effort = project, model, effort
        env = dict(os.environ)
        for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE", "CODEX_API_KEY"):
            env.pop(key, None)
        self.staging_login = os.environ.get("SKILLTRACE_STAGING_API_LOGIN") == "1"
        self.auth_home = None
        if self.staging_login:
            if not os.environ.get("OPENAI_API_KEY"):
                raise RuntimeError("Dedicated staging API auth unavailable")
            # Never reuse or modify the operator's personal Codex home.
            self.auth_home = tempfile.mkdtemp(prefix="skilltrace-staging-api-")
            env["CODEX_HOME"] = self.auth_home
        self.proc = subprocess.Popen(
            ["codex", "app-server", "--disable", "hooks", "--disable", "plugins",
             "--disable", "apps", "-c", 'approval_policy="never"', "-c", 'sandbox_mode="read-only"'],
            cwd=project, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", bufsize=1)
        self.events, self.id = queue.Queue(), 0
        def read():
            for line in self.proc.stdout:
                try:
                    self.events.put(json.loads(line))
                except ValueError:
                    pass
            self.events.put(None)
        threading.Thread(target=read, daemon=True).start()

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()
        if self.auth_home:
            shutil.rmtree(self.auth_home)

    def authenticate_staging(self, deadline):
        if self.staging_login:
            # The secret stays in the private staging process/RPC; do not log it.
            login = self.call("account/login/start", {"type":"apiKey","apiKey":os.environ["OPENAI_API_KEY"]}, deadline)
            if login.get("type") != "apiKey":
                raise RuntimeError("Dedicated staging API login rejected")

    def send(self, payload):
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def event(self, deadline):
        if time.monotonic() >= deadline:
            raise TimeoutError("App Server event deadline")
        event = self.events.get(timeout=max(0.01, deadline-time.monotonic()))
        if event is None:
            raise RuntimeError("App Server ended")
        # No consent to execute a server-initiated approval or tool request.
        if "method" in event and "id" in event:
            self.send({"id": event["id"], "error": {"code": -32000, "message": "No approval in routing fixture"}})
        return event

    def call(self, method, params, deadline, observed=None):
        self.id += 1
        request_id = self.id
        self.send({"id": request_id, "method": method, "params": params})
        while True:
            event = self.event(deadline)
            if event.get("id") == request_id and "method" not in event:
                if "error" in event:
                    raise RuntimeError("App Server request rejected: " + method)
                return event["result"]
            if observed is not None:
                observed.append(event)

    def probe(self, marker):
        deadline = time.monotonic() + 120
        self.call("initialize", {"clientInfo": {"name": "skilltrace-routing-test", "version": "1"}}, deadline)
        self.send({"method": "initialized"})
        self.authenticate_staging(deadline)
        catalog = self.call("skills/list", {"cwds": [str(self.project)], "forceReload": True}, deadline)
        native = self.project / ".agents/skills" / NAME / "SKILL.md"
        found = [s for d in catalog["data"] for s in d["skills"] if s["name"] == NAME and s["enabled"]
                 and Path(s["path"]).resolve() == native.resolve()]
        if len(found) != 1:
            return {"native_selection": False, "effective_model": None, "effective_effort": None,
                    "read_marker": False, "answer_marker": False}
        selected = found[0]
        thread = self.call("thread/start", {"cwd": str(self.project), "model": self.model,
            "ephemeral": True, "sandbox": "read-only", "approvalPolicy": "never",
            "config": {"model_reasoning_effort": self.effort}}, deadline)
        observations = []
        start = self.call("turn/start", {"threadId": thread["thread"]["id"], "model": self.model,
            "effort": self.effort, "approvalPolicy": "never", "input": [
                {"type": "text", "text": "Use the selected Skill to read its receipt reference and return only the marker. Do not use the network or modify files."},
                {"type": "skill", "name": NAME, "path": selected["path"]}]}, deadline, observations)
        turn_id = start["turn"]["id"]
        while not any(e.get("method") == "turn/completed" and
                      e.get("params", {}).get("turn", {}).get("id") == turn_id for e in observations):
            observations.append(self.event(deadline))
        items = [e.get("params", {}).get("item", {}) for e in observations if e.get("method") == "item/completed"
                 and e.get("params", {}).get("turnId") == turn_id]
        commands = [i for i in items if i.get("type") == "commandExecution"]
        answers = [i.get("text", "") for i in items if i.get("type") == "agentMessage"]
        rerouted = any(e.get("method", "").lower() == "model/rerouted" for e in observations)
        completed = next(e["params"]["turn"]["status"] for e in observations
            if e.get("method") == "turn/completed" and e.get("params", {}).get("turn", {}).get("id") == turn_id)
        reference = native.parent / "references/marker.txt"
        def exact_read(item):
            for action in item.get("commandActions", []):
                if action.get("type") == "read" and action.get("path"):
                    path = Path(action["path"])
                    if not path.is_absolute():
                        path = Path(item.get("cwd") or self.project) / path
                    if path.resolve() == reference.resolve():
                        return True
            # Some app-server tools do not classify a shell read. Require the
            # actual selected native/canonical path in that tool's command.
            command = str(item.get("command", ""))
            return (any(str(path) in command for path in (reference, reference.resolve()))
                    or (Path(item.get("cwd") or self.project).resolve() == self.project
                        and str(reference.relative_to(self.project)) in command))
        return {"native_selection": True, "effective_model": thread.get("model"),
                "effective_effort": thread.get("reasoningEffort"), "known_model_reroute": rerouted,
                "read_marker": any(exact_read(i) and marker in
                    str(i.get("aggregatedOutput", "")) and i.get("exitCode") == 0 for i in commands),
                "answer_marker": bool(answers and answers[-1].strip() == marker),
                "turn_status": completed}


def exercise(report, root, cli, model=None, effort="low"):
    root = Path(root).resolve()
    project, sibling, source = (root / n for n in ("project", "sibling", "source"))
    for p in (project, sibling, source):
        p.mkdir()
    home = root / "fixture-home"
    home.mkdir()
    registry = root / "registry"
    cli_env = dict(os.environ, HOME=str(home))
    def call(*args, expected=0):
        result = subprocess.run([str(cli), "workspace", "--registry-root", str(registry), *map(str, args)],
            cwd=root, env=cli_env, text=True, capture_output=True, timeout=45)
        if result.returncode != expected:
            raise RuntimeError("Unexpected fixture CLI exit")
        return json.loads(result.stdout)
    def apply(plan, file):
        return call("apply", file, "--approve-plan-id", plan["plan_id"])
    skill = source / NAME
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: "+NAME+"\ndescription: Read a synthetic receipt marker for an isolated test.\n---\nRead the receipt with the read-only shell command `cat .agents/skills/routing-receipt-fixture/references/marker.txt` from the project root, and report its exact marker.\n")
    ref = skill / "references/marker.txt"
    ref.write_text(MARKERS["default"])
    for label, path in (("primary", project), ("sibling", sibling)):
        declared = path / "declaration.json"
        declared.write_text(json.dumps({"schema_version": "skills-auditor-workspace-declaration/v1",
                                           "baseline": ["fixture"], "platforms": ["codex"]}))
        if label == "primary":
            call("environment", "add", "qa", "--provider", "local", "--generation", "qa-v1", "--state-dir", root/"node")
            call("source", "add", "fixture", "--root", source, "--kind", "local", "--include", NAME,
                 "--entry", NAME+"="+NAME, "--platform", "codex")
        call("register", label, "--environment", "qa", "--path", path, "--declaration", declared)
    file = root/"default.json"
    baseline = call("plan", "primary", "sibling", "--plan-out", file)
    report.check("approved-default", "completed", apply(baseline, file)["status"])
    ref.write_text(MARKERS["routed"])
    file = root/"routed.json"
    routed = call("plan", "primary", "--plan-out", file)
    report.check("approved-route", "completed", apply(routed, file)["status"])
    bind=call("routing", "bind", "primary", file, "--approve-plan-id", routed["plan_id"])
    ids = [b["installation_id"] for b in bind["bindings"]]
    report.check("bind-on", "on", bind["mode"])
    ref.write_text("UNREVIEWED-THIRD")
    def local_marker(path):
        return (path/".agents/skills"/NAME/"references/marker.txt").read_text()
    for stage, mode, marker in (("routed-initial", "on", MARKERS["routed"]), ("default-restored", "off", MARKERS["default"]), ("routed-restored", "on", MARKERS["routed"])):
        report.scenario = stage
        current = local_marker(project)
        file = root/"switch.json"
        plan = call("routing", "plan", "primary", mode, "--plan-out", file)
        report.check("preview-no-write", current, local_marker(project))
        report.check("wrong-approval-denied", "workspace_approval", call("apply", file, "--approve-plan-id", "wrong", expected=3)["code"])
        report.check("approved-switch", "completed", apply(plan, file)["status"])
        state = call("routing", "status", "primary")
        report.check("effective-mode", mode, state["mode"])
        report.check("stable-installation-ids", ids, [b["installation_id"] for b in state["bindings"]])
        report.check("native-path-reference", marker, local_marker(project))
        report.check("sibling-independent", MARKERS["default"], local_marker(sibling))
        if model:
            app = App(project, model, effort)
            try:
                result = app.probe(marker)
            finally:
                app.close()
            report.check("app-server-native-selection", True, result["native_selection"])
            report.check("app-server-model-config", model, result["effective_model"])
            report.check("app-server-effort-config", effort, result["effective_effort"])
            report.check("app-server-no-known-reroute", False, result.get("known_model_reroute"))
            report.check("app-server-exact-reference-read", True, result["read_marker"])
            report.check("app-server-answer", True, result["answer_marker"])
            report.check("app-server-turn", "completed", result["turn_status"])
    report.check("unreviewed-source-preserved", "UNREVIEWED-THIRD", ref.read_text())


def run(report, root, wheel, model=None, effort="low", unverified=RuntimeError):
    if model:
        try:
            auth = subprocess.run(["codex", "login", "status"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            raise unverified("Codex App Server unavailable")
        if auth.returncode or "Logged in using ChatGPT" not in auth.stdout + auth.stderr:
            raise unverified("Existing ChatGPT Codex login required")
    root = Path(root).resolve()
    env = root / "wheel-env"
    venv.EnvBuilder(with_pip=True).create(env)
    subprocess.run([str(env/"bin/pip"), "install", "--disable-pip-version-check", str(wheel)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    exercise(report, root, env/"bin/skills-audit", model, effort)
