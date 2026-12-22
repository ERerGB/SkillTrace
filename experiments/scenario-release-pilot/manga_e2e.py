"""Experimental host adapter for a profile-bound, intact Scenario release."""
import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import secrets
import tempfile
import time
from pathlib import Path

from app_server import AppServer

ORIGIN = "https://github.com/scenario-labs/skills.git"
TAG = "skills-v0.64.0"
COMMIT = "ba5474f9524b504f77834029e88bc6eac863325d"
PROFILE = ("codex", "gpt-6.2-astra", "high")
TASK = (
    "Prepare a local production brief for an original four-panel gag manga about a baker and a clock. "
    "Give the four beats, the reading order for a print page with two strips, the minimum lettering "
    "size for a single strip posted to a phone, and the comic production workflow's proof and cold-read "
    "checks. Consult the installed editorial guidance and cite the local source files you used. "
    "This is planning only. Do not generate images, access the network, spend credits or edit files."
)


def git(*args, cwd=None):
    return subprocess.check_output(["git", "-c", "advice.detachedHead=false", *map(str, args)], cwd=cwd)


def read_json(path):
    return json.loads(path.read_text())


def copy_release(source, target, bare=False):
    options = ["--bare"] if bare else []
    git("clone", "--quiet", "--depth", "1", "--no-local", "--branch", TAG, *options, source.as_uri(), target)
    assert git("rev-parse", "HEAD", cwd=target).decode().strip() == COMMIT
    git("remote", "set-url", "origin", ORIGIN, cwd=target)
    assert not (target / ("objects" if bare else ".git/objects") / "info/alternates").exists()


def verify_tree(root):
    listing = git("ls-tree", "-rz", COMMIT, cwd=root)
    paths = set()
    for line in listing.split(b"\0"):
        if not line:
            continue
        header, name = line.split(b"\t", 1)
        mode, kind, expected = header.split()
        assert kind == b"blob"
        rel = os.fsdecode(name)
        paths.add(rel)
        path = root / rel
        bits = path.lstat().st_mode
        if mode == b"120000":
            assert stat.S_ISLNK(bits)
            content = os.fsencode(os.readlink(path))
        else:
            assert stat.S_ISREG(bits)
            assert bool(bits & 0o111) == (mode == b"100755")
            content = path.read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
        assert actual == expected.decode(), rel
    assert not git("status", "--porcelain", "--untracked-files=all", cwd=root)
    groups = read_json(root / ".claude-plugin/marketplace.json")["plugins"]
    catalog = read_json(root / "skills-manifest.json")["skills"]
    grouped = [Path(path).as_posix() for group in groups for path in group["skills"]]
    assert len(grouped) == len(set(grouped))
    assert set(grouped) == {entry["path"] for entry in catalog}
    entries = {(root / path / "SKILL.md").resolve() for path in grouped}
    assert all(path.is_file() for path in entries)
    return entries, {"commit": COMMIT, "tree": git("rev-parse", "HEAD^{tree}", cwd=root).decode().strip(),
                     "origin": ORIGIN, "files": len(paths), "groups": len(groups), "entries": len(entries)}


def select(thread, bindings):
    key = ("codex", thread.get("model"), thread.get("reasoningEffort"))
    return bindings.get(key)


def read_evidence(records, root, tid, turn_id, workspace, source):
    # Code-mode joins several shell reads in a single tool call. Match its output
    # to that call's ID and require the actual file text as well as the path.
    evidence = {
        "manga_entry": ("skills/scenario-mangaka/SKILL.md", "The parent's defaults"),
        "comic_parent": ("skills/scenario-comic-creator/SKILL.md", "A comic fails"),
        "four_panel_reference": ("skills/scenario-mangaka/references/four-koma.md", "Four panels of equal size"),
    }
    pending = {}
    matches = set()
    correct_session = active = outside = False
    for row in records:
        data = row.get("payload", {})
        if row["type"] == "session_meta":
            correct_session = data.get("id") == tid and Path(data["cwd"]).resolve() == workspace
        elif row["type"] == "turn_context":
            active = data.get("turn_id") == turn_id
        elif row["type"] == "response_item" and correct_session and active:
            if data.get("type") in ("custom_tool_call", "function_call"):
                cmd = data.get("input") or data.get("arguments", "")
                if str(source) + "/" in cmd or ("manga-author-" in cmd and "manga-recipient-" in str(workspace)):
                    outside = True
                pending[data["call_id"]] = cmd
            elif data.get("type") in ("custom_tool_call_output", "function_call_output"):
                cmd = pending.pop(data["call_id"], "")
                stdout = json.dumps(data.get("output", ""), ensure_ascii=False)
                for label, (rel, excerpt) in evidence.items():
                    # Accept a shared cwd/prefix for a batch of read commands.
                    path = Path(rel)
                    # The client can build a read from a base, family and filename
                    # in a JS loop. Require all three and a distinctive source excerpt.
                    components = (str(root), path.parts[1], path.name)
                    if all(part in cmd for part in components) and excerpt in stdout:
                        matches.add(label)
    return sorted(matches), outside


