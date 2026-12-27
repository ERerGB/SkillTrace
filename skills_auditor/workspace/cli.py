"""Chat-friendly operations backed by the same bounded Python API."""
import argparse
import json
from pathlib import Path

from ..lifecycle.common import LifecycleError
from . import catalog
from .common import DEFAULT_PLATFORMS, PLATFORMS, atomic_json, fail, read_json
from .service import WorkspaceService


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise LifecycleError("workspace_arguments", message, exit_code=2)


def parser(prog="skills-audit workspace"):
    root = Parser(prog=prog, description="Manage Skills across workspaces using existing local/SSH connections.")
    root.add_argument("--registry-root", type=Path, help="Private owner-local bindings and controller evidence.")
    root.add_argument("--format", choices=("json", "text"), default="json")
    sub = root.add_subparsers(dest="command", required=True)
    catalog.add_commands(sub)
    identity = sub.add_parser("identity", help="Observe pinned source paths and propose portable Skill identities.").add_subparsers(dest="identity_command", required=True)
    index = identity.add_parser("index")
    index.add_argument("--root", required=True, type=Path, help="Existing local Git object database; never fetch.")
    index.add_argument("--repository", required=True, help="Asserted canonical credential-free GitHub URL.")
    index.add_argument("--commit", required=True)
    index.add_argument("--review", type=Path, help="Explicit reviewed path relations and existing Skill UUIDs, bound to this commit.")
    index.add_argument("--select", action="append", default=[], help="Exact Skill directory relative to the Git root; never a bare alias.")
    env = sub.add_parser("environment", help="Bind an execution environment without provisioning connectivity.").add_subparsers(dest="environment_command", required=True)
    add = env.add_parser("add")
    add.add_argument("id")
    add.add_argument("--provider", choices=("local", "ssh", "potology"), required=True)
    add.add_argument("--generation", required=True)
    add.add_argument("--state-dir", required=True)
    for name in ("connection", "python", "python-path", "potology-state", "potology-tools", "potology-target", "pairing"):
        add.add_argument("--" + name)
    source = sub.add_parser("source", help="Bind an explicit package source; plugin packages are excluded.").add_subparsers(dest="source_command", required=True)
    add = source.add_parser("add")
    add.add_argument("id")
    add.add_argument("--root", required=True, type=Path)
    add.add_argument("--environment", help="Source owner; --root is interpreted there, never on the controller.")
    add.add_argument("--kind", choices=("git", "local"), required=True)
    add.add_argument("--commit")
    add.add_argument("--include", action="append", required=True)
    add.add_argument("--require-file", action="append", default=[])
    add.add_argument("--repository", help="Credential-free provenance URL; no implicit fetch.")
    add.add_argument("--entry", action="append", required=True, help="ALIAS=RELATIVE/SKILL/DIRECTORY")
    add.add_argument("--platform", action="append", choices=PLATFORMS)
    register = sub.add_parser("register", help="Explicitly bind a workspace and prepare empty native roots.")
    register.add_argument("id")
    register.add_argument("--environment", required=True)
    register.add_argument("--path", required=True)
    register.add_argument("--declaration", required=True, type=Path)
    for command in ("leave", "re-enroll"):
        transfer = sub.add_parser(command, help="Preview a local native handoff for exact approval.")
        transfer.add_argument("workspace")
        transfer.add_argument("--plan-out", type=Path)
        if command == "leave":
            options = transfer.add_mutually_exclusive_group(required=True)
            options.add_argument("--keep-native", action="store_true")
            options.add_argument("--eligibility", action="store_true",
                                 help="Inspect individual exit choices and combined risks without creating a plan.")
            options.add_argument("--compare", dest="choice", action="store_const", const="compare",
                                 help="Inspect a migrated original and the current package without selecting either.")
            options.add_argument("--restore-original", dest="choice", action="store_const", const="restore-original",
                                 help="Preview relinking the verified original migration source.")
            options.add_argument("--keep-current", dest="choice", action="store_const", const="keep-current",
                                 help="Preview keeping the complete active package after migration.")
        else:
            transfer.add_argument("--exit-plan", type=Path,
                                  help="For a migrated Skill, review the native version from this approved exit.")
    sub.add_parser("list")
    sub.add_parser("status")
    inv = sub.add_parser("inventory", help="Observe selected registered project entries without changing them.")
    inv.add_argument("scope", type=Path)
    inv.add_argument("--native", action="store_true")
    inv.add_argument("--counts", action="store_true")
    routing = sub.add_parser("routing", help="Choose a reviewed default or routed workspace snapshot.").add_subparsers(dest="routing_command", required=True)
    bind = routing.add_parser("bind")
    bind.add_argument("workspace")
    bind.add_argument("plan", type=Path)
    bind.add_argument("--approve-plan-id", required=True)
    bind_profile = routing.add_parser("bind-profile", help="Associate an exact model/effort with a completed approved version update.")
    bind_profile.add_argument("workspace")
    bind_profile.add_argument("plan", type=Path)
    bind_profile.add_argument("--approve-plan-id", required=True)
    bind_profile.add_argument("--platform", choices=("codex",), default="codex")
    bind_profile.add_argument("--model", required=True)
    bind_profile.add_argument("--effort", required=True)
    bind_profile.add_argument("--use-default", action="store_true", help="Associate the retained original while it is active.")
    profile_plan = routing.add_parser("profile-plan", help="Preview selection of an approved exact model/effort version.")
    profile_plan.add_argument("workspace")
    profile_plan.add_argument("--platform", choices=("codex",), default="codex")
    profile_plan.add_argument("--model", required=True)
    profile_plan.add_argument("--effort", required=True)
    profile_plan.add_argument("--revision", help="Previously reviewed completed update plan ID for this profile.")
    profile_plan.add_argument("--allow-default", action="store_true", help="Explicitly permit the original configuration if no exact profile matches.")
    profile_plan.add_argument("--use-default", action="store_true", help="Explicitly turn routing off even for a known model profile.")
    profile_plan.add_argument("--plan-out", type=Path, required=True)
    route_status = routing.add_parser("status")
    route_status.add_argument("workspace")
    route_plan = routing.add_parser("plan")
    route_plan.add_argument("workspace")
    route_plan.add_argument("mode", choices=("on", "off"))
    route_plan.add_argument("--plan-out", type=Path, required=True)
    turn_begin = routing.add_parser("turn-begin", help="Acquire a durable cooperating reader lease before skill discovery.")
    turn_begin.add_argument("workspace")
    turn_begin.add_argument("--platform", choices=PLATFORMS, required=True)
    turn_begin.add_argument("--turn-id", required=True)
    turn_begin.add_argument("--model")
    turn_begin.add_argument("--effort")
    turn_begin.add_argument("--revision")
    turn_begin.add_argument("--allow-default", action="store_true")
    turn_begin.add_argument("--use-default", action="store_true")
    turn_confirm = routing.add_parser("turn-confirm", help="Confirm the refreshed native selector paths before dispatching a turn.")
    turn_confirm.add_argument("workspace")
    turn_confirm.add_argument("--lease-id", required=True)
    turn_confirm.add_argument("--model")
    turn_confirm.add_argument("--effort")
    turn_confirm.add_argument("--selected", action="append", required=True, help="INSTALLATION_ID=ABSOLUTE_SKILL_MD_PATH")
    turn_end = routing.add_parser("turn-end", help="Release only after the host turn and its tools have terminated.")
    turn_end.add_argument("workspace")
    turn_end.add_argument("--lease-id", required=True)
    cancel = routing.add_parser("cancel", help="Cancel one exact queued routing plan before any pointer effects start.")
    cancel.add_argument("workspace")
    cancel.add_argument("pending_plan_id")
    plan = sub.add_parser("plan")
    plan.add_argument("workspaces", nargs="*")
    plan.add_argument("--legacy-receipt", action="append", default=[], help="ENVIRONMENT=CONTROLLER_RECEIPT_FILE; same-target proof only.")
    plan.add_argument("--release", type=Path, help="Retained source release; never restores old approvals.")
    plan.add_argument("--focus-skill", action="append", help="Upgrade only these existing active aliases; preserve all others at their reviewed versions.")
    plan.add_argument("--plan-out", type=Path)
    apply = sub.add_parser("apply")
    apply.add_argument("plan", type=Path)
    apply.add_argument("--approve-plan-id")
    verify = sub.add_parser("verify")
    verify.add_argument("workspaces", nargs="*")
    verify.add_argument("--native", action="append", choices=("grok",), default=[], help="Read the native catalog; never grants folder/hook trust or logs in.")
    rollback = sub.add_parser("rollback", help="Prepare a new reviewed inverse; never silently replays old approval.")
    rollback.add_argument("plan", type=Path)
    rollback.add_argument("--plan-out", type=Path)
    recover = sub.add_parser("recover")
    recover.add_argument("plan", type=Path)
    recover.add_argument("--mode", choices=("inspect", "resume"), default="inspect")
    recover.add_argument("--approve-plan-id")
    export = sub.add_parser("export-release")
    export.add_argument("plan", type=Path)
    export.add_argument("--out", required=True, type=Path)
    return root


