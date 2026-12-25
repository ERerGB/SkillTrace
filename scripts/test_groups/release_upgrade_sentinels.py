"""Exact-wheel, process-boundary compatibility sentinels (synthetic, no model).

Imported by the existing historical release migration audit. The old process
cooperates with the published turn protocol; this is not native Agent acceptance.
Crash injection is at the existing real lifecycle journal/commit checkpoints.
"""
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import tempfile
import venv

from runtime_routing_extended import Fixture, NAMES, markers, revision


READER = r"""
import json, sys
from pathlib import Path
from skills_auditor.workspace.service import WorkspaceService
from skills_auditor.workspace import routing
service = WorkspaceService(Path(sys.argv[1]))
project = Path(sys.argv[2])
names = json.loads(sys.argv[3])
lease = routing.turn_begin(service, "primary", "codex", sys.argv[4])
assert lease["status"] == "acquired"
selected = {r["installation_id"]: r["resolved_path"] for r in lease["expected"]}
try:
    assert routing.turn_confirm(service, "primary", lease["lease_id"], selected)["status"] == "confirmed"
    def root(name):
        return project / ".agents" / "skills" / name
    # Read the literal active host path again after the barrier, not a cached
    # resolved immutable snapshot. A mixed activation is therefore detectable.
    print(json.dumps([(root(n)/"SKILL.md").read_text() for n in names]), flush=True)
    if sys.stdin.readline() != "continue\n":
        raise RuntimeError("reader barrier not released")
    print(json.dumps([(root(n)/"references/marker.txt").read_text() for n in names]), flush=True)
finally:
    routing.turn_end(service, "primary", lease["lease_id"])
"""

CRASH = r"""
import json, os, signal, sys
from pathlib import Path
from skills_auditor.lifecycle.engine import Manager
root, plan, txid, boundary = Path(sys.argv[1]), json.loads(sys.argv[2]), sys.argv[3], sys.argv[4]
def terminate(name, transaction):
    if name == boundary:
        print("reached:"+name, flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
Manager(root).apply(plan, approve_plan_id=plan["plan_id"], transaction_id=txid, checkpoint=terminate)
raise RuntimeError("fault checkpoint not reached")
"""

STORE = r"""
import json, sys
from pathlib import Path
from skills_auditor.lifecycle.engine import Manager
root = Path(sys.argv[1])
manager = Manager(root)
op = sys.argv[2]
try:
    if op == "seed":
        source, target = root/"source", root/"host"/"skill"
        plan = manager.plan("install", source=source, target=target)
        result = manager.apply(plan, approve_plan_id=plan["plan_id"])
    elif op == "plan":
        result = manager.plan("update", installation_id=sys.argv[3], source=root/"source")
    elif op == "observe":
        installation = manager.get_installation(sys.argv[3])
        tx = manager.inspect_transaction(sys.argv[4])
        result = {"installation": installation, "transaction": tx,
                  "receipts": len(manager.repository.list("receipt"))}
    elif op == "recover":
        result = manager.recover(sys.argv[3], mode="resume", approve_plan_id=sys.argv[4])
    elif op == "verify":
        result = manager.verify(sys.argv[3])
    else:
        raise RuntimeError("unknown operation")
    print(json.dumps(result, sort_keys=True))
finally:
    manager.repository.close()
"""


def _line(process):
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        if not selector.select(timeout=45):
            raise RuntimeError("reader failed to reach explicit process barrier")
        line = process.stdout.readline()
    if not line:
        raise RuntimeError("reader exited before explicit process barrier")
    return json.loads(line)


