"""Read-only, pinned source identity observations for Skill repositories.

An ID is a proposed portable identity, not permission to install. Git source
locations, package trees and native entrypoints remain separate. Reviewed
source relationships are explicit inputs, never inferred from name or bytes.
"""
import os
import re
import subprocess
import uuid
from collections import defaultdict
from pathlib import Path, PurePosixPath

from ..cli import (_IGNORE_SKILL_SCAN_SEGMENTS, _extract_frontmatter,
                   _parse_frontmatter_scalars, skill_alias_for_install_root)
from .common import PREFIX, digest, fail, fields, identifier, relative
from .directory import skill_uuid
from .sources import PLUGIN_MARKERS

MAX_MANIFEST = 512 * 1024
MAX_MANIFEST_TOTAL = 128 * 1024 * 1024
MAX_TREE_OUTPUT = 32 * 1024 * 1024
OID = re.compile(r"[0-9a-f]{40}")


def repository_url(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
        fail("source_identity_repository", "Supply a credential-free canonical GitHub repository URL without .git.")
    owner, repo = value.split("/")[-2:]
    if owner in {".", ".."} or repo in {".", ".."} or repo.lower().endswith(".git"):
        fail("source_identity_repository", "Invalid canonical GitHub repository URL.")
    return value.lower()


def proposed_id(repository, path, kind):
    # Keep object types namespaced; a repository path is a locator, not evidence
    # that two different paths are the same capability.
    return str(uuid.uuid5(uuid.NAMESPACE_URL,
                          "skilltrace:" + kind + ":" + repository + "#" + path))


def git(root, *args, data=None):
    env = {key: value for key, value in os.environ.items()
           if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                          "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                          "GIT_NAMESPACE", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"}}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    try:
        return subprocess.check_output(
            ["git", "--no-pager", "-c", "core.hooksPath=/dev/null",
             "-c", "core.fsmonitor=", "-c", "protocol.allow=never",
             "-C", str(root), *args], input=data, env=env,
            stderr=subprocess.PIPE, timeout=90)
    except (OSError, subprocess.SubprocessError) as error:
        fail("source_identity_git", "Pinned local Git objects could not be read.", error=str(error))


def tree_entries(root, commit):
    if not isinstance(commit, str) or not OID.fullmatch(commit):
        fail("source_identity_commit", "Supply an exact 40-character Git commit.")
    if git(root, "rev-parse", commit + "^{commit}").decode().strip() != commit:
        fail("source_identity_commit", "Git commit did not resolve exactly.")
    raw = git(root, "ls-tree", "-r", "-t", "-z", "--full-tree", commit)
    if len(raw) > MAX_TREE_OUTPUT:
        fail("source_identity_capacity", "Git tree enumeration exceeds its bound.")
    rows = {}
    for record in raw.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        try:
            name = path.decode("utf-8")
        except UnicodeError:
            fail("source_identity_path", "Git tree has a path that is not UTF-8.")
        relative(name)
        if name in rows:
            fail("source_identity_path", "Duplicate Git tree path.")
        rows[name] = (mode, kind, oid)
    rows["."] = ("040000", "tree", git(root, "rev-parse", commit + "^{tree}").decode().strip())
    return rows


def manifest_blobs(root, rows):
    oids = sorted({row[2] for row in rows if row[0] in {"100644", "100755"}})
    if not oids:
        return {}, {}
    sizes = {}
    issues = {}
    data = ("".join(oid + "\n" for oid in oids)).encode()
    observations = git(root, "cat-file", "--batch-check", data=data).decode("ascii").splitlines()
    if len(observations) != len(oids):
        fail("source_identity_git", "Incomplete manifest size observations.")
    for oid, observation in zip(oids, observations):
        if observation == oid + " missing":
            issues[oid] = "missing_manifest_blob"
            continue
        actual, kind, size = observation.split()
        if actual != oid or kind != "blob":
            fail("source_identity_git", "Manifest object type did not match the tree.")
        if int(size) <= MAX_MANIFEST:
            sizes[oid] = int(size)
        else:
            issues[oid] = "manifest_capacity"
    if sum(sizes.values()) > MAX_MANIFEST_TOTAL:
        fail("source_identity_capacity", "Skill metadata exceeds its aggregate bound.")
    if not sizes:
        return {}, issues
    raw = git(root, "cat-file", "--batch", data=("".join(oid + "\n" for oid in sizes)).encode())
    result = {}
    offset = 0
    for oid, size in sizes.items():
        end = raw.index(b"\n", offset)
        header = raw[offset:end].decode("ascii").split()
        if header != [oid, "blob", str(size)] or raw[end + 1 + size:end + 2 + size] != b"\n":
            fail("source_identity_git", "Manifest blob did not match the enumerated Git object.")
        result[oid] = raw[end + 1:end + 1 + size]
        offset = end + 2 + size
    if offset != len(raw):
        fail("source_identity_git", "Unexpected manifest blob output.")
    return result, issues


