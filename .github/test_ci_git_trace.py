"""Offline checks for the CI-only Git observer."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from ci_git_trace import PREFIX, Trace


class GitTraceTests(unittest.TestCase):
    def test_only_successful_transport_to_own_repository(self):
        trace = Trace()

        def record(sid, cmd, transport, args, code=0):
            def event(kind, **fields):
                trace.consume(json.dumps(dict(event=kind, sid=sid, **fields)))
            event("start", time="2026-12-28T00:00:00Z")
            event("cmd_name", name=cmd)
            event("child_start", child_class=transport, argv=args)
            event("exit", code=code)

        https = ["origin", "https://private@example.invalid/x"]
        target = ["origin", "https://private@github.com/ERerGB/SkillTrace.git"]
        record("a", "clone", "remote-https", target)
        record("b", "clone", "transport/ssh", ["git@github.com", "git-upload-pack 'ERerGB/skills-auditor.git'"])
        record("c", "clone", "remote-https", https)
        record("d", "clone", "remote-https", target, 128)
        record("e", "fetch", "remote-https", target)
        record("f", "clone", "remote-https", ["https://github.com/ERerGB/SkillTrace-fork.git"])
        record("g", "clone", "transport/file", ["private"])
        row = trace.summary()
        self.assertEqual([c["id"] for c in row["clones"]], [hashlib.sha256(x).hexdigest() for x in (b"a", b"b")])
        self.assertEqual([row[k] for k in ["other", "failed", "fetch", "local"]], [2, 1, 1, 1])
        self.assertNotIn("private", json.dumps(row))
        trace.consume("broken private data")
        self.assertTrue(trace.invalid)
        self.assertFalse(trace.summary()["ok"])

    @unittest.skipIf(os.name == "nt", "POSIX CI shell")
    def test_real_grandchild_local_git_and_exit_status(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "--bare", "-q", str(root / "fixture")], check=True)
            script = root / "step"
            script.write_text("python3 -c \"import subprocess; subprocess.run(['git','clone','-q',"
                              "'file://" + str(root / "fixture") + "','copy'], check=True)\"\nexit 27\n")
            result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().with_name("ci_git_trace.py")),
                                     "test", str(script)], cwd=temp, text=True, capture_output=True)
            self.assertEqual(result.returncode, 27)
            self.assertTrue(result.stdout.startswith(PREFIX))
            record = json.loads(result.stdout[len(PREFIX):])
            self.assertTrue(record["ok"])
            self.assertEqual(record["local"], 1)
            self.assertEqual(record["clones"], [])
            self.assertNotIn(temp, result.stdout)


if __name__ == "__main__":
    unittest.main()
