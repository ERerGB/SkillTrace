#!/usr/bin/env python3
"""Validate, filter, and render SkillTrace's repository-owned roadmap graph.

No credentials or network needed. Issue coverage may optionally be checked against
a separately fetched GitHub open-issue snapshot.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT / "docs/roadmap/registry.json"
TEMPLATE = ROOT / "docs/roadmap/canvas.template.html"
KINDS = {
    "value", "feature", "product_infrastructure", "delivery_infrastructure",
    "research", "product_risk", "strategic_reference",
}
LIFECYCLES = {"planned", "implementing", "released", "withdrawn"}
RESEARCH_STATES = {"researching", "validating", "watching", "historical"}
PRIORITIES = {
    "current_candidate", "next_candidate", "watch", "deferred", "historical",
    "baseline", "ongoing", "not_applicable",
}
EDGE_TYPES = {"dependency", "supports", "related", "affects", "validates", "scales"}
PRODUCT_KINDS = {"value", "feature", "product_infrastructure", "product_risk"}
LIFECYCLE_KINDS = {"feature", "product_infrastructure", "delivery_infrastructure"}
RESEARCH_KINDS = {"research", "product_risk", "strategic_reference"}
ID_PATTERN = re.compile(r"^[a-z][A-Za-z0-9_-]*$")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
RELEASE_PATTERN = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class RoadmapError(ValueError):
    """The data cannot be used safely as a roadmap."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RoadmapError(message)


def is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    url = urlsplit(value)
    return url.scheme == "https" and bool(url.netloc) and not url.username and not url.password


