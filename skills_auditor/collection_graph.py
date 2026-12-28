"""Explicitly reviewed pinned source relations and deterministic read-only ordering.

This is a bounded source graph, not a lifecycle authorization, package
materializer, semantic inference engine, or observed host execution.
"""
import heapq
import re

from .collection_detection import (
    CollectionInputError, _Git, _digest, _path, _sha, detect_git, preview_git_scope,
)
from .features import COLLECTION, require_enabled
from .platform_support import require_posix_backend
from .workspace.source_identity import manifest_name, proposed_id, repository_url

MAX_SOURCES = 12
MAX_EDGES = 256
MAX_PACKAGE_BYTES = 8 * 1024 * 1024
_HEX = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def _fields(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise CollectionInputError("Unexpected graph document fields")


def _hex(value):
    return isinstance(value, str) and bool(_HEX.fullmatch(value))


def _package_observation(repo, report):
    """Read exact regular blobs separately from the logical reference scope."""
    git = _Git(repo, report["commit"])
    tree, inventory = git.inventory(report["entry"])
    if tree != report["package_tree_oid"] or inventory != report["inventory"]:
        raise CollectionInputError("Pinned tree evidence changed")
    receipts, problems, total = {}, {}, 0
    manifest_identity = "unresolved_manifest"
    nested = {path.rsplit("/", 1)[0] for path in inventory if path.endswith("/SKILL.md")}
    for path, row in sorted(inventory.items()):
        if row["mode"] not in ("100644", "100755") or any(path.startswith(prefix + "/") for prefix in nested):
            problems[path] = "unsupported_package_member"
            continue
        try:
            raw = git.object(row["oid"], "blob")
        except CollectionInputError:
            problems[path] = "blob_unavailable_or_over_limit"
            continue
        total += len(raw)
        if total > MAX_PACKAGE_BYTES:
            raise CollectionInputError("Package readback exceeds its aggregate limit")
        receipts[path] = {**row, "sha256": _sha(raw), "bytes": len(raw)}
        if path == "SKILL.md":
            name, issue = manifest_name(raw, report["entry"])
            if name and issue is None:
                manifest_identity = "source_locator_candidate"
    result = {"tree_oid": tree, "files": receipts, "problems": problems,
              "status": "incomplete" if problems else "regular_blobs_verified",
              "identity_status": manifest_identity}
    return {**result, "readback_sha256": _digest(result)}


def _observe(manifest):
    _fields(manifest, ("schema_version", "sources"))
    if manifest["schema_version"] != "skilltrace-collection-graph-input/v1":
        raise CollectionInputError("Unsupported graph input schema")
    sources = manifest["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= MAX_SOURCES:
        raise CollectionInputError("Select a bounded list of exact sources")
    nodes, local = {}, {}
    for spec in sources:
        _fields(spec, ("repository", "local_repo", "commit", "entry"))
        repository = repository_url(spec["repository"])
        commit, entry, root = spec["commit"], spec["entry"], spec["local_repo"]
        if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
            raise CollectionInputError("Expected an exact full commit ID")
        _path(entry, root=True)
        if not isinstance(root, str) or not root or len(root) > 4096:
            raise CollectionInputError("Expected a local repository path")
        pin = {"repository": repository, "commit": commit, "entry": entry}
        key = _digest(pin)
        if key in nodes:
            raise CollectionInputError("Duplicate exact source pin")
        identity = proposed_id(repository, str(_path(entry).parent), "skill")
        row = {"pin": pin, "proposed_identity": None,
               "owner_binding": "claimed_locator_not_authenticated"}
        local[key] = root
        try:
            detection = detect_git(root, commit, entry)
        except (CollectionInputError, OSError, UnicodeError):
            row.update(status="source_unavailable_or_unsupported")
        else:
            try:
                package = _package_observation(root, detection)
            except (CollectionInputError, OSError, UnicodeError):
                package = {"status": "incomplete", "reason": "package_readback_unavailable_or_over_limit"}
            row.update(detection=detection, physical_readback=package, status="observed")
            if package.get("identity_status") == "source_locator_candidate":
                row["proposed_identity"] = identity
        nodes[key] = row
    return nodes, local


def _order(active, dependencies, checks):
    """Cold prerequisite-success queue; review/failed prerequisites do not release parents."""
    reverse = {node: set() for node in active}
    remaining = {node: len(dependencies[node]) for node in active}
    for parent, children in dependencies.items():
        for child in children:
            reverse[child].add(parent)
    queue = [node for node in active if remaining[node] == 0 and checks[node] == "verified"]
    heapq.heapify(queue)
    ordered = []
    while queue:
        node = heapq.heappop(queue)
        ordered.append(node)
        for parent in sorted(reverse[node]):
            remaining[parent] -= 1
            if remaining[parent] == 0 and checks[parent] == "verified":
                heapq.heappush(queue, parent)
    return ordered, sorted(active - set(ordered))


def preview_git_graph(manifest, review=None):
    """Observe multiple explicit pins; optionally order their reviewed active subset.

    Local paths are not in the receipt. A canonical repository locator is a
    caller-supplied provenance claim, not remote authentication. Only exact
    source bytes are proven. No graph or scope receipt grants write authority.
    """
    require_enabled(COLLECTION)
    require_posix_backend("collection graph")
    nodes, local = _observe(manifest)
    observation = {"schema_version": "skilltrace-collection-graph-observation/v1",
                   "nodes": nodes, "semantic_completeness": "unknown",
                   "graph_sealed": False}
    seal = _digest(observation)
    observation["observation_sha256"] = seal
    if review is None:
        return {**observation, "status": "review_required"}
    _fields(review, ("observation_sha256", "roots", "scopes", "relations", "complete"))
    if review["observation_sha256"] != seal:
        raise CollectionInputError("Graph observation changed; review the new evidence")
    roots, scopes, edges = review["roots"], review["scopes"], review["relations"]
    if (not isinstance(roots, list) or not roots or any(not _hex(k) or k not in nodes for k in roots)
            or len(set(roots)) != len(roots) or not isinstance(scopes, dict)
            or set(scopes) - set(nodes) or not isinstance(edges, list) or len(edges) > MAX_EDGES
            or not isinstance(review["complete"], list)
            or any(not _hex(k) or k not in nodes for k in review["complete"])
            or len(set(review["complete"])) != len(review["complete"])):
        raise CollectionInputError("Invalid reviewed graph selection")
    complete = set(review["complete"])
    rows, seen = {}, set()
    for edge in edges:
        _fields(edge, ("source", "target", "role", "active", "evidence_path", "evidence_sha256"))
        source, target, role, active = (edge[k] for k in ("source", "target", "role", "active"))
        if (not _hex(source) or source not in nodes or not _hex(target)
                or not isinstance(role, str) or role not in ("required", "advisory", "optional", "conditional", "alternative", "unknown")
                or (active is not None and type(active) is not bool)):
            raise CollectionInputError("Invalid typed relation")
        expected = {"required": True, "advisory": False, "optional": False, "unknown": None,
                    "alternative": None}
        if role != "conditional" and active is not expected[role]:
            raise CollectionInputError("Relation activation is inconsistent with its role")
        evidence = edge["evidence_path"]
        _path(evidence)
        documents = nodes[source].get("detection", {}).get("documents", {})
        if not _hex(edge["evidence_sha256"]) or documents.get(evidence) != edge["evidence_sha256"]:
            raise CollectionInputError("Relation must cite an exact observed source document")
        if (source, target) in seen:
            raise CollectionInputError("Duplicate or conflicting source relation")
        seen.add((source, target))
        rows.setdefault(source, []).append(edge)
    # Only an explicitly active path can select another source. An advisory
    # label is kept in the graph but does not silently activate its target.
    active_nodes, pending = set(roots), sorted(roots)
    while pending:
        node = pending.pop()
        for edge in rows.get(node, []):
            target = edge["target"]
            if edge["active"] is True and target in nodes and target not in active_nodes:
                active_nodes.add(target)
                pending.append(target)
    checks, reasons, scope_results, dependencies, identities = {}, {}, {}, {}, {}
    for node in sorted(active_nodes):
        row = nodes[node]
        dependencies[node] = set()
        blocked, uncertain = [], []
        if row["status"] != "observed":
            blocked.append("source_unavailable_or_unsupported")
        else:
            if row["physical_readback"].get("identity_status") != "source_locator_candidate":
                uncertain.append("unresolved_manifest_identity")
            else:
                identities.setdefault(row["proposed_identity"], []).append(node)
            if row["physical_readback"]["status"] != "regular_blobs_verified":
                blocked.append("incomplete_physical_package")
            if node not in scopes:
                uncertain.append("scope_review_missing")
            else:
                pin = row["pin"]
                result = preview_git_scope(local[node], pin["commit"], pin["entry"], scopes[node])
                scope_results[node] = result
                if result["detection_sha256"] != row["detection"]["detection_sha256"]:
                    raise CollectionInputError("Scope and graph observations differ")
                if result["status"] == "blocked":
                    blocked.append("scope_blocked")
                elif result["status"] != "selected_scope_available":
                    uncertain.append("scope_review_required")
        if node not in complete:
            uncertain.append("relation_review_incomplete")
        for edge in rows.get(node, []):
            if edge["active"] is None:
                uncertain.append("unresolved_relation")
            elif edge["active"]:
                if edge["target"] not in nodes:
                    blocked.append("required_target_not_selected")
                else:
                    dependencies[node].add(edge["target"])
                if edge["evidence_path"] not in scope_results.get(node, {}).get("selected_paths", []):
                    uncertain.append("active_relation_evidence_outside_scope")
        reasons[node] = {"blocked": sorted(set(blocked)), "review": sorted(set(uncertain))}
        checks[node] = "blocked" if blocked else "review" if uncertain else "verified"
    for pins in identities.values():
        if len(pins) > 1:
            for node in pins:
                reasons[node]["review"].append("multiple_active_versions_of_one_proposed_identity")
                if checks[node] == "verified":
                    checks[node] = "review"
    _, cyclic = _order(active_nodes, dependencies, {node: "verified" for node in active_nodes})
    for node in cyclic:
        reasons[node]["blocked"].append("cycle_or_cycle_dependent")
        checks[node] = "blocked"
    order, pending = _order(active_nodes, dependencies, checks)
    status = ("blocked" if any(v == "blocked" for v in checks.values()) else
              "review_required" if pending else "reviewed_source_graph_available")
    return {**observation, "schema_version": "skilltrace-collection-graph-preview/v1",
            "status": status, "review_sha256": _digest(review), "active_nodes": sorted(active_nodes),
            "relations": sorted(edges, key=lambda edge: (edge["source"], edge["target"])),
            "checks": checks, "reasons": reasons, "scopes": scope_results,
            "verification_order": order, "unreleased_nodes": pending, "cycle_or_cycle_dependent": cyclic,
            "graph_sealed": False, "runtime_readiness": "not_established"}
