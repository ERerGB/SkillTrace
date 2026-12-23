"""Installed console-script routing round-trip; no source module imports."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class TestInstalledWorkspaceRouting(unittest.TestCase):
    def test_default_routed_default_routed_approval_and_isolation(self):
        with tempfile.TemporaryDirectory(prefix="st-routing-e2e-") as folder:
            root = Path(folder).resolve()
            home = root/"home"
            home.mkdir()
            env = dict(os.environ, HOME=str(home))
            def cli(*args, code=0):
                result = subprocess.run([os.environ["SKILLS_AUDITOR_CLI"], "workspace",
                    "--registry-root", str(root/"registry"), *map(str, args)],
                    cwd=root, env=env, text=True, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                return json.loads(result.stdout)
            source = root/"source"
            skill = source/"recipe"
            (skill/"references").mkdir(parents=True)
            (skill/"SKILL.md").write_text("---\nname: recipe\ndescription: test recipe\n---\nRead references/marker.txt\n")
            marker = skill/"references/marker.txt"
            marker.write_text("DEFAULT")
            cli("environment", "add", "local", "--provider", "local", "--generation", "fixture-v1", "--state-dir", root/"node")
            cli("source", "add", "src", "--root", source, "--kind", "local", "--include", "recipe",
                "--entry", "recipe=recipe", "--platform", "codex")
            for name in ("primary", "sibling"):
                workspace = root/name
                workspace.mkdir()
                declared = workspace/"declaration.json"
                declared.write_text(json.dumps({"schema_version": "skills-auditor-workspace-declaration/v1",
                                                "baseline": ["src"], "platforms": ["codex"]}))
                cli("register", name, "--environment", "local", "--path", workspace, "--declaration", declared)
            path = root/"plan.json"
            def apply(plan):
                return cli("apply", path, "--approve-plan-id", plan["plan_id"])
            def read(name):
                return (root/name/".agents/skills/recipe/references/marker.txt").read_text()
            self.assertEqual(apply(cli("plan", "primary", "sibling", "--plan-out", path))["status"], "completed")
            marker.write_text("ROUTED")
            update = cli("plan", "primary", "--plan-out", path)
            self.assertEqual(apply(update)["status"], "completed")
            binding = cli("routing", "bind", "primary", path, "--approve-plan-id", update["plan_id"])
            self.assertEqual(binding["mode"], "on")
            ids = [b["installation_id"] for b in binding["bindings"]]
            reader = cli("routing", "turn-begin", "primary", "--platform", "codex", "--turn-id", "fixture-turn")
            selected = [item for row in reader["expected"] for item in
                        ("--selected", row["installation_id"] + "=" + row["resolved_path"])]
            self.assertEqual(cli("routing", "turn-confirm", "primary", "--lease-id", reader["lease_id"], *selected)["status"], "confirmed")
            queued = cli("routing", "plan", "primary", "off", "--plan-out", path)
            self.assertEqual(apply(queued)["status"], "pending")
            self.assertEqual(read("primary"), "ROUTED")
            self.assertEqual(cli("routing", "turn-begin", "primary", "--platform", "codex", "--turn-id", "blocked")["status"], "pending")
            cli("routing", "turn-end", "primary", "--lease-id", reader["lease_id"])
            self.assertEqual(cli("recover", path, "--mode", "resume", "--approve-plan-id", queued["plan_id"])["status"], "completed")
            self.assertEqual(read("primary"), "DEFAULT")
            next_reader = cli("routing", "turn-begin", "primary", "--platform", "codex", "--turn-id", "new")
            self.assertEqual(cli("routing", "turn-confirm", "primary", "--lease-id", next_reader["lease_id"], *selected, code=3)["code"], "routing_guard_selection")
            cli("routing", "turn-end", "primary", "--lease-id", next_reader["lease_id"])
            marker.write_text("UNREVIEWED")
            for mode, want in (("off", "DEFAULT"), ("on", "ROUTED"), ("off", "DEFAULT")):
                prior = read("primary")
                plan = cli("routing", "plan", "primary", mode, "--plan-out", path)
                self.assertEqual(prior, read("primary"))
                self.assertEqual(cli("apply", path, "--approve-plan-id", "incorrect", code=3)["code"], "workspace_approval")
                self.assertEqual(apply(plan)["status"], "completed")
                self.assertEqual(read("primary"), want)
                self.assertEqual(read("sibling"), "DEFAULT")
                state = cli("routing", "status", "primary")
                self.assertEqual(state["mode"], mode)
                self.assertEqual([b["installation_id"] for b in state["bindings"]], ids)
            self.assertEqual(marker.read_text(), "UNREVIEWED")
            self.assertTrue(cli("verify", "primary", "sibling")["valid"])
