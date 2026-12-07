---
name: cclean
description: Preview untracked tooling artifacts in a Git working tree and remove selected files after approval. Use for cclean or cleanup of generated screenshots, reports, logs, or temporary AI output.
---

From the task workspace, run `python3 "<plugin-root>/prepare.py" cclean`
(`py -3` on Windows). The plugin root is two directories above this skill's
directory. On success, read `SKILL.md` from the returned directory and follow it
with the original arguments. Use that directory for all relative resources. On
failure, report the error and stop.