def assess(events, turn_id):
    output = []
    for event in events:
        params = event.get("params", {})
        if params.get("turnId") != turn_id or event["method"] != "item/completed":
            continue
        item = params["item"]
        if item["type"] == "agentMessage" and item.get("phase") != "commentary":
            output.append(item.get("text", ""))
    answer = "\n".join(output)
    folded = answer.lower().replace("**", "")
    attributes = {"phone_lettering": bool(re.search(r"2\s*(?:%|percent)", folded)) and "width" in folded,
                  "right_strip_first": bool(re.search(r"right.{0,45}(?:first|before|then|→)|first.{0,30}right", folded)),
                  "proof": "proof" in folded, "cold_read": bool(re.search(r"cold[- ]read", folded))}
    return {"answer_checks": attributes}


def restore_profile(observed, packet_root, target):
    """Select the one approved experiment binding before creating a workspace copy."""
    binding = read_json(packet_root / "binding.json")
    if tuple(binding["profile"]) != PROFILE or not select(observed, {PROFILE: binding}):
        raise ValueError("No approved release for the observed profile")
    if (binding["origin"], binding["tag"], binding["commit"]) != (ORIGIN, TAG, COMMIT):
        raise ValueError("Binding does not identify the approved upstream release")
    packet = packet_root / binding["commit"]
    assert git("rev-parse", TAG + "^{commit}", cwd=packet).decode().strip() == COMMIT
    copy_release(packet, target)
    return verify_tree(target)


def write_binding(packet_root):
    binding = dict(profile=PROFILE, origin=ORIGIN, tag=TAG, commit=COMMIT)
    (packet_root / "binding.json").write_text(json.dumps(binding))


def export_workspace(target, packet_root, destination):
    copy_release(target, destination / COMMIT, bare=True)
    (destination / "binding.json").write_bytes((packet_root / "binding.json").read_bytes())


def run_workspace(workspace, packet_root, source):
    workspace.mkdir()
    target = workspace.parent / ("store-" + secrets.token_hex(6))
    host = AppServer(workspace)
    try:
        started = host.call("thread/start", cwd=str(workspace), model=PROFILE[1], sandbox="read-only",
                            approvalPolicy="never", ephemeral=False)
        tid = started["thread"]["id"]
        host.call("thread/settings/update", threadId=tid, model=PROFILE[1], effort=PROFILE[2])
        observed = host.call("thread/read", threadId=tid)["thread"]
        entries, integrity = restore_profile(observed, packet_root, target)
        host.call("skills/extraRoots/set", extraRoots=sorted(str(p.parent) for p in entries))
        catalog = host.call("skills/list", cwds=[str(workspace)], forceReload=True)["data"][0]["skills"]
        active = [row for row in catalog if row["enabled"]]
        discovered = {Path(row["path"]).resolve() for row in active}
        assert entries <= discovered, (len(entries), len(entries - discovered))
        names = {p.parent.name for p in entries}
        assert not any(row["name"] in names and Path(row["path"]).resolve() not in entries for row in active)
        before = len(host.events)
        turn = host.call("turn/start", threadId=tid, input=[{"type": "text", "text": TASK, "text_elements": []}])
        turn_id = turn["turn"]["id"]
        deadline = time.monotonic() + 180
        while True:
            done = next((e["params"]["turn"] for e in host.events[before:] if e["method"] == "turn/completed"
                         and e["params"]["turn"]["id"] == turn_id), None)
            if done:
                break
            host.receive(deadline)
        assert done["status"] == "completed", done["status"]
        thread = host.call("thread/read", threadId=tid)["thread"]
        contexts = set()
        with Path(thread["path"]).open() as records:
            for line in records:
                row = json.loads(line)
                data = row.get("payload", {})
                if row.get("type") == "turn_context" and data.get("turn_id") == turn_id:
                    contexts.add((data.get("model"), data.get("effort")))
        assert contexts == {PROFILE[1:]}
        assert not any(e["method"] == "model/rerouted" for e in host.events[before:])
        result = assess(host.events[before:], turn_id)
        with Path(thread["path"]).open() as records:
            reads, outside = read_evidence((json.loads(line) for line in records), target, tid, turn_id, workspace, source)
        result.update(file_reads=reads, outside_source_read=outside)
        assert verify_tree(target)[1] == integrity
        result.update(integrity=integrity, profile=list(PROFILE), native_entries=len(entries & discovered))
        return result, target
    finally:
        host.close()