def run(old, candidate, wheelhouse, check, call, install_exact):
    """Both wheels installed independently; all state is fresh and temporary."""
    with tempfile.TemporaryDirectory(prefix="skilltrace-upgrade-sentinels-") as d:
        root = Path(d).resolve()
        home = root / "home"
        home.mkdir()
        env = {k:v for k,v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TMPDIR","SYSTEMROOT"}}
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home/"config"), XDG_STATE_HOME=str(home/"state"),
                   XDG_DATA_HOME=str(home/"data"), CODEX_HOME=str(home/"codex"),
                   PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONWARNINGS="default::ResourceWarning,default::RuntimeWarning,default::DeprecationWarning,default::FutureWarning",
                   SKILLS_AUDITOR_SKILL_TRACE_CONFIG=str(home/"capture-settings.json"),
                   SKILLS_AUDITOR_LOG_DIR=str(home/"capture"))
        bins = []
        for label, wheel in (("stable", old), ("candidate", candidate)):
            path = root/label
            venv.EnvBuilder(with_pip=True).create(path)
            python, cli = path/"bin/python", path/"bin/skills-audit"
            install_exact(wheel, wheelhouse, python, cli, root, env, check)
            bins.append((python, cli))
        (old_python, old_cli), (new_python, new_cli) = bins

        # Old installed controller seeds the actual old registry and target.
        state = root/"routing"; state.mkdir()
        saved = os.environ.copy()
        try:
            os.environ.clear(); os.environ.update(env)
            f = Fixture(state, old_cli)
        finally:
            os.environ.clear(); os.environ.update(saved)
        src = state/"source"; src.mkdir()
        revision(src, "DEFAULT"); f.source("fixture", src, NAMES)
        project = f.workspace("primary", ["fixture"])
        sibling = f.workspace("sibling", ["fixture"])
        f.deploy("primary", "sibling")
        def ids(cli, name):
            result = json.loads(call([cli, "workspace","--registry-root",f.registry,"verify",name],state,f.environment))
            check("verified "+name+" compatibility binding",result["valid"])
            return {x["installation_id"]:x["version_id"] for x in result["targets"][0]["results"]}
        default_ids = ids(old_cli,"primary")
        sibling_ids = ids(old_cli,"sibling")
        revision(src, "ROUTED")
        plan, path = f.deploy("primary")
        f.bind("primary", plan, path)
        routed_ids = ids(old_cli,"primary")
        check("mixed-version old installed variants differ",routed_ids!=default_ids and routed_ids.keys()==default_ids.keys())
        revision(src, "UNAPPROVED")
        owned = sibling/".agents/skills/user-owned"
        owned.mkdir()
        (owned/"SKILL.md").write_text("user changes must survive")
        def invoke(cli, *args):
            return json.loads(call([cli, "workspace","--registry-root",f.registry,*args], state, f.environment))
        def start(python, turn):
            return subprocess.Popen([str(python), "-c", READER, str(f.registry), str(project),
                                     json.dumps(NAMES), turn], cwd=state, env=f.environment,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def finish(proc):
            proc.stdin.write("continue\n"); proc.stdin.flush()
            refs = _line(proc)
            _, stderr = proc.communicate(timeout=45)
            if proc.returncode:
                raise RuntimeError("reader failed after release")
            from release_log_gate import scan
            if any(not x.get("advisory") for x in scan(stderr.encode())):
                raise RuntimeError("reader emitted blocking diagnostics")
            return refs
        def cleanup(proc):
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=10)
        def receipt_ids():
            code = ("import json,sys; from skills_auditor.lifecycle.engine import Manager; "
                    "m=Manager(sys.argv[1],create=False); "
                    "print(json.dumps(sorted(r['id'] for r in m.repository.list('receipt')))); "
                    "m.repository.close()")
            return json.loads(call([new_python,"-c",code,state/"node"/"managed"],state,f.environment))
        before_receipts = receipt_ids()
        proc = start(old_python, "mixed-stable-reader")
        off = state/"switch-off.json"
        try:
            instruction = _line(proc)
            check("mixed-version stable reader observed old instructions", all(markers(n,"ROUTED")[0] in data for n,data in zip(NAMES,instruction)) and len(instruction)==len(NAMES))
            approved = invoke(new_cli,"routing","plan","primary","off","--plan-out",off)
            check("mixed-version candidate waits for stable reader",invoke(new_cli,"apply",off,"--approve-plan-id",approved["plan_id"])["status"],"pending")
            contender = state/"contender.json"
            old_write = invoke(old_cli, "plan","primary","--plan-out",contender)
            try:
                denied = invoke(old_cli,"apply",contender,"--approve-plan-id",old_write["plan_id"])
            except subprocess.CalledProcessError as error:
                if error.returncode != 3:
                    raise
                denied = json.loads(error.stdout)
            check("mixed-version old writer fenced by pending route",denied.get("status")=="partial" and
                  [t.get("code") for t in denied.get("targets",[])]==["routing_guard_pending"])
            check("mixed-version neither writer commits while old reader holds lease",receipt_ids(),before_receipts)
            check("mixed-version existing active identities remain routed",ids(old_cli,"primary"),routed_ids)
            check("mixed-version stable reader observed old references",finish(proc),[markers(n,"ROUTED")[1] for n in NAMES])
        finally:
            cleanup(proc)
        resumed = invoke(new_cli,"recover",off,"--mode","resume","--approve-plan-id",approved["plan_id"])
        check("mixed-version approved candidate activation completes",resumed["status"],"completed")
        after_receipts = receipt_ids()
        check("mixed-version exactly one new receipt per approved Skill",len(after_receipts)==len(before_receipts)+len(NAMES) and set(before_receipts)<=set(after_receipts))
        repeat = invoke(new_cli,"recover",off,"--mode","resume","--approve-plan-id",approved["plan_id"])
        check("mixed-version recovery repeats same plan without another activation",repeat["status"]=="completed" and repeat["journal"]["plan_id"]==approved["plan_id"])
        check("mixed-version receipt identities unchanged on replay",receipt_ids(),after_receipts)
        check("mixed-version resulting default identities exact",ids(new_cli,"primary"),default_ids)
        check("mixed-version sibling identity unchanged",ids(new_cli,"sibling"),sibling_ids)
        check("mixed-version old unmanaged/user source changes preserved",
              (owned/"SKILL.md").read_text()=="user changes must survive" and all(
                  (src/n/"references/marker.txt").read_text()==markers(n,"UNAPPROVED")[1] and
                  (f.native(sibling,n)/"references/marker.txt").read_text()==markers(n,"DEFAULT")[1] for n in NAMES))
        fresh = start(new_python, "mixed-candidate-reader")
        try:
            rule = _line(fresh)
            check("mixed-version fresh candidate reader sees new active instructions",len(rule)==len(NAMES) and all(markers(n,"DEFAULT")[0] in data for n,data in zip(NAMES,rule)))
            check("mixed-version fresh candidate reader sees new active references",finish(fresh),[markers(n,"DEFAULT")[1] for n in NAMES])
        finally:
            cleanup(fresh)
        check("mixed-version no remaining reader or queued activation",invoke(new_cli,"routing","status","primary")["guard"]["active_readers"]==0 and invoke(new_cli,"routing","status","primary")["guard"]["pending_plan_id"] is None)

        # Real legacy installation -> exact candidate lifecycle update. Hold at
        # two durable boundaries; SIGKILL bypasses exception cleanup entirely.
        for label, boundary, committed in (("pre-activation","step:0:staged",False),
                                           ("post-commit","transaction:committed",True)):
            case = root/label; case.mkdir()
            source = case/"source"; source.mkdir()
            host = case/"host"; host.mkdir()
            target = host/"skill"
            sibling_file = host/"personal.txt"; sibling_file.write_text("personal")
            def write(version):
                (source/"SKILL.md").write_text("rule-"+version)
                (source/"reference.txt").write_text("ref-"+version)
            def contents():
                return [(target/"SKILL.md").read_text(), (target/"reference.txt").read_text()]
            def store(python,*args):
                return json.loads(call([python,"-c",STORE,case,*args],case,env))
            write("old")
            initial = store(old_python,"seed")
            iid = initial["installation_id"]
            check(label+" old wheel installed and bound",contents(),["rule-old","ref-old"])
            write("new")
            planned = store(new_python,"plan",iid)
            txid = "upgrade-"+label
            killed = subprocess.run([str(new_python),"-c",CRASH,str(case),json.dumps(planned),txid,boundary],
                                    cwd=case,env=env,capture_output=True,text=True,timeout=45)
            from release_log_gate import scan
            check(label+" actual candidate SIGKILL at durable boundary",
                  killed.returncode==-signal.SIGKILL and killed.stdout.strip()=="reached:"+boundary and not scan(killed.stderr.encode()))
            observed = store(new_python,"observe",iid,txid)
            check(label+" coherent version at crash boundary",contents(), ["rule-new","ref-new"] if committed else ["rule-old","ref-old"])
            check(label+" durable receipt count before restart",observed["receipts"],2 if committed else 1)
            check(label+" durable transaction receipt agrees with boundary",bool(observed["transaction"]["receipt_id"]),committed)
            check(label+" durable registry version matches public activation boundary",
                  (observed["installation"]["version_id"] != initial["version_id"]),committed)
            recovered = store(new_python,"recover",txid,planned["plan_id"])
            check(label+" restart recovery completed",recovered["status"],"completed")
            check(label+" correct installation identity retained",recovered["installation_id"],iid)
            check(label+" approved new whole Skill active",contents(),["rule-new","ref-new"])
            check(label+" restarted candidate independently verifies binding",store(new_python,"verify",iid)["valid"])
            repeat = store(new_python,"recover",txid,planned["plan_id"])
            check(label+" replay exactly same receipt",repeat["receipt_id"],recovered["receipt_id"])
            final = store(new_python,"observe",iid,txid)
            check(label+" exactly one new durable receipt",final["receipts"],2)
            check(label+" durable state and recovered receipt agree",
                  final["installation"]["version_id"]==recovered["version_id"] and
                  final["transaction"]["receipt_id"]==recovered["receipt_id"])
            check(label+" no collateral mutation",sibling_file.read_text()=="personal" and
                  (source/"SKILL.md").read_text()=="rule-new" and not list(host.glob(".skills-auditor-tx-"+txid+"-*")))
