---
name: ai-cli-version
description: Check CLI versions, installed agent plugins, and standalone skill updates across Claude Code, Codex, Grok Build, Muse Code, and Antigravity, plus the tool CLIs agents call (twg, gh, ntn, Playwright CLI, gk).
---

From the task workspace, run `python3 "<plugin-root>/prepare.py" ai-cli-version`
(`py -3` on Windows). The plugin root is two directories above this skill's
directory. On success, read `SKILL.md` from the returned directory and follow it
with the original arguments. Use that directory for all relative resources. On
failure, report the error and stop.