def offline(source):
    """Verify the transport and exact tree without starting Codex or calling a model."""
    observed = {"model": PROFILE[1], "reasoningEffort": PROFILE[2]}
    with tempfile.TemporaryDirectory() as folder:
        transport = Path(folder) / "portable"
        transport.mkdir()
        with tempfile.TemporaryDirectory(dir=folder) as author:
            author_input = Path(author) / "input"
            author_input.mkdir()
            (author_input / COMMIT).symlink_to(source, target_is_directory=True)
            write_binding(author_input)
            author_copy = Path(author) / "store"
            _, original = restore_profile(observed, author_input, author_copy)
            export_workspace(author_copy, author_input, transport)

        restored = Path(folder) / "recipient"
        for model, effort in [(PROFILE[1], "low"), (PROFILE[1], None), ("unmapped", "high")]:
            try:
                restore_profile({"model": model, "reasoningEffort": effort}, transport, restored)
            except ValueError as error:
                assert str(error) == "No approved release for the observed profile"
            else:
                raise AssertionError("Unmapped profile restored a copy")
            assert not restored.exists()
        _, integrity = restore_profile(observed, transport, restored)
        assert integrity == original
        recorded = read_json(Path(__file__).with_name("receipt.json"))
        assert integrity == recorded["workspaces"]["recipient"]["integrity"]
        relative = "skills/scenario-mangaka/references/four-koma.md"
        with (restored / relative).open("ab") as file:
            file.write(b"fixture mutation")
        try:
            verify_tree(restored)
        except AssertionError as error:
            assert str(error) == relative
        else:
            raise AssertionError("Modified reference passed verification")
    print(json.dumps(integrity, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--offline", action="store_true")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="Live run receipt destination")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O; this experiment uses assertions to verify results.")
    if args.live and not args.out:
        parser.error("--live requires --out")

    source = args.source.resolve()
    assert git("remote", "get-url", "origin", cwd=source).decode().strip() == ORIGIN
    if args.offline:
        offline(source)
        return 0
    receipt = {"scenario_release": TAG, "ordinary_prompt": TASK, "workspaces": {}}
    with tempfile.TemporaryDirectory(prefix="scenario-e2e-") as temp:
        transport = Path(temp) / "portable"
        transport.mkdir()
        author_input = Path(temp) / "author-input"
        author_input.mkdir()
        (author_input / COMMIT).symlink_to(source, target_is_directory=True)
        write_binding(author_input)
        for name in ("author", "recipient"):
            with tempfile.TemporaryDirectory(prefix="manga-" + name + "-") as folder:
                workspace = Path(folder) / "project"
                packet = author_input if name == "author" else transport
                row, target = run_workspace(workspace, packet, source)
                if name == "author":
                    export_workspace(target, packet, transport)
                receipt["workspaces"][name] = row
                args.out.write_text(json.dumps(receipt, indent=2) + "\n")
                print(name, row["file_reads"], row["answer_checks"], flush=True)
    return 0 if all(len(row["file_reads"]) == 3 and not row["outside_source_read"]
                    and all(row["answer_checks"].values()) for row in receipt["workspaces"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