def valid_position(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    return (
        all(is_integer(value.get(k)) and 0 <= value[k] <= 100_000 for k in ("x", "y"))
        and is_integer(value.get("radius")) and 16 <= value["radius"] <= 100
    )


def load_registry(path: Path = DEFAULT_REGISTRY) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RoadmapError(f"Cannot read registry: {exc}") from exc
    validate(value)
    return value


def validate(registry: dict, github_issues: list | None = None) -> None:
    """Validate the typed graph, state evidence, identity and issue coverage."""
    require(isinstance(registry, dict), "registry must be an object")
    require(registry.get("schema_version") == 1, "unsupported schema_version")
    try:
        date.fromisoformat(registry["as_of"])
    except (ValueError, TypeError, KeyError) as exc:
        raise RoadmapError("as_of must be an ISO calendar date") from exc
    repo = registry.get("repository", "")
    require(isinstance(repo, str) and bool(REPO_PATTERN.fullmatch(repo)), "invalid repository")
    require(bool(RELEASE_PATTERN.fullmatch(str(registry.get("stable_release", "")))), "invalid stable_release")
    require(bool(COMMIT_PATTERN.fullmatch(str(registry.get("main_commit", "")))), "invalid main_commit")
    require(is_text(registry.get("review_state")), "review_state must be explicit")
    layout = registry.get("layout")
    require(isinstance(layout, dict), "missing layout")
    require(all(is_integer(layout.get(k)) and 400 <= layout[k] <= 100_000 for k in ("width", "height")), "invalid canvas extent")
    require(valid_position(layout.get("hub")), "invalid hub position")
    require(isinstance(layout.get("value_colors"), dict), "value_colors must be an object")
    require(isinstance(layout.get("hub_links"), list), "hub_links must be a list")
    nodes = registry.get("nodes")
    require(isinstance(nodes, list) and bool(nodes), "nodes must be a nonempty list")
    issue_rows = registry.get("issues")
    require(isinstance(issue_rows, list), "issues must be a list")
    issue_ids = {}
    for row in issue_rows:
        require(isinstance(row, dict), "issue record must be an object")
        num = row.get("number")
        require(is_integer(num) and num > 0 and num not in issue_ids, f"invalid or duplicate issue number {num}")
        require(row.get("state") in {"open", "closed"}, f"invalid issue state #{num}")
        require(is_text(row.get("title")), f"missing issue title #{num}")
        require(row.get("url") == f"https://github.com/{repo}/issues/{num}", f"incorrect canonical URL #{num}")
        issue_ids[num] = row
    primary_refs = {}
    by_id = {}
    for node in nodes:
        require(isinstance(node, dict), "node must be an object")
        node_id = node.get("id")
        require(isinstance(node_id, str) and bool(ID_PATTERN.fullmatch(node_id)) and node_id != "hub", f"invalid node id {node_id}")
        require(node_id not in by_id, f"duplicate node id {node_id}")
        kind = node.get("kind")
        require(isinstance(kind,str) and kind in KINDS, f"invalid kind on {node_id}")
        expected_audience = "product" if kind in PRODUCT_KINDS else "internal"
        require(node.get("audience") == expected_audience, f"incompatible audience for {node_id}")
        for field in ("title", "label_zh", "canvas_label_zh", "summary", "detail_zh"):
            require(is_text(node.get(field)), f"missing {field} on {node_id}")
        require(isinstance(node.get("priority"),str) and node["priority"] in PRIORITIES, f"invalid priority on {node_id}")
        require(node["priority"] == "not_applicable" if kind == "value" else node["priority"] != "not_applicable",
                f"priority incompatible with kind on {node_id}")
        life = node.get("lifecycle")
        research = node.get("research_state")
        if kind in LIFECYCLE_KINDS:
            require(isinstance(life,str) and life in LIFECYCLES and research is None, f"feature lifecycle required, research state forbidden on {node_id}")
        elif kind in RESEARCH_KINDS:
            require(life is None and isinstance(research,str) and research in RESEARCH_STATES, f"research/observation state required, feature lifecycle forbidden on {node_id}")
        else:
            require(life is None and research is None, f"value is not a delivery state on {node_id}")
        require(node.get("state_annotation_zh") is None or is_text(node["state_annotation_zh"]), f"invalid state annotation on {node_id}")
        require(is_text(node.get("state_reason_zh")) if kind != "value" else node.get("state_reason_zh") is None,
                f"state needs a reason on {node_id}")
        ev = node.get("evidence")
        require(isinstance(ev, list) and bool(ev) and all(is_url(u) for u in ev), f"missing or invalid evidence on {node_id}")
        if life == "released":
            require(node.get("release_scope") in {"scoped_baseline", "historical_only"}, f"release scope required on {node_id}")
            require(any(url.startswith(f"https://github.com/{repo}/releases/tag/") for url in ev), f"released node lacks published release link: {node_id}")
        else:
            require(node.get("release_scope") is None, f"release_scope only for released nodes: {node_id}")
        require(life != "withdrawn" or (node["priority"] in {"deferred", "historical"} and is_url(node.get("withdrawal_decision"))), f"withdrawal requires recorded disposition and decision link on {node_id}")
        refs = node.get("primary_issues")
        require(isinstance(refs, list) and all(is_integer(i) and i in issue_ids for i in refs), f"unregistered issue on {node_id}")
        for num in refs:
            require(num not in primary_refs, f"#{num} has more than one primary node")
            primary_refs[num] = node_id
        prs = node.get("related_prs")
        require(isinstance(prs, list) and all(is_integer(i) and i > 0 for i in prs) and len(prs) == len(set(prs)), f"invalid related PR list on {node_id}")
        position = node.get("layout")
        if position is not None:
            require(isinstance(position, dict), f"invalid layout on {node_id}")
            require(valid_position(position), f"invalid coordinates on {node_id}")
            require(is_text(position.get("glyph")) and isinstance(position.get("annotation"), str), f"invalid canvas labels on {node_id}")
        by_id[node_id] = node
    require(set(primary_refs) == set(issue_ids), f"unmapped issue(s): {sorted(set(issue_ids)-set(primary_refs))}")
    require(any(n["kind"] == "value" for n in nodes), "at least one explicit value axis is required")
    for key, color in layout["value_colors"].items():
        require(key in by_id and by_id[key]["kind"] == "value" and isinstance(color,str) and bool(HEX_COLOR.fullmatch(color)), f"invalid value color {key}")
    for entry in layout["hub_links"]:
        require(isinstance(entry, dict) and entry.get("to") in by_id and entry.get("kind") in {"branch", "base"} and isinstance(entry.get("color"), str) and bool(HEX_COLOR.fullmatch(entry["color"])), "unknown or invalid hub link")
    edges = registry.get("edges")
    require(isinstance(edges, list), "edges must be a list")
    keys = set()
    dependency = {node_id: [] for node_id in by_id}
    for edge in edges:
        require(isinstance(edge, dict), "edge must be an object")
        a,b,t = edge.get("from"),edge.get("to"),edge.get("type")
        require(isinstance(a,str) and isinstance(b,str) and isinstance(t,str) and a in by_id and b in by_id and a != b and t in EDGE_TYPES, f"invalid edge {a}->{b} ({t})")
        require((a,b,t) not in keys, f"duplicate edge {a}->{b} ({t})")
        keys.add((a,b,t))
        require(edge.get("basis") in {"proposed", "documented", "verified"} and is_text(edge.get("reason_zh")), f"edge needs rationale and evidence level: {a}->{b}")
        require(isinstance(edge.get("show_by_default"), bool), f"edge show_by_default must be boolean: {a}->{b}")
        require(edge["basis"] == "proposed" or (isinstance(edge.get("evidence"),list) and len(edge["evidence"])>0 and all(is_url(u) for u in edge["evidence"])), f"edge evidence required: {a}->{b}")
        if t == "scales":
            require(by_id[a]["kind"] == "product_infrastructure" and by_id[b]["kind"] == "value",
                    f"scales must connect user-side product infrastructure to a value: {a}->{b}")
        if t == "supports" and by_id[b]["kind"] == "value":
            require(by_id[a]["kind"] in {"feature", "research"},
                    f"direct value support must be a user Feature or explicitly labeled research: {a}->{b}")
        if t == "validates":
            require(by_id[a]["kind"] == "delivery_infrastructure" and by_id[b]["kind"] in LIFECYCLE_KINDS,
                    f"validates must connect delivery infrastructure to implementation: {a}->{b}")
        if t == "dependency":
            require(by_id[a]["kind"] in LIFECYCLE_KINDS and by_id[b]["kind"] in LIFECYCLE_KINDS, f"dependency must connect implementation nodes: {a}->{b}")
            require(by_id[a]["audience"] == by_id[b]["audience"], f"do not confuse internal CI with a runtime dependency: {a}->{b}")
            dependency[a].append(b)
    # Topological validation is for hard dependencies only; associations may form loops.
    remaining = {key: 0 for key in dependency}
    for successors in dependency.values():
        for successor in successors:
            remaining[successor] += 1
    ready = [key for key, count in remaining.items() if count == 0]
    processed = 0
    while ready:
        key = ready.pop()
        processed += 1
        for successor in dependency[key]:
            remaining[successor] -= 1
            if remaining[successor] == 0:
                ready.append(successor)
    require(processed == len(remaining), "hard dependency cycle (related/affects edges may be cyclic)")
    if github_issues is not None:
        require(isinstance(github_issues,list) and all(isinstance(i,dict) and is_integer(i.get("number")) for i in github_issues), "invalid GitHub issue snapshot")
        seen = {i["number"] for i in github_issues}
        require(len(seen)==len(github_issues), "duplicate records in GitHub issue snapshot")
        recorded = {i for i,r in issue_ids.items() if r["state"]=="open"}
        require(recorded==seen, f"issue snapshot drift: missing {sorted(seen-recorded)}, stale open {sorted(recorded-seen)}")


def assign_layout(registry: dict) -> dict:
    """Keep reviewed positions; automatically place new, unpositioned nodes in a satellite area."""
    prepared = copy.deepcopy(registry)
    width, height = prepared["layout"]["width"], prepared["layout"]["height"]
    occupied = [n["layout"] for n in prepared["nodes"] if n.get("layout")]
    for o in occupied:
        prepared["layout"]["width"] = max(prepared["layout"]["width"], o["x"] + 110) if o["x"] > width else prepared["layout"]["width"]
        prepared["layout"]["height"] = max(prepared["layout"]["height"], o["y"] + 90) if o["y"] > height else prepared["layout"]["height"]
    for n in prepared["nodes"]:
        if n.get("layout"):
            continue
        # Reserve a satellite to the right of the current canvas; extend only when needed.
        # Separate internal and product nodes vertically without assuming a fixed grid.
        base_x = width + 160
        base_y = 760 if n["audience"] == "internal" else 260
        x,y = base_x,base_y
        while any(abs(o["x"]-x)<180 and abs(o["y"]-y)<135 for o in occupied):
            y += 145
            if y > height - 80:
                x += 200
                y = base_y
        n["layout"] = {"x":x,"y":y,"radius":24,"glyph":"·","annotation":""}
        occupied.append(n["layout"])
        if x+120 > prepared["layout"]["width"]:
            prepared["layout"]["width"] = x+120
        if y+100 > prepared["layout"]["height"]:
            prepared["layout"]["height"] = y+100
    return prepared


def render(registry: dict, template: Path = TEMPLATE) -> str:
    validate(registry)
    payload = json.dumps(assign_layout(registry), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    # JSON is embedded in a non-executable script; protect the HTML parser even
    # when GitHub issue titles contain markup or a literal script closing tag.
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    source = template.read_text(encoding="utf-8")
    require(source.count("__ROADMAP_DATA__") == 1, "template must have exactly one data slot")
    return source.replace("__ROADMAP_DATA__", payload)


def select_nodes(registry: dict, *, kind: str | None = None, audience: str | None = None,
                 lifecycle: str | None = None, research_state: str | None = None,
                 priority: str | None = None, issue: int | None = None) -> list[dict]:
    validate(registry)
    found = [
        n for n in registry["nodes"]
        if (kind is None or n["kind"] == kind)
        and (audience is None or n["audience"] == audience)
        and (lifecycle is None or n["lifecycle"] == lifecycle)
        and (research_state is None or n["research_state"] == research_state)
        and (priority is None or n["priority"] == priority)
        and (issue is None or issue in n["primary_issues"])
    ]
    return sorted(found, key=lambda n: (n["kind"], n["id"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate graph and optional externally fetched GitHub issue snapshot")
    check.add_argument("--issues-snapshot", type=Path)
    view = sub.add_parser("render", help="generate a standalone, offline, interactive HTML canvas")
    view.add_argument("--output", type=Path, required=True)
    listing = sub.add_parser("list", help="filter canonical nodes and print a deterministic inventory")
    listing.add_argument("--kind", choices=sorted(KINDS))
    listing.add_argument("--audience", choices=("product", "internal"))
    listing.add_argument("--lifecycle", choices=sorted(LIFECYCLES))
    listing.add_argument("--research-state", choices=sorted(RESEARCH_STATES))
    listing.add_argument("--priority", choices=sorted(PRIORITIES))
    listing.add_argument("--issue", type=int)
    listing.add_argument("--format", choices=("json","text"), default="text")
    args = parser.parse_args()
    try:
        registry = load_registry(args.registry)
        if args.command == "check":
            snapshot = json.loads(args.issues_snapshot.read_text(encoding="utf-8")) if args.issues_snapshot else None
            validate(registry,snapshot)
            print(f"PASS: {len(registry['nodes'])} nodes, {len(registry['edges'])} edges, {sum(i['state']=='open' for i in registry['issues'])} open issues")
        elif args.command == "render":
            output = args.output.resolve()
            require(output.suffix.lower() in {".html",".htm"}, "output must be HTML")
            require(output != TEMPLATE.resolve(), "refusing to overwrite the source template")
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(render(registry), encoding="utf-8")
            print(f"Rendered {output}")
        elif args.command == "list":
            result = select_nodes(registry,kind=args.kind,audience=args.audience,lifecycle=args.lifecycle,
                                  research_state=args.research_state,priority=args.priority,issue=args.issue)
            if args.format == "json":
                print(json.dumps(result,ensure_ascii=False,indent=2))
            else:
                for node in result:
                    refs = ", ".join(f"#{i}" for i in node["primary_issues"])
                    print(f"{node['id']} | {node['kind']} | {node['audience']} | {node['lifecycle'] or node['research_state'] or '-'} | {node['priority']} | {refs}")
    except (RoadmapError,OSError,json.JSONDecodeError) as exc:
        print(f"Roadmap error: {exc}",file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
