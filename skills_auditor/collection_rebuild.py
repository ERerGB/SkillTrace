"""In-process logical receipts for freshly verified pinned Collection graphs."""
from collections import defaultdict
from skills_auditor.collection_detection import CollectionInputError, _digest
from skills_auditor.collection_graph import preview_git_graph
from skills_auditor.features import COLLECTION, require_enabled

_POLICY = "skilltrace-reviewed-source-logical-receipt/v1"

def _project(graph):
    """Only current, independently verified graph reports are projected."""
    records, relations = {}, defaultdict(list)
    for e in graph["relations"]:
        relations[e["source"]].append(e)
    for node in graph["active_nodes"]:
        edges = relations[node]
        signature = _digest({
            "source": graph["nodes"][node],
            "scope": graph["scopes"].get(node),
            "relations": edges,
            "check": graph["checks"][node],
            "reasons": graph["reasons"][node],
        })
        records[node] = (signature, tuple(sorted(e["target"] for e in edges if e["active"] is True)))
    return records

def _dirty(previous, current):
    dirty = {node for node in previous.keys() | current.keys() if previous.get(node) != current.get(node)}
    reverse = defaultdict(set)
    for records in (previous, current):
        for parent, (_, children) in records.items():
            for child in children:
                reverse[child].add(parent)
    queue = list(dirty)
    while queue:
        for parent in reverse[queue.pop()]:
            if parent not in dirty:
                dirty.add(parent)
                queue.append(parent)
    return dirty

def _derive(records, ordered, generation, previous, memo, previous_generation,
            current_complete, previous_complete, force_full=False):
    """One logical receipt per current successful node; no readiness decision."""
    if len(set(ordered)) != len(ordered) or set(ordered) - records.keys():
        raise CollectionInputError("Invalid prerequisite verification order")
    dirty = _dirty(previous, records)
    if force_full:
        mode = "forced_cold"
    elif previous_generation is None:
        mode = "initial_cold"
    elif generation != previous_generation:
        mode = "generation_changed"
    elif not current_complete or not previous_complete:
        mode = "incomplete_graph_cold"
    elif ordered and len(dirty.intersection(ordered))*3 >= len(ordered)*2:
        mode = "dense_change_cold"
    else:
        mode = "reverse_incremental"
    computed, reused, next_memo = [], [], {}
    for node in ordered:
        signature, children = records[node]
        if any(child not in next_memo for child in children):
            raise CollectionInputError("Verified prerequisite lacks a current logical receipt")
        input_key = (_POLICY, generation, node, signature,
                     tuple((child, next_memo[child][1]) for child in children))
        prior = memo.get(node)
        if mode == "reverse_incremental" and node not in dirty and prior is not None and prior[0] == input_key:
            value = prior[1]
            reused.append(node)
        else:
            value = _digest(input_key)
            computed.append(node)
        next_memo[node] = (input_key, value)
    return {
        "policy": _POLICY,
        "generation": generation,
        "mode": mode,
        "dirty_nodes": sorted(dirty),
        "removed_nodes": sorted(previous.keys() - records.keys()),
        "recomputed_receipts": computed,
        "reused_receipts": reused,
        "logical_receipts": {node: entry[1] for node, entry in next_memo.items()},
        "source_readback_skipped": False,
        "cache_scope": "in_process_only",
        "source_preview_basis": "current_graph_only",
    }, next_memo

class CollectionVerificationSession:
    """Caller-owned, sequential, in-process logical receipt values.

    No import/export of cache state. Every call observes and verifies the
    pinned sources and graph anew. Reuse never changes current graph status.
    Not a thread-safe or persistent session, nor an authorization boundary.
    """
    def __init__(self):
        self._reset()

    def _reset(self):
        self._records = {}
        self._memo = {}
        self._generation = None
        self._complete = False

    def rebuild(self, manifest, review, *, generation, force_full=False):
        try:
            require_enabled(COLLECTION)
            if not isinstance(generation, str) or not generation or len(generation) > 128 or any(ord(c) < 32 for c in generation):
                raise CollectionInputError("Expected a bounded generation label")
            if type(force_full) is not bool:
                raise CollectionInputError("Expected explicit full-mode boolean")
            if review is None:
                raise CollectionInputError("A reviewed source graph is required")
            graph = preview_git_graph(manifest, review)
            records = _project(graph)
            complete = graph["status"] == "reviewed_source_graph_available"
            result, memo = _derive(records, graph["verification_order"], generation,
                                   self._records, self._memo, self._generation,
                                   complete, self._complete, force_full)
        except Exception:
            self._reset()
            raise
        self._records, self._memo, self._generation, self._complete = records, memo, generation, complete
        return {"schema_version": "skilltrace-collection-transition/v1",
                "graph": graph, "transition": result, "graph_sealed": False,
                "runtime_readiness": "not_established"}


def rebuild_git_collection(manifest, review, *, generation, previous_manifest=None,
                           previous_review=None, previous_generation=None, force_full=False):
    """Compare one or two explicitly reviewed source snapshots, never saved cache JSON."""
    require_enabled(COLLECTION)
    if (previous_manifest is None) != (previous_review is None) or (
            previous_manifest is None and previous_generation is not None):
        raise CollectionInputError("Previous manifest and review must be supplied together")
    session = CollectionVerificationSession()
    prior = None
    if previous_manifest is not None:
        prior = session.rebuild(previous_manifest, previous_review,
                                generation=generation if previous_generation is None else previous_generation)
    result = session.rebuild(manifest, review, generation=generation, force_full=force_full)
    result["previous_transition"] = None if prior is None else prior["transition"]
    return result
