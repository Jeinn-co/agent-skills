---
name: cclean
description: Preview and remove untracked tooling artifacts in a Git working tree after approval. Use when the user invokes cclean or asks to clean up generated screenshots, test reports, debug logs, or temporary AI output.
license: MIT
metadata:
  author: Jeinn
  version: "1.0.1"
---

# Clean up tooling artifacts

When the host loads this file from its installed Jeinn plugin directory, look
two directories above the skill directory for `plugins/jeinn/skills/cclean/SKILL.md`.
If present, follow that entry with the original arguments. This applies to
full-package installs from GitHub.

Use the current Git working tree and run Git from its root. If there is no working tree, ask the user to open one. A cleanup request starts with a preview and requires separate approval before deletion.

## Find candidates

Use `git ls-files --others -z` to get untracked paths, including ignored paths. Read its NUL-delimited output literally. An ignore rule, untracked status, or an image extension alone does not identify an artifact. List regular files only. Skip symlinks and paths reached through symlinked directories.

- Include files named exactly `.DS_Store` outside protected directories.
- Use the project's test or browser configuration, a recognizable generated report layout, or a tool's output record to identify artifacts. Typical locations include `.playwright-cli/`, `.playwright-mcp/`, `test-results/`, `playwright-report/`, and `coverage/`. Confirm generated reports are no longer needed for investigation, comparison, or sharing.
- Include root-level package manager debug logs such as `npm-debug.log*`, `yarn-debug.log*`, `yarn-error.log*`, and `.pnpm-debug.log*` after they are no longer needed. Include temporary AI output only when the producing tool can be identified and the files are no longer in use.
- Treat loose images, recordings, and trace archives as candidates only when tool output identifies the exact files or the user names them for cleanup. For example, a screenshot path from a Playwright run is evidence. A loose SVG or a file called `trace.zip` on its own is not.

Exclude tracked files, dependencies, active build or compiler caches, source files apart from `.DS_Store`, hand-written notes, original assets, and local settings. Exclude credentials, `.env*` files, browser profiles, cookies, and authentication or storage state files even inside tool output folders. If you cannot tell whether a file is generated, in use, or sensitive, leave it out.

## Preview and get approval

Record each candidate's size and modification time. Show its exact path relative to the Git root, size, and why it qualifies. Group files if useful while keeping every path visible. Ask which listed files to remove. Require selection by exact path for loose images, recordings, or archives. Group approval covers only the specific files shown in that group.

## Remove approved files

Immediately before deletion, recheck each approved path against the current untracked list and its recorded file metadata. Skip it if it changed, is no longer a regular file, resolves outside the Git root or through a symlink, or now qualifies for an exclusion.

Delete approved files by their literal paths with a file-only operation such as `os.unlink`, `rm` without recursion, or PowerShell's `[System.IO.File]::Delete()`. Pass paths as data or arguments with literal handling. Leave directories alone. Report the exact files removed and any approved paths skipped or failed.