def manifest_name(raw, path):
    lines, error = _extract_frontmatter(raw.decode("utf-8", errors="replace"))
    if error is not None:
        return None, error
    values, findings = _parse_frontmatter_scalars(lines, Path(path))
    name = values.get("name", "").strip()
    if any(f.code == "duplicate_frontmatter_key" for f in findings):
        return None, "duplicate_frontmatter_key"
    if not name:
        return None, "missing_name"
    if not skill_alias_for_install_root(name):
        return None, "invalid_alias"
    return name, None


def reviewed_relations(review, repository, commit, rows, entries):
    if review is None:
        return {}, {}, []
    fields(review, {"schema_version", "repository", "commit", "relations", "skill_ids"}, {"references"})
    if (review["schema_version"] != PREFIX + "source-identity-review/v1"
            or repository_url(review["repository"]) != repository or review["commit"] != commit):
        fail("source_identity_review", "Review must bind this exact repository and commit.")
    if not isinstance(review["relations"], dict) or not isinstance(review["skill_ids"], dict):
        fail("source_identity_review", "Relations and Skill IDs must be path-keyed objects.")
    links = review["relations"]
    for path, relation in links.items():
        fields(relation, {"canonical_path", "evidence_path", "reason"})
        canonical = relative(relation["canonical_path"])
        evidence = relative(relation["evidence_path"])
        if (path not in entries or canonical not in entries or path == canonical
                or canonical in links or not entries[path]["name"]
                or entries[path]["name"] != entries[canonical]["name"]
                or rows.get(evidence, (None,))[0] not in {"100644", "100755"}
                or not isinstance(relation["reason"], str) or not relation["reason"].strip()):
            fail("source_identity_review", "Review requires distinct direct paths, matching names and pinned evidence.", path=path)
    ids = {}
    for path, key in review["skill_ids"].items():
        if path not in entries or path in links or not entries[path]["name"]:
            fail("source_identity_review", "Existing UUID must belong to a canonical observed path.", path=path)
        ids[path] = skill_uuid(key)
    references = review.get("references", [])
    if not isinstance(references, list):
        fail("source_identity_review", "Reviewed router references must be a list.")
    seen = set()
    for edge in references:
        fields(edge, {"router_path", "canonical_path", "reference_path", "evidence_path", "reason"}, {"resources_path"})
        router = relative(edge["router_path"])
        canonical = relative(edge["canonical_path"])
        resource = relative(edge["reference_path"])
        evidence = relative(edge["evidence_path"])
        if (router not in entries or canonical not in entries or canonical in links or router == canonical
                or not resource.startswith(("" if router == "." else router + "/"))
                or PurePosixPath(resource).name == "SKILL.md"
                or resource in seen or not entries[router]["name"] or not entries[canonical]["name"]
                or rows.get(resource, (None,))[0] not in {"100644", "100755"}
                or rows.get(evidence, (None,))[0] not in {"100644", "100755"}
                or not isinstance(edge["reason"], str) or not edge["reason"].strip()):
            fail("source_identity_review", "Reference edge requires verified source locations and pinned evidence.")
        if "resources_path" in edge:
            resources = relative(edge["resources_path"])
            if (not resources.startswith(("" if router == "." else router + "/"))
                    or rows.get(resources, (None,))[0] != "040000"):
                fail("source_identity_review", "Reference resources must be a tree within the router.")
        seen.add(resource)
    return links, ids, references


