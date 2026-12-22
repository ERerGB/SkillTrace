"""Regression cases for direct and batched reads in a single Codex turn."""
import unittest
from pathlib import Path

from manga_e2e import read_evidence


class EvidenceTest(unittest.TestCase):
    workspace = Path("/fixture/project")
    snapshot = Path("/fixture/store")
    source = Path("/fixture/source")

    def read(self, events):
        rows = [
            {"type": "session_meta", "payload": {"id": "t", "cwd": str(self.workspace)}},
            {"type": "turn_context", "payload": {"turn_id": "one"}},
        ]
        rows.extend({"type": "response_item", "payload": event} for event in events)
        return read_evidence(rows, self.snapshot, "t", "one", self.workspace, self.source)

    def test_batched_read_requires_matching_result_and_snapshot(self):
        call = {"type": "custom_tool_call", "call_id": "read",
                "input": "const base='/fixture/store/skills'; ['scenario-mangaka'].map(x => base+'/'+x+'/SKILL.md')"}
        result = {"type": "custom_tool_call_output", "call_id": "read", "output": "The parent's defaults"}
        self.assertEqual(self.read([call, result]), (["manga_entry"], False))
        self.assertEqual(self.read([call, dict(result, call_id="other")]), ([], False))
        self.assertEqual(self.read([call, dict(result, output="file not found")]), ([], False))
        other = dict(call, input=call["input"].replace("/fixture/store", "/fixture/source"))
        self.assertEqual(self.read([other, result]), ([], True))


if __name__ == "__main__":
    unittest.main()
