#!/usr/bin/env python3
"""Generate bilingual support evidence for one exact CI candidate.

Never promote an older/different wheel's host test into current support.
The existing release summary remains the prerequisite; this report exposes
its verified limits and binds the mixed-wrapper and native transport lanes.
"""
import argparse
import ast
from email.parser import BytesParser
import hashlib
import json
import platform
import sys
from pathlib import Path
from zipfile import ZipFile

from compatibility_inventory import LEDGER, ROOT
from compatibility_contract import source_names
from compatibility_plugin_matrix import WRAPPER, checked_history, classify

WINDOWS_REQUIRED = {
    "console-script-version": 0, "brand-alias-version": 0,
    "brand-alias-audit": 0, "audit": 0, "discovery": 0, "capture-status": 0,
    "capture-check": 0, "feedback-offline-preview": 0,
    "feedback-disabled-send-refusal": 3, "feedback-unapproved-send-refusal": 2,
    "managed-plan-refusal": 3, "workspace-registry-refusal": 3,
    "metadata-write-refusal": 3, "capture-enable-refusal": 3,
    "resource-scope-refusal": 3, "no-managed-effects": None,
}
STATUS_LABELS = {
    "supported_verified": ("Verified in stated scope", "已验证（仅注明范围）"),
    "supported_unverified": ("Documented, candidate unverified", "有说明，候选实测未知"),
    "limited": ("Limited", "有限支持"),
    "experimental": ("Experimental", "实验"),
    "deprecated": ("Deprecated", "已弃用"),
    "unsupported": ("Unsupported", "不支持"),
    "deferred": ("Deferred", "暂停"),
    "unknown": ("Unknown", "未知"),
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_mixed(report, identity, history, wrapper_digest):
    if (report["status"] != "PASS_BOUNDED" or report["candidate_commit"] != identity["commit"] or
            report["candidate_version"] != identity["version"] or
            report["candidate_wheel_sha256"] != identity["wheel_sha256"]):
        raise ValueError("mixed wrapper evidence is not bound to candidate")
    pins = [{"version":x["version"],"sha256":x["wheel_sha256"]} for x in history]
    if report["historical_wheels"] != pins:
        raise ValueError("mixed wrapper history differs from pinned matrix")
    indexed={x["version"]:x for x in history}
    expected={(w,c,p,u) for w,c in ([(label,"candidate") for label in indexed]+
                                   [("candidate",label) for label in indexed]+[("candidate","candidate")])
              for p,u in ((1,1),(0,1),(1,0))}
    actual=set()
    for row in report["rows"]:
        key=(row["wrapper_source"],row["core"],row["product"],row["capture"])
        want=wrapper_digest if key[0]=="candidate" else indexed[key[0]]["plugin_wrapper_sha256"]
        if key in actual or row["wrapper_sha256"]!=want or classify(row,indexed)["status"]!="PASS_BOUNDED" or row["status"]!="PASS_BOUNDED":
            raise ValueError("mixed wrapper control missing, duplicated, or failed")
        actual.add(key)
    if actual!=expected:
        raise ValueError("mixed wrapper coverage is incomplete")


def checked_launch(report, identity, history):
    indexed={x["version"]:x for x in history}
    expected={}
    for product,capture in ((1,1),(0,1),(1,0)):
        expected["intended-"+str(product)+str(capture)]=("candidate",product,capture,int(product and capture),"none",identity["commit"])
    for product in (1,0):
        expected["stale-0144-"+str(product)]=("0.14.4",product,1,product,"none",identity["commit"])
        expected["stale-0120-"+str(product)]=("0.12.0",product,1,0,"missing_feature_module",identity["commit"])
    for capture in (1,0):
        expected["legacy-wrapper-stale-0120-"+str(capture)]=("0.12.0",0,capture,capture,"none",indexed["0.12.0"]["source_commit"])
    rows={row["case"]:row for row in report["shipped_launch_controls"]}
    if len(rows)!=len(report["shipped_launch_controls"]) or set(rows)!=set(expected):
        raise ValueError("shipped launch control coverage is incomplete")
    for name,spec in expected.items():
        core,product,capture,logs,stderr,commit=spec
        row=rows[name]
        version=identity["version"] if core=="candidate" else core
        digest=identity["wheel_sha256"] if core=="candidate" else indexed[core]["wheel_sha256"]
        wanted={"core":core,"product":product,"capture":capture,"log_lines":logs,"stderr_category":stderr,
                "wrapper_commit":commit,"resolved_core_version":version,"resolved_core_wheel_sha256":digest,
                "origin":"installed-wheel" if core=="candidate" else "marketplace-source",
                "interpreter_matches":True,"origin_matches":True,"core_matches":True,
                "fixture_unchanged":True,"exit":0,"status":"PASS_BOUNDED"}
        if any(row.get(k)!=v for k,v in wanted.items()):
            raise ValueError("shipped launch provenance differs: "+name)


def checked_windows(receipt, candidate, identity):
    if candidate != identity or receipt["status"]!="passed" or receipt["platform"]!="win32" or receipt["wheel"]["sha256"]!=identity["wheel_sha256"]:
        raise ValueError("native Windows receipt does not bind exact candidate")
    checks={x["name"]:x for x in receipt["checks"]}
    if len(checks)!=len(receipt["checks"]) or not all(x["passed"] for x in checks.values()):
        raise ValueError("native Windows check failed or duplicated")
    for name,exit_code in WINDOWS_REQUIRED.items():
        if name not in checks or checks[name].get("exit_code")!=exit_code:
            raise ValueError("native Windows capability/refusal evidence incomplete: "+name)


def build(evidence, summary, commit, require_platform=True):
    if summary["status"]!="PASS" or summary["commit"]!=commit:
        raise ValueError("release contract summary missing or wrong commit")
    identity={k:summary[k] for k in ("version","commit","wheel_sha256")}
    dist=evidence/"release-docs-and-distribution-evidence"/"candidate"
    wheel=dist/("skills_auditor-"+identity["version"]+"-py3-none-any.whl")
    if sha(wheel)!=identity["wheel_sha256"]:
        raise ValueError("support matrix candidate wheel mismatch")
    with ZipFile(wheel) as z:
        metadata=BytesParser().parsebytes(z.read(next(p for p in z.namelist() if p.endswith(".dist-info/METADATA"))))
        has_windows_boundary="skills_auditor/platform_support.py" in z.namelist()
        has_claude_project_inventory="skills_auditor/claude_project_prompt.py" in z.namelist()
        retention=ast.parse(z.read("skills_auditor/lifecycle/retention.py"))
        unconditional_posix_lock=any(isinstance(n,ast.Import) and any(a.name=="fcntl" for a in n.names) for n in retention.body)
    history=checked_history()
    wrapper_sha=sha(ROOT/WRAPPER)
    mixed=read(evidence/"release-migration-ubuntu-latest"/"compatibility-plugin-matrix.json")
    checked_mixed(mixed,identity,history,wrapper_sha)
    checked_launch(mixed,identity,history)
    native=read(evidence/"release-native-transport"/"native-transport.json")
    if native["status"]!="PASS" or native["candidate_version"]!=identity["version"] or native["wheel_sha256"]!=identity["wheel_sha256"]:
        raise ValueError("native transport evidence does not bind exact candidate")
    os_lanes={}
    evidence_paths=["release-native-transport/native-transport.json",
                    "release-migration-ubuntu-latest/compatibility-plugin-matrix.json"]
    for name in ("ubuntu-latest","macos-latest"):
        row=read(evidence/("release-migration-"+name)/"migration.json")
        if row["status"]!="PASS" or row["release_readiness"]!="PASS" or row["candidate_commit"]!=commit or row["candidate_sha256"]!=identity["wheel_sha256"]:
            raise ValueError("OS migration lane not bound to candidate: "+name)
        evidence_paths.append("release-migration-"+name+"/migration.json")
        platform_relative="release-migration-"+name+"/support-platform.json"
        platform_path=evidence/platform_relative
        observed=None
        if platform_path.exists():
            observed=read(platform_path)
            evidence_paths.append(platform_relative)
            if observed["candidate"]!=identity or observed["system"]!=("Linux" if name=="ubuntu-latest" else "Darwin") or not observed["machine"] or not observed["python"].startswith("3.12."):
                raise ValueError("platform receipt does not bind exact OS/candidate: "+name)
        elif require_platform:
            raise ValueError("exact platform architecture receipt missing: "+name)
        os_lanes[name]={"migration":"PASS","python_tested":"3.12","platform_receipt":observed,
                        "scope":"isolated installed CLI and synthetic state"}
    native_win=evidence/"release-windows-native"
    windows=None
    if (native_win/"windows-native.json").exists():
        windows=read(native_win/"windows-native.json")
        checked_windows(windows,read(native_win/"candidate-wheel.json"),identity)
        evidence_paths.extend(["release-windows-native/windows-native.json","release-windows-native/candidate-wheel.json"])
    elif has_windows_boundary:
        raise ValueError("candidate advertises native Windows boundary but lacks exact Windows evidence")
    names=source_names(ROOT)
    rows=[]
    def add(id,status,en,zh,proof):
        if status not in STATUS_LABELS:
            raise ValueError("unknown status")
        rows.append({"id":id,"status":status,"scope_en":en,"scope_zh":zh,"evidence":proof})
    add("python-source-unit","supported_verified","Python 3.9–3.14 source unit lanes; not each OS/runtime pair","Python 3.9–3.14 源码单测；不代表所有系统与版本组合","required release summary")
    for lane,name,display in (("ubuntu-latest","linux-cli","Ubuntu"),("macos-latest","macos-cli","macOS")):
        platform_row=os_lanes[lane]["platform_receipt"]
        architecture=platform_row["machine"] if platform_row else "architecture unverified"
        add(name,"supported_verified",f"{display} {architecture} Python 3.12 installed, local POSIX synthetic state upgrade and recovery",
            f"{display} {architecture} Python 3.12 实包、POSIX 本地合成状态升级及恢复","release-migration-"+lane)
    add("other-filesystems-architecture","unknown","Other Linux distros, network filesystems, WSL-specific and architecture-specific parity not established","其他 Linux 发行版、网络文件系统、WSL 专项及其他架构尚未验证","no exact candidate evidence")
    if windows:
        add("native-windows-inspection-feedback","limited","Exact native Windows "+windows["python"]+" read-only inspection and offline Feedback preview; no managed mutations","精确 Windows 原生 Python "+windows["python"]+" 只读检查和离线 Feedback 预览；不支持受管写入","release-windows-native")
        add("native-windows-managed","unsupported","Managed transactions, snapshot mutation and rollback denied; Feedback requires separate consent","受管事务、快照写入、回滚拒绝；Feedback 另需同意","release-windows-native")
    else:
        status="unsupported" if unconditional_posix_lock else "unknown"
        add("native-windows-inspection-feedback",status,
            "No exact Windows receipt for this candidate; published 0.15.0 has POSIX fcntl startup incompatibility. Separate #109 evidence is not this build.",
            "本候选无精确 Windows 收据；已发布 0.15.0 有 POSIX fcntl 启动不兼容；#109 独立证据不属于此构建",
            "current unconditional POSIX lock import and known published boundary" if unconditional_posix_lock else "candidate native Windows unverified")
        add("native-windows-managed","unsupported","No native Windows managed writes or rollback promise","不承诺 Windows 原生受管写入或回滚","no exact candidate evidence")
    add("wsl","supported_unverified","Use Linux CLI and Linux filesystem semantics; Windows-mounted filesystem parity not established","使用 Linux CLI 与 Linux 文件系统语义；未验证 Windows 挂载文件系统的受管兼容","documented migration boundary, no WSL-specific receipt")
    add("codex-native-transport","supported_verified","Exact pinned Codex "+native["codex"]+" deterministic local native transport; no real provider inference or semantic result","精确 Codex "+native["codex"]+" 确定性本地原生传输；无真实模型推理或语义结论","release-native-transport")
    for host in ("claude-code","cursor-cli","deepseek-harness","grok","remote-environment"):
        add(host,"supported_unverified","Existing integration surface; no evidence here binds the full native workflow of this host to this exact candidate","已有集成入口；这里没有把该宿主完整原生工作流绑定到本候选的证据","historical test groups; do not substitute earlier wheel")
    claude_components={}
    if has_claude_project_inventory:
        plugin=ROOT/"plugins/skill-trace-claude"
        claude_components={"claude_project_plugin_version":read(plugin/".claude-plugin/plugin.json")["version"],
                           "claude_project_manifest_sha256":sha(plugin/".claude-plugin/plugin.json"),
                           "claude_project_hook_sha256":sha(plugin/"hooks/hooks.json"),
                           "claude_project_skill_sha256":sha(plugin/"skills/skill-trace/SKILL.md")}
        evidence_paths.append("release-logs-smoke/smoke-log.json")
        add("claude-project-inventory","limited","Exact installed candidate shipped hook command and scoped synthetic parent/child inventory; native Claude dispatch, user trust and model response remain unverified",
            "精确候选实包的随附钩子命令和合成父子项目盘点范围；Claude 原生触发、用户信任和模型回答仍未验证","release-logs-smoke; no native Claude semantic evidence")
    add("plugin-mixed-capture","limited","Synthetic hook/core combinations: older hook + candidate core supported in scope; candidate hook + 0.12–0.14.3 core cannot capture, upgrade core first","合成 Hook/核心组合：旧 Hook 搭配候选核心有限通过；候选 Hook 搭配 0.12–0.14.3 核心不采集，先升级核心","release-migration-ubuntu-latest/compatibility-plugin-matrix.json")
    add("plugin-shipped-launch-provenance","limited","Isolated shipped command tests bind PATH interpreter and resolved core; stale marketplace checkout can override terminal core. Old cached wrapper + old core may ignore a new terminal product flag. No native host dispatch inferred.","隔离实测 shipped command 的 PATH 解释器与实际核心；旧 marketplace checkout 可覆盖终端核心，旧缓存 Hook + 旧核心可能不识别新产品开关。不代表原生宿主触发。","release-migration-ubuntu-latest/compatibility-plugin-matrix.json")
    add("plugin-native-trust-and-live-capture","unknown","Synthetic wrapper run is not native dispatch, trust or live task evidence","合成 Wrapper 运行不等于原生触发、信任或实际任务采集","no exact native hook dispatch evidence")
    add("hosted-catalog","deferred","Legacy release-only directory 404; retained local replay only, do not re-enable hosted feature","旧 release-only 服务目录 404；仅保留本地回放，不重新开启托管功能","historical migration receipts")
    add("handbook-and-model-behavior","experimental","Experiment and semantic behavior are not certified by deterministic release tests","实验及模型语义表现未由确定性发版测试证明","existing feature policy")
    return {"schema_version":1,"scope":"exact-candidate-support-and-evidence-limits","candidate":identity,
            "python_requires":metadata["Requires-Python"],"candidate_components":{**names,**claude_components,"wrapper_sha256":wrapper_sha,
            "standalone_skill_version":"not_separately_declared","standalone_skill_sha256":sha(ROOT/"SKILL.md"),
            "plugin_skill_sha256":sha(ROOT/"plugins/skill-trace/skills/skill-trace/SKILL.md"),
            "registry_source_schema_sha256":sha(ROOT/"services/workspace-registry/schema.sql"),
            "registry_source_worker_sha256":sha(ROOT/"services/workspace-registry/worker.mjs"),
            "registry_source_protocol":"release-only-v1 (hosted deferred)"},
            "historical_support":history,"mixed_controls":len(mixed["rows"]),"shipped_launch_controls":len(mixed["shipped_launch_controls"]),"os_lanes":os_lanes,
            "evidence_sha256":{path:sha(evidence/path) for path in evidence_paths},
            "statuses":rows}


def markdown(report, locale):
    cn=locale=="zh-CN"; i=1 if cn else 0
    a=report["candidate"]
    lines=["# 精确候选支持矩阵" if cn else "# Exact candidate support matrix","",
           f"Version: {a['version']}  ",f"Commit: {a['commit']}  ",f"Wheel SHA-256: {a['wheel_sha256']}","",
           ("仅限列明验收范围，不是所有历史版本、平台、宿主和行为的保证。" if cn else
            "Only the stated evidence scope is verified; no blanket support across releases, hosts or behaviors."),"",
           "| capability | 状态 | 范围 | 证据 |" if cn else "| Capability | Status | Scope | Evidence |","|---|---|---|---|"]
    for row in report["statuses"]:
        lines.append(f"| {row['id']} | {STATUS_LABELS[row['status']][i]} | {row['scope_zh' if cn else 'scope_en']} | {row['evidence']} |")
    lines+=["",f"Python: {report['python_requires']}  ",f"Plugin: {report['candidate_components']['plugin']} {report['candidate_components']['plugin_version']}  ",
            f"Standalone Skill: {report['candidate_components']['root_skill']}  ",f"Mixed controls: {report['mixed_controls']}  ",f"Launch provenance controls: {report.get('shipped_launch_controls',0)}",""]
    lines+=["## 固定历史组件" if cn else "## Pinned historical components","",
            "| CLI | Python | Plugin | Registry | Current wrapper + old core |","|---|---|---|---|---|"]
    for row in report.get("historical_support",[]):
        state=({"unsupported_capture":"不支持采集","supported_bounded":"有限采集已验证"} if cn else
               {"unsupported_capture":"unsupported capture","supported_bounded":"bounded capture verified"})[row["latest_wrapper_on_old_core"]]
        lines.append(f"| {row['version']} | {row['python_requires']} | {row['plugin_version']} | {row['registry_source']['protocol']} | {state} |")
    lines.append("")
    return "\n".join(lines)


def record_platform(dist, commit, out):
    from release_evidence_set import record
    identity=record(dist,commit)
    result={"schema_version":1,"candidate":identity,"system":platform.system(),
            "machine":platform.machine(),"python":platform.python_version(),
            "platform":sys.platform,"scope":"runner identity; local synthetic filesystem fixtures only"}
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence",type=Path)
    p.add_argument("--summary",type=Path)
    p.add_argument("--record-platform",type=Path,metavar="DIST")
    p.add_argument("--commit",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.record_platform:
        if a.evidence or a.summary: p.error("record mode cannot generate a report")
        record_platform(a.record_platform,a.commit,a.out)
        return
    if not a.evidence or not a.summary: p.error("evidence and summary required")
    report=build(a.evidence,read(a.summary),a.commit)
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"release-support-matrix.json").write_text(json.dumps(report,indent=2,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf-8")
    for locale in ("en","zh-CN"):
        (a.out/("release-support-matrix-"+locale+".md")).write_text(markdown(report,locale),encoding="utf-8")
    print("Support matrix bound to",report["candidate"]["wheel_sha256"])


if __name__=="__main__":
    main()
