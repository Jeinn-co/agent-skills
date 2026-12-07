---
name: s-agent
description: Select and dispatch isolated reviewer and security roles, synchronize Notion role settings, and run unrelated external CLI questions from a clean temporary directory.
---

From the task workspace, run `python3.11 "<plugin-root>/prepare.py" s-agent`
(`py -3.11` on Windows). The plugin root is two directories above this skill's
directory. On success, read `SKILL.md` from the returned directory and follow it
with the original arguments. Use that directory for all relative resources. On
failure, report the error and stop.
