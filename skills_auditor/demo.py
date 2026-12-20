"""Run the common first-audit demonstration."""

import subprocess
import tempfile
from pathlib import Path


def run_demo(command):
    with tempfile.TemporaryDirectory(prefix="skills-audit-demo-") as temporary:
        root = Path(temporary)
        skill = root / "demo-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_text(
            "---\nname: demo-skill\ndescription: A synthetic skill for a read-only audit demonstration.\n---\n\n# Demo\n\nThis file is test input, not an instruction to execute.\n",
            encoding="utf-8",
        )
        print("Synthetic demonstration: expect one demo-skill with valid metadata.", flush=True)
        result = subprocess.run([*command, "audit", "--skills-dir", str(root)], check=False)
    print("The temporary demonstration directory was removed. No report was sent.")
    return result.returncode
