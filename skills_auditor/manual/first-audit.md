# Audit your own skills

Choose an existing directory containing the skills you want to inspect.
For example, to audit the skills installed for this user in Codex, run:

    skills-audit audit --skills-dir "$HOME/.agents/skills"

For a project installation, run skills-audit audit --skills-dir .agents/skills
from the project's root. Use skills-audit audit --help for additional options.

Check that the inventory lists the expected paths. An empty inventory is a
reason to check the directory. In the inventory, has_skill_md=true means the
file exists. The metadata check below the inventory reports whether its
frontmatter needs attention. For duplicate names, compare the listed paths.
For metadata findings, inspect the named SKILL.md and its frontmatter.
The final audit result line gives the exit code, reason, and explanation for
all selected directories together. For example, exit=5 reason=invalid_metadata
means the scan completed and found metadata to review. Read the finding above
it for the file and the specific problem. Run skills-audit audit --help for
the full exit-code checklist.
Running the audit leaves the installed skills in place. To revisit the sample,
run skills-audit docs demo.
