"""Read-only public repository identity admission and isolated lifecycle control.

The five pins are the approved Deep Batch. Education-specific review records
come from its explicit pack catalog and deterministic source generator; they
are test evidence, never a generic name-matching or installation algorithm.
No upstream code/instructions are executed.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from runtime_routing_extended import Fixture
from runtime_routing_sources import digest, export, run as routing_run

PINS = {
    "D01": ("scenario-labs/skills", "ba5474f9524b504f77834029e88bc6eac863325d", 207),
    "D06": ("GarethManning/education-agent-skills", "17b648edd3aeab085f3cae80c5c0d769b71cf7c1", 503),
    "D09": ("trailofbits/skills", "c8b882174a4a67ef0ff56ea9eb1f02fd62e764e5", 100),
    "D10": ("nexscope-ai/eCommerce-Skills", "55c38c0fcc487d68041199cbd6a6c70fdd3d1f8a", 162),
    "D11": ("aipoch/medical-research-skills", "e12621d6a3bdc8ef2def65d467bcf0590cbf761a", 605),
}


def git(repo, *args):
    return subprocess.check_output(["git", "-c", "protocol.allow=never", "-C", str(repo), *args])


def education_review(repo, raw):
    """Translate the *reviewed pinned* catalog and generator, without running it."""
    repository, commit, _ = PINS["D06"]
    catalog = json.loads(git(repo, "show", commit + ":plugin-catalog.json"))
    packs = {p["name"]: p for p in catalog["packs"]}
    canonical = {e["path"]: e for e in raw["entries"] if e["path"].startswith("skills/")}
    assert len(canonical) == 165 and len({e["name"] for e in canonical.values()}) == 165
    paths = {e["path"] for e in raw["entries"]}
    trees = set(git(repo, "ls-tree", "-r", "-t", "--name-only", commit).decode().splitlines())
    relations, references, router_paths = {}, [], set()
    for name, pack in packs.items():
        if pack["kind"] == "suite":
            for router in pack["routers"]:
                router_path = f"plugins/{name}/skills/{router['name']}"
                router_paths.add(router_path)
                body = git(repo, "show", commit + ":" + router_path + "/SKILL.md").decode()
                domains = packs[router["sourcePack"]]["domains"]
                for path, source in canonical.items():
                    if path.split("/")[1] not in domains:
                        continue
                    ref = f"{router_path}/references/{source['name']}.md"
                    resources = ref[:-3]
                    assert ref in trees and f"(references/{source['name']}.md)" in body
                    edge = {"router_path": router_path, "canonical_path": path,
                            "reference_path": ref, "evidence_path": "scripts/build-plugins.py",
                            "reason": "Pinned plugin-catalog sourcePack/domains and generated router's explicit reference link."}
                    if resources in trees:
                        edge["resources_path"] = resources
                    references.append(edge)
        else:
            domains = pack["domains"]
            for path, source in canonical.items():
                if domains != ["*"] and path.split("/")[1] not in domains:
                    continue
                member = f"plugins/{name}/skills/{source['name']}"
                assert member in paths
                relations[member] = {"canonical_path": path,
                                     "evidence_path": "scripts/build-plugins.py",
                                     "reason": "Pinned catalog domain membership and generator materializes canonical Skill into this pack."}
    assert paths == set(canonical) | set(relations) | router_paths
    assert len(relations) == 330 and len(references) == 152 and len(router_paths) == 8
    return {"schema_version": "skills-auditor-workspace-source-identity-review/v1",
            "repository": "https://github.com/" + repository, "commit": commit,
            "relations": relations, "references": references, "skill_ids": {}}


def run(root, cli, repos):
    fixture = Fixture(root, cli)
    rows, checks, ids = [], [], {}
    def check(step, expected, observed):
        assert expected == observed and type(expected) == type(observed), (step, expected, observed)
        checks.append({"step": step, "expected": expected, "observed": observed, "status": "passed"})
    def index(key, *extra):
        repo, rev, _ = PINS[key]
        return fixture.call("identity", "index", "--root", repos / key,
                            "--repository", "https://github.com/" + repo, "--commit", rev, *extra)
    for key, (repo, rev, expected) in PINS.items():
        raw = index(key)
        check(key + "-index-preserves-all-entry-paths", expected, raw["summary"]["entries"])
        check(key + "-unreviewed-source-locators-remain-distinct", expected - raw["summary"]["unresolved_manifests"], raw["summary"]["logical_candidates"])
        reviewed = raw
        if key == "D06":
            review = education_review(repos / key, raw)
            review_file = root / "education-review.json"
            review_file.write_text(json.dumps(review))
            reviewed = index(key, "--review", review_file)
            check("education-reviewed-canonical-plus-eight-routers", 173, reviewed["summary"]["logical_candidates"])
            check("education-preserves-152-router-reference-edges", 152, reviewed["summary"]["reference_edges"])
            check("education-references-not-installable", True, all(not e["installable_entry"] for e in reviewed["reference_edges"]))
            for n in ("formative-assessment-loop-designer", "adaptive-hint-sequence-designer"):
                canonical = "skills/ai-learning-science/" + n
                specialized = "plugins/edu-ai/skills/" + n
                legacy = "plugins/education-agent-skills/skills/" + n
                by_path = {e["path"]: e for e in reviewed["entries"]}
                check(n + "-same-reviewed-identity", 1, len({by_path[p]["skill_id"] for p in (canonical,specialized,legacy)}))
                check(n + "-separate-packaging-identities", 3, len({by_path[p]["artifact_id"] for p in (canonical,specialized,legacy)}))
                edge = next(e for e in reviewed["reference_edges"] if e["canonical_path"] == canonical)
                check(n + "-router-reference-targets-canonical", by_path[canonical]["skill_id"], edge["skill_id"])
                selection = index(key, "--review", review_file, "--select", canonical)
                check(n + "-portable-declaration", {n: by_path[canonical]["skill_id"]}, selection["declaration_skill_ids"])
                ids[canonical] = selection["declaration_skill_ids"][n]
            fixture.call("identity", "index", "--root", repos/key, "--repository", "https://github.com/"+repo,
                         "--commit", rev, "--review", review_file,
                         "--select", "skills/ai-learning-science/formative-assessment-loop-designer",
                         "--select", "plugins/edu-ai/skills/formative-assessment-loop-designer", expected=3)
        if key == "D11":
            paths = ["scientific-skills/Academic Writing/cover-letter-drafter",
                     "awesome-med-research-skills/Academic Writing/cover-letter-drafter"]
            for p in paths:
                selection = index(key, "--select", p)
                ids[p] = selection["declaration_skill_ids"]["cover-letter-drafter"]
            check("aipoch-conflicting-name-distinct-ids", True, ids[paths[0]] != ids[paths[1]])
            fixture.call("identity", "index", "--root", repos/key, "--repository", "https://github.com/"+repo,
                         "--commit", rev, "--select", paths[0], "--select", paths[1], expected=3)
        reasons = dict(Counter(e["manifest_issue"] for e in reviewed["entries"] if e["manifest_issue"]))
        check(key + "-unresolved-manifests-accounted-for", reviewed["summary"]["unresolved_manifests"], sum(reasons.values()))
        rows.append({"id": key, "repository": repo, "commit": rev, "raw": raw["summary"],
                     "reviewed": reviewed["summary"], "manifest_issues": reasons,
                     "selected_test_admission": "partial" if reasons else "identity_stage_passed",
                     "scope": "source identity only; runtime compatibility separately required"})
    check("all-five-pinned-repositories-indexed", 1577, sum(r["raw"]["entries"] for r in rows))
    # Same logical Skill, two actual independently managed copies in isolated
    # workspaces. Export exact source trees; do not install a native plugin.
    edu = repos / "D06"
    revision = PINS["D06"][1]
    skill = "formative-assessment-loop-designer"
    canonical = "skills/ai-learning-science/" + skill
    packaged = "plugins/edu-ai/skills/" + skill
    direct = root / "direct-source"
    plugin = root / "plugin-source"
    export(edu, revision, canonical, direct / skill)
    export(edu, revision, packaged, plugin / skill)
    fixture.source("direct", direct, [skill])
    fixture.source("packaged", plugin, [skill])
    a = fixture.workspace("direct-test", ["direct"], {skill: ids[canonical]})
    b = fixture.workspace("packaged-test", ["packaged"], {skill: ids[canonical]})
    plan, _ = fixture.deploy("direct-test", "packaged-test")
    check("same-portable-id-in-two-explicit-scopes", {ids[canonical]: 2},
          dict(Counter(d["skill_id"] for t in plan["targets"] for d in t["plan"]["desired"])))
    v = fixture.call("verify", "direct-test", "packaged-test")
    check("same-logical-skill-has-two-installation-ids", 2,
          len({r["installation_id"] for t in v["targets"] for r in t["results"]}))
    check("same-logical-skill-has-two-content-versions", 2,
          len({r["version_id"] for t in v["targets"] for r in t["results"]}))
    check("direct-installation-correct-bytes", digest(direct / skill), digest(fixture.native(a, skill)))
    check("packaged-installation-correct-bytes", digest(plugin / skill), digest(fixture.native(b, skill)))
    (direct / skill / "synthetic-local-draft.txt").write_text("inert test-only draft")
    fixture.deploy("direct-test")
    check("direct-local-version-no-cross-workspace-mutation", digest(plugin / skill), digest(fixture.native(b, skill)))
    route_root = root / "routing"
    route_root.mkdir()
    result = routing_run(route_root, cli, repos, ids=ids)
    return {"scope": "pinned Git metadata and isolated exact-source byte/lifecycle tests; not actual upstream model runs or plugin-native installation",
            "repositories": rows, "checks": checks, "runtime_source_controls": result["checks"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--git-objects", type=Path, required=True)
    p.add_argument("--cli", type=Path, required=True)
    p.add_argument("--wheel", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    # Verify the executable's installed package bytes against the specified wheel.
    import zipfile
    installed = Path(subprocess.check_output([str(a.cli.parent/"python"), "-c",
        "import skills_auditor; print(skills_auditor.__file__)"], cwd="/tmp", text=True).strip()).parent.parent
    with zipfile.ZipFile(a.wheel) as z:
        for n in z.namelist():
            if n.startswith("skills_auditor/") and n.endswith(".py"):
                assert (installed/n).read_bytes() == z.read(n)
    with tempfile.TemporaryDirectory(prefix="skilltrace-identity-") as d:
        value = run(Path(d), a.cli, a.git_objects)
    value["wheel_sha256"] = hashlib.sha256(a.wheel.read_bytes()).hexdigest()
    a.out.write_text(json.dumps(value, indent=2) + "\n")
    print("identity", len(value["checks"]), "routing", len(value["runtime_source_controls"]), "all passed")


if __name__ == "__main__":
    main()
