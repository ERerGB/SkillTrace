#!/bin/sh
# Candidate treatment example only. No telemetry or filesystem repair.
printf 'Enter the skill directory you want to audit (an absolute path): '
IFS= read -r audit_skills_dir || exit 2
case "$audit_skills_dir" in
  /*) ;;
  *) printf '%s\n' 'Use an absolute directory path; no audit was run.' >&2; exit 2 ;;
esac
if [ ! -d "$audit_skills_dir" ]; then
  printf '%s\n' 'That directory does not exist; no audit was run.' >&2
  exit 2
fi
skills-audit audit --skills-dir "$audit_skills_dir"
audit_status=$?
printf '%s\n' 'Before reporting completion, confirm the inventory contains the skills you intended to inspect and that you understand the findings.'
printf '%s\n' 'An empty or wrong directory is not a completed actual audit, even when the command exits successfully. No report was sent.'
exit "$audit_status"