def main(argv=None, prog="skills-audit workspace"):
    try:
        args = parser(prog).parse_args(argv)
        service = WorkspaceService(args.registry_root)
        if args.command == "catalog":
            value = catalog.run(args, service)
        elif args.command == "identity":
            from ..domains.identity import observe_source_index
            value = observe_source_index(args.root, args.repository, args.commit,
                                 read_json(args.review) if args.review else None, args.select)
        elif args.command == "environment":
            config = {"provider": args.provider, "generation": args.generation, "state_dir": args.state_dir}
            for key in ("connection", "python", "python_path", "potology_state", "potology_tools", "potology_target", "pairing"):
                if getattr(args, key):
                    config[key] = getattr(args, key)
            service.registry.put("environments", args.id, config)
            value = {"status": "bound", "environment": args.id, "generation": args.generation}
        elif args.command == "source":
            entries = {}
            for item in args.entry:
                name, sep, path = item.partition("=")
                if not sep or name in entries:
                    fail("workspace_arguments", "Entrypoints must be distinct ALIAS=PATH operands.")
                entries[name] = path
            if args.environment and (not args.root.is_absolute() or ".." in args.root.parts):
                fail("workspace_source", "Environment-owned sources require an absolute owner-local root.")
            try:
                if args.environment:
                    source_root = str(args.root)
                else:
                    local_root = args.root.expanduser()
                    if local_root.is_symlink() and not local_root.exists():
                        fail("workspace_source", "Source root link is dangling or cyclic.")
                    source_root = str(local_root.resolve())
            except (OSError, RuntimeError) as error:
                fail("workspace_source", "Source root cannot be resolved.", error=str(error))
            binding = {"root": source_root, "kind": args.kind,
                       "include": args.include, "entries": entries,
                       "required_files": args.require_file,
                       "platforms": args.platform or list(DEFAULT_PLATFORMS)}
            if args.commit:
                binding["commit"] = args.commit
            if args.environment:
                binding["environment"] = args.environment
            if args.repository:
                binding["repository"] = args.repository
            service.registry.put("sources", args.id, binding)
            value = {"status": "bound", "source": args.id}
        elif args.command == "register":
            value = service.register(args.id, args.environment, args.path, args.declaration)
        elif args.command == "leave" and args.eligibility:
            if args.plan_out:
                fail("workspace_arguments", "An eligibility report cannot be saved as an approval plan.")
            value = service.leave_eligibility(args.workspace)
        elif args.command in {"leave", "re-enroll"}:
            choice = getattr(args, "choice", None)
            if choice == "compare" and args.plan_out:
                fail("workspace_arguments", "A comparison is read-only and cannot be saved as an approval plan.")
            prior = read_json(args.exit_plan) if getattr(args, "exit_plan", None) else None
            value = service.handoff(args.workspace, args.command, choice=choice, exit_plan=prior)
            if args.plan_out:
                migration = value.get("prior_exit", value).get("migration")
                if migration:
                    output = args.plan_out.resolve()
                    for directory in (migration["original"]["path"], Path(value["workspace_path"]) / ".agents",
                                      migration["active"]["path"], migration["original"]["retained"]["path"]):
                        if Path(directory) in output.parents:
                            fail("workspace_arguments", "Save the migration plan outside discovery and package directories.")
                # A preview must never replace an existing user file or link.
                with args.plan_out.open("x", encoding="utf-8") as stream:
                    json.dump(value, stream, indent=2)
                args.plan_out = None
        elif args.command == "list":
            value = service.registry.read()
        elif args.command == "status":
            value = service.status()
        elif args.command == "inventory":
            from .inventory import inventory
            from ..features import CROSS_ENVIRONMENT_INVENTORY
            from .common import require_capability
            require_capability(CROSS_ENVIRONMENT_INVENTORY)
            value = inventory(service, read_json(args.scope), native=args.native, counts=args.counts)
        elif args.command == "routing":
            from . import routing
            if args.routing_command == "bind":
                value = routing.bind(service, args.workspace, read_json(args.plan), args.approve_plan_id)
            elif args.routing_command == "bind-profile":
                value = routing.bind_profile(service, args.workspace, read_json(args.plan), args.approve_plan_id,
                                             args.platform, args.model, args.effort, args.use_default)
            elif args.routing_command == "profile-plan":
                value = routing.profile_plan(service, args.workspace, args.platform, args.model, args.effort,
                                             args.revision, args.allow_default, args.use_default)
            elif args.routing_command == "status":
                value = routing.status(service, args.workspace)
            elif args.routing_command == "turn-begin":
                value = routing.turn_begin(service, args.workspace, args.platform, args.turn_id, args.model, args.effort, args.revision, args.allow_default, args.use_default)
            elif args.routing_command == "turn-confirm":
                selected = {}
                for item in args.selected:
                    name, sep, path = item.partition("=")
                    if not sep or name in selected:
                        fail("routing_guard_selection", "Supply distinct INSTALLATION_ID=PATH operands.")
                    selected[name] = path
                value = routing.turn_confirm(service, args.workspace, args.lease_id, selected, args.model, args.effort)
            elif args.routing_command == "turn-end":
                value = routing.turn_end(service, args.workspace, args.lease_id)
            elif args.routing_command == "cancel":
                value = routing.cancel(service, args.workspace, args.pending_plan_id)
            else:
                value = routing.plan(service, args.workspace, args.mode)
        elif args.command == "plan":
            receipts = {}
            for item in args.legacy_receipt:
                name, sep, path = item.partition("=")
                if not sep:
                    fail("workspace_arguments", "Legacy receipt requires ENVIRONMENT=FILE.")
                receipts.setdefault(name, []).append(read_json(path))
            value = service.plan(args.workspaces, legacy_receipts=receipts, release=read_json(args.release) if args.release else None, focus_skills=args.focus_skill)
        elif args.command == "apply":
            value = service.apply(read_json(args.plan), approve_plan_id=args.approve_plan_id)
        elif args.command == "verify":
            value = service.verify(args.workspaces, native_platforms=args.native)
        elif args.command == "rollback":
            value = service.rollback(read_json(args.plan))
        elif args.command == "recover":
            value = service.recover(read_json(args.plan), mode=args.mode, approve_plan_id=args.approve_plan_id)
        else:
            value = service.export_release(read_json(args.plan), args.out)
        if getattr(args, "plan_out", None) and value.get("reason") != "handoff_incomplete":
            atomic_json(args.plan_out, value)
        if args.format == "text":
            print("Workspace {}: {}".format(args.command, value.get("status", "passed" if value.get("valid") else "observed")))
            if args.command == "leave" and args.eligibility:
                print("Read-only review. No combined exit or approval plan.")
                for row in value["entries"]:
                    print(" | ".join([row["scope"], json.dumps(row["name"], ensure_ascii=False), row["owner"],
                                      row["kind"], ", ".join(row["choices"]) or "no verified choice",
                                      ", ".join(row["reasons"])]).rstrip(" |"))
            if "summary" in value:
                print("Changes: {changes}; unchanged: {unchanged}; blocked: {blocked}".format(**value["summary"]))
        print(json.dumps(value, indent=2, ensure_ascii=False))
        return 3 if value.get("status") in {"blocked", "partial", "uncertain"} or value.get("valid") is False else 0
    except (LifecycleError, OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"schema_version": "skills-auditor-workspace-error/v1", "status": "error",
                          "code": getattr(error, "code", "workspace_io"), "message": str(error)[:1000],
                          "details": getattr(error, "details", {})}))
        return getattr(error, "exit_code", 3)