def source_index(root, repository, commit, review=None, selected=()):
    repository = repository_url(repository)
    rows = tree_entries(root, commit)
    ignored = _IGNORE_SKILL_SCAN_SEGMENTS | {".skills-auditor-local"}
    manifests = {p: row for p, row in rows.items()
                 if PurePosixPath(p).name == "SKILL.md"
                 and not (set(PurePosixPath(p).parts) & ignored)}
    blobs, issues = manifest_blobs(root, manifests.values())
    plugin_roots = set()
    for path in rows:
        parts = PurePosixPath(path).parts
        if parts and parts[-1] in PLUGIN_MARKERS and rows[path][1] == "tree":
            plugin_roots.add(str(PurePosixPath(path).parent))
    entries = {}
    for manifest, (mode, kind, oid) in sorted(manifests.items()):
        path = str(PurePosixPath(manifest).parent)
        if mode not in {"100644", "100755"}:
            name, issue = None, "non_regular_manifest"
        elif oid not in blobs:
            name, issue = None, issues[oid]
        else:
            name, issue = manifest_name(blobs[oid], manifest)
        tree_oid = rows[path][2]
        artifact = proposed_id(repository, path, "artifact")
        parents = [p for p in plugin_roots if p == "." or path == p or path.startswith(p + "/")]
        plugin = max(parents, key=lambda p: len(PurePosixPath(p).parts)) if parents else None
        entries[path] = {"path": path, "manifest_path": manifest, "manifest_oid": oid,
                         "name": name, "alias": skill_alias_for_install_root(name) if name else None,
                         "artifact_id": artifact, "git_tree_oid": tree_oid,
                         "artifact_revision": digest([artifact, tree_oid]),
                         "plugin_root": plugin,
                         "entry_status": "observed" if name else "unresolved_manifest",
                         "manifest_issue": issue}
    relations, existing, references = reviewed_relations(review, repository, commit, rows, entries)
    assigned = {}
    for path, entry in entries.items():
        if not entry["name"]:
            entry.update(skill_id=None, canonical_path=None,
                         identity_status="unresolved_manifest", relation=None)
            continue
        link = relations.get(path)
        canonical = link["canonical_path"] if link else path
        skill_id = existing.get(canonical) or proposed_id(repository, canonical, "skill")
        if skill_id in assigned and assigned[skill_id] != canonical:
            fail("source_identity_review", "A Skill UUID cannot identify unrelated canonical paths.")
        assigned[skill_id] = canonical
        entry.update(skill_id=skill_id, canonical_path=canonical,
                     identity_status=("reviewed_relation" if link else
                                      "existing_uuid" if canonical in existing else "source_locator_candidate"),
                     relation=({**link, "evidence_blob_oid": rows[link["evidence_path"]][2]} if link else None))
    edges = []
    for edge in references:
        path = edge["reference_path"]
        artifact = proposed_id(repository, path, "reference")
        resources_oid = rows[edge["resources_path"]][2] if "resources_path" in edge else None
        edges.append({**edge, "kind": "reviewed_materialized_reference",
                      "router_skill_id": entries[edge["router_path"]]["skill_id"],
                      "skill_id": entries[edge["canonical_path"]]["skill_id"],
                      "artifact_id": artifact, "reference_blob_oid": rows[path][2],
                      "resources_tree_oid": resources_oid,
                      "artifact_revision": digest([artifact, rows[path][2], resources_oid]),
                      "evidence_blob_oid": rows[edge["evidence_path"]][2],
                      "installable_entry": False})
    aliases = defaultdict(list)
    for path, entry in entries.items():
        if entry["alias"]:
            aliases[entry["alias"]].append(path)
    collisions = [{"alias": alias, "paths": paths,
                   "distinct_skill_ids": len({entries[p]["skill_id"] for p in paths}),
                   "distinct_trees": len({entries[p]["git_tree_oid"] for p in paths})}
                  for alias, paths in sorted(aliases.items()) if len(paths) > 1]
    # Select by exact source path only. Do not rename, prefer, flatten or dedup
    # same-name native entries. Existing workspace declaration supports a unique
    # alias and portable UUID per workspace; conflicts require distinct scopes.
    chosen = {}
    chosen_ids = set()
    chosen_aliases = set()
    for path in selected:
        if path not in entries or not entries[path]["name"]:
            fail("source_identity_selection", "Select an exact observed manifest directory.", path=path)
        entry = entries[path]
        alias = identifier(entry["alias"])
        if alias.casefold() in chosen_aliases or entry["skill_id"] in chosen_ids:
            fail("source_identity_selection", "Selected paths collide in one workspace; use separate scopes.")
        chosen[alias] = {key: entry[key] for key in ("path", "skill_id", "artifact_id", "artifact_revision", "git_tree_oid", "plugin_root")}
        chosen_ids.add(entry["skill_id"])
        chosen_aliases.add(alias.casefold())
    return {"schema_version": PREFIX + "source-identity-index/v1",
            "status": "observed", "repository": repository, "commit": commit,
            "identity_scope": "asserted_repository_and_pinned_git_objects",
            "entries": list(entries.values()), "alias_collisions": collisions,
            "reference_edges": edges,
            "selected_entries": chosen,
            "declaration_skill_ids": {alias: record["skill_id"] for alias, record in chosen.items()},
            "summary": {"entries": len(entries), "logical_candidates": len(assigned),
                        "alias_collisions": len(collisions), "reference_edges": len(edges),
                        "unresolved_manifests": sum(e["entry_status"] != "observed" for e in entries.values()),
                        "plugin_owned": sum(e["plugin_root"] is not None for e in entries.values())}}
